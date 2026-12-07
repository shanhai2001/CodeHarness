"""End-to-end tests for session switching and request handling."""
import pytest
import asyncio
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from codeharness.api.server import app
from codeharness.infrastructure.models import RunStatus, Session


@pytest.fixture
def mock_provider_with_delay():
    """Mock provider that simulates slow response."""
    provider = MagicMock()

    async def slow_generate(*args, **kwargs):
        await asyncio.sleep(0.5)  # Simulate processing time
        return MagicMock(content="Response", usage=MagicMock(total_tokens=10))

    provider.generate = slow_generate
    return provider


def test_concurrent_requests_to_different_sessions(tmp_path):
    """Test that concurrent requests to different sessions are handled correctly."""
    with patch("codeharness.api.server.database") as mock_db, \
         patch("codeharness.api.server.model_provider") as mock_provider, \
         patch("codeharness.api.server.app_config"):

        mock_session = MagicMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()

        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=MagicMock(
            id="workspace-1",
            name="Test",
            root_path=str(tmp_path),
        ))

        # Two different sessions
        session1 = MagicMock(id="session-1", workspace_id="workspace-1")
        session2 = MagicMock(id="session-2", workspace_id="workspace-1")

        mock_session_repo = MagicMock()

        # Return different sessions based on call order
        call_count = [0]
        async def get_session(session_id):
            if session_id == "session-1":
                return session1
            elif session_id == "session-2":
                return session2
            return None

        mock_session_repo.get = get_session
        mock_session_repo.create = AsyncMock()
        mock_session_repo.update_timestamp = AsyncMock()

        mock_run_repo = MagicMock()
        mock_run_repo.create = AsyncMock()
        mock_run_repo.list_by_session = AsyncMock(return_value=[])
        mock_run_repo.update_result = AsyncMock()

        mock_provider.generate = AsyncMock(return_value=MagicMock(
            content="Response",
            usage=MagicMock(total_tokens=10)
        ))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo), \
             patch("codeharness.api.server.RunRepository", return_value=mock_run_repo):

            client = TestClient(app)

            # Send requests to different sessions
            response1 = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "Message 1", "session_id": "session-1"},
            )

            response2 = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "Message 2", "session_id": "session-2"},
            )

            # Both should succeed
            assert response1.status_code == 200
            assert response2.status_code == 200

            data1 = response1.json()
            data2 = response2.json()

            # Verify they went to different sessions
            assert data1["session_id"] == "session-1"
            assert data2["session_id"] == "session-2"
            assert data1["run_id"] != data2["run_id"]


def test_query_run_from_different_session(tmp_path):
    """Test that run status can be queried even after switching sessions."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()

        # Run belongs to session-1
        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=MagicMock(
            id="run-1",
            session_id="session-1",
            status=RunStatus.COMPLETED,
            user_message="Test",
            result="Response",
            usage_total_tokens=10,
            error=None,
            created_at=datetime.now(),
        ))

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=MagicMock(
            id="session-1",
            workspace_id="workspace-1",
        ))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.RunRepository", return_value=mock_run_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo):

            client = TestClient(app)

            # Query run status (simulating user switched to different session but checking old run)
            response = client.get("/api/workspaces/workspace-1/runs/run-1")

            assert response.status_code == 200
            data = response.json()
            assert data["run_id"] == "run-1"
            assert data["session_id"] == "session-1"
            assert data["status"] == "COMPLETED"


def test_new_session_creation_does_not_affect_existing():
    """Test that creating new session doesn't interfere with existing sessions."""
    with patch("codeharness.api.server.database") as mock_db, \
         patch("codeharness.api.server.model_provider") as mock_provider, \
         patch("codeharness.api.server.app_config"):

        mock_session = MagicMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()

        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=MagicMock(
            id="workspace-1",
            name="Test",
            root_path="/tmp/test",
        ))

        # Track created sessions
        created_sessions = []

        async def create_session(session):
            created_sessions.append(session)

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=None)  # No existing session
        mock_session_repo.create = create_session
        mock_session_repo.update_timestamp = AsyncMock()

        mock_run_repo = MagicMock()
        mock_run_repo.create = AsyncMock()
        mock_run_repo.list_by_session = AsyncMock(return_value=[])
        mock_run_repo.update_result = AsyncMock()

        mock_provider.generate = AsyncMock(return_value=MagicMock(
            content="Response",
            usage=MagicMock(total_tokens=10)
        ))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo), \
             patch("codeharness.api.server.RunRepository", return_value=mock_run_repo):

            client = TestClient(app)

            # Create two new sessions by sending messages without session_id
            response1 = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "First message"},
            )

            response2 = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "Second message"},
            )

            assert response1.status_code == 200
            assert response2.status_code == 200

            # Two different sessions should be created
            assert len(created_sessions) == 2
            assert created_sessions[0].id != created_sessions[1].id


def test_session_messages_isolated_by_session(tmp_path):
    """Test that messages are correctly isolated by session."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session_obj = MagicMock()

        # Session 1 runs
        run1 = MagicMock(
            id="run-1",
            user_message="Message 1",
            result="Response 1",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        # Session 2 runs
        run2 = MagicMock(
            id="run-2",
            user_message="Message 2",
            result="Response 2",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        async def get_session(session_id):
            if session_id == "session-1":
                return MagicMock(id="session-1", workspace_id="workspace-1")
            elif session_id == "session-2":
                return MagicMock(id="session-2", workspace_id="workspace-1")
            return None

        async def list_by_session(session_id):
            if session_id == "session-1":
                return [run1]
            elif session_id == "session-2":
                return [run2]
            return []

        mock_session_repo = MagicMock()
        mock_session_repo.get = get_session

        mock_run_repo = MagicMock()
        mock_run_repo.list_by_session = list_by_session

        mock_agent_run_repo = MagicMock()
        mock_agent_run_repo.events_for_runs = AsyncMock(return_value={})

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session_obj)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo), \
             patch("codeharness.api.server.RunRepository", return_value=mock_run_repo), \
             patch("codeharness.api.server.AgentRunRepository", return_value=mock_agent_run_repo):

            client = TestClient(app)

            # Get messages from session 1
            response1 = client.get("/api/workspaces/workspace-1/sessions/session-1/messages")
            assert response1.status_code == 200
            messages1 = response1.json()

            # Get messages from session 2
            response2 = client.get("/api/workspaces/workspace-1/sessions/session-2/messages")
            assert response2.status_code == 200
            messages2 = response2.json()

            # Verify isolation
            assert len(messages1) == 2  # user + assistant
            assert len(messages2) == 2  # user + assistant
            assert messages1[0]["content"] == "Message 1"
            assert messages2[0]["content"] == "Message 2"
