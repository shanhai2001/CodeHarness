"""Durable agent runs used by the web client."""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal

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
from codeharness.agent.model_registry import ModelRegistry, ReasoningConfig, ReasoningOption
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutor, ToolExecutionStateUnknown
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository, WorkspaceRepository
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.infrastructure.repositories.durable_tool_execution import DurableToolExecutionRepository
from codeharness.infrastructure.tables import AgentRunTable, RunTable, SessionTable, ToolExecutionTable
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
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] | None = None


class AnswerQuestion(BaseModel):
    answer: str | list[str]


def make_agent_router(get_database: Callable, get_provider: Callable, get_model_config: Callable = lambda: None) -> APIRouter:
    router = APIRouter()
    tasks: dict[str, asyncio.Task] = {}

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

    def require_ready():
        db, provider = get_database(), get_provider()
        if db is None or provider is None:
            raise HTTPException(status_code=503, detail="Agent execution is not configured")
        return db, provider

    def require_database():
        db = get_database()
        if db is None:
            raise HTTPException(status_code=503, detail="Database not initialized")
        return db

    def model_options(provider):
        config = get_model_config()
        default_id = getattr(provider, "model", None)
        choices = {item.id: list(item.reasoning_efforts) for item in config.choices} if config and callable(getattr(provider, "with_options", None)) else {}
        if default_id and default_id not in choices:
            choices[default_id] = []
        return default_id, choices

    @router.get("/api/model-options")
    async def get_model_options():
        """Get available models with their reasoning capabilities."""
        provider = get_provider()
        config = get_model_config()

        if provider is None or config is None:
            return {"default_model": None, "models": []}

        # Get current model as default
        default_model = getattr(provider, "model", None)

        # Initialize model registry
        data_dir = Path.home() / ".codeharness"
        registry = ModelRegistry(data_dir, supported_controls={"effort"})

        # Load Models.dev capabilities (non-blocking, use cache if available)
        try:
            await registry.load_capabilities()
        except Exception as e:
            logger.warning("Failed to load Models.dev capabilities: %s", e)

        # Build user overrides from config
        user_overrides = {}
        for override in config.capability_overrides:
            override_key = f"{override.provider_id}:{override.model_id}"
            reasoning_config = None
            if override.reasoning_options is not None:
                # User explicitly configured options (could be empty list)
                options = [
                    ReasoningOption(id=opt, label=opt.capitalize())
                    for opt in override.reasoning_options
                ]
                reasoning_config = ReasoningConfig(
                    options=options,
                    default_option=override.default_reasoning
                )
            # None reasoning_config means disable control entirely
            user_overrides[override_key] = reasoning_config

        # Build model list from config.choices (legacy) or use default model
        models_to_query = []
        if config.choices:
            # Use configured model choices
            for choice in config.choices:
                # Assume openai provider for now (TODO: provider detection)
                models_to_query.append(("openai", choice.id, choice.id))
        elif default_model:
            # Use default model only
            models_to_query.append(("openai", default_model, default_model))

        # Get model info from registry
        model_infos = registry.list_models(models_to_query, user_overrides)

        # Convert to API response format
        models = []
        for info in model_infos:
            model_dict = {
                "id": info.id,
                "provider_id": info.provider_id,
                "display_name": info.display_name,
            }

            if info.reasoning is not None:
                model_dict["reasoning"] = {
                    "options": [
                        {"id": opt.id, "label": opt.label}
                        for opt in info.reasoning.options
                    ]
                }
                if info.reasoning.default_option:
                    model_dict["reasoning"]["default_option"] = info.reasoning.default_option

            models.append(model_dict)

        return {
            "default_model": default_model,
            "models": models
        }

    async def owned_run(db, workspace_id, run_id):
        async with db.get_session() as session:
            run = await RunRepository(session).get(run_id)
            conversation = await SessionRepository(session).get(run.session_id) if run else None
            mode = await AgentRunRepository(session).mode(run_id) if run else None
            if not conversation or conversation.workspace_id != workspace_id or mode is None:
                raise HTTPException(status_code=404, detail="Run not found")
            return run, conversation, mode

    async def service_for(db, provider, session, workspace_id, mode, bus):
        registry = ToolRegistry()
        registry.register(AskUserTool())
        if workspace_id is not None:
            workspace = await WorkspaceRepository(session).get(workspace_id)
            if workspace is None:
                raise ValueError("Workspace not found")
            for tool in create_builtin_tools(FileSystem(Path(workspace.root_path))):
                registry.register(tool)
        executor = ToolExecutor(registry, durable_tool_execution_repo=DurableToolExecutionRepository(db), permission_mode=mode)
        return AgentServiceV2(provider, registry, executor, SessionRepository(session), RunRepository(session), bus,
                              str(db.db_path.parent / "checkpoints.db"), stream_model=True)

    async def work(db: Database, provider, run_id: str, workspace_id: str | None, answer=None):
        bus = EventBus()
        queue: asyncio.Queue = asyncio.Queue()
        for kind in (EventType.MODEL_STARTED, EventType.MODEL_STREAM_CHUNK, EventType.TOOL_STARTED,
                     EventType.TOOL_COMPLETED, EventType.TOOL_FAILED):
            def capture(event, kind=kind):
                # Tool arguments and results can contain sensitive project content.
                data = {"text": event.data.get("text", "")} if kind == EventType.MODEL_STREAM_CHUNK else (
                    {"tool": event.data.get("tool", "")} if kind in (EventType.TOOL_STARTED, EventType.TOOL_COMPLETED, EventType.TOOL_FAILED) else {})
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
                selected_model, reasoning_effort, omit_temperature = await AgentRunRepository(session).model_settings(run_id)
                if selected_model is not None:
                    if callable(getattr(provider, "with_options", None)):
                        provider = provider.with_options(selected_model, reasoning_effort, omit_temperature)
                    elif getattr(provider, "model", None) != selected_model or reasoning_effort is not None:
                        raise ValueError("Configured model provider cannot select a model")
                service = await service_for(db, provider, session, workspace_id, mode, bus)
                if answer is None:
                    result = await service.execute(RunRequest(workspace_path=Path("."), workspace_id=workspace_id,
                                                   session_id=run.session_id, user_message=run.user_message or "",
                                                   existing_run_id=run_id), load_history=True)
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
        db, provider = require_ready()
        workspace_id = None if workspace_id == "-" else workspace_id
        mode = PermissionMode(request.permission_mode)
        default_model, choices = model_options(provider)
        selected_model = request.model_id or default_model
        omit_temperature = bool(choices.get(selected_model, []))
        if workspace_id is None and mode != PermissionMode.READ_ONLY:
            raise HTTPException(status_code=400, detail="选择工作空间后才能启用自动模式")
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
                saved_model, saved_effort, _ = await AgentRunRepository(session).model_settings(run_id)
                if not conversation or conversation.workspace_id != workspace_id or existing.user_message != request.user_message or saved_mode != mode or (request.model_id is not None and saved_model != request.model_id) or saved_effort != request.reasoning_effort or (request.session_id and request.session_id != existing.session_id):
                    raise HTTPException(status_code=409, detail="Run identifier already used")
                if existing.status == RunStatus.CREATED:
                    await session.commit()
                    async with db.get_session() as claim_session:
                        claimed = await AgentRunRepository(claim_session).claim_new(run_id)
                    if claimed:
                        launch(db, provider, run_id, workspace_id)
                        return {"run_id": run_id, "session_id": existing.session_id, "status": "RUNNING"}
                return {"run_id": run_id, "session_id": existing.session_id, "status": existing.status.value}
            if request.model_id and request.model_id not in choices:
                raise HTTPException(status_code=400, detail="所选模型未配置")
            if request.reasoning_effort and (not selected_model or request.reasoning_effort not in choices.get(selected_model, [])):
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
            await AgentRunRepository(session).create(run_id, mode, selected_model, request.reasoning_effort, omit_temperature)
            await session.commit()
        async with db.get_session() as session:
            claimed = await AgentRunRepository(session).claim_new(run_id)
        if claimed:
            launch(db, provider, run_id, workspace_id)
        return {"run_id": run_id, "session_id": conversation.id, "status": "RUNNING" if claimed else "CREATED"}

    @router.get("/api/workspaces/{workspace_id}/agent-runs/{run_id}")
    async def status(workspace_id: str, run_id: str):
        db, provider = require_database(), get_provider()
        workspace_id = None if workspace_id == "-" else workspace_id
        run, conversation, mode = await owned_run(db, workspace_id, run_id)
        async with db.get_session() as session:
            selected_model, reasoning_effort, _ = await AgentRunRepository(session).model_settings(run_id)
        question = None
        if run.status == RunStatus.WAITING_USER:
            async with db.get_session() as session:
                service = await service_for(db, provider, session, workspace_id, mode, EventBus())
                question = await service.pending_question(run_id)
        return {"run_id": run.id, "session_id": run.session_id, "workspace_id": workspace_id,
                "status": run.status.value, "user_message": run.user_message, "assistant_message": run.result,
                "error": run.error, "created_at": run.created_at.isoformat(), "question": question,
                "permission_mode": mode.value, "model_id": selected_model, "reasoning_effort": reasoning_effort,
                "execution_state": "unknown" if run.status in (RunStatus.CREATED, RunStatus.RUNNING) and run_id not in tasks else "known"}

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
        db, provider = require_ready()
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
        db, provider = require_ready()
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
            raise HTTPException(status_code=400, detail="Invalid event cursor")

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
        try:
            async with db.get_session() as session:
                changed = await session.execute(update(RunTable).where(RunTable.id == run_id,
                    RunTable.status.in_(["CREATED", "RUNNING", "WAITING_USER"]))
                    .values(status="CANCELLED", error="Cancelled by user", updated_at=datetime.utcnow()))
                await session.commit()
        finally:
            if lock_fd is not None:
                os.close(lock_fd)
        if changed.rowcount != 1:
            raise HTTPException(status_code=409, detail="Run is already finished")
        return {"status": "CANCELLED"}

    return router
