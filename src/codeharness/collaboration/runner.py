"""Persist and execute child Agent runs through the normal Agent service."""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.collaboration.manager import (
    ApprovalRequester,
    IsolationMode,
    SubagentResult,
    SubagentSpec,
    agent_policy,
)
from codeharness.context.offloading import ReadToolResultTool, ToolResultStore
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.workspace.builtin_tools import AskUserTool, create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry
from codeharness.workspace.worktree import (
    WorktreeError,
    WorktreeInfo,
    cleanup_worktree,
    create_worktree,
    inspect_worktree,
)

SubagentServiceFactory = Callable[
    [AsyncSession, SubagentSpec, ApprovalRequester, Path],
    Awaitable[AgentServiceV2],
]


def child_task_prompt(spec: SubagentSpec) -> str:
    """Build the one-shot context handed to a child Agent."""
    role_instruction = (
        "You are a read-only explorer. Investigate the workspace and report findings. "
        "You cannot modify files, run shell commands, or spawn more agents."
        if spec.agent_type.value == "explorer"
        else (
            "You are a worker. Complete the assigned implementation task within your "
            "workspace. Report changed files, tests run, and unresolved problems. "
            "You cannot spawn more agents."
        )
    )
    isolation_note = (
        "You are working in an isolated Git worktree."
        if spec.isolation is IsolationMode.WORKTREE
        else "You are working in the parent workspace."
    )
    return (
        f"{role_instruction}\n"
        f"{isolation_note}\n\n"
        "Complete this task independently. Do not assume access to the parent "
        "conversation.\n\n"
        f"Task:\n{spec.task}"
    )


def create_child_tool_registry(
    spec: SubagentSpec,
    *,
    workspace_path: Path | None = None,
    allow_shell: bool = False,
    tool_result_store: ToolResultStore | None = None,
    extra_tools: Iterable[object] = (),
) -> ToolRegistry:
    """Build a role-filtered registry without any subagent scheduling tools."""
    policy = agent_policy(spec.agent_type, spec.parent.permission_mode)
    filesystem = FileSystem(workspace_path or spec.parent.workspace_path)
    registry = ToolRegistry()
    registry.register(AskUserTool())
    if tool_result_store is not None:
        registry.register(ReadToolResultTool(tool_result_store))
    for tool in create_builtin_tools(
        filesystem,
        allow_shell=allow_shell and spec.permission_mode is PermissionMode.TRUSTED,
    ):
        if policy.allowed_tools and tool.name not in policy.allowed_tools:
            continue
        registry.register(tool)
    for tool in extra_tools:
        if policy.allowed_tools and tool.name not in policy.allowed_tools:
            continue
        registry.register(tool)
    return registry


class PersistedSubagentRunner:
    """Create an internal Session/Run and execute it with AgentServiceV2."""

    def __init__(
        self,
        database: Database,
        service_factory: SubagentServiceFactory,
        *,
        managed_worktree_root: Path | None = None,
    ) -> None:
        self.database = database
        self.service_factory = service_factory
        self.managed_worktree_root = managed_worktree_root

    async def run(
        self,
        spec: SubagentSpec,
        request_approval: ApprovalRequester,
    ) -> SubagentResult:
        child_session_id = str(uuid.uuid4())
        now = datetime.utcnow()
        async with self.database.get_session() as session:
            child_session = Session(
                id=child_session_id,
                workspace_id=spec.parent.workspace_id,
                agent_id=spec.agent_type.value,
                thread_id=str(uuid.uuid4()),
                title=f"Subagent {spec.agent_type.value}: {spec.task[:80]}",
                created_at=now,
                updated_at=now,
                archived_at=now,
            )
            await SessionRepository(session).create(child_session)
            await RunRepository(session).create(
                Run(
                    id=spec.agent_id,
                    session_id=child_session_id,
                    status=RunStatus.RUNNING,
                    user_message=child_task_prompt(spec),
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                    parent_run_id=spec.parent.run_id,
                    agent_type=spec.agent_type.value,
                )
            )
            await AgentRunRepository(session).create(
                spec.agent_id,
                _persisted_permission(spec.permission_mode),
            )
            await session.commit()

            service = None
            worktree: WorktreeInfo | None = None
            execution_path = spec.parent.workspace_path
            try:
                if spec.isolation is IsolationMode.WORKTREE:
                    try:
                        worktree = await create_worktree(
                            spec.parent.workspace_path,
                            spec.parent.run_id,
                            spec.agent_id,
                            managed_root=self.managed_worktree_root,
                        )
                    except WorktreeError as error:
                        message = f"{error.code}: {error}"
                        await self._mark_terminal(
                            spec.agent_id,
                            RunStatus.FAILED,
                            message,
                        )
                        return SubagentResult(
                            status=RunStatus.FAILED,
                            error=message,
                            warnings=[message],
                        )
                    execution_path = worktree.workspace_path

                async def child_approval(question: dict, context: dict):
                    await self._mark_status(spec.agent_id, RunStatus.WAITING_USER)
                    try:
                        return await request_approval(question, context)
                    finally:
                        await self._mark_status(spec.agent_id, RunStatus.RUNNING)

                service = await self.service_factory(
                    session,
                    spec,
                    child_approval,
                    execution_path,
                )
                result = await service.execute(
                    RunRequest(
                        workspace_path=spec.parent.workspace_path,
                        workspace_id=spec.parent.workspace_id,
                        session_id=child_session_id,
                        user_message=child_task_prompt(spec),
                        existing_run_id=spec.agent_id,
                        use_memory=False,
                    ),
                    load_history=False,
                )
                result_value = SubagentResult(
                    status=result.status,
                    result=result.assistant_message,
                    error=result.error,
                    workspace_path=str(execution_path),
                )
                finalized = await _finalize_worktree(result_value, worktree)
                await self._persist_worktree_metadata(spec, finalized)
                return finalized
            except asyncio.CancelledError:
                await _best_effort_rollback(session)
                cancelled = await _finalize_worktree(
                    SubagentResult(
                        status=RunStatus.CANCELLED,
                        error="Cancelled",
                        workspace_path=str(execution_path),
                    ),
                    worktree,
                    cancelled=True,
                )
                await asyncio.shield(
                    self._mark_terminal(
                        spec.agent_id,
                        RunStatus.CANCELLED,
                        error="Cancelled",
                    )
                )
                await self._persist_worktree_metadata(spec, cancelled)
                return cancelled
            except Exception as error:
                await _best_effort_rollback(session)
                message = str(error) or type(error).__name__
                failed = await _finalize_worktree(
                    SubagentResult(
                        status=RunStatus.FAILED,
                        error=message,
                        workspace_path=str(execution_path),
                    ),
                    worktree,
                )
                await asyncio.shield(
                    self._mark_terminal(
                        spec.agent_id,
                        RunStatus.FAILED,
                        error=message,
                    )
                )
                await self._persist_worktree_metadata(spec, failed)
                return failed
            finally:
                if service is not None:
                    await service.close()

    async def _mark_terminal(
        self,
        run_id: str,
        status: RunStatus,
        error: str,
    ) -> None:
        async with self.database.get_session() as session:
            repo = RunRepository(session)
            run = await repo.get(run_id)
            if run is None or run.status not in {
                RunStatus.CREATED,
                RunStatus.RUNNING,
                RunStatus.WAITING_USER,
            }:
                return
            await repo.update_result(run_id, status=status, error=error)
            await session.commit()

    async def _mark_status(self, run_id: str, status: RunStatus) -> None:
        async with self.database.get_session() as session:
            repo = RunRepository(session)
            run = await repo.get(run_id)
            if run is None or run.status in {
                RunStatus.COMPLETED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
            }:
                return
            await repo.update_status(run_id, status)
            await session.commit()

    async def _persist_worktree_metadata(
        self,
        spec: SubagentSpec,
        result: SubagentResult,
    ) -> None:
        async with self.database.get_session() as session:
            await RunRepository(session).update_worktree_metadata(
                spec.agent_id,
                isolation=spec.isolation.value,
                worktree_path=result.workspace_path,
                branch=result.branch,
                base_commit=result.base_commit,
                changed_files=result.changed_files,
                cleaned=result.worktree_cleaned,
                warnings=result.warnings,
            )
            await session.commit()


def _persisted_permission(mode: PermissionMode) -> PermissionMode:
    if mode is PermissionMode.TRUSTED:
        return PermissionMode.WORKSPACE_WRITE
    return mode


async def _best_effort_rollback(session: AsyncSession) -> None:
    try:
        await session.rollback()
    except Exception:
        pass


async def _finalize_worktree(
    result: SubagentResult,
    worktree: WorktreeInfo | None,
    *,
    cancelled: bool = False,
) -> SubagentResult:
    if worktree is None:
        return result
    result.workspace_path = str(worktree.workspace_path)
    result.branch = worktree.branch
    result.base_commit = worktree.base_commit
    result.warnings = list(worktree.warnings)
    try:
        status = await inspect_worktree(worktree)
    except Exception as error:
        result.warnings.append(
            f"Could not inspect worktree state; directory retained: {error}"
        )
        return result
    result.changed_files = status.changed_files
    if status.head_changed:
        result.warnings.append("Worktree has commits beyond its base commit.")
    if status.conflicted_files:
        result.warnings.append(
            "Worktree has unresolved conflicts: "
            + ", ".join(status.conflicted_files)
        )
    if status.safe_to_remove:
        try:
            _, cleaned, cleanup_error = await cleanup_worktree(worktree)
        except Exception as error:
            result.warnings.append(
                f"Worktree cleanup failed; directory retained: {error}"
            )
            return result
        result.worktree_cleaned = cleaned
        if cleanup_error:
            result.warnings.append(cleanup_error)
    elif status.reason:
        result.warnings.append(f"Worktree retained: {status.reason}")
    if cancelled and not result.worktree_cleaned:
        result.warnings.append("Cancelled worktree was retained for inspection.")
    return result

