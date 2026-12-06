"""Tests for request recovery and state handling."""
import pytest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from codeharness.api.server import app
from codeharness.infrastructure.models import RunStatus


@pytest.fixture
def mock_provider():
    """Mock model provider."""
    provider = MagicMock()
    provider.generate = AsyncMock()
    return provider


def test_run_created_before_model_call(tmp_path):
    """Test that run is persisted before calling model (prevents blind retry)."""
    with patch("codeharness.api.server.database") as mock_db, \
         patch("codeharness.api.server.model_provider") as mock_provider, \
         patch("codeharness.api.server.app_config") as mock_config:

        # Setup mocks
        mock_session = MagicMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()

        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=MagicMock(
            id="workspace-1",
            name="Test",
            root_path=str(tmp_path),
        ))

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=None)
        mock_session_repo.create = AsyncMock()
        mock_session_repo.update_timestamp = AsyncMock()

        mock_run_repo = MagicMock()
        mock_run_repo.create = AsyncMock()
        mock_run_repo.list_by_session = AsyncMock(return_value=[])
        mock_run_repo.update_result = AsyncMock()

        # Track call order
        call_order = []

        async def track_create(*args, **kwargs):
            call_order.append('run_created')

        async def track_commit(*args, **kwargs):
            call_order.append('committed')

        async def track_generate(*args, **kwargs):
            call_order.append('model_called')
            return MagicMock(content="Response", usage=MagicMock(total_tokens=10))

        mock_run_repo.create.side_effect = track_create
        mock_session.commit.side_effect = track_commit
        mock_provider.generate.side_effect = track_generate

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo), \
             patch("codeharness.api.server.RunRepository", return_value=mock_run_repo):

            client = TestClient(app)
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "Test"},
            )

            assert response.status_code == 200

            # Verify order: run created -> committed (before model) -> model called
            # The key is that run is created and committed BEFORE model is called
            assert call_order[:3] == ['run_created', 'committed', 'model_called']
            # After model call, there's another commit for the result
            assert len(call_order) == 4 and call_order[3] == 'committed'


def test_get_run_by_id(tmp_path):
    """Test retrieving run status by ID."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()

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
            response = client.get("/api/workspaces/workspace-1/runs/run-1")

            assert response.status_code == 200
            data = response.json()
            assert data["run_id"] == "run-1"
            assert data["status"] == "COMPLETED"
            assert data["assistant_message"] == "Response"


def test_get_run_validates_workspace_ownership():
    """Test that get_run validates workspace ownership."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()

        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=MagicMock(
            id="run-1",
            session_id="session-1",
        ))

        mock_session_repo = MagicMock()
        # Session belongs to different workspace
        mock_session_repo.get = AsyncMock(return_value=MagicMock(
            id="session-1",
            workspace_id="workspace-2",
        ))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.RunRepository", return_value=mock_run_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo):

            client = TestClient(app)
            response = client.get("/api/workspaces/workspace-1/runs/run-1")

            # Should return 404 because run doesn't belong to workspace-1
            assert response.status_code == 404


def test_model_failure_returns_structured_error(tmp_path):
    """Test that model failure returns structured error, not exception."""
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

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=None)
        mock_session_repo.create = AsyncMock()

        mock_run_repo = MagicMock()
        mock_run_repo.create = AsyncMock()
        mock_run_repo.list_by_session = AsyncMock(return_value=[])
        mock_run_repo.update_result = AsyncMock()

        # Model call fails
        mock_provider.generate = AsyncMock(side_effect=Exception("API Error"))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo), \
             patch("codeharness.api.server.RunRepository", return_value=mock_run_repo):

            client = TestClient(app)
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "Test"},
            )

            # Should return 200 with FAILED status, not 500
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "FAILED"
            assert data["error"] == "模型调用失败，请稍后重试"

            # Verify run was marked as failed in database
            mock_run_repo.update_result.assert_called()
            call_kwargs = mock_run_repo.update_result.call_args.kwargs
            assert call_kwargs["status"] == RunStatus.FAILED


def test_session_validation_for_existing_session(tmp_path):
    """Test that existing session must belong to workspace."""
    with patch("codeharness.api.server.database") as mock_db, \
         patch("codeharness.api.server.model_provider"), \
         patch("codeharness.api.server.app_config"):

        mock_session = MagicMock()

        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=MagicMock(
            id="workspace-1",
            name="Test",
            root_path=str(tmp_path),
        ))

        mock_session_repo = MagicMock()
        # Session exists but belongs to different workspace
        mock_session_repo.get = AsyncMock(return_value=MagicMock(
            id="session-1",
            workspace_id="workspace-2",
        ))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo):

            client = TestClient(app)
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "Test", "session_id": "session-1"},
            )

            # Should return 403 Forbidden
            assert response.status_code == 403
            assert "does not belong" in response.json()["detail"]
