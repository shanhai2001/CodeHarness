"""Agent run metadata and stream event persistence."""
import asyncio
from datetime import datetime

import pytest

from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository


@pytest.mark.asyncio
async def test_mode_and_events_survive_independent_sessions(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    now = datetime.now()
    try:
        async with db.get_session() as session:
            await SessionRepository(session).create(Session(id="s", workspace_id=None, agent_id="default", thread_id="t", title="test", created_at=now, updated_at=now))
            await RunRepository(session).create(Run(id="r", session_id="s", status=RunStatus.CREATED, user_message="test", result=None, error=None, usage_total_tokens=None, created_at=now, updated_at=now))
            await AgentRunRepository(session).create("r", PermissionMode.READ_ONLY)
            await session.commit()

        async def append(value):
            async with db.get_session() as session:
                await AgentRunRepository(session).append_events("r", [("delta", {"text": value})])

        await asyncio.gather(append("one"), append("two"))
        async with db.get_session() as session:
            repo = AgentRunRepository(session)
            assert await repo.mode("r") == PermissionMode.READ_ONLY
            events = await repo.events_after("r", 0)
            assert [e["sequence"] for e in events] == [1, 2]
            assert {e["data"]["text"] for e in events} == {"one", "two"}
            assert len(await repo.events_after("r", 1)) == 1
            assert await repo.claim_new("r")
            assert not await repo.claim_new("r")
    finally:
        await db.close()
