"""Tests for cancel run functionality."""
import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from codeharness.api.server import app
from codeharness.infrastructure.models import RunStatus


def test_cancel_running_request():
    """Test cancelling a running request."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_session.commit = AsyncMock()

        # Run is currently RUNNING
        mock_run = MagicMock(
            id="run-1",
            session_id="session-1",
            status=RunStatus.RUNNING,
        )

        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=mock_run)
        mock_run_repo.update_result = AsyncMock()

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
            response = client.post("/api/workspaces/workspace-1/runs/run-1/cancel")

            assert response.status_code == 200
            data = response.json()
            assert data["run_id"] == "run-1"
            assert data["status"] == "CANCELLED"

            # Verify update_result was called with CANCELLED status
            mock_run_repo.update_result.assert_called_once()
            call_kwargs = mock_run_repo.update_result.call_args.kwargs
            assert call_kwargs["run_id"] == "run-1"
            assert call_kwargs["status"] == RunStatus.CANCELLED
            assert call_kwargs["error"] == "Cancelled by user"


def test_cannot_cancel_completed_request():
    """Test that completed requests cannot be cancelled."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()

        # Run is already COMPLETED
        mock_run = MagicMock(
            id="run-1",
            session_id="session-1",
            status=RunStatus.COMPLETED,
        )

        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=mock_run)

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
            response = client.post("/api/workspaces/workspace-1/runs/run-1/cancel")

            # Should return 400 Bad Request
            assert response.status_code == 400
            assert "Cannot cancel" in response.json()["detail"]


def test_cancel_validates_workspace_ownership():
    """Test that cancel validates workspace ownership."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session_obj = MagicMock()

        mock_run = MagicMock(
            id="run-1",
            session_id="session-1",
            status=RunStatus.RUNNING,
        )

        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=mock_run)

        # Session belongs to different workspace
        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=MagicMock(
            id="session-1",
            workspace_id="workspace-2",
        ))

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session_obj)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.RunRepository", return_value=mock_run_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo):

            client = TestClient(app)
            response = client.post("/api/workspaces/workspace-1/runs/run-1/cancel")

            # Should return 404 to not leak information
            assert response.status_code == 404


def test_cancel_nonexistent_run():
    """Test cancelling a non-existent run."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()

        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=None)

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.RunRepository", return_value=mock_run_repo):
            client = TestClient(app)
            response = client.post("/api/workspaces/workspace-1/runs/nonexistent/cancel")

            assert response.status_code == 404


def test_cancel_waiting_user_request():
    """Test that WAITING_USER requests can be cancelled."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_session.commit = AsyncMock()

        mock_run = MagicMock(
            id="run-1",
            session_id="session-1",
            status=RunStatus.WAITING_USER,
        )

        mock_run_repo = MagicMock()
        mock_run_repo.get = AsyncMock(return_value=mock_run)
        mock_run_repo.update_result = AsyncMock()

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
            response = client.post("/api/workspaces/workspace-1/runs/run-1/cancel")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "CANCELLED"
