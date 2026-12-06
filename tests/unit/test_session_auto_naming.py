"""Tests for session auto-naming."""
import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from codeharness.api.server import app


def test_new_session_auto_named_from_message():
    """Test that new session is automatically named from first message."""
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

        # Track created session
        created_sessions = []

        async def create_session(session):
            created_sessions.append(session)

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=None)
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
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "帮我写一个 Python 函数计算斐波那契数列"},
            )

            assert response.status_code == 200

            # Verify session was created with auto-generated title
            assert len(created_sessions) == 1
            session = created_sessions[0]
            assert session.title == "帮我写一个 Python 函数计算斐波那契数列"


def test_new_session_title_truncated_at_50_chars():
    """Test that long messages are truncated to 50 chars."""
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

        created_sessions = []

        async def create_session(session):
            created_sessions.append(session)

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=None)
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

            # Send very long message
            long_message = "a" * 100
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": long_message},
            )

            assert response.status_code == 200

            # Verify title is truncated to 50 chars + "..."
            session = created_sessions[0]
            assert len(session.title) == 53  # 50 + "..."
            assert session.title == "a" * 50 + "..."


def test_new_session_title_first_line_only():
    """Test that multi-line messages use only first line for title."""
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

        created_sessions = []

        async def create_session(session):
            created_sessions.append(session)

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=None)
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

            # Send multi-line message
            multiline_message = "First line title\nSecond line details\nThird line more"
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": multiline_message},
            )

            assert response.status_code == 200

            # Verify only first line is used
            session = created_sessions[0]
            assert session.title == "First line title"


def test_existing_session_keeps_original_title():
    """Test that existing session title is not changed."""
    with patch("codeharness.api.server.database") as mock_db, \
         patch("codeharness.api.server.model_provider") as mock_provider, \
         patch("codeharness.api.server.app_config"):

        mock_session_obj = MagicMock()
        mock_session_obj.commit = AsyncMock()
        mock_session_obj.flush = AsyncMock()

        mock_workspace_repo = MagicMock()
        mock_workspace_repo.get = AsyncMock(return_value=MagicMock(
            id="workspace-1",
            name="Test",
            root_path="/tmp/test",
        ))

        # Existing session with original title
        existing_session = MagicMock(
            id="session-1",
            workspace_id="workspace-1",
            title="Original Title",
        )

        mock_session_repo = MagicMock()
        mock_session_repo.get = AsyncMock(return_value=existing_session)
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
        mock_db.get_session.return_value.__aenter__ = AsyncMock(return_value=mock_session_obj)
        mock_db.get_session.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("codeharness.api.server.WorkspaceRepository", return_value=mock_workspace_repo), \
             patch("codeharness.api.server.SessionRepository", return_value=mock_session_repo), \
             patch("codeharness.api.server.RunRepository", return_value=mock_run_repo):

            client = TestClient(app)
            response = client.post(
                "/api/workspaces/workspace-1/runs",
                json={"user_message": "New different message", "session_id": "session-1"},
            )

            assert response.status_code == 200

            # Verify create was not called (session already exists)
            mock_session_repo.create.assert_not_called()

            # Title should remain "Original Title"
            assert existing_session.title == "Original Title"
