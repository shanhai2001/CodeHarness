"""Tests for FastAPI server."""
import pytest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from codeharness.api.server import app, ServiceConfig
from codeharness.infrastructure.models import PermissionMode, Workspace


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


def test_create_workspace(client):
    """Test creating workspace."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()
        mock_workspace_repo.create = AsyncMock()

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.post(
                "/api/workspaces",
                json={
                    "name": "Test Workspace",
                    "root_path": "/tmp/test",
                    "permission_mode": "workspace-write",
                },
            )

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Test Workspace"
    assert data["root_path"] == "/tmp/test"
    assert "id" in data


def test_create_workspace_invalid_permission(client):
    """Test creating workspace with invalid permission."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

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
        mock_workspace_repo.list_all = AsyncMock(return_value=[workspace])

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.get("/api/workspaces")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == "test-id"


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
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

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
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.get("/api/workspaces/nonexistent")

    assert response.status_code == 404


def test_create_run(client):
    """Test creating run."""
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
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo):
            response = client.post(
                "/api/workspaces/workspace-id/runs",
                json={
                    "user_message": "Test message",
                },
            )

    assert response.status_code == 200
    data = response.json()
    assert data["user_message"] == "Test message"
    assert data["status"] == "queued"
    assert "run_id" in data


def test_create_run_workspace_not_found(client):
    """Test creating run for non-existent workspace."""
    with patch("codeharness.api.server.database") as mock_db:
        mock_session = MagicMock()
        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=None)

        mock_db.get_session = MagicMock()
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.get_session.return_value.__aexit__ = AsyncMock()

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
    assert config.port == 8080
    assert config.max_concurrent_runs == 1
