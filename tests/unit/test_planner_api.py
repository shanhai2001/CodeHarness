"""Planner API history and latest-snapshot tests."""
from datetime import datetime
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI

from codeharness.api.agent_runs import make_agent_router
from codeharness.api.server import list_session_messages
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
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.planner.manager import DatabasePlanStore


async def seed_plan(database: Database, tmp_path):
    async with database.get_session() as session:
        await WorkspaceRepository(session).create(
            Workspace(
                id="ws",
                name="test",
                root_path=str(tmp_path),
                permission_mode=PermissionMode.READ_ONLY,
                created_at=datetime.utcnow(),
            )
        )
        await SessionRepository(session).create(
            Session(
                id="session-1",
                workspace_id="ws",
                agent_id="default",
                thread_id="thread-1",
                title="test",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )
        await RunRepository(session).create(
            Run(
                id="run-1",
                session_id="session-1",
                status=RunStatus.COMPLETED,
                user_message="build",
                result="done",
                error=None,
                usage_total_tokens=1,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )
        await AgentRunRepository(session).create(
            "run-1",
            PermissionMode.READ_ONLY,
            "test-model",
        )
        await session.commit()
    await DatabasePlanStore(database).save(
        "run-1",
        tasks=[
            {
                "id": "T1",
                "description": "analyze",
                "status": "completed",
                "depends_on": [],
            },
            {
                "id": "T2",
                "description": "implement",
                "status": "pending",
                "depends_on": ["T1"],
            },
        ],
        retired_task_ids=[],
        explanation="ready to implement",
        expected_revision=0,
    )


@pytest.mark.asyncio
async def test_session_history_attaches_latest_plan(tmp_path):
    database = Database(tmp_path / "planner-api.db")
    await database.initialize()
    try:
        await seed_plan(database, tmp_path)
        with patch("codeharness.api.server.database", database):
            messages = await list_session_messages("ws", "session-1")
        assistant = next(message for message in messages if message.role == "assistant")
        assert assistant.plan["revision"] == 1
        assert assistant.plan["ready_tasks"] == ["T2"]
        assert assistant.plan["tasks"][0]["derived_status"] == "completed"
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_latest_plan_endpoint_returns_derived_snapshot(tmp_path):
    database = Database(tmp_path / "planner-api-run.db")
    await database.initialize()
    app = FastAPI()
    app.include_router(make_agent_router(lambda: database, lambda: tmp_path))
    try:
        await seed_plan(database, tmp_path)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/workspaces/ws/agent-runs/run-1/plan")
            assert response.status_code == 200
            payload = response.json()
            assert payload["revision"] == 1
            assert payload["ready_tasks"] == ["T2"]
            assert payload["progress"]["completed"] == 1
            assert payload["progress"]["total"] == 2
    finally:
        await database.close()
