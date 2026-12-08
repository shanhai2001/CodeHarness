"""Run-scoped subagent scheduling for the primary agent."""
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.infrastructure.models import PermissionMode, RunStatus


class SubagentType(str, Enum):
    """Built-in subagent roles."""

    EXPLORER = "explorer"
    WORKER = "worker"


class IsolationMode(str, Enum):
    """Working-directory isolation selected for a child run."""

    SHARED = "shared"
    WORKTREE = "worktree"


@dataclass(frozen=True)
class ParentRunContext:
    """Identity and authorization inherited by child runs."""

    run_id: str
    session_id: str
    workspace_id: str
    workspace_path: Path
    permission_mode: PermissionMode


@dataclass(frozen=True)
class SubagentSpec:
    """Immutable description of one child run."""

    agent_id: str
    parent: ParentRunContext
    agent_type: SubagentType
    task: str
    isolation: IsolationMode
    permission_mode: PermissionMode


@dataclass
class SubagentResult:
    """Terminal outcome reported by a child runtime."""

    status: RunStatus
    result: str | None = None
    error: str | None = None
    workspace_path: str | None = None
    branch: str | None = None
    base_commit: str | None = None
    changed_files: list[str] = field(default_factory=list)
    worktree_cleaned: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class SubagentRecord:
    """Manager-owned state for one child run."""

    spec: SubagentSpec
    status: RunStatus = RunStatus.CREATED
    result: str | None = None
    error: str | None = None
    workspace_path: str | None = None
    branch: str | None = None
    base_commit: str | None = None
    changed_files: list[str] = field(default_factory=list)
    worktree_cleaned: bool = False
    warnings: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.monotonic)
    started_at: float | None = None
    finished_at: float | None = None
    task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def terminal(self) -> bool:
        return self.status in {
            RunStatus.COMPLETED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }

    @property
    def duration_ms(self) -> int | None:
        if self.started_at is None:
            return None
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return max(0, round((end - self.started_at) * 1000))


class SubagentError(Exception):
    """Structured error raised by the manager."""

    code = "SUBAGENT_ERROR"


class SubagentLimitError(SubagentError):
    """A per-run creation or concurrency limit was reached."""

    code = "SUBAGENT_LIMIT"


class UnknownSubagentError(SubagentError):
    """The requested run is not owned by this manager."""

    code = "UNKNOWN_SUBAGENT"


class SubagentClosedError(SubagentError):
    """The manager has already started shutting down."""

    code = "SUBAGENT_MANAGER_CLOSED"


ApprovalRequester = Callable[[dict, dict], Awaitable[Any]]


class SubagentRunner(Protocol):
    """Execute one child run through the normal Agent runtime."""

    async def run(
        self,
        spec: SubagentSpec,
        request_approval: ApprovalRequester,
    ) -> SubagentResult:
        """Run to a terminal state or raise."""
        ...


@dataclass
class PendingApproval:
    """One child tool waiting for a parent-scoped user decision."""

    id: str
    agent_id: str
    question: dict
    future: asyncio.Future[Any] = field(repr=False)


@dataclass(frozen=True)
class AgentPolicy:
    """Effective restrictions for a built-in subagent role."""

    permission_mode: PermissionMode
    default_isolation: IsolationMode
    allowed_tools: frozenset[str]


_EXPLORER_TOOLS = frozenset(
    {
        "read_file",
        "list_files",
        "grep",
        "read_tool_result",
        "load_skill",
    }
)


def agent_policy(
    agent_type: SubagentType | str,
    parent_permission: PermissionMode,
) -> AgentPolicy:
    """Return the child role's permission and tool restrictions."""
    role = SubagentType(agent_type)
    if role is SubagentType.EXPLORER:
        return AgentPolicy(
            permission_mode=PermissionMode.READ_ONLY,
            default_isolation=IsolationMode.SHARED,
            allowed_tools=_EXPLORER_TOOLS,
        )
    return AgentPolicy(
        permission_mode=parent_permission,
        default_isolation=IsolationMode.WORKTREE,
        allowed_tools=frozenset(),
    )


class SubagentManager:
    """Create, wait for, and cancel child runs owned by one primary run."""

    def __init__(
        self,
        parent: ParentRunContext,
        runner: SubagentRunner,
        *,
        max_concurrent: int = 4,
        max_total: int = 8,
        timeout_seconds: int = 300,
        result_limit: int = 20_000,
        event_bus: EventBus | None = None,
    ) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1")
        if max_total < max_concurrent:
            raise ValueError("max_total must be at least max_concurrent")
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be at least 1")
        if result_limit < 1:
            raise ValueError("result_limit must be at least 1")
        self.parent = parent
        self.runner = runner
        self.max_concurrent = max_concurrent
        self.max_total = max_total
        self.timeout_seconds = timeout_seconds
        self.result_limit = result_limit
        self.event_bus = event_bus
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()
        self._records: dict[str, SubagentRecord] = {}
        self._approvals: dict[str, list[PendingApproval]] = {}
        self._created = 0
        self._closed = False
        self._attention = asyncio.Event()

    @property
    def created_count(self) -> int:
        return self._created

    async def spawn(
        self,
        agent_type: SubagentType | str,
        task: str,
        isolation: IsolationMode | str | None = None,
    ) -> SubagentRecord:
        """Register and start a child task, returning without waiting for it."""
        role = SubagentType(agent_type)
        normalized_task = task.strip()
        if not normalized_task:
            raise ValueError("Subagent task must not be empty")
        policy = agent_policy(role, self.parent.permission_mode)
        mode = (
            policy.default_isolation
            if isolation is None
            else IsolationMode(isolation)
        )
        async with self._lock:
            if self._closed:
                raise SubagentClosedError("Subagent manager is closed")
            if self._created >= self.max_total:
                raise SubagentLimitError(
                    f"Subagent creation limit reached ({self.max_total})"
                )
            self._created += 1
            agent_id = f"run_{uuid.uuid4().hex}"
            spec = SubagentSpec(
                agent_id=agent_id,
                parent=self.parent,
                agent_type=role,
                task=normalized_task,
                isolation=mode,
                permission_mode=policy.permission_mode,
            )
            record = SubagentRecord(spec=spec)
            record.task = asyncio.create_task(
                self._run(record),
                name=f"subagent:{agent_id}",
            )
            self._records[agent_id] = record
            self._publish(
                EventType.SUBAGENT_STARTED,
                {
                    "parent_run_id": self.parent.run_id,
                    "agent_id": agent_id,
                    "agent_type": role.value,
                    "task": normalized_task[:2000],
                    "isolation": mode.value,
                },
            )
            return record

    async def wait(
        self,
        agent_ids: list[str],
        timeout_ms: int = 60_000,
        *,
        stop_on_approval: bool = False,
    ) -> dict:
        """Wait for children, optionally yielding when an approval is pending."""
        if timeout_ms < 1:
            raise ValueError("timeout_ms must be at least 1")
        records = self._owned_records(agent_ids)
        ids = [record.spec.agent_id for record in records]
        deadline = time.monotonic() + timeout_ms / 1000
        while True:
            tasks = [
                record.task
                for record in records
                if record.task is not None and not record.task.done()
            ]
            if not tasks:
                return self._wait_result(records, ids, timed_out=False)
            if stop_on_approval and self.pending_approvals(ids):
                return self._wait_result(records, ids, timed_out=False)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return self._wait_result(records, ids, timed_out=True)
            self._attention.clear()
            if stop_on_approval and self.pending_approvals(ids):
                return self._wait_result(records, ids, timed_out=False)
            attention = asyncio.create_task(self._attention.wait())
            try:
                await asyncio.wait(
                    [*tasks, attention],
                    timeout=remaining,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                if not attention.done():
                    attention.cancel()
                    await asyncio.gather(attention, return_exceptions=True)

    async def cancel(self, agent_id: str) -> SubagentRecord:
        """Cancel a child and wait until its task has actually stopped."""
        record = self._owned_records([agent_id])[0]
        task = record.task
        if record.terminal or task is None or task.done():
            return record
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            if not record.terminal:
                self._finish(record, status=RunStatus.CANCELLED, error="Cancelled")
        return record

    def pending_approvals(self, agent_ids: list[str] | None = None) -> list[dict]:
        """Return approval questions for owned children without changing state."""
        if agent_ids is not None:
            owned = {record.spec.agent_id for record in self._owned_records(agent_ids)}
        else:
            owned = set(self._records)
        return [
            {
                "approval_id": approval.id,
                "agent_id": approval.agent_id,
                "question": dict(approval.question),
            }
            for agent_id in owned
            for approval in self._approvals.get(agent_id, [])
        ]

    def resolve_approval(
        self,
        agent_id: str,
        approval_id: str,
        answer: Any,
    ) -> bool:
        """Deliver one user decision to a waiting child tool."""
        approvals = self._approvals.get(agent_id, [])
        for approval in list(approvals):
            if approval.id == approval_id and not approval.future.done():
                approvals.remove(approval)
                approval.future.set_result(answer)
                self._attention.set()
                self._publish(
                    EventType.SUBAGENT_APPROVAL_ANSWERED,
                    {
                        "parent_run_id": self.parent.run_id,
                        "agent_id": agent_id,
                        "approval_id": approval_id,
                        "answer": answer,
                    },
                )
                return True
        return False

    async def wait_for_attention(
        self,
        agent_ids: list[str],
        timeout_ms: int,
    ) -> bool:
        """Wait until all finish, any approval appears, or the timeout elapses."""
        if timeout_ms < 1:
            raise ValueError("timeout_ms must be at least 1")
        records = self._owned_records(agent_ids)
        ids = [record.spec.agent_id for record in records]
        deadline = time.monotonic() + timeout_ms / 1000
        while True:
            if self.pending_approvals(ids) or all(record.terminal for record in records):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            self._attention.clear()
            if self.pending_approvals(ids) or all(record.terminal for record in records):
                return True
            try:
                await asyncio.wait_for(self._attention.wait(), timeout=remaining)
            except TimeoutError:
                return False

    async def close(self) -> None:
        """Cancel every unfinished child and wait for all child tasks."""
        async with self._lock:
            if self._closed:
                return
            self._closed = True
            for approvals in self._approvals.values():
                for approval in approvals:
                    if not approval.future.done():
                        approval.future.set_result(False)
            tasks = [
                record.task
                for record in self._records.values()
                if record.task is not None and not record.task.done()
            ]
            for record in self._records.values():
                if not record.terminal and record.task is not None:
                    record.task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def reset(self, parent: ParentRunContext) -> None:
        """Start a fresh run scope while keeping the shared CLI runtime usable."""
        await self.close()
        async with self._lock:
            self.parent = parent
            self._records.clear()
            self._approvals.clear()
            self._created = 0
            self._semaphore = asyncio.Semaphore(self.max_concurrent)
            self._attention = asyncio.Event()
            self._closed = False

    def snapshot(self, agent_id: str) -> SubagentRecord:
        """Return the current record for one owned child."""
        return self._owned_records([agent_id])[0]

    def public_snapshot(self, agent_id: str) -> dict:
        """Return a bounded, JSON-safe view of one owned child."""
        return self.serialize(self.snapshot(agent_id))

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[SubagentManager]:
        """Close the manager automatically at the end of the parent run."""
        try:
            yield self
        finally:
            await self.close()

    async def _run(self, record: SubagentRecord) -> None:
        try:
            async with self._semaphore:
                record.status = RunStatus.RUNNING
                record.started_at = time.monotonic()
                timeout = asyncio.timeout(self.timeout_seconds)
                async with timeout:
                    result = await self.runner.run(
                        record.spec,
                        self._request_approval(record.spec.agent_id),
                    )
                if timeout.expired():
                    raise TimeoutError
            terminal_status = result.status
            if terminal_status not in {
                RunStatus.COMPLETED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
            }:
                terminal_status = RunStatus.FAILED
                result.error = (
                    "Subagent runtime returned a non-terminal status: "
                    f"{result.status.value}"
                )
            self._finish(
                record,
                status=terminal_status,
                result=result.result,
                error=result.error,
                workspace_path=result.workspace_path,
                branch=result.branch,
                base_commit=result.base_commit,
                changed_files=result.changed_files,
                worktree_cleaned=result.worktree_cleaned,
                warnings=result.warnings,
            )
        except asyncio.CancelledError:
            self._finish(record, status=RunStatus.CANCELLED, error="Cancelled")
        except TimeoutError:
            self._finish(
                record,
                status=RunStatus.FAILED,
                error=f"Subagent timed out after {self.timeout_seconds} seconds",
            )
        except Exception as error:
            self._finish(
                record,
                status=RunStatus.FAILED,
                error=str(error) or type(error).__name__,
            )

    def _request_approval(self, agent_id: str):
        async def request(question: dict, context: dict) -> Any:
            approval = PendingApproval(
                id=f"approval_{uuid.uuid4().hex}",
                agent_id=agent_id,
                question={
                    **question,
                    "parent_run_id": self.parent.run_id,
                    "agent_id": agent_id,
                    "workspace_path": str(context.get("workspace_path") or self.parent.workspace_path),
                },
                future=asyncio.get_running_loop().create_future(),
            )
            self._approvals.setdefault(agent_id, []).append(approval)
            record = self._records[agent_id]
            record.status = RunStatus.WAITING_USER
            self._attention.set()
            self._publish(
                EventType.SUBAGENT_APPROVAL_REQUESTED,
                {
                    "parent_run_id": self.parent.run_id,
                    "agent_id": agent_id,
                    "approval_id": approval.id,
                    "question": dict(approval.question),
                },
            )
            try:
                return await approval.future
            finally:
                approvals = self._approvals.get(agent_id, [])
                if approval in approvals:
                    approvals.remove(approval)
                if (
                    not record.terminal
                    and not self._approvals.get(agent_id)
                    and record.status is RunStatus.WAITING_USER
                ):
                    record.status = RunStatus.RUNNING
                self._attention.set()

        return request

    def _wait_result(
        self,
        records: list[SubagentRecord],
        agent_ids: list[str],
        *,
        timed_out: bool,
    ) -> dict:
        pending = self.pending_approvals(agent_ids)
        return {
            "timed_out": timed_out,
            "pending_approvals": pending,
            "agents": [self.serialize(record) for record in records],
        }

    def _finish(
        self,
        record: SubagentRecord,
        *,
        status: RunStatus,
        result: str | None = None,
        error: str | None = None,
        workspace_path: str | None = None,
        branch: str | None = None,
        base_commit: str | None = None,
        changed_files: list[str] | None = None,
        worktree_cleaned: bool = False,
        warnings: list[str] | None = None,
    ) -> None:
        record.status = status
        record.result = result
        record.error = error
        record.workspace_path = workspace_path
        record.branch = branch
        record.base_commit = base_commit
        record.changed_files = list(changed_files or [])
        record.worktree_cleaned = worktree_cleaned
        record.warnings = list(warnings or [])
        record.finished_at = time.monotonic()
        self._attention.set()
        event_type = {
            RunStatus.COMPLETED: EventType.SUBAGENT_COMPLETED,
            RunStatus.FAILED: EventType.SUBAGENT_FAILED,
            RunStatus.CANCELLED: EventType.SUBAGENT_FAILED,
        }.get(status, EventType.SUBAGENT_FAILED)
        self._publish(
            event_type,
            {
                "parent_run_id": self.parent.run_id,
                "agent_id": record.spec.agent_id,
                "agent_type": record.spec.agent_type.value,
                "task": record.spec.task,
                "isolation": record.spec.isolation.value,
                "status": status.value,
                "result": result,
                "error": error,
                "duration_ms": record.duration_ms,
                "workspace_path": workspace_path,
                "branch": branch,
                "base_commit": base_commit,
                "changed_files": list(changed_files or []),
                "worktree_cleaned": worktree_cleaned,
                "warnings": list(record.warnings),
            },
        )

    def _owned_records(self, agent_ids: list[str]) -> list[SubagentRecord]:
        if not agent_ids:
            raise ValueError("At least one agent_id is required")
        if len(agent_ids) != len(set(agent_ids)):
            raise ValueError("agent_ids must be unique")
        records = []
        for agent_id in agent_ids:
            record = self._records.get(agent_id)
            if record is None:
                raise UnknownSubagentError(f"Unknown subagent: {agent_id}")
            records.append(record)
        return records

    def serialize(self, record: SubagentRecord) -> dict:
        result = record.result
        if result is not None and len(result) > self.result_limit:
            result = result[: self.result_limit] + "\n\n[result truncated]"
        error = record.error
        if error is not None and len(error) > self.result_limit:
            error = error[: self.result_limit] + "\n\n[error truncated]"
        return {
            "agent_id": record.spec.agent_id,
            "agent_type": record.spec.agent_type.value,
            "task": record.spec.task,
            "status": record.status.value,
            "result": result,
            "error": error,
            "isolation": record.spec.isolation.value,
            "duration_ms": record.duration_ms,
            "worktree_path": record.workspace_path,
            "branch": record.branch,
            "base_commit": record.base_commit,
            "changed_files": list(record.changed_files),
            "worktree_cleaned": record.worktree_cleaned,
            "warnings": list(record.warnings),
        }

    def _publish(self, event_type: EventType, data: dict) -> None:
        if self.event_bus is None:
            return
        try:
            self.event_bus.publish(
                Event(
                    type=event_type,
                    timestamp=datetime.utcnow(),
                    data=data,
                )
            )
        except Exception:
            pass

