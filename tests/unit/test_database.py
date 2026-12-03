"""Tests for database infrastructure."""
import uuid
from datetime import datetime
from pathlib import Path

import pytest

from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import (
    PermissionMode,
    Run,
    RunStatus,
    Session,
    Workspace,
)
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.infrastructure.repositories.workspace import WorkspaceRepository


@pytest.fixture
async def test_db(tmp_path: Path):
    """Create a test database."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.initialize()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_database_initialization(tmp_path: Path):
    """Test database initialization creates tables."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.initialize()

    # Check database file exists
    assert db_path.exists()

    await db.close()


@pytest.mark.asyncio
async def test_session_repository_create_and_get(test_db: Database):
    """Test creating and retrieving a session."""
    # First create workspace (required by foreign key)
    async with test_db.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspace = Workspace(
            id="ws-1",
            name="Test Workspace",
            root_path="/tmp/test",
            permission_mode=PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await workspace_repo.create(workspace)
        await db_session.commit()

    # Create session
    async with test_db.get_session() as db_session:
        repo = SessionRepository(db_session)

        session = Session(
            id=str(uuid.uuid4()),
            workspace_id="ws-1",
            agent_id="agent-1",
            thread_id=str(uuid.uuid4()),
            title="Test Session",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await repo.create(session)
        await db_session.commit()

    # Retrieve session in new transaction
    async with test_db.get_session() as db_session:
        repo = SessionRepository(db_session)
        retrieved = await repo.get(session.id)

        assert retrieved is not None
        assert retrieved.id == session.id
        assert retrieved.workspace_id == session.workspace_id
        assert retrieved.title == session.title


@pytest.mark.asyncio
async def test_session_repository_list(test_db: Database):
    """Test listing sessions for a workspace."""
    workspace_id = "ws-1"

    # Create workspace first
    async with test_db.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspace = Workspace(
            id=workspace_id,
            name="Test Workspace",
            root_path="/tmp/test",
            permission_mode=PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await workspace_repo.create(workspace)
        await db_session.commit()

    async with test_db.get_session() as db_session:
        repo = SessionRepository(db_session)

        # Create multiple sessions
        for i in range(3):
            session = Session(
                id=f"session-{i}",
                workspace_id=workspace_id,
                agent_id="agent-1",
                thread_id=f"thread-{i}",
                title=f"Session {i}",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            await repo.create(session)
        await db_session.commit()

    # List sessions
    async with test_db.get_session() as db_session:
        repo = SessionRepository(db_session)
        sessions = await repo.list(workspace_id)

        assert len(sessions) == 3
        assert all(s.workspace_id == workspace_id for s in sessions)


@pytest.mark.asyncio
async def test_run_repository_create_and_get(test_db: Database):
    """Test creating and retrieving a run."""
    # First create workspace and session (required by foreign keys)
    async with test_db.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspace = Workspace(
            id="ws-1",
            name="Test Workspace",
            root_path="/tmp/test",
            permission_mode=PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await workspace_repo.create(workspace)

        session_repo = SessionRepository(db_session)
        session = Session(
            id="session-1",
            workspace_id="ws-1",
            agent_id="agent-1",
            thread_id="thread-1",
            title="Test Session",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await session_repo.create(session)
        await db_session.commit()

    # Create run
    async with test_db.get_session() as db_session:
        repo = RunRepository(db_session)
        run = Run(
            id="run-1",
            session_id="session-1",
            status=RunStatus.CREATED,
            user_message="Test message",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await repo.create(run)
        await db_session.commit()

    # Retrieve run
    async with test_db.get_session() as db_session:
        repo = RunRepository(db_session)
        retrieved = await repo.get("run-1")

        assert retrieved is not None
        assert retrieved.id == "run-1"
        assert retrieved.status == RunStatus.CREATED
        assert retrieved.user_message == "Test message"


@pytest.mark.asyncio
async def test_run_repository_update_status(test_db: Database):
    """Test updating run status."""
    # Setup workspace, session and run
    async with test_db.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspace = Workspace(
            id="ws-1",
            name="Test Workspace",
            root_path="/tmp/test",
            permission_mode=PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await workspace_repo.create(workspace)

        session_repo = SessionRepository(db_session)
        session = Session(
            id="session-1",
            workspace_id="ws-1",
            agent_id="agent-1",
            thread_id="thread-1",
            title="Test Session",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await session_repo.create(session)

        run_repo = RunRepository(db_session)
        run = Run(
            id="run-1",
            session_id="session-1",
            status=RunStatus.CREATED,
            user_message="Test",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await run_repo.create(run)
        await db_session.commit()

    # Update status
    async with test_db.get_session() as db_session:
        repo = RunRepository(db_session)
        await repo.update_status("run-1", RunStatus.RUNNING)
        await db_session.commit()

    # Verify update
    async with test_db.get_session() as db_session:
        repo = RunRepository(db_session)
        updated = await repo.get("run-1")

        assert updated is not None
        assert updated.status == RunStatus.RUNNING


@pytest.mark.asyncio
async def test_run_repository_get_active_run(test_db: Database):
    """Test retrieving active run for a session."""
    # Setup workspace and session
    async with test_db.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspace = Workspace(
            id="ws-1",
            name="Test Workspace",
            root_path="/tmp/test",
            permission_mode=PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await workspace_repo.create(workspace)

        session_repo = SessionRepository(db_session)
        session = Session(
            id="session-1",
            workspace_id="ws-1",
            agent_id="agent-1",
            thread_id="thread-1",
            title="Test Session",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await session_repo.create(session)

        # Create multiple runs with different statuses
        run_repo = RunRepository(db_session)
        completed_run = Run(
            id="run-1",
            session_id="session-1",
            status=RunStatus.COMPLETED,
            user_message="Completed",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await run_repo.create(completed_run)

        active_run = Run(
            id="run-2",
            session_id="session-1",
            status=RunStatus.RUNNING,
            user_message="Active",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await run_repo.create(active_run)
        await db_session.commit()

    # Get active run
    async with test_db.get_session() as db_session:
        repo = RunRepository(db_session)
        active = await repo.get_active_run("session-1")

        assert active is not None
        assert active.id == "run-2"
        assert active.status == RunStatus.RUNNING
