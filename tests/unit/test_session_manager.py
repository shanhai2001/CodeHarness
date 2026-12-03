"""Tests for session history management."""
import pytest
from datetime import datetime
from pathlib import Path

from codeharness.agent.session_manager import ContextWindowManager, SessionHistory
from codeharness.agent.model import ModelMessage
from codeharness.agent.langchain_utils import model_message_to_langchain
from codeharness.infrastructure.models import Run, RunStatus, Session, Workspace, PermissionMode
from codeharness.infrastructure.repositories import RunRepository, SessionRepository, WorkspaceRepository


@pytest.mark.asyncio
async def test_session_history_loads_past_runs(tmp_path: Path):
    """Test that SessionHistory loads past runs correctly."""
    from codeharness.infrastructure.database import Database

    # Setup database
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.initialize()

    try:
        async with db.get_session() as db_session:
            # Create workspace first
            workspace_repo = WorkspaceRepository(db_session)
            workspace = Workspace(
                id="test-workspace",
                name="Test",
                root_path=str(tmp_path),
                permission_mode=PermissionMode.READ_ONLY,
                created_at=datetime.now(),
            )
            await workspace_repo.create(workspace)

            # Create session
            session_repo = SessionRepository(db_session)
            session = Session(
                id="test-session",
                workspace_id="test-workspace",
                agent_id="test-agent",
                thread_id="test-thread",
                title="Test Session",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            )
            await session_repo.create(session)

            run_repo = RunRepository(db_session)

            # Create some past runs
            session_id = "test-session"

            run1 = Run(
                id="run1",
                session_id=session_id,
                status=RunStatus.COMPLETED,
                user_message="Hello",
                result="Hi! How can I help?",
                error=None,
                usage_total_tokens=10,
                created_at=datetime(2024, 1, 1, 10, 0, 0),
                updated_at=datetime(2024, 1, 1, 10, 0, 1),
            )
            await run_repo.create(run1)

            run2 = Run(
                id="run2",
                session_id=session_id,
                status=RunStatus.COMPLETED,
                user_message="What can you do?",
                result="I can help with coding tasks!",
                error=None,
                usage_total_tokens=15,
                created_at=datetime(2024, 1, 1, 10, 1, 0),
                updated_at=datetime(2024, 1, 1, 10, 1, 1),
            )
            await run_repo.create(run2)

            await db_session.commit()

            # Load history
            history = SessionHistory(session_id, run_repo)
            await history.load(limit=10)

            # Verify messages
            messages = history.get_messages()
            assert len(messages) == 4  # 2 user + 2 assistant

            # Verify order (oldest first)
            from codeharness.agent.langchain_utils import langchain_to_model_message

            msg0 = langchain_to_model_message(messages[0])
            assert msg0.role == "user"
            assert msg0.content == "Hello"

            msg1 = langchain_to_model_message(messages[1])
            assert msg1.role == "assistant"
            assert msg1.content == "Hi! How can I help?"

            msg2 = langchain_to_model_message(messages[2])
            assert msg2.role == "user"
            assert msg2.content == "What can you do?"

            msg3 = langchain_to_model_message(messages[3])
            assert msg3.role == "assistant"
            assert msg3.content == "I can help with coding tasks!"

            # Verify context summary
            summary = history.get_context_summary()
            assert summary["total_messages"] == 4
            assert summary["user_messages"] == 2
            assert summary["assistant_messages"] == 2
            assert summary["loaded"] is True

    finally:
        await db.close()


@pytest.mark.asyncio
async def test_session_history_handles_empty():
    """Test SessionHistory with no past runs."""
    from unittest.mock import AsyncMock

    run_repo = AsyncMock()
    run_repo.list_by_session = AsyncMock(return_value=[])

    history = SessionHistory("empty-session", run_repo)
    await history.load()

    messages = history.get_messages()
    assert len(messages) == 0

    summary = history.get_context_summary()
    assert summary["total_messages"] == 0


def test_context_window_manager_trims_messages():
    """Test ContextWindowManager trims messages correctly."""
    manager = ContextWindowManager(max_tokens=100)

    # Create messages that exceed limit
    messages = []
    for i in range(10):
        msg = ModelMessage(role="user", content="A" * 100)  # ~25 tokens each
        messages.append(model_message_to_langchain(msg))

    # Should trim to fit
    trimmed = manager.trim_messages(messages)

    # Should keep only recent messages
    assert len(trimmed) < len(messages)
    assert len(trimmed) >= 1  # At least one message

    # Verify token count is under limit
    assert not manager.should_trim(trimmed)


def test_context_window_manager_keeps_system_message():
    """Test that system message is always kept."""
    manager = ContextWindowManager(max_tokens=100)

    system_msg = ModelMessage(role="system", content="You are a helpful assistant.")
    system_lc = model_message_to_langchain(system_msg)

    # Create many user messages
    messages = []
    for i in range(10):
        msg = ModelMessage(role="user", content="A" * 100)
        messages.append(model_message_to_langchain(msg))

    # Trim with system message
    trimmed = manager.trim_messages(messages, system_message=system_lc)

    # System message should be first
    assert len(trimmed) >= 1
    from codeharness.agent.langchain_utils import langchain_to_model_message
    first_msg = langchain_to_model_message(trimmed[0])
    assert first_msg.role == "system"


def test_context_window_manager_should_trim():
    """Test should_trim detection."""
    manager = ContextWindowManager(max_tokens=100)

    # Small message list
    small_messages = [
        model_message_to_langchain(ModelMessage(role="user", content="Hi"))
    ]
    assert not manager.should_trim(small_messages)

    # Large message list
    large_messages = [
        model_message_to_langchain(ModelMessage(role="user", content="A" * 1000))
        for _ in range(10)
    ]
    assert manager.should_trim(large_messages)
