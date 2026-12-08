"""Planner integration with the real AgentServiceV2 loop and SQLite store."""
import json
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.model import ModelResponse
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, RunStatus, Workspace
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.planner.manager import DatabasePlanStore, PlanManager
from codeharness.workspace.tools import ToolRegistry


def tool_call(call_id: str, plan: list[dict], explanation: str | None = None):
    arguments = {"plan": plan}
    if explanation is not None:
        arguments["explanation"] = explanation
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "update_plan",
            "arguments": json.dumps(arguments, ensure_ascii=False),
        },
    }


async def make_runtime(tmp_path, provider, *, enabled=True):
    db = Database(tmp_path / "planner-runtime.db")
    await db.initialize()
    async with db.get_session() as session:
        await WorkspaceRepository(session).create(
            Workspace(
                id="ws",
                name="test",
                root_path=str(tmp_path),
                permission_mode=PermissionMode.READ_ONLY,
                created_at=datetime.utcnow(),
            )
        )
        await session.commit()
    bus = EventBus()
    registry = ToolRegistry()
    manager = (
        PlanManager(DatabasePlanStore(db), event_bus=bus) if enabled else None
    )
    return db, bus, registry, manager


async def run_service(db, provider, registry, bus, manager, tmp_path, message="build"):
    return await _run_service(db, provider, registry, bus, manager, tmp_path, message)


async def _run_service(db, provider, registry, bus, manager, tmp_path, message):
    async with db.get_session() as session:
        service = AgentServiceV2(
            provider,
            registry,
            ToolExecutor(registry),
            SessionRepository(session),
            RunRepository(session),
            bus,
            str(tmp_path / "checkpoints.db"),
            planner_manager=manager,
        )
        return await service.execute(
            RunRequest(workspace_path=tmp_path, workspace_id="ws", user_message=message)
        )


@pytest.mark.asyncio
async def test_model_can_create_and_update_plan_and_context_is_refreshed(tmp_path):
    provider = AsyncMock()
    provider.generate.side_effect = [
        ModelResponse(
            content=None,
            tool_calls=[
                tool_call(
                    "plan-1",
                    [
                        {"id": "T1", "description": "analyze", "status": "in_progress"},
                        {"id": "T2", "description": "implement", "depends_on": ["T1"]},
                    ],
                    "start",
                )
            ],
            usage=None,
            finish_reason="tool_calls",
        ),
        ModelResponse(
            content=None,
            tool_calls=[
                tool_call(
                    "plan-2",
                    [
                        {"id": "T1", "description": "analyze", "status": "completed"},
                        {"id": "T2", "description": "implement", "status": "in_progress", "depends_on": ["T1"]},
                    ],
                    "implementation started",
                )
            ],
            usage=None,
            finish_reason="tool_calls",
        ),
        ModelResponse(content="done", tool_calls=None, usage=None, finish_reason="stop"),
    ]
    db, bus, registry, manager = await make_runtime(tmp_path, provider)
    events = []
    bus.subscribe(EventType.PLAN_UPDATED, events.append)
    try:
        result = await run_service(db, provider, registry, bus, manager, tmp_path)
        assert result.status.value == "COMPLETED"
        assert registry.has_tool("update_plan")
        assert len(events) == 2
        snapshot = await manager.get(result.run_id)
        assert snapshot.revision == 2
        assert snapshot.progress.completed == 1
        assert snapshot.tasks[1].derived_status == "in_progress"

        second_request = provider.generate.await_args_list[1].kwargs["messages"]
        rendered = "\n".join(
            str(message.content) for message in second_request
        )
        assert "[CodeHarness plan]" in rendered
        assert "T1 [in_progress; in_progress]" in rendered

        third_request = provider.generate.await_args_list[2].kwargs["messages"]
        refreshed = "\n".join(
            str(message.content) for message in third_request
        )
        assert "T1 [completed; completed]" in refreshed

    finally:
        await db.close()


@pytest.mark.asyncio
async def test_invalid_cycle_tool_result_keeps_plan_absent(tmp_path):
    provider = AsyncMock()
    provider.generate.side_effect = [
        ModelResponse(
            content=None,
            tool_calls=[
                tool_call(
                    "bad-plan",
                    [
                        {"id": "T1", "description": "one", "depends_on": ["T2"]},
                        {"id": "T2", "description": "two", "depends_on": ["T1"]},
                    ],
                )
            ],
            usage=None,
            finish_reason="tool_calls",
        ),
        ModelResponse(content="fixed by direct work", tool_calls=None, usage=None, finish_reason="stop"),
    ]
    db, bus, registry, manager = await make_runtime(tmp_path, provider)
    try:
        result = await run_service(db, provider, registry, bus, manager, tmp_path)
        assert result.status.value == "COMPLETED"
        assert await manager.get(result.run_id) is None
        tool_result = provider.generate.await_args_list[1].kwargs["messages"][-1]
        assert "PLAN_CYCLE" in str(tool_result.content)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_disabled_planner_does_not_register_tool_or_inject_prompt(tmp_path):
    provider = AsyncMock()
    provider.generate.return_value = ModelResponse(
        content="direct", tool_calls=None, usage=None, finish_reason="stop"
    )
    db, bus, registry, manager = await make_runtime(tmp_path, provider, enabled=False)
    try:
        result = await run_service(
            db, provider, registry, bus, manager, tmp_path, "hello"
        )
        assert result.status.value == "COMPLETED"
        assert not registry.has_tool("update_plan")
        messages = provider.generate.await_args.kwargs["messages"]
        assert all("[CodeHarness plan]" not in str(item.content) for item in messages)
        assert manager is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_plans_are_isolated_by_run_and_survive_new_store_instance(tmp_path):
    db = Database(tmp_path / "planner-isolation.db")
    await db.initialize()
    try:
        async with db.get_session() as session:
            workspace = Workspace(
                id="ws",
                name="test",
                root_path=str(tmp_path),
                permission_mode=PermissionMode.READ_ONLY,
                created_at=datetime.utcnow(),
            )
            await WorkspaceRepository(session).create(workspace)
            from codeharness.infrastructure.models import Run, Session
            from codeharness.infrastructure.repositories import RunRepository, SessionRepository

            session_row = Session(
                id="session-1",
                workspace_id="ws",
                agent_id="default",
                thread_id="thread-1",
                title="test",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            await SessionRepository(session).create(session_row)
            for run_id in ("run-1", "run-2"):
                await RunRepository(session).create(
                    Run(
                        id=run_id,
                        session_id="session-1",
                        status=RunStatus.COMPLETED,
                        user_message="x",
                        result="x",
                        error=None,
                        usage_total_tokens=0,
                        created_at=datetime.utcnow(),
                        updated_at=datetime.utcnow(),
                    )
                )
            await session.commit()
        store = DatabasePlanStore(db)
        manager1 = PlanManager(store)
        manager2 = PlanManager(DatabasePlanStore(db))
        await manager1.update("run-1", [{"id": "T1", "description": "one"}])
        await manager2.update("run-2", [{"id": "X1", "description": "other"}])

        reopened = PlanManager(DatabasePlanStore(db))
        assert [task.id for task in (await reopened.get("run-1")).tasks] == ["T1"]
        assert [task.id for task in (await reopened.get("run-2")).tasks] == ["X1"]
        assert await reopened.get("run-3") is None
    finally:
        await db.close()
