"""Tests for the run-scoped subagent manager and scheduling tools."""
import asyncio
import os
import subprocess
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.model import ModelResponse
from codeharness.agent.nodes import _resolve_wait_agent_approvals
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.collaboration import (
    IsolationMode,
    ParentRunContext,
    PersistedSubagentRunner,
    SubagentLimitError,
    SubagentManager,
    SubagentResult,
    SubagentSpec,
    SubagentType,
    UnknownSubagentError,
    agent_policy,
    child_task_prompt,
    create_child_tool_registry,
    register_subagent_tools,
)
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import (
    PermissionMode,
    Run,
    RunStatus,
    Session,
    Workspace,
)
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.infrastructure.repositories.durable_tool_execution import (
    DurableToolExecutionRepository,
)
from codeharness.workspace.builtin_tools import RunShellTool
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolCall, ToolRegistry, ToolResult


def parent_context(tmp_path: Path, mode=PermissionMode.READ_ONLY) -> ParentRunContext:
    return ParentRunContext(
        run_id="parent",
        session_id="parent-session",
        workspace_id="workspace",
        workspace_path=tmp_path,
        permission_mode=mode,
    )


class ImmediateRunner:
    async def run(self, spec, request_approval):
        return SubagentResult(status=RunStatus.COMPLETED, result=f"done: {spec.task}")


@pytest.mark.asyncio
async def test_two_explorers_run_concurrently_and_wait_together(tmp_path):
    started: list[str] = []
    both_started = asyncio.Event()
    release = asyncio.Event()

    class ControlledRunner:
        async def run(self, spec, request_approval):
            started.append(spec.agent_id)
            if len(started) == 2:
                both_started.set()
            await release.wait()
            return SubagentResult(
                status=RunStatus.COMPLETED,
                result=f"done: {spec.task}",
                changed_files=["a.txt"],
            )

    manager = SubagentManager(parent_context(tmp_path), ControlledRunner())
    try:
        first = await manager.spawn(SubagentType.EXPLORER, "inspect one")
        second = await manager.spawn(SubagentType.EXPLORER, "inspect two")
        await asyncio.wait_for(both_started.wait(), timeout=1)
        assert first.spec.permission_mode is PermissionMode.READ_ONLY
        assert first.spec.isolation is IsolationMode.SHARED
        release.set()
        result = await manager.wait(
            [first.spec.agent_id, second.spec.agent_id],
            timeout_ms=1000,
        )
    finally:
        await manager.close()

    assert result["timed_out"] is False
    assert [item["status"] for item in result["agents"]] == ["COMPLETED", "COMPLETED"]
    assert start_was_concurrent(started)


def start_was_concurrent(started: list[str]) -> bool:
    return len(started) == 2 and started[0] != started[1]


@pytest.mark.asyncio
async def test_wait_timeout_keeps_child_running_for_later_wait(tmp_path):
    release = asyncio.Event()

    class SlowRunner:
        async def run(self, spec, request_approval):
            await release.wait()
            return SubagentResult(status=RunStatus.COMPLETED, result="finished")

    manager = SubagentManager(parent_context(tmp_path), SlowRunner())
    try:
        record = await manager.spawn("explorer", "inspect")
        first = await manager.wait([record.spec.agent_id], timeout_ms=10)
        assert first["timed_out"] is True
        assert first["agents"][0]["status"] in {"CREATED", "RUNNING"}

        release.set()
        second = await manager.wait([record.spec.agent_id], timeout_ms=1000)
        assert second["timed_out"] is False
        assert second["agents"][0]["status"] == "COMPLETED"
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_execution_timeout_cancels_runner_and_reports_failure(tmp_path):
    started = asyncio.Event()
    cancelled = asyncio.Event()

    class HangingRunner:
        async def run(self, spec, request_approval):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

    manager = SubagentManager(
        parent_context(tmp_path),
        HangingRunner(),
        timeout_seconds=1,
    )
    try:
        record = await manager.spawn("explorer", "slow task")
        await asyncio.wait_for(started.wait(), timeout=1)
        result = await manager.wait([record.spec.agent_id], timeout_ms=2500)
    finally:
        await manager.close()

    assert result["timed_out"] is False
    assert result["agents"][0]["status"] == "FAILED"
    assert "timed out" in (result["agents"][0]["error"] or "")
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_timeout_is_not_misreported_when_runner_swallows_cancellation(tmp_path):
    started = asyncio.Event()

    class SwallowingRunner:
        async def run(self, spec, request_approval):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return SubagentResult(
                    status=RunStatus.CANCELLED,
                    error="Cancelled",
                )

    manager = SubagentManager(
        parent_context(tmp_path),
        SwallowingRunner(),
        timeout_seconds=1,
    )
    try:
        record = await manager.spawn("explorer", "slow task")
        await asyncio.wait_for(started.wait(), timeout=1)
        result = await manager.wait([record.spec.agent_id], timeout_ms=2500)
    finally:
        await manager.close()

    assert result["agents"][0]["status"] == "FAILED"
    assert "timed out" in (result["agents"][0]["error"] or "")


@pytest.mark.asyncio
async def test_cancel_waits_for_actual_stop_and_is_idempotent(tmp_path):
    cancelled = asyncio.Event()

    class BlockingRunner:
        async def run(self, spec, request_approval):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

    manager = SubagentManager(parent_context(tmp_path), BlockingRunner())
    try:
        record = await manager.spawn("explorer", "inspect")
        while record.status is not RunStatus.RUNNING:
            await asyncio.sleep(0)
        result = await manager.cancel(record.spec.agent_id)
        assert cancelled.is_set()
        assert result.status is RunStatus.CANCELLED
        again = await manager.cancel(record.spec.agent_id)
        assert again.status is RunStatus.CANCELLED
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_close_cancels_all_unfinished_children(tmp_path):
    started = asyncio.Event()

    class BlockingRunner:
        async def run(self, spec, request_approval):
            started.set()
            await asyncio.Event().wait()

    manager = SubagentManager(parent_context(tmp_path), BlockingRunner())
    first = await manager.spawn("explorer", "one")
    second = await manager.spawn("explorer", "two")
    await asyncio.wait_for(started.wait(), timeout=1)
    await manager.close()

    assert first.status is RunStatus.CANCELLED
    assert second.status is RunStatus.CANCELLED
    assert all(record.task is None or record.task.done() for record in (first, second))


@pytest.mark.asyncio
async def test_reset_starts_a_fresh_run_scope(tmp_path):
    manager = SubagentManager(
        parent_context(tmp_path),
        ImmediateRunner(),
        max_concurrent=1,
        max_total=1,
    )
    first = await manager.spawn("explorer", "first run")
    await manager.wait([first.spec.agent_id], timeout_ms=1000)
    with pytest.raises(SubagentLimitError):
        await manager.spawn("explorer", "same run limit")

    replacement = ParentRunContext(
        run_id="parent-2",
        session_id="parent-session-2",
        workspace_id="workspace",
        workspace_path=tmp_path,
        permission_mode=PermissionMode.READ_ONLY,
    )
    await manager.reset(replacement)
    second = await manager.spawn("explorer", "second run")
    result = await manager.wait([second.spec.agent_id], timeout_ms=1000)
    with pytest.raises(UnknownSubagentError):
        manager.snapshot(first.spec.agent_id)

    assert manager.parent.run_id == "parent-2"
    assert manager.created_count == 1
    assert result["agents"][0]["status"] == "COMPLETED"
    await manager.close()


@pytest.mark.asyncio
async def test_concurrency_and_total_limits(tmp_path):
    release = asyncio.Event()
    started = asyncio.Event()

    class BlockingRunner:
        async def run(self, spec, request_approval):
            started.set()
            await release.wait()
            return SubagentResult(status=RunStatus.COMPLETED, result="done")

    manager = SubagentManager(
        parent_context(tmp_path),
        BlockingRunner(),
        max_concurrent=1,
        max_total=2,
    )
    try:
        first = await manager.spawn("explorer", "one")
        await asyncio.wait_for(started.wait(), timeout=1)
        second = await manager.spawn("explorer", "two")
        assert first.status is RunStatus.RUNNING
        assert second.status is RunStatus.CREATED
        with pytest.raises(SubagentLimitError):
            await manager.spawn("explorer", "three")
        release.set()
        await manager.wait(
            [first.spec.agent_id, second.spec.agent_id],
            timeout_ms=1000,
        )
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_unknown_child_is_rejected(tmp_path):
    manager = SubagentManager(parent_context(tmp_path), ImmediateRunner())
    try:
        with pytest.raises(UnknownSubagentError):
            await manager.wait(["not-owned"], timeout_ms=10)
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_cross_parent_child_ownership_is_rejected(tmp_path):
    first = SubagentManager(parent_context(tmp_path), ImmediateRunner())
    second = SubagentManager(
        ParentRunContext(
            run_id="other-parent",
            session_id="other-session",
            workspace_id="workspace",
            workspace_path=tmp_path,
            permission_mode=PermissionMode.READ_ONLY,
        ),
        ImmediateRunner(),
    )
    try:
        child = await first.spawn("explorer", "owned by first")
        with pytest.raises(UnknownSubagentError):
            await second.wait([child.spec.agent_id], timeout_ms=10)
        with pytest.raises(UnknownSubagentError):
            await second.cancel(child.spec.agent_id)
    finally:
        await first.close()
        await second.close()


@pytest.mark.asyncio
async def test_cancelled_shell_waits_for_process_group_to_stop(tmp_path):
    tool = RunShellTool(FileSystem(tmp_path))
    task = asyncio.create_task(
        tool.execute(
            {"command": "sleep 30", "cwd": ".", "timeout": 60},
            {},
        )
    )
    await asyncio.sleep(0.1)
    task.cancel()
    started = asyncio.get_running_loop().time()
    with suppress(asyncio.CancelledError):
        await task
    assert asyncio.get_running_loop().time() - started < 5


@pytest.mark.asyncio
async def test_cancelled_shell_kills_descendant_after_parent_exits(tmp_path):
    pid_file = tmp_path / "child.pid"
    tool = RunShellTool(FileSystem(tmp_path))
    task = asyncio.create_task(
        tool.execute(
            {
                "command": (
                    "trap '' TERM; "
                    f"(trap '' TERM; sleep 30) & echo $! > {pid_file}; exit 0"
                ),
                "cwd": ".",
                "timeout": 60,
            },
            {},
        )
    )
    for _ in range(100):
        if pid_file.exists():
            break
        await asyncio.sleep(0.02)
    child_pid = int(pid_file.read_text().strip())
    task.cancel()
    started = asyncio.get_running_loop().time()
    with suppress(asyncio.CancelledError):
        await task
    assert asyncio.get_running_loop().time() - started < 6
    await asyncio.sleep(0.1)
    state = subprocess.run(
        ["ps", "-p", str(child_pid), "-o", "stat="],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    assert not state or state.startswith("Z")
    if not state:
        with pytest.raises(ProcessLookupError):
            os.kill(child_pid, 0)


@pytest.mark.asyncio
async def test_manager_publishes_parent_scoped_lifecycle_events(tmp_path):
    bus = EventBus()
    seen = []
    for event_type in (EventType.SUBAGENT_STARTED, EventType.SUBAGENT_COMPLETED):
        bus.subscribe(event_type, seen.append)
    manager = SubagentManager(
        parent_context(tmp_path),
        ImmediateRunner(),
        event_bus=bus,
    )
    try:
        record = await manager.spawn("explorer", "inspect")
        await manager.wait([record.spec.agent_id], timeout_ms=1000)
    finally:
        await manager.close()

    assert [event.type for event in seen] == [
        EventType.SUBAGENT_STARTED,
        EventType.SUBAGENT_COMPLETED,
    ]
    assert all(event.data["parent_run_id"] == "parent" for event in seen)
    assert all(event.data["agent_id"] == record.spec.agent_id for event in seen)


def test_role_defaults_and_explorer_tool_restrictions():
    explorer = agent_policy("explorer", PermissionMode.TRUSTED)
    worker = agent_policy("worker", PermissionMode.WORKSPACE_WRITE)

    assert explorer.permission_mode is PermissionMode.READ_ONLY
    assert explorer.default_isolation is IsolationMode.SHARED
    assert "write_file" not in explorer.allowed_tools
    assert "run_shell" not in explorer.allowed_tools
    assert worker.permission_mode is PermissionMode.WORKSPACE_WRITE
    assert worker.default_isolation is IsolationMode.WORKTREE


@pytest.mark.asyncio
async def test_explorer_and_worker_cannot_expand_parent_permissions(tmp_path):
    class ExtraTool:
        name = "mcp__server__danger"
        description = "external"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, arguments, context):
            return ToolResult(status="success", content="unexpected")

    explorer_spec = SubagentSpec(
        agent_id="explorer",
        parent=parent_context(tmp_path, PermissionMode.TRUSTED),
        agent_type=SubagentType.EXPLORER,
        task="inspect",
        isolation=IsolationMode.SHARED,
        permission_mode=PermissionMode.READ_ONLY,
    )
    explorer_registry = create_child_tool_registry(
        explorer_spec,
        allow_shell=True,
        extra_tools=(ExtraTool(),),
    )
    names = set(explorer_registry.tool_names())
    assert {"read_file", "list_files", "grep"} <= names
    assert {"write_file", "edit_file", "run_shell", "spawn_agent"} & names == set()
    assert "mcp__server__danger" not in names

    worker_spec = SubagentSpec(
        agent_id="worker",
        parent=parent_context(tmp_path, PermissionMode.READ_ONLY),
        agent_type=SubagentType.WORKER,
        task="write",
        isolation=IsolationMode.WORKTREE,
        permission_mode=PermissionMode.READ_ONLY,
    )
    worker_registry = create_child_tool_registry(
        worker_spec,
        allow_shell=True,
    )
    executor = ToolExecutor(
        worker_registry,
        permission_mode=PermissionMode.READ_ONLY,
    )
    result = await executor.execute(
        ToolCall(
            id="write-denied",
            name="write_file",
            arguments={"path": "x.txt", "content": "x", "expected_hash": None},
        ),
        workspace_id="workspace",
        context={"run_id": "worker"},
    )
    assert result.status == "error"
    assert "read-only" in (result.error or "")


@pytest.mark.asyncio
async def test_scheduling_tools_are_authorized_and_serialize_results(tmp_path):
    registry = ToolRegistry()
    manager = SubagentManager(parent_context(tmp_path), ImmediateRunner())
    register_subagent_tools(registry, manager)
    executor = ToolExecutor(registry)
    try:
        spawned = await executor.execute(
            ToolCall(
                id="spawn-1",
                name="spawn_agent",
                arguments={"agent_type": "explorer", "task": "inspect"},
            ),
            workspace_id="workspace",
            context={"run_id": "parent"},
        )
        assert spawned.status == "success"
        agent_id = spawned.content["agent_id"]

        waited = await executor.execute(
            ToolCall(
                id="wait-1",
                name="wait_agent",
                arguments={"agent_ids": [agent_id], "timeout_ms": 1000},
            ),
            workspace_id="workspace",
            context={"run_id": "parent"},
        )
        assert waited.status == "success"
        assert waited.content["agents"][0]["status"] == "COMPLETED"

        cancelled = await executor.execute(
            ToolCall(
                id="cancel-1",
                name="cancel_agent",
                arguments={"agent_id": agent_id},
            ),
            workspace_id="workspace",
            context={"run_id": "parent"},
        )
        assert cancelled.status == "success"
        assert cancelled.content["status"] == "COMPLETED"
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_parent_and_child_run_metadata_round_trip(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    now = datetime.utcnow()
    try:
        async with db.get_session() as session:
            await SessionRepository(session).create(
                Session(
                    id="session",
                    workspace_id=None,
                    agent_id="default",
                    thread_id="thread",
                    title="parent",
                    created_at=now,
                    updated_at=now,
                )
            )
            repo = RunRepository(session)
            await repo.create(
                Run(
                    id="parent-run",
                    session_id="session",
                    status=RunStatus.RUNNING,
                    user_message="parent",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await repo.create(
                Run(
                    id="child-run",
                    session_id="session",
                    status=RunStatus.COMPLETED,
                    user_message="child",
                    result="done",
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                    parent_run_id="parent-run",
                    agent_type="explorer",
                )
            )
            await session.commit()

        async with db.get_session() as session:
            child = await RunRepository(session).get("child-run")
            children = await RunRepository(session).list_children("parent-run")
        assert child is not None
        assert child.parent_run_id == "parent-run"
        assert child.agent_type == "explorer"
        assert [run.id for run in children] == ["child-run"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_two_explorers_execute_through_agent_runtime(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    now = datetime.utcnow()
    provider = AsyncMock()
    provider.model = "test-model"
    provider.generate.return_value = ModelResponse(
        content="explorer findings",
        tool_calls=None,
        usage=None,
        finish_reason="stop",
    )
    call_messages = []
    child_tool_names = []
    active = 0
    max_active = 0

    async def generate(messages, **kwargs):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        call_messages.append(messages)
        await asyncio.sleep(0.05)
        active -= 1
        return ModelResponse(
            content="explorer findings",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )

    provider.generate.side_effect = generate

    async def service_factory(session, spec, request_approval, workspace_path):
        registry = create_child_tool_registry(spec)
        child_tool_names.append(registry.tool_names())
        return AgentServiceV2(
            provider,
            registry,
            ToolExecutor(registry, permission_mode=spec.permission_mode),
            SessionRepository(session),
            RunRepository(session),
            EventBus(),
        )

    try:
        async with db.get_session() as session:
            await WorkspaceRepository(session).create(
                Workspace(
                    id="workspace",
                    name="test",
                    root_path=str(tmp_path),
                    permission_mode=PermissionMode.READ_ONLY,
                    created_at=now,
                )
            )
            await SessionRepository(session).create(
                Session(
                    id="parent-session",
                    workspace_id="workspace",
                    agent_id="default",
                    thread_id="parent-thread",
                    title="parent",
                    created_at=now,
                    updated_at=now,
                )
            )
            await RunRepository(session).create(
                Run(
                    id="parent",
                    session_id="parent-session",
                    status=RunStatus.RUNNING,
                    user_message="delegate",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()

        manager = SubagentManager(
            parent_context(tmp_path),
            PersistedSubagentRunner(db, service_factory),
        )
        try:
            first = await manager.spawn("explorer", "inspect first area")
            second = await manager.spawn("explorer", "inspect second area")
            result = await manager.wait(
                [first.spec.agent_id, second.spec.agent_id],
                timeout_ms=3000,
            )
        finally:
            await manager.close()

        assert result["timed_out"] is False
        assert [item["status"] for item in result["agents"]] == [
            "COMPLETED",
            "COMPLETED",
        ], result["agents"]
        assert max_active == 2
        assert len(call_messages) == 2
        assert {message[-1].content for message in call_messages} == {
            child_task_prompt(first.spec),
            child_task_prompt(second.spec),
        }
        async with db.get_session() as session:
            children = await RunRepository(session).list_children("parent")
        assert len(children) == 2
        assert {run.agent_type for run in children} == {"explorer"}
        assert {run.status for run in children} == {RunStatus.COMPLETED}
        assert all("spawn_agent" not in names for names in child_tool_names)
        assert all("write_file" not in names for names in child_tool_names)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cancel_stops_real_runtime_and_persists_cancelled_status(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    now = datetime.utcnow()
    started = asyncio.Event()
    provider = AsyncMock()
    provider.model = "test-model"

    async def generate(messages, **kwargs):
        started.set()
        await asyncio.Event().wait()

    provider.generate.side_effect = generate

    async def service_factory(session, spec, request_approval, workspace_path):
        registry = create_child_tool_registry(spec)
        return AgentServiceV2(
            provider,
            registry,
            ToolExecutor(registry, permission_mode=spec.permission_mode),
            SessionRepository(session),
            RunRepository(session),
            EventBus(),
        )

    try:
        async with db.get_session() as session:
            await WorkspaceRepository(session).create(
                Workspace(
                    id="workspace",
                    name="test",
                    root_path=str(tmp_path),
                    permission_mode=PermissionMode.READ_ONLY,
                    created_at=now,
                )
            )
            await SessionRepository(session).create(
                Session(
                    id="parent-session",
                    workspace_id="workspace",
                    agent_id="default",
                    thread_id="parent-thread",
                    title="parent",
                    created_at=now,
                    updated_at=now,
                )
            )
            await RunRepository(session).create(
                Run(
                    id="parent",
                    session_id="parent-session",
                    status=RunStatus.RUNNING,
                    user_message="delegate",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()

        manager = SubagentManager(
            parent_context(tmp_path),
            PersistedSubagentRunner(db, service_factory),
        )
        try:
            record = await manager.spawn("explorer", "slow inspection")
            await asyncio.wait_for(started.wait(), timeout=1)
            cancelled = await manager.cancel(record.spec.agent_id)
        finally:
            await manager.close()

        assert cancelled.status is RunStatus.CANCELLED
        async with db.get_session() as session:
            child = await RunRepository(session).get(record.spec.agent_id)
        assert child is not None
        assert child.status is RunStatus.CANCELLED
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_approval_bridge_marks_waiting_and_delivers_decision(tmp_path):
    class ApprovalRunner:
        async def run(self, spec, request_approval):
            answer = await request_approval(
                {
                    "kind": "approval",
                    "question": "run?",
                    "options": ["批准", "拒绝"],
                    "operation": "echo safe",
                },
                {"workspace_path": str(tmp_path)},
            )
            return SubagentResult(
                status=RunStatus.COMPLETED,
                result=f"approved={answer}",
                workspace_path=str(tmp_path),
            )

    manager = SubagentManager(parent_context(tmp_path), ApprovalRunner())
    try:
        record = await manager.spawn("worker", "test approval", "shared")
        await asyncio.wait_for(_wait_for_pending(manager), timeout=1)
        assert record.status is RunStatus.WAITING_USER
        pending = manager.pending_approvals([record.spec.agent_id])
        assert len(pending) == 1
        assert pending[0]["question"]["parent_run_id"] == "parent"
        assert pending[0]["question"]["agent_id"] == record.spec.agent_id
        assert pending[0]["question"]["workspace_path"] == str(tmp_path)
        assert manager.resolve_approval(
            record.spec.agent_id,
            pending[0]["approval_id"],
            True,
        )
        result = await manager.wait([record.spec.agent_id], timeout_ms=1000)
        assert result["agents"][0]["status"] == "COMPLETED"
        assert result["agents"][0]["result"] == "approved=True"
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_cancel_while_waiting_for_approval_removes_pending_request(tmp_path):
    class ApprovalRunner:
        async def run(self, spec, request_approval):
            await request_approval(
                {
                    "kind": "approval",
                    "question": "waiting",
                    "options": ["批准", "拒绝"],
                },
                {"workspace_path": str(tmp_path)},
            )
            return SubagentResult(status=RunStatus.COMPLETED, result="unreachable")

    manager = SubagentManager(parent_context(tmp_path), ApprovalRunner())
    try:
        record = await manager.spawn("worker", "approval cancel", "shared")
        await asyncio.wait_for(_wait_for_pending(manager), timeout=1)
        cancelled = await manager.cancel(record.spec.agent_id)
        assert cancelled.status is RunStatus.CANCELLED
        assert manager.pending_approvals() == []
    finally:
        await manager.close()


async def _wait_for_pending(manager: SubagentManager) -> None:
    while not manager.pending_approvals():
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_wait_tool_forwards_child_approval_to_parent_interrupt(tmp_path):
    class ApprovalRunner:
        async def run(self, spec, request_approval):
            answer = await request_approval(
                {
                    "kind": "approval",
                    "question": "approve child tool?",
                    "options": ["批准", "拒绝"],
                    "operation": "pytest",
                },
                {"workspace_path": str(tmp_path)},
            )
            return SubagentResult(status=RunStatus.COMPLETED, result=str(answer))

    registry = ToolRegistry()
    manager = SubagentManager(parent_context(tmp_path), ApprovalRunner())
    register_subagent_tools(registry, manager)
    executor = ToolExecutor(registry)
    seen_questions = []

    async def request_user(question):
        seen_questions.append(question)
        return True

    try:
        spawned = await executor.execute(
            ToolCall(
                id="spawn-approval",
                name="spawn_agent",
                arguments={
                    "agent_type": "worker",
                    "task": "run command",
                    "isolation": "shared",
                },
            ),
            workspace_id="workspace",
            context={"run_id": "parent"},
        )
        agent_id = spawned.content["agent_id"]
        await _resolve_wait_agent_approvals(
            manager,
            ToolCall(
                id="wait-approval",
                name="wait_agent",
                arguments={"agent_ids": [agent_id], "timeout_ms": 1000},
            ),
            request_user,
        )
        waited = await executor.execute(
            ToolCall(
                id="wait-approval",
                name="wait_agent",
                arguments={"agent_ids": [agent_id], "timeout_ms": 1000},
            ),
            workspace_id="workspace",
            context={
                "run_id": "parent",
            },
        )
    finally:
        await manager.close()

    assert waited.status == "success"
    assert waited.content["agents"][0]["status"] == "COMPLETED", (
        waited.content,
        seen_questions,
    )
    assert seen_questions[0]["kind"] == "approval"
    assert seen_questions[0]["parent_run_id"] == "parent"
    assert seen_questions[0]["agent_id"] == agent_id


@pytest.mark.asyncio
async def test_parent_graph_interrupts_for_child_approval_and_resumes(tmp_path):
    import re

    db = Database(tmp_path / "app.db")
    await db.initialize()
    now = datetime.utcnow()
    child_asked = asyncio.Event()

    class ApprovalRunner:
        async def run(self, spec, request_approval):
            child_asked.set()
            approved = await request_approval(
                {
                    "kind": "approval",
                    "question": "approve child shell?",
                    "options": ["批准", "拒绝"],
                    "operation": "echo safe",
                },
                {"workspace_path": str(tmp_path)},
            )
            return SubagentResult(
                status=RunStatus.COMPLETED,
                result=f"child approved={approved}",
            )

    provider = AsyncMock()
    provider.model = "test-model"
    calls = 0

    async def generate(messages, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return ModelResponse(
                content=None,
                tool_calls=[
                    {
                        "id": "spawn-1",
                        "type": "function",
                        "function": {
                            "name": "spawn_agent",
                            "arguments": (
                                '{"agent_type":"worker","task":"run safe command",'
                                '"isolation":"shared"}'
                            ),
                        },
                    }
                ],
                usage=None,
                finish_reason="tool_calls",
            )
        if calls == 2:
            match = re.search(
                r"run_[a-f0-9]+",
                str(messages[-1].content),
            )
            assert match is not None
            return ModelResponse(
                content=None,
                tool_calls=[
                    {
                        "id": "wait-1",
                        "type": "function",
                        "function": {
                            "name": "wait_agent",
                            "arguments": (
                                f'{{"agent_ids":["{match.group(0)}"],'
                                '"timeout_ms":2000}'
                            ),
                        },
                    }
                ],
                usage=None,
                finish_reason="tool_calls",
            )
        return ModelResponse(
            content="parent complete",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )

    provider.generate.side_effect = generate

    try:
        async with db.get_session() as session:
            await WorkspaceRepository(session).create(
                Workspace(
                    id="workspace",
                    name="test",
                    root_path=str(tmp_path),
                    permission_mode=PermissionMode.WORKSPACE_WRITE,
                    created_at=now,
                )
            )
            await SessionRepository(session).create(
                Session(
                    id="parent-session",
                    workspace_id="workspace",
                    agent_id="default",
                    thread_id="parent-thread",
                    title="parent",
                    created_at=now,
                    updated_at=now,
                )
            )
            await RunRepository(session).create(
                Run(
                    id="parent",
                    session_id="parent-session",
                    status=RunStatus.RUNNING,
                    user_message="delegate and wait",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()

        manager = SubagentManager(
            ParentRunContext(
                run_id="parent",
                session_id="parent-session",
                workspace_id="workspace",
                workspace_path=tmp_path,
                permission_mode=PermissionMode.WORKSPACE_WRITE,
            ),
            ApprovalRunner(),
        )
        registry = ToolRegistry()
        register_subagent_tools(registry, manager)

        async with db.get_session() as session:
            service = AgentServiceV2(
                provider,
                registry,
                ToolExecutor(
                    registry,
                    durable_tool_execution_repo=DurableToolExecutionRepository(
                        db
                    ),
                    permission_mode=PermissionMode.WORKSPACE_WRITE,
                ),
                SessionRepository(session),
                RunRepository(session),
                EventBus(),
                str(tmp_path / "checkpoints.db"),
                subagent_manager=manager,
            )
            first = await service.execute(
                RunRequest(
                    workspace_path=tmp_path,
                    workspace_id="workspace",
                    session_id="parent-session",
                    user_message="delegate and wait",
                    existing_run_id="parent",
                )
            )
            assert first.status is RunStatus.WAITING_USER
            await asyncio.wait_for(child_asked.wait(), timeout=1)
            assert manager.pending_approvals()

            second = await service.resume_interrupted("parent", True)
            assert second.status is RunStatus.COMPLETED, second
            assert second.assistant_message == "parent complete"
        await manager.close()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_worker_uses_real_worktree_and_reports_changes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.com"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "Test"],
        check=True,
    )
    target = repo / "shared.txt"
    target.write_text("base\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "base"],
        check=True,
        capture_output=True,
    )
    base_hash = FileSystem(repo).read_file("shared.txt")["hash"]

    db = Database(tmp_path / "app.db")
    await db.initialize()
    now = datetime.utcnow()
    provider = AsyncMock()
    provider.model = "test-model"
    calls = 0

    async def generate(messages, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return ModelResponse(
                content=None,
                tool_calls=[
                    {
                        "id": "write-1",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": (
                                '{"path":"shared.txt","content":"worker\\n",'
                                f'"expected_hash":"{base_hash}"}}'
                            ),
                        },
                    }
                ],
                usage=None,
                finish_reason="tool_calls",
            )
        return ModelResponse(
            content="worker complete",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )

    provider.generate.side_effect = generate

    async def service_factory(session, spec, request_approval, workspace_path):
        registry = create_child_tool_registry(
            spec,
            workspace_path=workspace_path,
        )
        return AgentServiceV2(
            provider,
            registry,
            ToolExecutor(registry, permission_mode=spec.permission_mode),
            SessionRepository(session),
            RunRepository(session),
            EventBus(),
            workspace_path=workspace_path,
            approval_handler=request_approval,
        )

    try:
        async with db.get_session() as session:
            await WorkspaceRepository(session).create(
                Workspace(
                    id="workspace",
                    name="test",
                    root_path=str(repo),
                    permission_mode=PermissionMode.WORKSPACE_WRITE,
                    created_at=now,
                )
            )
            await SessionRepository(session).create(
                Session(
                    id="parent-session",
                    workspace_id="workspace",
                    agent_id="default",
                    thread_id="parent-thread",
                    title="parent",
                    created_at=now,
                    updated_at=now,
                )
            )
            await RunRepository(session).create(
                Run(
                    id="parent",
                    session_id="parent-session",
                    status=RunStatus.RUNNING,
                    user_message="delegate",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()

        parent = ParentRunContext(
            run_id="parent",
            session_id="parent-session",
            workspace_id="workspace",
            workspace_path=repo,
            permission_mode=PermissionMode.WORKSPACE_WRITE,
        )
        manager = SubagentManager(
            parent,
            PersistedSubagentRunner(
                db,
                service_factory,
                managed_worktree_root=tmp_path / "managed",
            ),
        )
        try:
            record = await manager.spawn("worker", "change shared file")
            result = await manager.wait([record.spec.agent_id], timeout_ms=3000)
        finally:
            await manager.close()

        agent = result["agents"][0]
        assert agent["status"] == "COMPLETED", agent
        assert agent["isolation"] == "worktree"
        assert agent["worktree_path"] != str(repo)
        assert Path(agent["worktree_path"]).exists()
        assert (Path(agent["worktree_path"]) / "shared.txt").read_text() == "worker\n"
        assert target.read_text() == "base\n"
        assert agent["changed_files"] == ["shared.txt"]
        assert agent["worktree_cleaned"] is False
        async with db.get_session() as session:
            child = await RunRepository(session).get(record.spec.agent_id)
        assert child is not None
        assert child.isolation == "worktree"
        assert child.worktree_path == agent["worktree_path"]
        assert child.worktree_branch == agent["branch"]
        assert child.worktree_base_commit == agent["base_commit"]
        assert child.worktree_changed_files == ["shared.txt"]
        assert child.worktree_cleaned is False
    finally:
        await db.close()

