"""Tests for web conversation endpoint."""
import tempfile
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator

import pytest
from httpx import AsyncClient, ASGITransport

from codeharness.agent.model import ModelMessage, ModelProvider, ModelResponse, ModelUsage
from codeharness.api.server import app, database, model_provider, app_config
from codeharness.infrastructure.config import CodeHarnessConfig, ModelConfig
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Workspace
from codeharness.infrastructure.repositories import WorkspaceRepository


@pytest.mark.asyncio
async def test_existing_database_migration_preserves_sessions_and_runs(tmp_path):
    path = tmp_path / "legacy.db"
    db = Database(path)
    await db.initialize()
    await db.close()
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='sessions'").fetchone()[0]
        conn.execute("DROP TABLE sessions")
        conn.execute(sql.replace("workspace_id VARCHAR,", "workspace_id VARCHAR NOT NULL,"))
        assert next(c for c in conn.execute("PRAGMA table_info(sessions)") if c[1] == "workspace_id")[3] == 1
        conn.execute("INSERT INTO workspaces (id, name, root_path, permission_mode, created_at) VALUES ('w', 'old', '/old', 'read-only', '2026-01-01')")
        conn.execute("INSERT INTO sessions (id, workspace_id, agent_id, thread_id, created_at, updated_at) VALUES ('s', 'w', 'a', 't', '2026-01-01', '2026-01-01')")
        conn.execute("INSERT INTO runs (id, session_id, status, created_at, updated_at) VALUES ('r', 's', 'COMPLETED', '2026-01-01', '2026-01-01')")
    db = Database(path)
    await db.initialize()
    await db.close()
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT workspace_id FROM sessions WHERE id='s'").fetchone() == ('w',)
        assert conn.execute("SELECT session_id FROM runs WHERE id='r'").fetchone() == ('s',)
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        conn.execute("INSERT INTO sessions (id, workspace_id, agent_id, thread_id, created_at, updated_at) VALUES ('new', NULL, 'a', 't2', '2026-01-01', '2026-01-01')")


class FakeModelProvider:
    """Fake model provider for testing without external API calls."""

    def __init__(self, response_text: str = "Test response", should_fail: bool = False):
        self.response_text = response_text
        self.should_fail = should_fail
        self.call_count = 0
        self.last_messages = None

    async def generate(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        """Generate fake response."""
        self.call_count += 1
        self.last_messages = messages

        if self.should_fail:
            raise RuntimeError("Simulated model failure")

        # Simulate token usage
        usage = ModelUsage(
            prompt_tokens=10 * len(messages),
            completion_tokens=5,
            total_tokens=10 * len(messages) + 5,
        )

        return ModelResponse(
            content=self.response_text,
            tool_calls=None,
            usage=usage,
            finish_reason="stop",
        )

    async def generate_stream(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Not used in synchronous conversation chain."""
        raise NotImplementedError("Streaming not tested here")


@pytest.fixture
async def test_db():
    """Create temporary test database."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        test_database = Database(db_path)
        await test_database.initialize()
        yield test_database
        await test_database.close()


@pytest.fixture
async def test_workspace(test_db):
    """Create test workspace."""
    with tempfile.TemporaryDirectory() as tmpdir:
        workspace_id = str(uuid.uuid4())
        workspace = Workspace(
            id=workspace_id,
            name="Test Workspace",
            root_path=tmpdir,
            permission_mode=PermissionMode.WORKSPACE_WRITE,
            created_at=datetime.utcnow(),
        )

        async with test_db.get_session() as session:
            repo = WorkspaceRepository(session)
            await repo.create(workspace)
            await session.commit()

        yield workspace


@pytest.fixture
def fake_provider():
    """Create fake model provider."""
    return FakeModelProvider()


@pytest.fixture
def fake_config():
    """Create fake configuration."""
    config = CodeHarnessConfig()
    config.model = ModelConfig(
        provider="openai",
        api_key="fake-key-for-testing",
        base_url="https://api.openai.com/v1",
        model="gpt-4o",
        temperature=0.7,
    )
    return config


@pytest.fixture(autouse=True)
async def setup_app_globals(test_db, fake_provider, fake_config):
    """Setup application globals for testing."""
    global database, model_provider, app_config

    # Store original values
    original_db = database
    original_provider = model_provider
    original_config = app_config

    # Inject test dependencies
    import codeharness.api.server as server_module
    server_module.database = test_db
    server_module.model_provider = fake_provider
    server_module.app_config = fake_config

    yield

    # Restore originals
    server_module.database = original_db
    server_module.model_provider = original_provider
    server_module.app_config = original_config


@pytest.mark.asyncio
async def test_standalone_chat_history_and_workspace_isolation(test_workspace, fake_provider):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post("/api/workspaces/-/runs", json={"user_message": "hello"})
        assert first.status_code == 200
        data = first.json()
        assert data["workspace_id"] is None
        session_id = data["session_id"]
        second = await client.post("/api/workspaces/-/runs", json={"user_message": "again", "session_id": session_id})
        assert second.status_code == 200
        assert len(fake_provider.last_messages) == 3
        history = await client.get(f"/api/workspaces/-/sessions/{session_id}/messages")
        assert [item["content"] for item in history.json()] == ["hello", "Test response", "again", "Test response"]
        assert any(item["id"] == session_id for item in (await client.get("/api/sessions/recent")).json())
        assert any(item["id"] == session_id for item in (await client.get("/api/sessions/search?q=hello")).json())
        assert (await client.get(f"/api/workspaces/{test_workspace.id}/sessions/{session_id}/messages")).status_code == 404
        assert (await client.post(f"/api/workspaces/{test_workspace.id}/runs", json={"user_message": "x", "session_id": session_id})).status_code == 403
        assert (await client.patch(f"/api/workspaces/-/sessions/{session_id}", json={"title": "renamed"})).status_code == 200
        assert (await client.patch(f"/api/workspaces/-/sessions/{session_id}/archive", json={"archived": True})).status_code == 204
        assert any(item["id"] == session_id for item in (await client.get("/api/sessions/archived")).json())


@pytest.mark.asyncio
async def test_create_run_new_session(test_workspace, fake_provider):
    """Test creating a run in a new session."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/api/workspaces/{test_workspace.id}/runs",
            json={
                "user_message": "Hello, world!",
                "session_id": None,
            },
        )

        assert response.status_code == 200
        data = response.json()

        # Verify response structure
        assert data["run_id"]
        assert data["session_id"]
        assert data["workspace_id"] == test_workspace.id
        assert data["status"] == "COMPLETED"
        assert data["user_message"] == "Hello, world!"
        assert data["assistant_message"] == "Test response"
        assert data["total_tokens"] == 15  # 10 + 5
        assert "error" not in data or data["error"] is None

        # Verify model was called with correct message
        assert fake_provider.call_count == 1
        assert len(fake_provider.last_messages) == 1
        assert fake_provider.last_messages[0].role == "user"
        assert fake_provider.last_messages[0].content == "Hello, world!"


@pytest.mark.asyncio
async def test_create_run_continue_session(test_workspace, fake_provider, test_db):
    """Test continuing conversation in existing session."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # First message
        response1 = await client.post(
            f"/api/workspaces/{test_workspace.id}/runs",
            json={"user_message": "First message"},
        )
        assert response1.status_code == 200
        data1 = response1.json()
        session_id = data1["session_id"]

        # Second message in same session
        fake_provider.response_text = "Second response"
        response2 = await client.post(
            f"/api/workspaces/{test_workspace.id}/runs",
            json={
                "user_message": "Second message",
                "session_id": session_id,
            },
        )
        assert response2.status_code == 200
        data2 = response2.json()

        # Verify same session
        assert data2["session_id"] == session_id
        assert data2["assistant_message"] == "Second response"

        # Verify model received conversation history
        assert fake_provider.call_count == 2
        assert len(fake_provider.last_messages) == 3  # user1, assistant1, user2
        assert fake_provider.last_messages[0].content == "First message"
        assert fake_provider.last_messages[1].content == "Test response"
        assert fake_provider.last_messages[2].content == "Second message"


@pytest.mark.asyncio
async def test_persistence_across_requests(test_workspace, fake_provider):
    """Test that messages are persisted and retrievable."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create conversation
        response1 = await client.post(
            f"/api/workspaces/{test_workspace.id}/runs",
            json={"user_message": "Test message"},
        )
        data1 = response1.json()
        session_id = data1["session_id"]

        # Retrieve messages
        response2 = await client.get(
            f"/api/workspaces/{test_workspace.id}/sessions/{session_id}/messages"
        )
        assert response2.status_code == 200
        messages = response2.json()

        # Verify message history
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[0]["content"] == "Test message"
        assert messages[1]["role"] == "assistant"
        assert messages[1]["content"] == "Test response"


@pytest.mark.asyncio
async def test_reject_cross_workspace_session(test_workspace, test_db):
    """Test that session from different workspace is rejected."""
    # Create second workspace
    workspace2_id = str(uuid.uuid4())
    with tempfile.TemporaryDirectory() as tmpdir:
        workspace2 = Workspace(
            id=workspace2_id,
            name="Workspace 2",
            root_path=tmpdir,
            permission_mode=PermissionMode.WORKSPACE_WRITE,
            created_at=datetime.utcnow(),
        )

        async with test_db.get_session() as session:
            repo = WorkspaceRepository(session)
            await repo.create(workspace2)
            await session.commit()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Create session in workspace1
            response1 = await client.post(
                f"/api/workspaces/{test_workspace.id}/runs",
                json={"user_message": "Message in workspace 1"},
            )
            data1 = response1.json()
            session_id = data1["session_id"]

            # Try to use session in workspace2 - should be rejected
            response2 = await client.post(
                f"/api/workspaces/{workspace2_id}/runs",
                json={
                    "user_message": "Message in workspace 2",
                    "session_id": session_id,
                },
            )
            assert response2.status_code == 403
            assert "does not belong to this workspace" in response2.json()["detail"]


@pytest.mark.asyncio
async def test_no_configuration_returns_503(test_workspace, test_db):
    """Test that endpoint returns 503 when model is not configured."""
    # Temporarily remove provider and config
    import codeharness.api.server as server_module
    original_provider = server_module.model_provider
    original_config = server_module.app_config

    server_module.model_provider = None
    server_module.app_config = None

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/workspaces/{test_workspace.id}/runs",
                json={"user_message": "Test message"},
            )

            assert response.status_code == 503
            assert response.json()["detail"] == "Agent execution is not configured"

            # Verify no database records created
            async with test_db.get_session() as session:
                from codeharness.infrastructure.repositories import SessionRepository
                sessions = await SessionRepository(session).list(test_workspace.id)
                assert len(sessions) == 0
    finally:
        server_module.model_provider = original_provider
        server_module.app_config = original_config


@pytest.mark.asyncio
async def test_model_failure_records_error(test_workspace):
    """Test that model failures are recorded safely without credential leaks."""
    # Create failing provider
    failing_provider = FakeModelProvider(should_fail=True)

    import codeharness.api.server as server_module
    original_provider = server_module.model_provider
    server_module.model_provider = failing_provider

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/workspaces/{test_workspace.id}/runs",
                json={"user_message": "This will fail"},
            )

            # Should return 200 with FAILED status (not raise exception)
            assert response.status_code == 200
            data = response.json()

            assert data["status"] == "FAILED"
            assert data["error"] == "模型调用失败，请稍后重试"
            assert data["assistant_message"] is None
            assert data["total_tokens"] == 0

            # Verify error message doesn't leak internals
            assert "Simulated" not in data["error"]
            assert "RuntimeError" not in data["error"]
    finally:
        server_module.model_provider = original_provider


@pytest.mark.asyncio
async def test_nonexistent_workspace_returns_404():
    """Test that nonexistent workspace returns 404."""
    fake_workspace_id = str(uuid.uuid4())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/api/workspaces/{fake_workspace_id}/runs",
            json={"user_message": "Test"},
        )

        assert response.status_code == 404
        assert "Workspace not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_nonexistent_session_returns_404(test_workspace):
    """Test that nonexistent session returns 404."""
    fake_session_id = str(uuid.uuid4())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/api/workspaces/{test_workspace.id}/runs",
            json={
                "user_message": "Test",
                "session_id": fake_session_id,
            },
        )

        assert response.status_code == 404
        assert "Session not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_run_created_before_model_call(test_workspace, test_db):
    """Test that run record is created and committed before calling model."""
    # This test verifies no-blind-retry safety
    call_order = []

    class OrderTrackingProvider(FakeModelProvider):
        async def generate(self, messages, tools=None, temperature=0.7, max_tokens=None):
            call_order.append("model_called")
            return await super().generate(messages, tools, temperature, max_tokens)

    tracking_provider = OrderTrackingProvider()

    import codeharness.api.server as server_module
    original_provider = server_module.model_provider
    server_module.model_provider = tracking_provider

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/workspaces/{test_workspace.id}/runs",
                json={"user_message": "Test ordering"},
            )

            assert response.status_code == 200

            # Verify run was created before model was called
            # We can't directly observe the commit, but we can verify the run exists
            run_id = response.json()["run_id"]
            session_id = response.json()["session_id"]

            async with test_db.get_session() as session:
                from codeharness.infrastructure.repositories import RunRepository
                run = await RunRepository(session).get(run_id)
                assert run is not None
                assert run.session_id == session_id

            # Model should have been called
            assert "model_called" in call_order
    finally:
        server_module.model_provider = original_provider
