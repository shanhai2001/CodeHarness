"""Agent run metadata and stream event persistence."""
import asyncio
import sqlite3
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
            grouped = await repo.events_for_runs(["r", "missing"])
            assert len(grouped["r"]) == 2
            assert grouped["missing"] == []
            assert await repo.claim_new("r")
            assert not await repo.claim_new("r")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_existing_agent_runs_gain_answer_identity_column(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE agent_runs (run_id TEXT PRIMARY KEY, permission_mode TEXT NOT NULL, resume_answer TEXT)")
        connection.execute("INSERT INTO agent_runs VALUES ('old', 'read-only', NULL)")
    db = Database(path)
    await db.initialize()
    await db.close()
    with sqlite3.connect(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(agent_runs)")}
        assert {
            "resume_tool_call_id",
            "model_id",
            "provider_config_id",
            "reasoning_effort",
            "omit_temperature",
        } <= columns
        assert connection.execute("SELECT permission_mode FROM agent_runs WHERE run_id='old'").fetchone()[0] == "read-only"


@pytest.mark.asyncio
async def test_existing_runs_gain_parent_metadata_columns(tmp_path):
    path = tmp_path / "old-runs.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE runs (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                status TEXT NOT NULL,
                user_message TEXT,
                result TEXT,
                error TEXT,
                usage_total_tokens INTEGER,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO runs VALUES "
            "('old', 'session', 'COMPLETED', 'task', 'done', NULL, NULL, "
            "'2026-01-01', '2026-01-01')"
        )
    db = Database(path)
    await db.initialize()
    await db.close()
    with sqlite3.connect(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(runs)")}
        assert {
            "parent_run_id",
            "agent_type",
            "isolation",
            "worktree_path",
            "worktree_changed_files",
            "worktree_cleaned",
            "worktree_warnings",
        } <= columns
        row = connection.execute(
            "SELECT parent_run_id, agent_type FROM runs WHERE id='old'"
        ).fetchone()
        assert row == (None, "main")
