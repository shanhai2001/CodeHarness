"""Tests for agent service and tool executor."""
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage
from codeharness.agent.service import AgentService, RunRequest
from codeharness.agent.tool_executor import AuthzDecision, ToolExecutor
from codeharness.infrastructure.models import PermissionMode, RunStatus, Workspace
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
