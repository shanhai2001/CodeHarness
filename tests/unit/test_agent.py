"""Tests for agent service and tool executor."""
import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage
from codeharness.agent.service import AgentService, RunRequest
from codeharness.agent.tool_executor import AuthzDecision, ToolExecutor, ToolExecutionStateUnknown
from codeharness.infrastructure.models import PermissionMode, RunStatus, ToolExecutionStatus, Workspace
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.workspace.builtin_tools import ReadFileTool, create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolCall, ToolRegistry, ToolResult


@pytest.fixture
def tool_registry(tmp_path: Path):
    """Create tool registry with built-in tools."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    fs = FileSystem(workspace)

    # Create a test file
    (workspace / "test.txt").write_text("Hello World")

    registry = ToolRegistry()
    for tool in create_builtin_tools(fs):
        registry.register(tool)
    return registry


@pytest.fixture
def tool_executor(tool_registry: ToolRegistry):
    """Create tool executor."""
    return ToolExecutor(tool_registry)


@pytest.fixture
def event_bus():
    """Create event bus."""
    return EventBus()


def test_tool_executor_authorize_known_tool(tool_executor: ToolExecutor):
    """Test authorization for known tool."""
    tool_call = ToolCall(id="call_1", name="read_file", arguments={"path": "test.txt"})

    decision = tool_executor.authorize(tool_call, "workspace_1")

    assert decision.action == "allow"


def test_tool_executor_authorize_unknown_tool(tool_executor: ToolExecutor):
    """Test authorization rejects unknown tool."""
    tool_call = ToolCall(id="call_1", name="unknown_tool", arguments={})

    decision = tool_executor.authorize(tool_call, "workspace_1")

    assert decision.action == "deny"
    assert "Unknown tool" in decision.reason


@pytest.mark.asyncio
async def test_tool_executor_execute_success(tool_executor: ToolExecutor):
    """Test executing a tool successfully."""
    tool_call = ToolCall(
        id="call_1",
        name="read_file",
        arguments={"path": "test.txt", "offset": 0, "limit": 200},
    )

    result = await tool_executor.execute(
        tool_call, workspace_id="ws_1", context={"run_id": "run_1"}
    )

    assert result.status == "success"
    assert "Hello World" in result.content["content"]


@pytest.mark.asyncio
async def test_tool_executor_execute_unknown_tool(tool_executor: ToolExecutor):
    """Test executing unknown tool returns error."""
    tool_call = ToolCall(id="call_1", name="unknown_tool", arguments={})

    result = await tool_executor.execute(
        tool_call, workspace_id="ws_1", context={"run_id": "run_1"}
    )

    assert result.status == "error"
    assert "Unknown tool" in result.error


@pytest.mark.asyncio
async def test_tool_executor_denies_write_by_default(tool_executor: ToolExecutor, tmp_path: Path):
    tool_call = ToolCall(id="call_write", name="write_file", arguments={"path": "denied.txt", "content": "data", "expected_hash": None})
    result = await tool_executor.execute(tool_call, workspace_id="ws_1", context={"run_id": "run_1"})
    assert result.status == "error"
    assert "read-only" in result.error
    assert not (tmp_path / "workspace" / "denied.txt").exists()


@pytest.mark.asyncio
async def test_tool_executor_allows_explicit_workspace_write(tool_registry: ToolRegistry, tmp_path: Path):
    executor = ToolExecutor(tool_registry, permission_mode=PermissionMode.WORKSPACE_WRITE)
    tool_call = ToolCall(id="call_write", name="write_file", arguments={"path": "allowed.txt", "content": "data", "expected_hash": None})
    result = await executor.execute(tool_call, workspace_id="ws_1", context={"run_id": "run_1"})
    assert result.status == "success"
    assert (tmp_path / "workspace" / "allowed.txt").read_text() == "data"


@pytest.mark.asyncio
async def test_durable_write_stops_if_result_cannot_be_recorded(tool_registry, tmp_path):
    from codeharness.infrastructure.repositories.durable_tool_execution import ClaimOutcome, ClaimResult
    repository = AsyncMock()
    repository.try_claim.return_value = ClaimOutcome(result=ClaimResult.CLAIMED, execution=Mock(id="e"))
    repository.record_completion.return_value = False
    executor = ToolExecutor(tool_registry, durable_tool_execution_repo=repository, permission_mode=PermissionMode.WORKSPACE_WRITE)
    call = ToolCall(id="w", name="write_file", arguments={"path": "written.txt", "content": "data", "expected_hash": None})
    with pytest.raises(ToolExecutionStateUnknown, match="状态未知"):
        await executor.execute(call, "ws", {"run_id": "run"})
    assert (tmp_path / "workspace" / "written.txt").read_text() == "data"
    repository.record_completion.assert_awaited_once()


@pytest.mark.asyncio
async def test_durable_unknown_tool_state_stops_agent(tool_registry):
    from codeharness.infrastructure.repositories.durable_tool_execution import ClaimOutcome, ClaimResult
    repository = AsyncMock()
    repository.try_claim.return_value = ClaimOutcome(result=ClaimResult.STATE_UNKNOWN)
    executor = ToolExecutor(tool_registry, durable_tool_execution_repo=repository)
    with pytest.raises(ToolExecutionStateUnknown, match="状态未知"):
        await executor.execute(ToolCall(id="r", name="read_file", arguments={"path": "test.txt"}), "ws", {"run_id": "run"})
    repository.record_completion.assert_not_awaited()


@pytest.mark.asyncio
async def test_tool_executor_denies_unclassified_registered_tool(tool_registry: ToolRegistry):
    tool = Mock()
    tool.name = "external_tool"
    tool_registry.register(tool)
    executor = ToolExecutor(tool_registry, permission_mode=PermissionMode.TRUSTED)
    result = await executor.execute(ToolCall(id="external", name="external_tool", arguments={}), "ws_1", {})
    assert result.status == "error"
    tool.execute.assert_not_called()


@pytest.mark.asyncio
async def test_tool_executor_rejects_invalid_arguments_before_write(tool_registry: ToolRegistry, tmp_path: Path):
    executor = ToolExecutor(tool_registry, permission_mode=PermissionMode.WORKSPACE_WRITE)
    tool_call = ToolCall(id="invalid", name="write_file", arguments={"path": "invalid.txt", "content": 123})
    result = await executor.execute(tool_call, workspace_id="ws_1", context={"run_id": "run_1"})
    assert result.status == "error"
    assert "Invalid tool arguments" in result.error
    assert not (tmp_path / "workspace" / "invalid.txt").exists()


@pytest.mark.asyncio
async def test_tool_executor_records_tool_error_as_failed(tool_registry: ToolRegistry):
    repository = AsyncMock()
    repository.get.return_value = None  # Explicitly set to None
    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)
    call = ToolCall(id="missing", name="read_file", arguments={"path": "missing.txt"})
    result = await executor.execute(call, "ws_1", {"run_id": "run_1"})
    assert result.status == "error"
    assert repository.complete.await_args.args[1] == ToolExecutionStatus.FAILED
    assert repository.complete.await_args.args[3] == result.error


def test_event_bus_publish_and_subscribe(event_bus: EventBus):
    """Test publishing and subscribing to events."""
    received_events = []

    def handler(event: Event):
        received_events.append(event)

    event_bus.subscribe(EventType.RUN_STARTED, handler)

    event = Event(
        type=EventType.RUN_STARTED,
        timestamp=datetime.utcnow(),
        data={"run_id": "run_1"},
    )
    event_bus.publish(event)

    assert len(received_events) == 1
    assert received_events[0].type == EventType.RUN_STARTED


def test_event_bus_multiple_subscribers(event_bus: EventBus):
    """Test multiple subscribers receive events."""
    count1 = []
    count2 = []

    event_bus.subscribe(EventType.RUN_STARTED, lambda e: count1.append(e))
    event_bus.subscribe(EventType.RUN_STARTED, lambda e: count2.append(e))

    event = Event(
        type=EventType.RUN_STARTED,
        timestamp=datetime.utcnow(),
        data={},
    )
    event_bus.publish(event)

    assert len(count1) == 1
    assert len(count2) == 1


def test_event_bus_handler_error_does_not_break(event_bus: EventBus):
    """Test handler errors don't break event bus."""
    received = []

    def bad_handler(event):
        raise ValueError("Handler error")

    def good_handler(event):
        received.append(event)

    event_bus.subscribe(EventType.RUN_STARTED, bad_handler)
    event_bus.subscribe(EventType.RUN_STARTED, good_handler)

    event = Event(type=EventType.RUN_STARTED, timestamp=datetime.utcnow(), data={})
    event_bus.publish(event)

    # Good handler should still receive event
    assert len(received) == 1


@pytest.mark.asyncio
async def test_agent_service_simple_execution(tmp_path: Path):
    """Test simple agent execution without tool calls."""
    # Setup
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    # Mock repositories
    session_repo = AsyncMock(spec=SessionRepository)
    session_repo.get.return_value = None
    session_repo.create = AsyncMock()

    run_repo = AsyncMock(spec=RunRepository)
    run_repo.create = AsyncMock()
    run_repo.update_status = AsyncMock()

    # Mock model provider
    model_provider = AsyncMock()
    model_provider.generate = AsyncMock(
        return_value=ModelResponse(
            content="Hello! I'm an AI assistant.",
            tool_calls=None,
            usage=ModelUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            finish_reason="stop",
        )
    )

    # Create service
    fs = FileSystem(workspace)
    tool_registry = ToolRegistry()
    for tool in create_builtin_tools(fs):
        tool_registry.register(tool)

    tool_executor = ToolExecutor(tool_registry)
    event_bus = EventBus()

    service = AgentService(
        model_provider=model_provider,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        session_repo=session_repo,
        run_repo=run_repo,
        event_bus=event_bus,
    )

    # Execute
    request = RunRequest(
        workspace_path=workspace,
        user_message="Hello",
    )

    result = await service.execute(request)

    # Verify
    assert result.status == RunStatus.COMPLETED
    assert result.assistant_message == "Hello! I'm an AI assistant."
    assert result.error is None

    # Verify repositories called
    session_repo.create.assert_called_once()
    run_repo.create.assert_called_once()
    run_repo.update_status.assert_called_once()


@pytest.mark.asyncio
async def test_tool_executor_replay_reuses_succeeded_result(tool_registry: ToolRegistry):
    """Test replay reuses result from SUCCEEDED execution."""
    repository = AsyncMock()
    # Mock existing successful execution
    from codeharness.infrastructure.models import ToolExecution
    import json

    # Compute correct hash for validated arguments
    tool_call = ToolCall(id="call_replay", name="read_file", arguments={"path": "test.txt"})
    tool = tool_registry.get("read_file")
    from codeharness.agent.tool_parser import validate_tool_arguments
    from codeharness.workspace.tools import ToolDefinition
    validated_args = validate_tool_arguments(
        ToolDefinition(name=tool.name, description=tool.description, parameters=tool.parameters),
        tool_call.arguments
    )
    expected_hash = hashlib.sha256(json.dumps(validated_args, sort_keys=True).encode()).hexdigest()

    existing_exec = ToolExecution(
        id="exec_some_uuid",
        run_id="run_1",
        tool_call_id="call_replay",
        tool_name="read_file",
        arguments_hash=f"sha256:{expected_hash}",
        status=ToolExecutionStatus.SUCCEEDED,
        result=json.dumps({"content": "cached content", "line_count": 1}),
        error=None,
        created_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
    )
    repository.get.return_value = existing_exec

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_1"})

    assert result.status == "success"
    assert result.content["content"] == "cached content"
    # Should not create new execution
    repository.prepare.assert_not_called()


@pytest.mark.asyncio
async def test_tool_executor_replay_reuses_failed_result(tool_registry: ToolRegistry):
    """Test replay reuses error from FAILED execution."""
    repository = AsyncMock()
    from codeharness.infrastructure.models import ToolExecution
    import json

    # Compute correct hash for validated arguments
    tool_call = ToolCall(id="call_fail", name="read_file", arguments={"path": "missing.txt"})
    tool = tool_registry.get("read_file")
    from codeharness.agent.tool_parser import validate_tool_arguments
    from codeharness.workspace.tools import ToolDefinition
    validated_args = validate_tool_arguments(
        ToolDefinition(name=tool.name, description=tool.description, parameters=tool.parameters),
        tool_call.arguments
    )
    expected_hash = hashlib.sha256(json.dumps(validated_args, sort_keys=True).encode()).hexdigest()

    existing_exec = ToolExecution(
        id="exec_some_uuid2",
        run_id="run_2",
        tool_call_id="call_fail",
        tool_name="read_file",
        arguments_hash=f"sha256:{expected_hash}",
        status=ToolExecutionStatus.FAILED,
        result=None,
        error="File not found: missing.txt",
        created_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
    )
    repository.get.return_value = existing_exec

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_2"})

    assert result.status == "error"
    assert result.error == "File not found: missing.txt"
    repository.prepare.assert_not_called()


@pytest.mark.asyncio
async def test_tool_executor_replay_rejects_name_conflict(tool_registry: ToolRegistry):
    """Test replay rejects same call_id with different tool name."""
    repository = AsyncMock()
    from codeharness.infrastructure.models import ToolExecution
    existing_exec = ToolExecution(
        id="exec_call_conflict",
        run_id="run_3",
        tool_call_id="call_conflict",
        tool_name="read_file",
        arguments_hash="sha256:def456",
        status=ToolExecutionStatus.SUCCEEDED,
        result="{}",
        error=None,
        created_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
    )
    repository.get.return_value = existing_exec

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)
    # Same call_id but different tool name
    tool_call = ToolCall(id="call_conflict", name="list_files", arguments={"path": "."})

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_3"})

    assert result.status == "error"
    assert "identity conflict" in result.error
    assert "read_file" in result.error
    assert "list_files" in result.error
    repository.prepare.assert_not_called()


@pytest.mark.asyncio
async def test_tool_executor_replay_rejects_arguments_conflict(tool_registry: ToolRegistry):
    """Test replay rejects same call_id with different arguments."""
    repository = AsyncMock()
    from codeharness.infrastructure.models import ToolExecution
    existing_exec = ToolExecution(
        id="exec_call_args",
        run_id="run_4",
        tool_call_id="call_args",
        tool_name="read_file",
        arguments_hash="sha256:original_hash",
        status=ToolExecutionStatus.SUCCEEDED,
        result="{}",
        error=None,
        created_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
    )
    repository.get.return_value = existing_exec

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)
    # Same call_id but different arguments (different hash)
    tool_call = ToolCall(id="call_args", name="read_file", arguments={"path": "different.txt"})

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_4"})

    assert result.status == "error"
    assert "identity conflict" in result.error
    assert "different arguments" in result.error
    repository.prepare.assert_not_called()


@pytest.mark.asyncio
async def test_tool_executor_replay_rejects_non_terminal_state(tool_registry: ToolRegistry):
    """Test replay rejects execution in non-terminal state (RUNNING)."""
    repository = AsyncMock()
    from codeharness.infrastructure.models import ToolExecution
    import json

    # Compute correct hash for validated arguments
    tool_call = ToolCall(id="call_running", name="read_file", arguments={"path": "test.txt"})
    tool = tool_registry.get("read_file")
    from codeharness.agent.tool_parser import validate_tool_arguments
    from codeharness.workspace.tools import ToolDefinition
    validated_args = validate_tool_arguments(
        ToolDefinition(name=tool.name, description=tool.description, parameters=tool.parameters),
        tool_call.arguments
    )
    expected_hash = hashlib.sha256(json.dumps(validated_args, sort_keys=True).encode()).hexdigest()

    existing_exec = ToolExecution(
        id="exec_some_uuid3",
        run_id="run_5",
        tool_call_id="call_running",
        tool_name="read_file",
        arguments_hash=f"sha256:{expected_hash}",
        status=ToolExecutionStatus.RUNNING,
        result=None,
        error=None,
        created_at=datetime.utcnow(),
        completed_at=None,
    )
    repository.get.return_value = existing_exec

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_5"})

    assert result.status == "error"
    assert "non-terminal state" in result.error
    assert "RUNNING" in result.error
    repository.prepare.assert_not_called()


@pytest.mark.asyncio
async def test_tool_executor_replay_rejects_prepared_state(tool_registry: ToolRegistry):
    """Test replay rejects execution in PREPARED state."""
    repository = AsyncMock()
    from codeharness.infrastructure.models import ToolExecution
    import json

    # Compute correct hash for validated arguments
    tool_call = ToolCall(id="call_prep", name="read_file", arguments={"path": "test.txt"})
    tool = tool_registry.get("read_file")
    from codeharness.agent.tool_parser import validate_tool_arguments
    from codeharness.workspace.tools import ToolDefinition
    validated_args = validate_tool_arguments(
        ToolDefinition(name=tool.name, description=tool.description, parameters=tool.parameters),
        tool_call.arguments
    )
    expected_hash = hashlib.sha256(json.dumps(validated_args, sort_keys=True).encode()).hexdigest()

    existing_exec = ToolExecution(
        id="exec_some_uuid4",
        run_id="run_6",
        tool_call_id="call_prep",
        tool_name="read_file",
        arguments_hash=f"sha256:{expected_hash}",
        status=ToolExecutionStatus.PREPARED,
        result=None,
        error=None,
        created_at=datetime.utcnow(),
        completed_at=None,
    )
    repository.get.return_value = existing_exec

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_6"})

    assert result.status == "error"
    assert "non-terminal state" in result.error
    assert "PREPARED" in result.error


@pytest.mark.asyncio
async def test_tool_executor_replay_allows_different_call_id(tool_registry: ToolRegistry):
    """Test different call_id allows new execution even with same arguments."""
    repository = AsyncMock()
    repository.get.return_value = None  # No existing execution for this call_id

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)
    # Different call_id, same arguments as some previous call
    tool_call = ToolCall(id="call_new", name="read_file", arguments={"path": "test.txt"})

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_1"})

    # Should execute normally
    assert result.status == "success"
    repository.prepare.assert_called_once()
    repository.mark_running.assert_called_once()
    repository.complete.assert_called_once()


@pytest.mark.asyncio
async def test_tool_executor_replay_allows_different_run_id(tool_registry: ToolRegistry):
    """Test different run_id allows new execution with same call_id."""
    repository = AsyncMock()
    repository.get.return_value = None  # No existing execution for this (run_id, call_id)

    executor = ToolExecutor(tool_registry, tool_execution_repo=repository)
    # Same call_id but different run
    tool_call = ToolCall(id="call_1", name="read_file", arguments={"path": "test.txt"})

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_different"})

    # Should execute normally
    assert result.status == "success"
    repository.get.assert_called_once_with("run_different", "call_1")
    repository.prepare.assert_called_once()


@pytest.mark.asyncio
async def test_tool_executor_no_repository_executes_normally(tool_registry: ToolRegistry):
    """Test execution without repository (testing mode) works normally."""
    # No repository provided
    executor = ToolExecutor(tool_registry, tool_execution_repo=None)
    tool_call = ToolCall(id="call_test", name="read_file", arguments={"path": "test.txt"})

    result = await executor.execute(tool_call, "ws_1", {"run_id": "run_1"})

    # Should execute without any replay checking
    assert result.status == "success"
    assert "Hello World" in result.content["content"]


@pytest.mark.asyncio
async def test_tool_executor_replay_with_real_sqlite(tmp_path: Path):
    """Integration test: real SQLite repository with tool replay scenarios."""
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
    from codeharness.infrastructure.tables import Base, WorkspaceTable, SessionTable, RunTable, ToolExecutionTable
    from codeharness.infrastructure.repositories.tool_execution import ToolExecutionRepository
    import json

    # Setup real SQLite database with async support
    db_path = tmp_path / "test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with AsyncSessionLocal() as db:
        # Create workspace, session, and runs with valid foreign keys
        now = datetime.utcnow()
        workspace = WorkspaceTable(
            id="ws_test",
            name="Test Workspace",
            root_path=str(tmp_path / "workspace"),
            permission_mode=PermissionMode.READ_ONLY.value,
            created_at=now,
            archived_at=None
        )
        db.add(workspace)
        await db.commit()

        session = SessionTable(
            id="session_test",
            workspace_id="ws_test",
            agent_id="agent_test",
            thread_id="thread_test",
            title="Test Session",
            created_at=now,
            updated_at=now,
            archived_at=None
        )
        db.add(session)
        await db.commit()

        run1 = RunTable(
            id="run_1",
            session_id="session_test",
            status=RunStatus.RUNNING.value,
            user_message="test",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=now,
            updated_at=now
        )
        run2 = RunTable(
            id="run_2",
            session_id="session_test",
            status=RunStatus.RUNNING.value,
            user_message="test",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=now,
            updated_at=now
        )
        db.add(run1)
        db.add(run2)
        await db.commit()

        # Create repository and tool registry
        repo = ToolExecutionRepository(db)
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        (workspace_path / "test.txt").write_text("content")

        fs = FileSystem(workspace_path)
        registry = ToolRegistry()
        for tool in create_builtin_tools(fs):
            registry.register(tool)

        executor = ToolExecutor(registry, tool_execution_repo=repo)

        # Scenario 1: Different runs with same call_id should not collide
        call1 = ToolCall(id="call_shared", name="read_file", arguments={"path": "test.txt"})
        result1 = await executor.execute(call1, "ws_test", {"run_id": "run_1"})
        assert result1.status == "success"

        # Same call_id in different run should execute independently
        result2 = await executor.execute(call1, "ws_test", {"run_id": "run_2"})
        assert result2.status == "success"

        # Scenario 2: Same identity replay reuses result
        result1_replay = await executor.execute(call1, "ws_test", {"run_id": "run_1"})
        assert result1_replay.status == "success"
        assert result1_replay.content == result1.content

        # Scenario 3: Corrupted JSON in database causes fail-closed behavior
        # Create corrupted execution directly in database
        call_corrupted = ToolCall(id="call_corrupted", name="read_file", arguments={"path": "test.txt"})

        # Compute actual hash
        tool = registry.get("read_file")
        from codeharness.agent.tool_parser import validate_tool_arguments
        from codeharness.workspace.tools import ToolDefinition
        validated_args = validate_tool_arguments(
            ToolDefinition(name=tool.name, description=tool.description, parameters=tool.parameters),
            call_corrupted.arguments
        )
        actual_hash = hashlib.sha256(json.dumps(validated_args, sort_keys=True).encode()).hexdigest()

        corrupted_exec_table = ToolExecutionTable(
            id=f"exec_corrupted_{uuid.uuid4().hex}",
            run_id="run_1",
            tool_call_id="call_corrupted",
            tool_name="read_file",
            arguments_hash=f"sha256:{actual_hash}",
            status=ToolExecutionStatus.SUCCEEDED.value,
            result="{invalid json}",  # Corrupted JSON
            error=None,
            created_at=datetime.utcnow(),
            completed_at=datetime.utcnow()
        )
        db.add(corrupted_exec_table)
        await db.commit()

        # This should fail when trying to decode corrupted JSON (fail closed)
        result_corrupted = await executor.execute(call_corrupted, "ws_test", {"run_id": "run_1"})
        assert result_corrupted.status == "error"
        assert "corrupted" in result_corrupted.error.lower()

    await engine.dispose()



@pytest.mark.asyncio
async def test_agent_service_with_tool_call(tmp_path: Path):
    """Test agent execution with tool call."""
    # Setup
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "test.txt").write_text("Test content")

    # Mock repositories
    session_repo = AsyncMock(spec=SessionRepository)
    session_repo.get.return_value = None
    session_repo.create = AsyncMock()

    run_repo = AsyncMock(spec=RunRepository)
    run_repo.create = AsyncMock()
    run_repo.update_status = AsyncMock()

    # Mock model provider with tool call
    model_provider = AsyncMock()
    model_provider.generate = AsyncMock(
        return_value=ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": '{"path": "test.txt"}',
                    },
                }
            ],
            usage=ModelUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            finish_reason="tool_calls",
        )
    )

    # Create service
    fs = FileSystem(workspace)
    tool_registry = ToolRegistry()
    for tool in create_builtin_tools(fs):
        tool_registry.register(tool)

    tool_executor = ToolExecutor(tool_registry)
    event_bus = EventBus()

    # Track events
    events = []
    for event_type in EventType:
        event_bus.subscribe(event_type, lambda e: events.append(e))

    service = AgentService(
        model_provider=model_provider,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        session_repo=session_repo,
        run_repo=run_repo,
        event_bus=event_bus,
    )

    # Execute
    request = RunRequest(workspace_path=workspace, user_message="Read test.txt")
    result = await service.execute(request)

    # Verify
    assert result.status == RunStatus.COMPLETED
    assert result.error is None

    # Verify events published
    event_types = [e.type for e in events]
    assert EventType.RUN_STARTED in event_types
    assert EventType.MODEL_STARTED in event_types
    assert EventType.MODEL_COMPLETED in event_types
    assert EventType.TOOL_STARTED in event_types
    assert EventType.TOOL_COMPLETED in event_types
    assert EventType.RUN_COMPLETED in event_types
