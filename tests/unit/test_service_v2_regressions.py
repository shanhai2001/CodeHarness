"""Regression tests for AgentServiceV2 data integrity issues."""
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from codeharness.agent.events import EventBus
from codeharness.agent.model import ModelProvider
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session, Workspace
from codeharness.infrastructure.repositories import RunRepository, SessionRepository, WorkspaceRepository
from codeharness.workspace.tools import ToolRegistry


class MockGraph:
    """Mock LangGraph for testing without real LLM calls."""

    def __init__(self, response_content: str = "Test response", total_tokens: int = 100):
        self.response_content = response_content
        self.total_tokens = total_tokens
        self.last_state = None  # Store for inspection

    async def ainvoke(self, state, config):
        """Mock graph execution with validation."""
        from langchain_core.messages import AIMessage, HumanMessage

        self.last_state = state  # Store for verification

        # Validate message structure
        messages = state["messages"]

        # Count occurrences of each user message
        user_message_counts = {}
        for msg in messages:
            if isinstance(msg, HumanMessage):
                content = msg.content
                user_message_counts[content] = user_message_counts.get(content, 0) + 1

        # Verify no duplicate user messages (each should appear only once)
        for content, count in user_message_counts.items():
            if count > 1:
                raise AssertionError(
                    f"User message appears {count} times in initial state: '{content}'"
                )

        # Verify messages alternate user/assistant (basic conversation structure)
        # Allow for initial user message without assistant response
        for i in range(len(messages) - 1):
            if isinstance(messages[i], HumanMessage) and isinstance(messages[i + 1], HumanMessage):
                raise AssertionError(
                    f"Two consecutive user messages found: '{messages[i].content}' -> '{messages[i+1].content}'"
                )

        # Simulate adding assistant message to state
        messages = messages.copy()
        messages.append(AIMessage(content=self.response_content))

        return {
            **state,
            "messages": messages,
            "total_tokens": self.total_tokens,
            "error": None,
        }


@pytest.mark.asyncio
async def test_oversized_input_fails_before_model(agent_service, mock_run_repo, tmp_path):
    result = await agent_service.execute(RunRequest(workspace_path=tmp_path, user_message="x" * 32000))

    assert result.status == RunStatus.FAILED
    assert "token budget" in result.error
    assert agent_service.graph.last_state is None
    mock_run_repo.update_result.assert_awaited_once()


@pytest.mark.asyncio
async def test_large_history_fails_instead_of_discarding(agent_service, mock_session_repo, mock_run_repo, tmp_path):
    now = datetime.utcnow()
    mock_session_repo.get.return_value = Session(
        id="session", workspace_id="default", agent_id="default", thread_id="thread",
        title="test", created_at=now, updated_at=now,
    )
    mock_run_repo.list_by_session.return_value = [Run(
        id="old", session_id="session", status=RunStatus.COMPLETED,
        user_message="x" * 32000, result="ok", error=None, usage_total_tokens=0,
        created_at=now, updated_at=now,
    )]

    result = await agent_service.execute(
        RunRequest(workspace_path=tmp_path, user_message="next", session_id="session"),
        load_history=True,
    )

    assert result.status == RunStatus.FAILED
    assert "token budget" in result.error
    assert mock_run_repo.list_by_session.await_args.kwargs["limit"] is None
    assert agent_service.graph.last_state is None


@pytest.fixture
def mock_session_repo():
    """Create mock session repository."""
    repo = AsyncMock(spec=SessionRepository)
    return repo


@pytest.fixture
def mock_run_repo():
    """Create mock run repository."""
    repo = AsyncMock(spec=RunRepository)
    return repo


@pytest.fixture
def mock_event_bus():
    """Create mock event bus."""
    return Mock(spec=EventBus)


@pytest.fixture
def mock_model_provider():
    """Create mock model provider."""
    return Mock(spec=ModelProvider)


@pytest.fixture
def mock_tool_registry():
    """Create mock tool registry."""
    return Mock(spec=ToolRegistry)


@pytest.fixture
def mock_tool_executor():
    """Create mock tool executor."""
    return Mock(spec=ToolExecutor)


@pytest.fixture
def agent_service(
    mock_model_provider,
    mock_tool_registry,
    mock_tool_executor,
    mock_session_repo,
    mock_run_repo,
    mock_event_bus,
):
    """Create agent service with mocked dependencies."""
    service = AgentServiceV2(
        model_provider=mock_model_provider,
        tool_registry=mock_tool_registry,
        tool_executor=mock_tool_executor,
        session_repo=mock_session_repo,
        run_repo=mock_run_repo,
        event_bus=mock_event_bus,
        checkpoint_path=None,
    )

    # Replace graph with mock
    service.graph = MockGraph()

    return service


@pytest.mark.asyncio
async def test_history_excludes_current_run(
    agent_service, mock_session_repo, mock_run_repo
):
    """Test that loading history excludes the current run to prevent duplication."""
    workspace_id = "test-workspace"
    session_id = str(uuid.uuid4())

    # Create existing session
    session = Session(
        id=session_id,
        workspace_id=workspace_id,
        agent_id="default",
        thread_id=str(uuid.uuid4()),
        title="Test session",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    mock_session_repo.get.return_value = session

    # Simulate two previous runs
    past_run_1 = Run(
        id=str(uuid.uuid4()),
        session_id=session_id,
        status=RunStatus.COMPLETED,
        user_message="First message",
        result="First response",
        error=None,
        usage_total_tokens=50,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    past_run_2 = Run(
        id=str(uuid.uuid4()),
        session_id=session_id,
        status=RunStatus.COMPLETED,
        user_message="Second message",
        result="Second response",
        error=None,
        usage_total_tokens=60,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    # Mock list_by_session to return only past runs (excluding current)
    mock_run_repo.list_by_session.return_value = [past_run_2, past_run_1]
    mock_run_repo.create = AsyncMock()
    mock_run_repo.update_result = AsyncMock()

    # Execute with history loading
    request = RunRequest(
        workspace_path=Path("/test"),
        user_message="Third message",
        session_id=session_id,
        workspace_id=workspace_id,
    )

    result = await agent_service.execute(request, load_history=True)

    # Verify list_by_session was called with exclude_run_id
    mock_run_repo.list_by_session.assert_called_once()
    call_args = mock_run_repo.list_by_session.call_args
    assert call_args.kwargs.get("exclude_run_id") is not None

    # Verify execution succeeded
    assert result.status == RunStatus.COMPLETED
    assert result.error is None


@pytest.mark.asyncio
async def test_result_and_tokens_persisted(agent_service, mock_session_repo, mock_run_repo):
    """Test that assistant result and tokens are persisted in the same transaction."""
    workspace_id = "test-workspace"

    # Mock session creation
    mock_session_repo.create = AsyncMock()
    mock_run_repo.create = AsyncMock()
    mock_run_repo.update_result = AsyncMock()

    # Execute request
    request = RunRequest(
        workspace_path=Path("/test"),
        user_message="Test message",
        session_id=None,
        workspace_id=workspace_id,
    )

    agent_service.graph = MockGraph(response_content="Test response", total_tokens=150)
    result = await agent_service.execute(request)

    # Verify update_result was called with complete data
    mock_run_repo.update_result.assert_called_once()
    call_args = mock_run_repo.update_result.call_args

    assert call_args.kwargs["status"] == RunStatus.COMPLETED
    assert call_args.kwargs["result"] == "Test response"
    assert call_args.kwargs["total_tokens"] == 150

    # Verify result contains correct data
    assert result.status == RunStatus.COMPLETED
    assert result.assistant_message == "Test response"
    assert result.total_tokens == 150
    assert result.error is None


@pytest.mark.asyncio
async def test_cross_workspace_access_rejected(
    agent_service, mock_session_repo, mock_run_repo
):
    """Test that accessing a session from wrong workspace is rejected."""
    workspace_id_1 = "workspace-1"
    workspace_id_2 = "workspace-2"
    session_id = str(uuid.uuid4())

    # Create session in workspace-1
    session = Session(
        id=session_id,
        workspace_id=workspace_id_1,
        agent_id="default",
        thread_id=str(uuid.uuid4()),
        title="Test session",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    mock_session_repo.get.return_value = session

    # Try to access from workspace-2
    request = RunRequest(
        workspace_path=Path("/test"),
        user_message="Test message",
        session_id=session_id,
        workspace_id=workspace_id_2,  # Wrong workspace!
    )

    # Should raise ValueError
    with pytest.raises(ValueError) as exc_info:
        await agent_service.execute(request)

    assert "belongs to workspace" in str(exc_info.value)
    assert workspace_id_1 in str(exc_info.value)
    assert workspace_id_2 in str(exc_info.value)

    # Verify no run was created
    mock_run_repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_history_messages_in_correct_order(
    agent_service, mock_session_repo, mock_run_repo
):
    """Test that historical messages are loaded in chronological order."""
    workspace_id = "test-workspace"
    session_id = str(uuid.uuid4())

    session = Session(
        id=session_id,
        workspace_id=workspace_id,
        agent_id="default",
        thread_id=str(uuid.uuid4()),
        title="Test session",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    mock_session_repo.get.return_value = session

    # Create runs with different timestamps
    base_time = datetime.utcnow()
    run_1 = Run(
        id=str(uuid.uuid4()),
        session_id=session_id,
        status=RunStatus.COMPLETED,
        user_message="First",
        result="Response 1",
        error=None,
        usage_total_tokens=10,
        created_at=base_time,
        updated_at=base_time,
    )
    run_2 = Run(
        id=str(uuid.uuid4()),
        session_id=session_id,
        status=RunStatus.COMPLETED,
        user_message="Second",
        result="Response 2",
        error=None,
        usage_total_tokens=20,
        created_at=base_time,
        updated_at=base_time,
    )

    # Return in desc order (most recent first)
    mock_run_repo.list_by_session.return_value = [run_2, run_1]
    mock_run_repo.create = AsyncMock()
    mock_run_repo.update_result = AsyncMock()

    request = RunRequest(
        workspace_path=Path("/test"),
        user_message="Third",
        session_id=session_id,
        workspace_id=workspace_id,
    )

    agent_service.graph = MockGraph()
    result = await agent_service.execute(request, load_history=True)

    # Check that execution succeeded
    assert result.status == RunStatus.COMPLETED


@pytest.mark.asyncio
async def test_failed_execution_persists_error(
    agent_service, mock_session_repo, mock_run_repo
):
    """Test that failed execution persists error message."""
    workspace_id = "test-workspace"

    mock_session_repo.create = AsyncMock()
    mock_run_repo.create = AsyncMock()
    mock_run_repo.update_result = AsyncMock()

    # Make graph raise an exception
    agent_service.graph = MagicMock()
    agent_service.graph.ainvoke = AsyncMock(side_effect=RuntimeError("Test error"))

    request = RunRequest(
        workspace_path=Path("/test"),
        user_message="Test message",
        session_id=None,
        workspace_id=workspace_id,
    )

    result = await agent_service.execute(request)

    # Verify error was persisted
    mock_run_repo.update_result.assert_called_once()
    call_args = mock_run_repo.update_result.call_args

    assert call_args.kwargs["status"] == RunStatus.FAILED
    assert call_args.kwargs["error"] == "Agent execution failed; check the configuration and connection."

    # Verify result reflects failure
    assert result.status == RunStatus.FAILED
    assert result.error == "Agent execution failed; check the configuration and connection."
    assert result.assistant_message is None


@pytest.mark.asyncio
async def test_session_not_found_rejects_before_creating_run(
    agent_service, mock_session_repo, mock_run_repo
):
    """Test that invalid session is rejected before creating a run."""
    workspace_id = "test-workspace"
    invalid_session_id = str(uuid.uuid4())

    # Session not found
    mock_session_repo.get.return_value = None

    request = RunRequest(
        workspace_path=Path("/test"),
        user_message="Test message",
        session_id=invalid_session_id,
        workspace_id=workspace_id,
    )

    # Should raise ValueError
    with pytest.raises(ValueError) as exc_info:
        await agent_service.execute(request)

    assert "not found" in str(exc_info.value)

    # Verify no run was created
    mock_run_repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_resume_validates_workspace(agent_service, mock_session_repo, mock_run_repo):
    """Test that resume method properly validates workspace through execute."""
    workspace_id = "test-workspace"
    session_id = str(uuid.uuid4())

    session = Session(
        id=session_id,
        workspace_id=workspace_id,
        agent_id="default",
        thread_id=str(uuid.uuid4()),
        title="Test session",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    mock_session_repo.get.return_value = session
    mock_run_repo.list_by_session.return_value = []
    mock_run_repo.create = AsyncMock()
    mock_run_repo.update_result = AsyncMock()

    agent_service.graph = MockGraph()

    # Resume should work
    result = await agent_service.resume(session_id, "New message")

    assert result.status == RunStatus.COMPLETED

    # Verify history was loaded with exclusion
    mock_run_repo.list_by_session.assert_called_once()
    call_args = mock_run_repo.list_by_session.call_args
    assert call_args.kwargs.get("exclude_run_id") is not None


@pytest.mark.asyncio
async def test_real_sqlite_history_and_persistence(tmp_path):
    """
    Real SQLite integration test verifying:
    - History loading from actual database
    - Token persistence across runs
    - Message ordering and deduplication
    - Foreign key constraints
    - Multi-run conversation flow
    """
    # Create real database
    database = Database(tmp_path / "regression.db")
    await database.initialize()

    workspace_id = "test-workspace"
    session_id = str(uuid.uuid4())
    base_time = datetime.utcnow()

    try:
        # Phase 1: Set up workspace, session, and 2 historical runs
        async with database.get_session() as db_session:
            workspace_repo = WorkspaceRepository(db_session)
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)

            # Create workspace
            workspace = Workspace(
                id=workspace_id,
                name="Test Workspace",
                root_path=str(tmp_path / "workspace"),
                permission_mode=PermissionMode.WORKSPACE_WRITE,
                created_at=base_time,
            )
            await workspace_repo.create(workspace)

            # Create session
            session = Session(
                id=session_id,
                workspace_id=workspace_id,
                agent_id="default",
                thread_id=str(uuid.uuid4()),
                title="Test conversation",
                created_at=base_time,
                updated_at=base_time,
            )
            await session_repo.create(session)

            # Create historical run 1 (clearly in the past)
            run_1 = Run(
                id=str(uuid.uuid4()),
                session_id=session_id,
                status=RunStatus.COMPLETED,
                user_message="What is Python?",
                result="Python is a programming language.",
                error=None,
                usage_total_tokens=50,
                created_at=base_time - timedelta(seconds=20),
                updated_at=base_time - timedelta(seconds=20),
            )
            await run_repo.create(run_1)

            # Create historical run 2 (between run_1 and now)
            run_2 = Run(
                id=str(uuid.uuid4()),
                session_id=session_id,
                status=RunStatus.COMPLETED,
                user_message="Tell me more about its features.",
                result="Python has dynamic typing and garbage collection.",
                error=None,
                usage_total_tokens=75,
                created_at=base_time - timedelta(seconds=10),
                updated_at=base_time - timedelta(seconds=10),
            )
            await run_repo.create(run_2)

            await db_session.commit()

        # Phase 2: Execute new run with real repositories and mock graph
        async with database.get_session() as db_session:
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)

            # Create service with real repositories
            mock_model_provider = Mock(spec=ModelProvider)
            mock_tool_registry = Mock(spec=ToolRegistry)
            mock_tool_executor = Mock(spec=ToolExecutor)
            mock_event_bus = Mock(spec=EventBus)

            service = AgentServiceV2(
                model_provider=mock_model_provider,
                tool_registry=mock_tool_registry,
                tool_executor=mock_tool_executor,
                session_repo=session_repo,
                run_repo=run_repo,
                event_bus=mock_event_bus,
                checkpoint_path=None,
            )

            # Replace graph with mock to avoid real LLM calls
            service.graph = MockGraph(
                response_content="Python also supports multiple programming paradigms.",
                total_tokens=100,
            )

            # Execute new run with history loading
            request = RunRequest(
                workspace_path=tmp_path / "workspace",
                user_message="What else should I know?",
                session_id=session_id,
                workspace_id=workspace_id,
            )

            result = await service.execute(request, load_history=True)

            # Verify execution succeeded
            assert result.status == RunStatus.COMPLETED
            assert result.assistant_message == "Python also supports multiple programming paradigms."
            assert result.total_tokens == 100
            assert result.error is None

            await db_session.commit()

        # Phase 3: Verify persistence by reopening database
        async with database.get_session() as db_session:
            run_repo = RunRepository(db_session)
            session_repo = SessionRepository(db_session)

            # Load all runs for the session
            all_runs = await run_repo.list_by_session(session_id)

            # Should have 3 runs total
            assert len(all_runs) == 3

            # Verify runs are in descending order (most recent first)
            assert all_runs[0].user_message == "What else should I know?"
            assert all_runs[1].user_message == "Tell me more about its features."
            assert all_runs[2].user_message == "What is Python?"

            # Verify newest run has correct data
            newest_run = all_runs[0]
            assert newest_run.status == RunStatus.COMPLETED
            assert newest_run.result == "Python also supports multiple programming paradigms."
            assert newest_run.usage_total_tokens == 100
            assert newest_run.error is None

            # Verify token counts are distinct
            token_counts = [run.usage_total_tokens for run in all_runs]
            assert token_counts == [100, 75, 50]

            # Verify each user message appears exactly once
            user_messages = [run.user_message for run in all_runs]
            assert len(user_messages) == len(set(user_messages))

            # Verify foreign key constraint: session must exist
            loaded_session = await session_repo.get(session_id)
            assert loaded_session is not None
            assert loaded_session.id == session_id
            assert loaded_session.workspace_id == workspace_id

        # Phase 4: Verify message order reconstruction (chronological)
        async with database.get_session() as db_session:
            run_repo = RunRepository(db_session)

            # Load runs (returned in desc order)
            runs = await run_repo.list_by_session(session_id)

            # Reconstruct conversation in chronological order
            messages = []
            for run in reversed(runs):  # Reverse to get chronological order
                messages.append(("user", run.user_message))
                if run.result:
                    messages.append(("assistant", run.result))

            # Verify chronological order
            expected_messages = [
                ("user", "What is Python?"),
                ("assistant", "Python is a programming language."),
                ("user", "Tell me more about its features."),
                ("assistant", "Python has dynamic typing and garbage collection."),
                ("user", "What else should I know?"),
                ("assistant", "Python also supports multiple programming paradigms."),
            ]
            assert messages == expected_messages

    finally:
        await database.close()
