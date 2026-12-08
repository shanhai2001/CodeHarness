"""Shared subagent runtime construction for Web and CLI entry points."""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.model import ModelProvider
from codeharness.agent.service_v2 import AgentServiceV2
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.collaboration.manager import (
    ApprovalRequester,
    ParentRunContext,
    SubagentManager,
    SubagentSpec,
)
from codeharness.collaboration.runner import (
    PersistedSubagentRunner,
    create_child_tool_registry,
)
from codeharness.context.offloading import ToolResultStore
from codeharness.infrastructure.config import SubagentConfig
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.infrastructure.repositories.durable_tool_execution import (
    DurableToolExecutionRepository,
)
from codeharness.skills.service import SkillManager

ExtraToolsFactory = Callable[
    [SubagentSpec, Path],
    Awaitable[Iterable[object]],
]


def _child_event_bus(
    parent_event_bus: EventBus,
    spec: SubagentSpec,
    workspace_path: Path,
) -> EventBus:
    bus = EventBus()

    def forward(event: Event) -> None:
        parent_event_bus.publish(
            Event(
                type=event.type,
                timestamp=event.timestamp,
                data={
                    **event.data,
                    "parent_run_id": spec.parent.run_id,
                    "agent_id": spec.agent_id,
                    "agent_type": spec.agent_type.value,
                    "workspace_path": str(workspace_path),
                },
            )
        )

    for event_type in EventType:
        bus.subscribe(event_type, forward)
    return bus


def build_subagent_manager(
    *,
    parent: ParentRunContext,
    database: Database,
    model_provider: ModelProvider,
    data_dir: Path,
    event_bus: EventBus,
    config: SubagentConfig,
    allow_shell: bool = False,
    context_window: int = 8000,
    extra_tools_factory: ExtraToolsFactory | None = None,
) -> SubagentManager:
    """Build one run-scoped manager using the normal persisted Agent runtime."""
    resolved_data_dir = data_dir.expanduser().resolve()

    async def service_factory(
        session,
        spec: SubagentSpec,
        request_approval: ApprovalRequester,
        workspace_path: Path,
    ) -> AgentServiceV2:
        result_store = ToolResultStore(resolved_data_dir)
        skill_service = SkillManager(resolved_data_dir).service(
            spec.parent.workspace_id,
            workspace_path,
        )
        extra_tools = (
            await extra_tools_factory(spec, workspace_path)
            if extra_tools_factory is not None
            else ()
        )
        registry = create_child_tool_registry(
            spec,
            workspace_path=workspace_path,
            allow_shell=allow_shell,
            tool_result_store=result_store,
            extra_tools=extra_tools,
        )
        executable_shell = (
            allow_shell and spec.permission_mode is PermissionMode.TRUSTED
        )
        executor = ToolExecutor(
            registry,
            durable_tool_execution_repo=DurableToolExecutionRepository(database),
            permission_mode=spec.permission_mode,
            allow_shell=executable_shell,
        )
        return AgentServiceV2(
            model_provider,
            registry,
            executor,
            SessionRepository(session),
            RunRepository(session),
            _child_event_bus(event_bus, spec, workspace_path),
            stream_model=False,
            context_window=context_window,
            tool_result_store=result_store,
            skill_service=skill_service,
            approval_handler=request_approval,
            workspace_path=workspace_path,
        )

    runner = PersistedSubagentRunner(
        database,
        service_factory,
        managed_worktree_root=config.managed_worktree_root,
    )
    return SubagentManager(
        parent,
        runner,
        max_concurrent=config.max_concurrent,
        max_total=config.max_total,
        timeout_seconds=config.timeout_seconds,
        result_limit=config.result_limit,
        event_bus=event_bus,
    )


def subagent_disabled() -> dict:
    """Stable status payload for clients when the experimental feature is off."""
    return {
        "enabled": False,
        "message": "Subagent scheduling is disabled",
    }
