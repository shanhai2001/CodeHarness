"""Durable agent runs used by the web client."""
import asyncio
import json
import logging
import os
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text, update

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.process import build_partial_answer
from codeharness.agent.provider_service import (
    ProviderConnectionError,
    ProviderDiscoveryService,
    confirmed_capability_updates,
    context_window_for_model,
    create_runtime_provider,
)
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutionStateUnknown, ToolExecutor
from codeharness.collaboration.manager import (
    IsolationMode,
    ParentRunContext,
    SubagentManager,
)
from codeharness.collaboration.runtime import build_subagent_manager
from codeharness.collaboration.tools import register_subagent_tools
from codeharness.context.memory import MemoryService
from codeharness.context.offloading import ReadToolResultTool, ToolResultStore
from codeharness.context.runtime import MemoryConfigurationError, build_memory_runtime
from codeharness.infrastructure.config import CodeHarnessConfig
from codeharness.infrastructure.credentials import LocalCredentialStore
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import (
    ContextSnapshotRepository,
    MemoryJobRepository,
    MemoryRepository,
    ModelConfigurationRepository,
    ProviderRepository,
    RunRepository,
    SessionRepository,
    SubagentSettingsRepository,
    WorkspaceRepository,
)
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.infrastructure.repositories.durable_tool_execution import (
    DurableToolExecutionRepository,
)
from codeharness.infrastructure.tables import (
    AgentRunTable,
    RunTable,
    SessionTable,
    ToolExecutionTable,
)
from codeharness.mcp import McpRuntimeRegistry
from codeharness.planner.manager import (
    DatabasePlanStore,
    PlanManager,
)
from codeharness.skills.service import SkillError, SkillManager
from codeharness.workspace.builtin_tools import AskUserTool, create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry

logger = logging.getLogger(__name__)


class StartAgentRun(BaseModel):
    run_id: uuid.UUID
    user_message: str = Field(min_length=1, max_length=100000)
    session_id: str | None = None
    permission_mode: Literal["read-only", "workspace-write"] = "read-only"
    model_id: str | None = Field(default=None, min_length=1, max_length=200)
    reasoning_effort: Literal["low", "medium", "high", "xhigh", "max", "none", "on", "off"] | None = None
    skill_ids: list[str] = Field(default_factory=list, max_length=20)


class AnswerQuestion(BaseModel):
    answer: str | list[str]


def make_agent_router(
    get_database: Callable,
    get_data_dir: Callable = lambda: Path.home() / ".codeharness",
    mcp_registry: McpRuntimeRegistry | None = None,
) -> APIRouter:
    router = APIRouter()
    tasks: dict[str, asyncio.Task] = {}
    active_subagent_managers: dict[str, SubagentManager] = {}
    skill_manager: SkillManager | None = None
    skill_manager_dir: Path | None = None

    def workspace_skill_manager() -> SkillManager:
        nonlocal skill_manager, skill_manager_dir
        selected_dir = Path(get_data_dir()).expanduser().resolve()
        if skill_manager is None or skill_manager_dir != selected_dir:
            skill_manager = SkillManager(selected_dir)
            skill_manager_dir = selected_dir
        return skill_manager

    def acquire_run_lock(db: Database, run_id: str) -> int | None:
        lock_dir = db.db_path.parent / "run-locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_dir / f"{run_id}.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except (BlockingIOError, OSError):
            os.close(fd)
            return None
        return fd

    def require_database():
        db = get_database()
        if db is None:
            raise HTTPException(status_code=503, detail="Database not initialized")
        return db

    async def managed_model_options(force_refresh: bool = False):
        db = get_database()
        if db is None:
            return None, []
        async with db.get_session() as session:
            providers = {
                provider.id: provider
                for provider in await ProviderRepository(session).list(enabled_only=True)
            }
            models = [
                model
                for model in await ModelConfigurationRepository(session).list(enabled_only=True)
                if model.provider_id in providers
            ]
        if not models:
            return None, []
        if force_refresh:
            service = ProviderDiscoveryService(get_data_dir())
            model_ids_by_provider: dict[str, list[str]] = {}
            for model in models:
                model_ids_by_provider.setdefault(model.provider_id, []).append(model.model_id)
            for provider_id, model_ids in model_ids_by_provider.items():
                metadata = await service.enrich_models(
                    providers[provider_id],
                    model_ids,
                    force_refresh=True,
                )
                async with db.get_session() as session:
                    repo = ModelConfigurationRepository(session)
                    for configured_model in await repo.list(provider_id=provider_id):
                        values = metadata.get(configured_model.model_id)
                        if values is None:
                            continue
                        await repo.update(
                            configured_model.id,
                            confirmed_capability_updates(values),
                        )
                    await session.commit()
            async with db.get_session() as session:
                providers = {
                    provider.id: provider
                    for provider in await ProviderRepository(session).list(enabled_only=True)
                }
                models = [
                    model
                    for model in await ModelConfigurationRepository(session).list(
                        enabled_only=True
                    )
                    if model.provider_id in providers
                ]
        default = next((model for model in models if model.is_default), models[0])
        result = []
        for model in models:
            provider = providers[model.provider_id]
            item = {
                "id": model.id,
                "model_id": model.model_id,
                "provider_id": provider.metadata_provider_id
                or provider.preset_id
                or provider.id,
                "provider_name": provider.name,
                "display_name": model.display_name,
            }
            if model.reasoning_supported is not None:
                item["reasoning_supported"] = model.reasoning_supported
            if model.reasoning_options:
                reasoning = {"options": model.reasoning_options}
                if model.reasoning_default is not None and any(
                    option.get("id") == model.reasoning_default
                    for option in model.reasoning_options
                ):
                    reasoning["default_option"] = model.reasoning_default
                item["reasoning"] = reasoning
            result.append(item)
        return default.id, result

    async def runtime_provider_for_config(model_config_id: str):
        db = get_database()
        if db is None:
            raise HTTPException(status_code=503, detail="Database not initialized")
        async with db.get_session() as session:
            model = await ModelConfigurationRepository(session).get(model_config_id)
            provider = (
                await ProviderRepository(session).get(model.provider_id)
                if model
                else None
            )
        if model is None or provider is None or not provider.enabled:
            raise HTTPException(status_code=400, detail="所选模型配置已不可用")
        stored = LocalCredentialStore(Path(get_data_dir())).get(provider.id)
        if provider.auth_type == "bearer" and not stored["api_key"]:
            raise HTTPException(
                status_code=400,
                detail=f"{provider.name} 尚未配置 API Key",
            )
        return create_runtime_provider(
            provider,
            stored["api_key"],
            stored["headers"],
            model.model_id,
        )

    async def runtime_provider_for_run(db: Database, run_id: str):
        async with db.get_session() as session:
            _, _, _, provider_config_id = await AgentRunRepository(
                session
            ).model_settings(run_id)
        if not provider_config_id:
            raise HTTPException(
                status_code=409,
                detail="运行未绑定数据库模型配置，无法安全恢复；旧环境变量配置不会被读取",
            )
        return await runtime_provider_for_config(provider_config_id)

    @router.get("/api/model-options")
    async def get_model_options():
        from dataclasses import asdict
        default_model, infos = await managed_model_options()
        models = []
        for info in infos:
            if isinstance(info, dict):
                models.append(info)
                continue
            item = asdict(info)
            if not item["reasoning_supported"]:
                item.pop("reasoning_supported")
            if item["reasoning"] is None:
                item.pop("reasoning")
            elif item["reasoning"]["default_option"] is None:
                item["reasoning"].pop("default_option")
            models.append(item)
        return {"default_model": default_model, "models": models}

    @router.post("/api/model-options/refresh")
    async def refresh_model_options():
        try:
            await managed_model_options(force_refresh=True)
        except ProviderConnectionError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return await get_model_options()

    async def owned_run(db, workspace_id, run_id):
        async with db.get_session() as session:
            run = await RunRepository(session).get(run_id)
            conversation = await SessionRepository(session).get(run.session_id) if run else None
            mode = await AgentRunRepository(session).mode(run_id) if run else None
            if not conversation or conversation.workspace_id != workspace_id or mode is None:
                raise HTTPException(status_code=404, detail="Run not found")
            return run, conversation, mode

    async def service_for(
        db,
        provider,
        session,
        workspace_id,
        mode,
        bus,
        context_window: int = 8000,
        subagent_manager: SubagentManager | None = None,
    ):
        registry = ToolRegistry()
        registry.register(AskUserTool())
        result_store = ToolResultStore(Path(get_data_dir()))
        registry.register(ReadToolResultTool(result_store))
        skill_service = workspace_skill_manager().service(workspace_id, None)
        workspace = None
        mcp_manager = None
        if workspace_id is not None:
            workspace = await WorkspaceRepository(session).get(workspace_id)
            if workspace is None:
                raise ValueError("Workspace not found")
            skill_service = workspace_skill_manager().service(
                workspace.id,
                Path(workspace.root_path),
            )
            filesystem = FileSystem(
                Path(workspace.root_path),
                skill_resource_reader=skill_service.skill_read_resolver(),
            )
            for tool in create_builtin_tools(filesystem):
                registry.register(tool)
        if mcp_registry is not None:
            mcp_manager = await mcp_registry.manager_for(
                workspace_id,
                Path(workspace.root_path) if workspace is not None else Path.cwd(),
            )
            await mcp_manager.register_tools(registry)
        if subagent_manager is not None:
            register_subagent_tools(registry, subagent_manager)
        try:
            memory_runtime = await build_memory_runtime(
                session,
                Path(get_data_dir()),
            )
            memory_service = memory_runtime.service
        except MemoryConfigurationError as error:
            logger.warning("Long-term memory is unavailable: %s", error)
            memory_service = MemoryService(MemoryRepository(session))
        executor = ToolExecutor(
            registry,
            durable_tool_execution_repo=DurableToolExecutionRepository(db),
            permission_mode=mode,
        )
        planner_manager = None
        if CodeHarnessConfig().planner.enabled:
            planner_manager = PlanManager(DatabasePlanStore(db), event_bus=bus)
        return AgentServiceV2(
            provider,
            registry,
            executor,
            SessionRepository(session),
            RunRepository(session),
            bus,
            str(db.db_path.parent / "checkpoints.db"),
            stream_model=True,
            context_window=context_window,
            snapshot_repo=ContextSnapshotRepository(session),
            memory_service=memory_service,
            tool_result_store=result_store,
            memory_job_repo=MemoryJobRepository(session),
            skill_service=skill_service,
            mcp_manager=mcp_manager,
            mcp_manager_owned=False,
            subagent_manager=subagent_manager,
            planner_manager=planner_manager,
        )

    async def work(db: Database, provider, run_id: str, workspace_id: str | None, answer=None):
        bus = EventBus()
        service = None
        result = None
        manager = active_subagent_managers.get(run_id)
        queue: asyncio.Queue = asyncio.Queue()
        subagent_event_types = (
            EventType.SUBAGENT_STARTED,
            EventType.SUBAGENT_COMPLETED,
            EventType.SUBAGENT_FAILED,
            EventType.SUBAGENT_APPROVAL_REQUESTED,
            EventType.SUBAGENT_APPROVAL_ANSWERED,
        )
        for kind in (
            EventType.MODEL_STARTED,
            EventType.MODEL_COMPLETED,
            EventType.MODEL_STREAM_CHUNK,
            EventType.TOOL_STARTED,
            EventType.TOOL_COMPLETED,
            EventType.TOOL_FAILED,
            EventType.PLAN_UPDATED,
            *subagent_event_types,
        ):
            def capture(event, kind=kind):
                # Tool arguments and results can contain sensitive project content.
                subagent_fields = {
                    key: event.data[key]
                    for key in (
                        "parent_run_id",
                        "agent_id",
                        "agent_type",
                        "workspace_path",
                        "task",
                        "isolation",
                        "status",
                        "result",
                        "error",
                        "duration_ms",
                        "branch",
                        "base_commit",
                        "changed_files",
                        "worktree_cleaned",
                        "warnings",
                        "question",
                        "answer",
                        "approval_id",
                    )
                    if key in event.data
                }
                if kind == EventType.MODEL_STREAM_CHUNK:
                    data = {**subagent_fields, "text": event.data.get("text", "")}
                elif kind == EventType.MODEL_COMPLETED:
                    data = {**subagent_fields, "tool_calls": event.data.get("tool_calls", 0)}
                elif kind == EventType.PLAN_UPDATED:
                    data = {
                        "run_id": event.data.get("run_id"),
                        "revision": event.data.get("revision"),
                        "explanation": event.data.get("explanation"),
                        "plan": event.data.get("plan"),
                    }
                elif kind in (EventType.TOOL_STARTED, EventType.TOOL_COMPLETED, EventType.TOOL_FAILED):
                    data = {**subagent_fields, "tool": event.data.get("tool", "")}
                else:
                    data = subagent_fields
                queue.put_nowait((kind.value, data))
            bus.subscribe(kind, capture)

        async def write_events():
            while True:
                item = await queue.get()
                if item is None:
                    return
                batch = [item]
                while not queue.empty():
                    item = queue.get_nowait()
                    if item is None:
                        async with db.get_session() as event_session:
                            await AgentRunRepository(event_session).append_events(run_id, batch)
                        return
                    batch.append(item)
                async with db.get_session() as event_session:
                    await AgentRunRepository(event_session).append_events(run_id, batch)

        writer = asyncio.create_task(write_events())
        try:
            async with db.get_session() as session:
                repo = RunRepository(session)
                run = await repo.get(run_id)
                mode = await AgentRunRepository(session).mode(run_id)
                if not run or mode is None:
                    return
                (
                    selected_model,
                    reasoning_effort,
                    omit_temperature,
                    provider_config_id,
                ) = await AgentRunRepository(session).model_settings(run_id)
                skill_ids = await AgentRunRepository(session).skill_ids(run_id)
                if selected_model is not None:
                    if callable(getattr(provider, "with_options", None)):
                        provider = provider.with_options(selected_model, reasoning_effort, omit_temperature)
                    elif getattr(provider, "model", None) != selected_model or reasoning_effort is not None:
                        raise ValueError("Configured model provider cannot select a model")
                configured_model = (
                    await ModelConfigurationRepository(session).get(
                        provider_config_id
                    )
                    if provider_config_id
                    else None
                )
                if (
                    manager is None
                    and workspace_id is not None
                    and await SubagentSettingsRepository(session).effective_enabled(
                        CodeHarnessConfig().subagents.enabled
                    )
                ):
                    workspace = await WorkspaceRepository(session).get(
                        workspace_id
                    )
                    if workspace is not None:
                        parent = ParentRunContext(
                            run_id=run_id,
                            session_id=run.session_id,
                            workspace_id=workspace.id,
                            workspace_path=Path(workspace.root_path),
                            permission_mode=mode,
                        )

                        async def extra_tools(spec, child_workspace):
                            if (
                                mcp_registry is None
                                or spec.isolation is IsolationMode.WORKTREE
                            ):
                                return ()
                            child_registry = await mcp_registry.manager_for(
                                workspace_id,
                                child_workspace,
                            )
                            discovered = ToolRegistry()
                            await child_registry.register_tools(discovered)
                            return [
                                discovered.get(name)
                                for name in discovered.tool_names()
                            ]

                        manager = build_subagent_manager(
                            parent=parent,
                            database=db,
                            model_provider=provider,
                            data_dir=Path(get_data_dir()),
                            event_bus=bus,
                            config=CodeHarnessConfig().subagents,
                            context_window=context_window_for_model(
                                configured_model
                            ),
                            extra_tools_factory=extra_tools,
                        )
                        active_subagent_managers[run_id] = manager
                service = await service_for(
                    db,
                    provider,
                    session,
                    workspace_id,
                    mode,
                    bus,
                    context_window_for_model(configured_model),
                    manager,
                )
                if answer is None:
                    result = await service.execute(RunRequest(workspace_path=Path("."), workspace_id=workspace_id,
                                                   session_id=run.session_id, user_message=run.user_message or "",
                                                   existing_run_id=run_id, skill_ids=skill_ids), load_history=True)
                else:
                    result = await service.resume_claimed(run_id, answer)
            queue.put_nowait(("run.status", {"status": result.status.value}))
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error("Agent run failed: %s", run_id)
            async with db.get_session() as session:
                # A failed resume after execution started is unknown and must not be retried blindly.
                message = str(error) if isinstance(error, ToolExecutionStateUnknown) else "执行中断，状态未知；请检查运行记录后再操作"
                await RunRepository(session).update_result(run_id, RunStatus.FAILED, error=message)
                await session.commit()
            queue.put_nowait(("run.status", {"status": "FAILED"}))
        finally:
            keep_manager = (
                result is not None and result.status == RunStatus.WAITING_USER
            )
            if manager is not None and not keep_manager:
                await manager.close()
                if active_subagent_managers.get(run_id) is manager:
                    active_subagent_managers.pop(run_id, None)
            if service is not None:
                await service.close()
            queue.put_nowait(None)
            try:
                await writer
            except Exception:
                logger.error("Failed to persist agent events for run %s", run_id)
    def launch(db, provider, run_id, workspace_id, answer=None, lock_fd=None):
        if lock_fd is None:
            lock_fd = acquire_run_lock(db, run_id)
        if lock_fd is None:
            return False
        try:
            task = asyncio.create_task(work(db, provider, run_id, workspace_id, answer))
        except BaseException:
            os.close(lock_fd)
            raise
        tasks[run_id] = task
        def finished(done):
            os.close(lock_fd)
            if tasks.get(run_id) is done:
                tasks.pop(run_id, None)
        task.add_done_callback(finished)
        return True

    @router.post("/api/workspaces/{workspace_id}/agent-runs")
    async def start(workspace_id: str, request: StartAgentRun):
        db = require_database()
        workspace_id = None if workspace_id == "-" else workspace_id
        mode = PermissionMode(request.permission_mode)
        default_model, infos = await managed_model_options()
        choices = {}
        for info in infos:
            if isinstance(info, dict):
                choices[info["id"]] = [
                    option.get("id")
                    for option in info.get("reasoning", {}).get("options", [])
                    if isinstance(option, dict) and option.get("id")
                ]
            else:
                choices[info.id] = (
                    [option.id for option in info.reasoning.options]
                    if info.reasoning
                    else []
                )
        selected_configuration = request.model_id or default_model
        selected_info = next(
            (
                item
                for item in infos
                if not isinstance(item, dict) and item.id == selected_configuration
            ),
            None,
        )
        if selected_info is None:
            selected_info = next(
                (
                    item
                    for item in infos
                    if isinstance(item, dict) and item["id"] == selected_configuration
                ),
                None,
            )
        selected_model = (
            selected_info["model_id"]
            if isinstance(selected_info, dict)
            else selected_configuration
        )
        omit_temperature = bool(set(choices.get(selected_configuration, [])) & {"none", "low", "medium", "high", "xhigh", "max"})
        if isinstance(selected_info, dict):
            provider_config_id = selected_info["id"]
        else:
            provider_config_id = None
        provider = (
            await runtime_provider_for_config(provider_config_id)
            if provider_config_id is not None
            else None
        )
        if workspace_id is None and mode != PermissionMode.READ_ONLY:
            raise HTTPException(status_code=400, detail="选择工作空间后才能启用自动模式")
        skill_service = workspace_skill_manager().service(None, None)
        if workspace_id is not None:
            async with db.get_session() as skill_lookup_session:
                skill_workspace = await WorkspaceRepository(
                    skill_lookup_session
                ).get(workspace_id)
            if skill_workspace is None:
                raise HTTPException(status_code=404, detail="Workspace not found")
            skill_service = workspace_skill_manager().service(
                skill_workspace.id,
                Path(skill_workspace.root_path),
            )
        try:
            selected_skill_ids = [
                record.id
                for record in await asyncio.to_thread(
                    skill_service.validate_manual_ids,
                    request.skill_ids,
                )
            ]
        except SkillError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        run_id = str(request.run_id)
        async with db.get_session() as session:
            # Serialize checks and creation, so one workspace has at most one active run.
            await session.execute(text("BEGIN IMMEDIATE"))
            workspace = await WorkspaceRepository(session).get(workspace_id) if workspace_id else None
            if workspace_id and workspace is None:
                raise HTTPException(status_code=404, detail="Workspace not found")
            existing = await RunRepository(session).get(run_id)
            if existing:
                conversation = await SessionRepository(session).get(existing.session_id)
                saved_mode = await AgentRunRepository(session).mode(run_id)
                saved_model, saved_effort, _, saved_provider_config = await AgentRunRepository(session).model_settings(run_id)
                saved_skill_ids = await AgentRunRepository(session).skill_ids(run_id)
                requested_saved_model = saved_provider_config or saved_model
                if (
                    not conversation
                    or conversation.workspace_id != workspace_id
                    or existing.user_message != request.user_message
                    or saved_mode != mode
                    or (request.model_id is not None and requested_saved_model != request.model_id)
                    or saved_effort != request.reasoning_effort
                    or (request.session_id and request.session_id != existing.session_id)
                    or (request.skill_ids and saved_skill_ids != selected_skill_ids)
                ):
                    raise HTTPException(status_code=409, detail="Run identifier already used")
                if existing.status == RunStatus.CREATED:
                    await session.commit()
                    existing_provider = (
                        provider
                        if saved_provider_config == provider_config_id and provider is not None
                        else await runtime_provider_for_run(db, run_id)
                    )
                    async with db.get_session() as claim_session:
                        claimed = await AgentRunRepository(claim_session).claim_new(run_id)
                    if claimed:
                        launch(db, existing_provider, run_id, workspace_id)
                        return {"run_id": run_id, "session_id": existing.session_id, "status": "RUNNING"}
                return {"run_id": run_id, "session_id": existing.session_id, "status": existing.status.value}
            if not infos:
                raise HTTPException(
                    status_code=503,
                    detail="请先在设置中添加并启用供应商和模型",
                )
            if selected_info is None or provider is None:
                raise HTTPException(status_code=400, detail="所选模型未配置")
            if request.model_id and request.model_id not in choices:
                raise HTTPException(status_code=400, detail="所选模型未配置")
            if request.reasoning_effort and (not selected_configuration or request.reasoning_effort not in choices.get(selected_configuration, [])):
                raise HTTPException(status_code=400, detail="所选模型不支持该思考强度")
            conversation = await SessionRepository(session).get(request.session_id) if request.session_id else None
            if request.session_id and (not conversation or conversation.workspace_id != workspace_id):
                raise HTTPException(status_code=404, detail="Session not found")
            if workspace_id is not None:
                active = await session.scalar(select(RunTable.id).join(SessionTable, RunTable.session_id == SessionTable.id)
                                              .where(SessionTable.workspace_id == workspace_id, RunTable.status.in_(["CREATED", "RUNNING", "WAITING_USER"])) .limit(1))
            elif conversation:
                active = await session.scalar(select(RunTable.id).where(RunTable.session_id == conversation.id, RunTable.status.in_(["CREATED", "RUNNING", "WAITING_USER"])).limit(1))
            else:
                active = None
            if active:
                raise HTTPException(status_code=409, detail="已有任务正在执行或等待回答")
            now = datetime.utcnow()
            if conversation is None:
                title = request.user_message.split("\n")[0][:50].strip()
                conversation = Session(id=str(uuid.uuid4()), workspace_id=workspace_id, agent_id="default", thread_id=str(uuid.uuid4()), title=title, created_at=now, updated_at=now)
                await SessionRepository(session).create(conversation)
            run = Run(id=run_id, session_id=conversation.id, status=RunStatus.CREATED, user_message=request.user_message,
                      result=None, error=None, usage_total_tokens=None, created_at=now, updated_at=now)
            await RunRepository(session).create(run)
            await AgentRunRepository(session).create(
                run_id,
                mode,
                selected_model,
                request.reasoning_effort,
                omit_temperature,
                provider_config_id,
                selected_skill_ids,
            )
            await session.commit()
        async with db.get_session() as session:
            claimed = await AgentRunRepository(session).claim_new(run_id)
        if claimed:
            launch(db, provider, run_id, workspace_id)
        return {"run_id": run_id, "session_id": conversation.id, "status": "RUNNING" if claimed else "CREATED"}

    @router.get("/api/workspaces/{workspace_id}/agent-runs/{run_id}")
    async def status(workspace_id: str, run_id: str):
        db = require_database()
        workspace_id = None if workspace_id == "-" else workspace_id
        run, conversation, mode = await owned_run(db, workspace_id, run_id)
        async with db.get_session() as session:
            (
                selected_model,
                reasoning_effort,
                _,
                provider_config_id,
            ) = await AgentRunRepository(session).model_settings(run_id)
        question = None
        if run.status == RunStatus.WAITING_USER:
            provider = await runtime_provider_for_run(db, run_id)
            async with db.get_session() as session:
                service = await service_for(db, provider, session, workspace_id, mode, EventBus())
                question = await service.pending_question(run_id)
        plan = await PlanManager(DatabasePlanStore(db)).get(run_id)
        return {"run_id": run.id, "session_id": run.session_id, "workspace_id": workspace_id,
                "status": run.status.value, "user_message": run.user_message, "assistant_message": run.result,
                "error": run.error, "created_at": run.created_at.isoformat(), "question": question,
                "permission_mode": mode.value, "model_id": selected_model,
                "model_config_id": provider_config_id, "reasoning_effort": reasoning_effort,
                "plan": plan.model_dump(mode="json") if plan is not None else None,
                "parent_run_id": run.parent_run_id, "agent_type": run.agent_type,
                "isolation": run.isolation, "worktree_path": run.worktree_path,
                "worktree_branch": run.worktree_branch,
                "worktree_base_commit": run.worktree_base_commit,
                "worktree_changed_files": run.worktree_changed_files,
                "worktree_cleaned": run.worktree_cleaned,
                "worktree_warnings": run.worktree_warnings,
                "execution_state": "unknown" if run.status in (RunStatus.CREATED, RunStatus.RUNNING) and run_id not in tasks else "known"}

    @router.get("/api/workspaces/{workspace_id}/agent-runs/{run_id}/plan")
    async def plan_snapshot(workspace_id: str, run_id: str):
        db = require_database()
        workspace_id = None if workspace_id == "-" else workspace_id
        await owned_run(db, workspace_id, run_id)
        plan = await PlanManager(DatabasePlanStore(db)).get(run_id)
        return plan.model_dump(mode="json") if plan is not None else None

    @router.get("/api/workspaces/{workspace_id}/sessions/{session_id}/active-agent-run")
    async def active_run(workspace_id: str, session_id: str, include_latest: bool = False):
        db = require_database()
        workspace_id = None if workspace_id == "-" else workspace_id
        async with db.get_session() as session:
            conversation = await SessionRepository(session).get(session_id)
            if not conversation or conversation.workspace_id != workspace_id:
                raise HTTPException(status_code=404, detail="Session not found")
            stmt = select(RunTable.id).join(AgentRunTable, AgentRunTable.run_id == RunTable.id).where(RunTable.session_id == session_id)
            if not include_latest:
                stmt = stmt.where(RunTable.status.in_(["CREATED", "RUNNING", "WAITING_USER"]))
            run_id = await session.scalar(stmt.order_by(RunTable.created_at.desc()).limit(1))
        return {"run_id": run_id}

    @router.post("/api/workspaces/{workspace_id}/agent-runs/{run_id}/answer")
    async def answer_question(workspace_id: str, run_id: str, request: AnswerQuestion):
        db = require_database()
        provider = await runtime_provider_for_run(db, run_id)
        workspace_id = None if workspace_id == "-" else workspace_id
        previous = tasks.get(run_id)
        if previous is not None:
            await asyncio.shield(previous)
        run, _, mode = await owned_run(db, workspace_id, run_id)
        if run.status != RunStatus.WAITING_USER:
            raise HTTPException(status_code=409, detail="Run is not waiting for an answer")
        async with db.get_session() as session:
            service = await service_for(db, provider, session, workspace_id, mode, EventBus())
            question = await service.pending_question(run_id)
            valid = AskUserTool().execute(question, {"user_answer": request.answer})
            if valid.status != "success":
                raise HTTPException(status_code=422, detail=valid.error)
            lock_fd = acquire_run_lock(db, run_id)
            if lock_fd is None:
                raise HTTPException(status_code=409, detail="任务仍在其他进程中运行")
            try:
                claimed = await AgentRunRepository(session).claim_answer(run_id, request.answer, question["tool_call_id"])
            except BaseException:
                os.close(lock_fd)
                raise
            if not claimed:
                os.close(lock_fd)
                raise HTTPException(status_code=409, detail="Run was already resumed")
        launch(db, provider, run_id, workspace_id, request.answer, lock_fd)
        return {"status": "RUNNING"}

    @router.post("/api/workspaces/{workspace_id}/agent-runs/{run_id}/recover")
    async def recover(workspace_id: str, run_id: str):
        """Recover only a persisted question or a committed answer at that question."""
        db = require_database()
        provider = await runtime_provider_for_run(db, run_id)
        workspace_id = None if workspace_id == "-" else workspace_id
        run, _, mode = await owned_run(db, workspace_id, run_id)
        if run.status not in (RunStatus.CREATED, RunStatus.RUNNING, RunStatus.WAITING_USER):
            raise HTTPException(status_code=409, detail="任务已结束")
        lock_fd = acquire_run_lock(db, run_id)
        if lock_fd is None:
            raise HTTPException(status_code=409, detail="任务仍在其他进程中运行")
        handed_off = False
        try:
            async with db.get_session() as session:
                run = await RunRepository(session).get(run_id)
                if not run or run.status not in (RunStatus.CREATED, RunStatus.RUNNING, RunStatus.WAITING_USER):
                    raise HTTPException(status_code=409, detail="任务状态已改变")
                if run.status == RunStatus.WAITING_USER:
                    return {"status": "WAITING_USER"}
                if run.status == RunStatus.CREATED:
                    if not await AgentRunRepository(session).claim_new(run_id):
                        raise HTTPException(status_code=409, detail="任务状态已改变")
                    handed_off = launch(db, provider, run_id, workspace_id, lock_fd=lock_fd)
                    return {"status": "RUNNING"}
                service = await service_for(db, provider, session, workspace_id, mode, EventBus())
                question = await service.checkpoint_question(run_id)
                if question is None:
                    raise HTTPException(status_code=409, detail="执行状态未知，无法安全恢复；请检查记录后决定是否取消")
                saved_call_id, saved_answer = await AgentRunRepository(session).saved_answer(run_id)
                if saved_answer is not None and saved_call_id is None:
                    raise HTTPException(status_code=409, detail="回答记录缺少关联标识，无法安全恢复")
                if saved_call_id == question.get("tool_call_id") and saved_answer is not None:
                    execution = await session.scalar(select(ToolExecutionTable).where(
                        ToolExecutionTable.run_id == run_id,
                        ToolExecutionTable.tool_call_id == saved_call_id,
                    ))
                    if execution and execution.status not in ("SUCCEEDED", "FAILED"):
                        raise HTTPException(status_code=409, detail="工具执行状态未知，无法安全重试")
                    if AskUserTool().execute(question, {"user_answer": saved_answer}).status != "success":
                        raise HTTPException(status_code=409, detail="已保存的回答无效，无法安全恢复")
                    handed_off = launch(db, provider, run_id, workspace_id, saved_answer, lock_fd)
                    return {"status": "RUNNING"}
                changed = await session.execute(update(RunTable).where(RunTable.id == run_id, RunTable.status == "RUNNING")
                                                .values(status="WAITING_USER", updated_at=datetime.utcnow()))
                await session.commit()
                if changed.rowcount != 1:
                    raise HTTPException(status_code=409, detail="任务状态已改变")
                return {"status": "WAITING_USER"}
        finally:
            if not handed_off:
                os.close(lock_fd)

    @router.get("/api/workspaces/{workspace_id}/agent-runs/{run_id}/events")
    async def events(workspace_id: str, run_id: str, request: Request, after: int = Query(0, ge=0)):
        db = require_database()
        workspace_id = None if workspace_id == "-" else workspace_id
        await owned_run(db, workspace_id, run_id)
        try:
            cursor = max(after, int(request.headers.get("last-event-id", "0")))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid event cursor") from None

        async def stream():
            nonlocal cursor
            heartbeat = asyncio.get_running_loop().time()
            while not await request.is_disconnected():
                async with db.get_session() as session:
                    batch = await AgentRunRepository(session).events_after(run_id, cursor)
                    run = await RunRepository(session).get(run_id)
                for item in batch:
                    cursor = item["sequence"]
                    yield f'id: {cursor}\ndata: {json.dumps(item, ensure_ascii=False)}\n\n'
                if run and run.status in (RunStatus.WAITING_USER, RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED) and run_id not in tasks:
                    yield f'data: {json.dumps({"type": "snapshot", "data": {"status": run.status.value}})}\n\n'
                    return
                if run and run.status in (RunStatus.RUNNING, RunStatus.CREATED) and run_id not in tasks:
                    yield f'data: {json.dumps({"type": "snapshot", "data": {"status": run.status.value, "execution_state": "unknown"}})}\n\n'
                    return
                now = asyncio.get_running_loop().time()
                if now - heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    heartbeat = now
                await asyncio.sleep(0.2)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.post("/api/workspaces/{workspace_id}/agent-runs/{run_id}/cancel")
    async def cancel(workspace_id: str, run_id: str):
        db = require_database()
        workspace_id = None if workspace_id == "-" else workspace_id
        run, _, _ = await owned_run(db, workspace_id, run_id)
        if run.status not in (RunStatus.CREATED, RunStatus.RUNNING, RunStatus.WAITING_USER):
            raise HTTPException(status_code=409, detail="Run is already finished")
        task = tasks.get(run_id)
        lock_fd = None
        if task is None:
            lock_fd = acquire_run_lock(db, run_id)
            if lock_fd is None:
                raise HTTPException(status_code=409, detail="任务仍在其他进程中运行，无法确认已停止")
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            if tasks.get(run_id) is task:
                tasks.pop(run_id, None)
        manager = active_subagent_managers.pop(run_id, None)
        if manager is not None:
            await manager.close()
        try:
            async with db.get_session() as session:
                events = await AgentRunRepository(session).events_after(run_id, 0)
                values = {
                    "status": "CANCELLED",
                    "error": "Cancelled by user",
                    "updated_at": datetime.utcnow(),
                }
                partial_answer = build_partial_answer(events)
                if partial_answer:
                    values["result"] = partial_answer
                changed = await session.execute(update(RunTable).where(RunTable.id == run_id,
                    RunTable.status.in_(["CREATED", "RUNNING", "WAITING_USER"]))
                    .values(**values))
                await session.commit()
        finally:
            if lock_fd is not None:
                os.close(lock_fd)
        if changed.rowcount != 1:
            raise HTTPException(status_code=409, detail="Run is already finished")
        return {"status": "CANCELLED"}

    return router
