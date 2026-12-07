"""Tests for FastAPI server."""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from codeharness.api.server import (
    ArchiveSessionRequest,
    ArchiveWorkspaceRequest,
    RenameSessionRequest,
    ServiceConfig,
    app,
    archived_sessions,
    archived_workspaces,
    list_session_messages,
    recent_sessions,
    rename_session,
    search_sessions,
    set_session_archive,
    set_workspace_archive,
)
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session, Workspace
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository


@pytest.fixture
def client():
    """Create test client."""
    return TestClient(app)


@pytest.fixture
def mock_database():
    """Create mock database."""
    db = MagicMock()
    db.get_session = MagicMock()
    return db


def test_health_check(client):
    """Test health check endpoint."""
    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data


def test_default_lifespan_initializes_database(tmp_path):
    config = ServiceConfig(database_path=str(tmp_path / "api.db"))
    with patch("codeharness.api.server.service_config", None), patch("codeharness.api.server.ServiceConfig", return_value=config):
        with TestClient(app) as running_client:
            assert running_client.get("/health").json()["database"] == "connected"
            assert running_client.get("/api/workspaces").json() == []


def test_create_workspace(client, tmp_path):
    """Test creating workspace."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_session.commit = AsyncMock()
        mock_workspace_repo = MagicMock()
        mock_workspace_repo.create = AsyncMock()

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.post(
                "/api/workspaces",
                json={
                    "name": "Test Workspace",
                    "root_path": str(tmp_path),
                    "permission_mode": "workspace-write",
                },
            )

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Test Workspace"
    assert data["root_path"] == str(tmp_path.resolve())
    assert "id" in data


@pytest.mark.parametrize("name", [None, "", "   "])
def test_create_workspace_defaults_name_to_folder(client, tmp_path, name):
    payload = {"root_path": str(tmp_path) + "/"}
    if name is not None:
        payload["name"] = name
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_session.commit = AsyncMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)
        repo = MagicMock()
        repo.create = AsyncMock()
        with patch("codeharness.api.server.WorkspaceRepository", return_value=repo):
            response = client.post("/api/workspaces", json=payload)

    assert response.status_code == 200
    assert response.json()["name"] == tmp_path.resolve().name
    assert repo.create.await_args.args[0].name == tmp_path.resolve().name
    assert response.json()["permission_mode"] == "read-only"
    assert repo.create.await_args.args[0].permission_mode == PermissionMode.READ_ONLY


def test_create_workspace_invalid_permission(client):
    """Test creating workspace with invalid permission."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.post(
                "/api/workspaces",
                json={
                    "name": "Test",
                    "root_path": "/tmp",
                    "permission_mode": "invalid",
                },
            )

    assert response.status_code == 400


def test_create_workspace_rejects_missing_or_relative_path(client, tmp_path):
    with patch("codeharness.api.server.database", MagicMock()):
        for path in ("relative/path", str(tmp_path / "missing")):
            response = client.post("/api/workspaces", json={"name": "Test", "root_path": path})
            assert response.status_code == 400


def test_list_workspaces(client):
    """Test listing workspaces."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()

        # Mock workspace
        workspace = Workspace(
            id="test-id",
            name="Test",
            root_path="/tmp",
            permission_mode=PermissionMode.WORKSPACE_WRITE,
            created_at=datetime.now(),
        )
        mock_workspace_repo.list = AsyncMock(return_value=[workspace])

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.get("/api/workspaces")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == "test-id"


def test_list_sessions(client):
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)
        mock_repo = MagicMock()
        mock_repo.list = AsyncMock(return_value=[])

        with patch("codeharness.api.server.SessionRepository", return_value=mock_repo):
            response = client.get("/api/workspaces/workspace-id/sessions?limit=10")

    assert response.status_code == 200
    assert response.json() == []
    mock_repo.list.assert_awaited_once_with("workspace-id", limit=10)


def test_session_messages_rejects_other_workspace(client):
    with patch("codeharness.api.server.database") as mock_db:
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)
        session_repo = MagicMock()
        session_repo.get = AsyncMock(return_value=MagicMock(workspace_id="other-workspace"))
        with patch("codeharness.api.server.SessionRepository", return_value=session_repo):
            response = client.get("/api/workspaces/workspace-id/sessions/session-id/messages")

    assert response.status_code == 404


def test_session_messages_chronological(client):
    with patch("codeharness.api.server.database") as mock_db:
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)
        session_repo = MagicMock()
        session_repo.get = AsyncMock(return_value=MagicMock(workspace_id="workspace-id"))
        run_repo = MagicMock()
        run_repo.list_by_session = AsyncMock(return_value=[
            MagicMock(id="later", user_message="second", result="answer", created_at=datetime(2024, 1, 2), updated_at=datetime(2024, 1, 2)),
            MagicMock(id="earlier", user_message="first", result=None, created_at=datetime(2024, 1, 1), updated_at=datetime(2024, 1, 1)),
        ])
        agent_run_repo = MagicMock()
        agent_run_repo.events_for_runs = AsyncMock(return_value={})
        with (
            patch("codeharness.api.server.SessionRepository", return_value=session_repo),
            patch("codeharness.api.server.RunRepository", return_value=run_repo),
            patch("codeharness.api.server.AgentRunRepository", return_value=agent_run_repo),
        ):
            response = client.get("/api/workspaces/workspace-id/sessions/session-id/messages")

    assert response.status_code == 200
    assert [(item["role"], item["content"]) for item in response.json()] == [
        ("user", "first"), ("user", "second"), ("assistant", "answer")
    ]


@pytest.mark.asyncio
async def test_session_messages_from_database(tmp_path):
    database = Database(tmp_path / "history.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await SessionRepository(db_session).create(Session(
                id="session", workspace_id="workspace", agent_id="agent", thread_id="thread",
                title="Conversation", created_at=now, updated_at=now,
            ))
            await RunRepository(db_session).create(Run(
                id="run", session_id="session", status=RunStatus.COMPLETED,
                user_message="Question", result="**Answer**", error=None, usage_total_tokens=1,
                created_at=now, updated_at=now,
            ))
            await db_session.commit()
            await AgentRunRepository(db_session).append_events(
                "run",
                [
                    ("model.started", {}),
                    ("model.stream.chunk", {"text": "Inspect the file."}),
                    ("model.completed", {"tool_calls": 1}),
                    ("tool.started", {"tool": "read_file"}),
                    ("tool.completed", {"tool": "read_file"}),
                    ("model.started", {}),
                    ("model.stream.chunk", {"text": "**Answer**"}),
                    ("model.completed", {"tool_calls": 0}),
                ],
            )

        with patch("codeharness.api.server.database", database):
            messages = await list_session_messages("workspace", "session")

        assert [(message.role, message.content) for message in messages] == [
            ("user", "Question"), ("assistant", "**Answer**")
        ]
        assert [step.model_dump() for step in messages[1].process_steps] == [
            {
                "id": "model-2",
                "kind": "model",
                "content": "Inspect the file.",
                "tool": None,
                "status": "completed",
            },
            {
                "id": "tool-4",
                "kind": "tool",
                "content": None,
                "tool": "read_file",
                "status": "completed",
            },
        ]
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_session_messages_preserve_cancelled_output_and_process(tmp_path):
    database = Database(tmp_path / "cancelled-history.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await SessionRepository(db_session).create(Session(
                id="session", workspace_id="workspace", agent_id="agent", thread_id="thread",
                title="Conversation", created_at=now, updated_at=now,
            ))
            await RunRepository(db_session).create(Run(
                id="partial", session_id="session", status=RunStatus.CANCELLED,
                user_message="Question", result="Partial answer", error="Cancelled by user",
                usage_total_tokens=None, created_at=now, updated_at=now,
            ))
            await RunRepository(db_session).create(Run(
                id="process-only", session_id="session", status=RunStatus.CANCELLED,
                user_message="Second question", result=None, error="Cancelled by user",
                usage_total_tokens=None, created_at=now + timedelta(seconds=1),
                updated_at=now + timedelta(seconds=1),
            ))
            await db_session.commit()
            await AgentRunRepository(db_session).append_events(
                "partial",
                [
                    ("model.started", {}),
                    ("model.stream.chunk", {"text": "Inspect the file."}),
                    ("model.completed", {"tool_calls": 1}),
                    ("tool.started", {"tool": "read_file"}),
                    ("tool.completed", {"tool": "read_file"}),
                    ("model.started", {}),
                    ("model.stream.chunk", {"text": "Partial answer"}),
                ],
            )
            await AgentRunRepository(db_session).append_events(
                "process-only",
                [
                    ("model.started", {}),
                    ("model.stream.chunk", {"text": "Checking files."}),
                    ("model.completed", {"tool_calls": 1}),
                    ("tool.started", {"tool": "list_files"}),
                ],
            )

        with patch("codeharness.api.server.database", database):
            messages = await list_session_messages("workspace", "session")

        assistants = [message for message in messages if message.role == "assistant"]
        assert [(message.content, message.cancelled) for message in assistants] == [
            ("Partial answer", True),
            ("", True),
        ]
        assert [step.model_dump() for step in assistants[0].process_steps] == [
            {
                "id": "model-2",
                "kind": "model",
                "content": "Inspect the file.",
                "tool": None,
                "status": "completed",
            },
            {
                "id": "tool-4",
                "kind": "tool",
                "content": None,
                "tool": "read_file",
                "status": "completed",
            },
        ]
        assert [step.model_dump() for step in assistants[1].process_steps] == [
            {
                "id": "model-2",
                "kind": "model",
                "content": "Checking files.",
                "tool": None,
                "status": "completed",
            },
            {
                "id": "tool-4",
                "kind": "tool",
                "content": None,
                "tool": "list_files",
                "status": "cancelled",
            },
        ]
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_search_sessions_across_active_workspaces(tmp_path):
    database = Database(tmp_path / "search.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            for workspace_id in ("first", "second", "archived"):
                await WorkspaceRepository(db_session).create(Workspace(
                    id=workspace_id, name=workspace_id, root_path=f"/tmp/{workspace_id}",
                    permission_mode=PermissionMode.READ_ONLY, created_at=now,
                    archived_at=now if workspace_id == "archived" else None,
                ))
                await SessionRepository(db_session).create(Session(
                    id=f"session-{workspace_id}", workspace_id=workspace_id, agent_id="agent",
                    thread_id=f"thread-{workspace_id}", title="100% example", created_at=now, updated_at=now,
                ))
                await RunRepository(db_session).create(Run(
                    id=f"run-{workspace_id}", session_id=f"session-{workspace_id}", status=RunStatus.COMPLETED,
                    user_message="unique user phrase", result="unique assistant phrase", error=None,
                    usage_total_tokens=1, created_at=now, updated_at=now,
                ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            matches = await search_sessions("100%")
            non_matches = await search_sessions("100_")
            message_matches = await search_sessions("assistant phrase")
            recent = await recent_sessions()

        assert {item.workspace_id for item in matches} == {"first", "second"}
        assert non_matches == []
        assert {item.workspace_id for item in message_matches} == {"first", "second"}
        assert {item.workspace_id for item in recent} == {"first", "second"}
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_rename_session_checks_workspace_and_persists(tmp_path):
    database = Database(tmp_path / "rename.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(id="ws", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now))
            await SessionRepository(db_session).create(Session(id="session", workspace_id="ws", agent_id="agent", thread_id="thread", title="Before", created_at=now, updated_at=now))
            await db_session.commit()
        with patch("codeharness.api.server.database", database):
            with pytest.raises(HTTPException) as error:
                await rename_session("other", "session", RenameSessionRequest(title="Wrong"))
            assert error.value.status_code == 404
            result = await rename_session("ws", "session", RenameSessionRequest(title="  After  "))
        assert result.title == "After"
        async with database.get_session() as db_session:
            assert (await SessionRepository(db_session).get("session")).title == "After"
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_archive_and_restore_session(tmp_path):
    database = Database(tmp_path / "archive.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(id="ws", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now))
            await SessionRepository(db_session).create(Session(id="session", workspace_id="ws", agent_id="agent", thread_id="thread", title="Conversation", created_at=now, updated_at=now))
            await db_session.commit()
        with patch("codeharness.api.server.database", database):
            with pytest.raises(HTTPException) as error:
                await set_session_archive("other", "session", ArchiveSessionRequest(archived=True))
            assert error.value.status_code == 404
            await set_session_archive("ws", "session", ArchiveSessionRequest(archived=True))
            assert [item.id for item in await archived_sessions()] == ["session"]
            assert await recent_sessions() == []
            await set_workspace_archive("ws", ArchiveWorkspaceRequest(archived=True))
            assert [item.id for item in await archived_sessions()] == ["session"]
            await set_workspace_archive("ws", ArchiveWorkspaceRequest(archived=False))
            await set_session_archive("ws", "session", ArchiveSessionRequest(archived=False))
            assert await archived_sessions() == []
            assert [item.id for item in await recent_sessions()] == ["session"]
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_archive_and_restore_workspace(tmp_path):
    database = Database(tmp_path / "workspace-archive.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="ws", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await SessionRepository(db_session).create(Session(
                id="session", workspace_id="ws", agent_id="agent", thread_id="thread",
                title="Conversation", created_at=now, updated_at=now,
            ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            with pytest.raises(HTTPException) as error:
                await set_workspace_archive("missing", ArchiveWorkspaceRequest(archived=True))
            assert error.value.status_code == 404

            await set_workspace_archive("ws", ArchiveWorkspaceRequest(archived=True))
            assert [item.id for item in await archived_workspaces()] == ["ws"]
            assert await recent_sessions() == []

            await set_workspace_archive("ws", ArchiveWorkspaceRequest(archived=False))
            assert await archived_workspaces() == []
            assert [item.id for item in await recent_sessions()] == ["session"]
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_recent_sessions_returns_all_active_records(tmp_path):
    database = Database(tmp_path / "all-sessions.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="ws", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            repo = SessionRepository(db_session)
            for index in range(105):
                await repo.create(Session(
                    id=f"session-{index}", workspace_id="ws", agent_id="agent",
                    thread_id=f"thread-{index}", title=f"Conversation {index}", created_at=now, updated_at=now,
                ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            sessions = await recent_sessions()

        assert len(sessions) == 105
    finally:
        await database.close()


def test_get_workspace(client):
    """Test getting workspace by ID."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()

        workspace = Workspace(
            id="test-id",
            name="Test",
            root_path="/tmp",
            permission_mode=PermissionMode.WORKSPACE_WRITE,
            created_at=datetime.now(),
        )
        mock_workspace_repo.get = AsyncMock(return_value=workspace)

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.get("/api/workspaces/test-id")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "test-id"


def test_get_workspace_not_found(client):
    """Test getting non-existent workspace."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=None)

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.get("/api/workspaces/nonexistent")

    assert response.status_code == 404


def test_create_run_reports_unconfigured_service(client):
    """An unconfigured service must not report a queued run."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()

        workspace = Workspace(
            id="workspace-id",
            name="Test",
            root_path="/tmp",
            permission_mode=PermissionMode.WORKSPACE_WRITE,
            created_at=datetime.now(),
        )
        mock_workspace_repo.get = AsyncMock(return_value=workspace)

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.post(
                "/api/workspaces/workspace-id/runs",
                json={
                    "user_message": "Test message",
                },
            )

    assert response.status_code == 503
    assert response.json()["detail"] == "请先在设置中添加并启用供应商和模型"


def test_create_run_workspace_not_found(client):
    """Test creating run for non-existent workspace."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=None)

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.post(
                "/api/workspaces/nonexistent/runs",
                json={"user_message": "Test"},
            )

    assert response.status_code == 404


def test_service_config_defaults():
    """Test service config defaults."""
    config = ServiceConfig()

    assert config.host == "127.0.0.1"
    assert config.port == 8888
    assert config.max_concurrent_runs == 1


@pytest.mark.asyncio
async def test_get_run_returns_correct_fields(tmp_path):
    """Test getting a run returns correct mapped fields."""
    database = Database(tmp_path / "get_run.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await SessionRepository(db_session).create(Session(
                id="session", workspace_id="workspace", agent_id="agent", thread_id="thread",
                title="Conversation", created_at=now, updated_at=now,
            ))
            await RunRepository(db_session).create(Run(
                id="run", session_id="session", status=RunStatus.COMPLETED,
                user_message="Question", result="Answer text", error=None, usage_total_tokens=100,
                created_at=now, updated_at=now,
            ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            client = TestClient(app)
            response = client.get("/api/workspaces/workspace/runs/run")

        assert response.status_code == 200
        data = response.json()
        assert data["run_id"] == "run"
        assert data["session_id"] == "session"
        assert data["workspace_id"] == "workspace"
        assert data["status"] == "COMPLETED"
        assert data["user_message"] == "Question"
        assert data["assistant_message"] == "Answer text"
        assert data["total_tokens"] == 100
        assert data["error"] is None
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_get_run_returns_404_for_other_workspace(tmp_path):
    """Test getting a run with different workspace returns 404."""
    database = Database(tmp_path / "get_run_other.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace-a", name="Test A", root_path="/tmp/a", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace-b", name="Test B", root_path="/tmp/b", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await SessionRepository(db_session).create(Session(
                id="session", workspace_id="workspace-a", agent_id="agent", thread_id="thread",
                title="Conversation", created_at=now, updated_at=now,
            ))
            await RunRepository(db_session).create(Run(
                id="run", session_id="session", status=RunStatus.COMPLETED,
                user_message="Question", result="Answer", error=None, usage_total_tokens=50,
                created_at=now, updated_at=now,
            ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            client = TestClient(app)
            # Try to access run from workspace-a using workspace-b
            response = client.get("/api/workspaces/workspace-b/runs/run")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_get_run_returns_404_for_missing_run(tmp_path):
    """Test getting non-existent run returns 404."""
    database = Database(tmp_path / "get_run_missing.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            client = TestClient(app)
            response = client.get("/api/workspaces/workspace/runs/nonexistent")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_get_run_handles_null_tokens(tmp_path):
    """Test getting a run with null tokens returns 0."""
    database = Database(tmp_path / "get_run_null.db")
    await database.initialize()
    now = datetime(2024, 1, 1)
    try:
        async with database.get_session() as db_session:
            await WorkspaceRepository(db_session).create(Workspace(
                id="workspace", name="Test", root_path="/tmp", permission_mode=PermissionMode.READ_ONLY, created_at=now,
            ))
            await SessionRepository(db_session).create(Session(
                id="session", workspace_id="workspace", agent_id="agent", thread_id="thread",
                title="Conversation", created_at=now, updated_at=now,
            ))
            await RunRepository(db_session).create(Run(
                id="run", session_id="session", status=RunStatus.RUNNING,
                user_message="Question", result=None, error=None, usage_total_tokens=None,
                created_at=now, updated_at=now,
            ))
            await db_session.commit()

        with patch("codeharness.api.server.database", database):
            client = TestClient(app)
            response = client.get("/api/workspaces/workspace/runs/run")

        assert response.status_code == 200
        data = response.json()
        assert data["total_tokens"] == 0
        assert data["assistant_message"] is None
    finally:
        await database.close()
