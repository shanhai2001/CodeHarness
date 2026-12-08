"""Shared asynchronous runtime setup for CodeHarness CLI commands."""
import asyncio
import uuid
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.agent.events import EventBus
from codeharness.agent.provider_service import (
    context_window_for_model,
    create_runtime_provider,
)
from codeharness.agent.service_v2 import AgentServiceV2
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.collaboration.manager import (
    IsolationMode,
    ParentRunContext,
    SubagentManager,
)
from codeharness.collaboration.runtime import build_subagent_manager
from codeharness.collaboration.tools import register_subagent_tools
from codeharness.context.extraction import MemoryExtractionWorker
from codeharness.context.mem0_adapter import close_mem0_adapters
from codeharness.context.memory import MemoryService
from codeharness.context.offloading import ReadToolResultTool, ToolResultStore
from codeharness.context.runtime import MemoryConfigurationError, build_memory_runtime
from codeharness.hooks import HookRegistry
from codeharness.infrastructure.config import CodeHarnessConfig
from codeharness.infrastructure.credentials import LocalCredentialStore
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import (
    ConfiguredModel,
    ModelProvider,
    PermissionMode,
    Run,
    RunStatus,
    Session,
    Workspace,
)
from codeharness.infrastructure.repositories import (
    ContextSnapshotRepository,
    McpServerRepository,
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
from codeharness.mcp import McpManager, McpServerConfig
from codeharness.observability import lifecycle as observability_lifecycle
from codeharness.planner.manager import DatabasePlanStore, PlanManager
from codeharness.skills.service import SkillManager
from codeharness.workspace.builtin_tools import AskUserTool, create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry


class CliRuntimeError(ValueError):
    """A CLI runtime configuration is missing or invalid."""


@dataclass
class SelectedModel:
    """A configured model and its provider connection."""

    provider: ModelProvider
    model: ConfiguredModel

    def create_provider(self):
        store = LocalCredentialStore(self._data_dir)
        credentials = store.get(self.provider.id)
        runtime = create_runtime_provider(
            self.provider,
            credentials["api_key"],
            credentials["headers"],
            self.model.model_id,
        )
        effort = self.model.reasoning_default
        if hasattr(runtime, "with_options"):
            option_ids = {
                option.get("id")
                for option in self.model.reasoning_options or []
                if isinstance(option, dict)
            }
            omit_temperature = bool(
                option_ids & {"none", "low", "medium", "high", "xhigh", "max"}
            )
            runtime = runtime.with_options(
                self.model.model_id,
                effort,
                omit_temperature,
            )
        return runtime

    _data_dir: Path


@dataclass
class CliRuntime:
    """A fully configured CLI agent runtime."""

    database: Database
    db_session: AsyncSession
    workspace: Workspace
    selected_model: SelectedModel
    session_repo: SessionRepository
    run_repo: RunRepository
    agent_run_repo: AgentRunRepository
    service: AgentServiceV2
    event_bus: EventBus
    subagent_manager: SubagentManager | None = None

    async def create_run(
        self,
        *,
        user_message: str,
        session_id: str | None = None,
    ) -> Run:
        if session_id:
            conversation = await self.session_repo.get(session_id)
            if conversation is None:
                raise CliRuntimeError(f"Session not found: {session_id}")
            if conversation.workspace_id != self.workspace.id:
                raise CliRuntimeError("Session does not belong to this workspace")
        else:
            conversation = Session(
                id=str(uuid.uuid4()),
                workspace_id=self.workspace.id,
                agent_id="default",
                thread_id=str(uuid.uuid4()),
                title=user_message[:80],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            await self.session_repo.create(conversation)

        active = await self.run_repo.get_active_run(conversation.id)
        if active is not None:
            raise CliRuntimeError(
                f"Session already has an unfinished run {active.id} ({active.status.value})"
            )

        run = Run(
            id=str(uuid.uuid4()),
            session_id=conversation.id,
            status=RunStatus.RUNNING,
            user_message=user_message,
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await self.run_repo.create(run)
        await self.agent_run_repo.create(
            run.id,
            (
                PermissionMode.WORKSPACE_WRITE
                if self.workspace.permission_mode == PermissionMode.TRUSTED
                else self.workspace.permission_mode
            ),
            model_id=self.selected_model.model.model_id,
            reasoning_effort=self.selected_model.model.reasoning_default,
            provider_config_id=self.selected_model.model.id,
            omit_temperature=bool(
                {
                    option.get("id")
                    for option in self.selected_model.model.reasoning_options or []
                    if isinstance(option, dict)
                }
                & {"none", "low", "medium", "high", "xhigh", "max"}
            ),
        )
        await self.db_session.commit()
        if self.subagent_manager is not None:
            await self.subagent_manager.reset(
                ParentRunContext(
                    run_id=run.id,
                    session_id=conversation.id,
                    workspace_id=self.workspace.id,
                    workspace_path=Path(self.workspace.root_path),
                    permission_mode=self.workspace.permission_mode,
                )
            )
        return run


async def _resolve_model(
    db_session: AsyncSession,
    data_dir: Path,
    model_ref: str | None,
) -> SelectedModel:
    model_repo = ModelConfigurationRepository(db_session)
    provider_repo = ProviderRepository(db_session)
    if model_ref:
        model = await model_repo.get(model_ref)
        if model is None:
            matches = [
                item
                for item in await model_repo.list(enabled_only=True)
                if item.model_id == model_ref
            ]
            if len(matches) == 1:
                model = matches[0]
            elif len(matches) > 1:
                choices = ", ".join(f"{item.display_name}={item.id}" for item in matches)
                raise CliRuntimeError(
                    f"Multiple configured models use '{model_ref}'; pass one of: {choices}"
                )
    else:
        model = await model_repo.get_default()

    if model is None or not model.enabled:
        raise CliRuntimeError(
            "No enabled model is configured. Add one in CodeHarness settings first."
        )
    provider = await provider_repo.get(model.provider_id)
    if provider is None or not provider.enabled:
        raise CliRuntimeError("The selected model's provider is unavailable or disabled")
    stored = LocalCredentialStore(data_dir).get(provider.id)
    if provider.auth_type == "bearer" and not stored["api_key"]:
        raise CliRuntimeError(f"{provider.name} is missing an API key")
    return SelectedModel(provider, model, data_dir)


async def _ensure_workspace(
    db_session: AsyncSession,
    path: Path,
    permission_mode: PermissionMode | None,
) -> Workspace:
    repo = WorkspaceRepository(db_session)
    root = str(FileSystem(path).root_path)
    workspace = await repo.get_by_root_path(root)
    if workspace is None:
        workspace = Workspace(
            id=str(uuid.uuid4()),
            name=path.name or root,
            root_path=root,
            permission_mode=permission_mode or PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await repo.create(workspace)
        await db_session.commit()
    elif permission_mode is not None and workspace.permission_mode != permission_mode:
        await repo.update_permission(workspace.id, permission_mode)
        await db_session.commit()
        workspace.permission_mode = permission_mode
    return workspace


@asynccontextmanager
async def open_cli_runtime(
    workspace_path: Path,
    *,
    data_dir: Path,
    permission_mode: PermissionMode | None = None,
    allow_shell: bool = False,
    model_ref: str | None = None,
    run_id: str | None = None,
    tool_allowlist: set[str] | None = None,
):
    """Open a CLI runtime against the same database and credentials as the Web app."""
    data_dir = data_dir.expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(data_dir / "app.db")
    await database.initialize()
    await asyncio.to_thread(
        observability_lifecycle.start,
        CodeHarnessConfig().observability,
        data_dir,
    )
    mcp_manager: McpManager | None = None
    memory_worker: MemoryExtractionWorker | None = None
    memory_task: asyncio.Task | None = None
    try:
        async with database.get_session() as db_session:
            parent_session_id = ""
            if run_id:
                run_repo = RunRepository(db_session)
                run = await run_repo.get(run_id)
                conversation = (
                    await SessionRepository(db_session).get(run.session_id)
                    if run is not None
                    else None
                )
                persisted_workspace = (
                    await WorkspaceRepository(db_session).get(conversation.workspace_id)
                    if conversation is not None and conversation.workspace_id is not None
                    else None
                )
                if run is None or conversation is None or persisted_workspace is None:
                    raise CliRuntimeError(f"Run not found or has no workspace: {run_id}")
                workspace_path = Path(persisted_workspace.root_path)
                permission_mode = persisted_workspace.permission_mode
                workspace = persisted_workspace
                agent_run_repo = AgentRunRepository(db_session)
                _, _, _, provider_config_id = await agent_run_repo.model_settings(run_id)
                selected = await _resolve_model(
                    db_session,
                    data_dir,
                    provider_config_id or model_ref,
                )
                parent_session_id = conversation.id
            else:
                workspace = await _ensure_workspace(db_session, workspace_path, permission_mode)
                selected = await _resolve_model(db_session, data_dir, model_ref)

            model_provider = selected.create_provider()
            registry = ToolRegistry()
            registry.register(AskUserTool())
            result_store = ToolResultStore(data_dir)
            registry.register(ReadToolResultTool(result_store))
            skill_service = SkillManager(data_dir).service(
                workspace.id,
                workspace_path,
            )
            for tool in create_builtin_tools(
                FileSystem(
                    workspace_path,
                    skill_resource_reader=skill_service.skill_read_resolver(),
                ),
                allow_shell=allow_shell,
            ):
                if tool_allowlist is not None and tool.name not in tool_allowlist:
                    continue
                registry.register(tool)
            mcp_configs = []
            for stored in await McpServerRepository(db_session).list(enabled_only=True):
                try:
                    mcp_configs.append(
                        McpServerConfig.from_stored(
                            name=stored.name,
                            config=stored.config,
                            trusted=stored.trusted,
                            enabled=stored.enabled,
                        )
                    )
                except Exception:
                    # Invalid legacy configuration must not prevent the CLI
                    # from starting with built-in tools.
                    continue
            mcp_manager = McpManager(mcp_configs, workspace_path)
            if mcp_configs:
                await mcp_manager.connect_all()
                await mcp_manager.register_tools(registry)
                if tool_allowlist is not None:
                    for name in registry.tool_names():
                        if name.startswith("mcp__") and name not in tool_allowlist:
                            registry._tools.pop(name, None)
            hook_registry = HookRegistry()
            hooks_path = data_dir / "hooks.yaml"
            if hooks_path.exists():
                payload = yaml.safe_load(hooks_path.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and isinstance(payload.get("hooks"), list):
                    hook_registry.load_python_hooks(payload["hooks"])
            executor = ToolExecutor(
                registry,
                durable_tool_execution_repo=DurableToolExecutionRepository(database),
                permission_mode=workspace.permission_mode,
                allow_shell=allow_shell,
            )
            event_bus = EventBus()
            subagent_config = CodeHarnessConfig().subagents
            subagent_manager = None
            if await SubagentSettingsRepository(db_session).effective_enabled(
                subagent_config.enabled
            ):
                parent = ParentRunContext(
                    run_id=run_id or "",
                    session_id=parent_session_id,
                    workspace_id=workspace.id,
                    workspace_path=workspace_path,
                    permission_mode=workspace.permission_mode,
                )

                async def extra_tools(spec, child_workspace):
                    if (
                        mcp_manager is None
                        or spec.isolation is IsolationMode.WORKTREE
                    ):
                        return ()
                    discovered = ToolRegistry()
                    await mcp_manager.register_tools(discovered)
                    return [
                        discovered.get(name)
                        for name in discovered.tool_names()
                    ]

                subagent_manager = build_subagent_manager(
                    parent=parent,
                    database=database,
                    model_provider=model_provider,
                    data_dir=data_dir,
                    event_bus=event_bus,
                    config=subagent_config,
                    allow_shell=allow_shell,
                    context_window=context_window_for_model(selected.model),
                    extra_tools_factory=extra_tools,
                )
                register_subagent_tools(registry, subagent_manager)
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)
            try:
                memory_runtime = await build_memory_runtime(db_session, data_dir)
                memory_service = memory_runtime.service
            except MemoryConfigurationError:
                memory_service = MemoryService(MemoryRepository(db_session))
            service = AgentServiceV2(
                model_provider,
                registry,
                executor,
                session_repo,
                run_repo,
                event_bus,
                str(data_dir / "checkpoints.db"),
                stream_model=True,
                context_window=context_window_for_model(selected.model),
                snapshot_repo=ContextSnapshotRepository(db_session),
                memory_service=memory_service,
                tool_result_store=result_store,
                memory_job_repo=MemoryJobRepository(db_session),
                hook_registry=hook_registry,
                mcp_manager=mcp_manager,
                skill_service=skill_service,
                subagent_manager=subagent_manager,
                planner_manager=(
                    PlanManager(DatabasePlanStore(database), event_bus=event_bus)
                    if CodeHarnessConfig().planner.enabled
                    else None
                ),
            )
            memory_worker = MemoryExtractionWorker(
                session_factory=database.session_factory,
                data_dir=data_dir,
            )
            memory_task = asyncio.create_task(memory_worker.run())
            yield CliRuntime(
                database=database,
                db_session=db_session,
                workspace=workspace,
                selected_model=selected,
                session_repo=session_repo,
                run_repo=run_repo,
                agent_run_repo=AgentRunRepository(db_session),
                service=service,
                event_bus=event_bus,
                subagent_manager=subagent_manager,
            )
    finally:
        if "subagent_manager" in locals() and subagent_manager is not None:
            await subagent_manager.close()
        if memory_worker is not None:
            memory_worker.stop()
        if memory_task is not None:
            memory_task.cancel()
            with suppress(asyncio.CancelledError):
                await memory_task
        if mcp_manager is not None:
            await mcp_manager.disconnect_all()
        await asyncio.to_thread(observability_lifecycle.stop)
        await close_mem0_adapters()
        await database.close()
