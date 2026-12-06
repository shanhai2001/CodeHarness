"""End-to-end integration test for the full system."""
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage
from codeharness.agent.openai_provider import OpenAIProvider
from codeharness.agent.service import AgentService, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.models import PermissionMode, RunStatus
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.workspace.builtin_tools import create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry


@pytest.mark.asyncio
async def test_end_to_end_read_file(tmp_path: Path):
    """
    E2E test: User asks to read a file, agent calls read_file tool.

    This test verifies the complete flow:
    1. User request → AgentService
    2. AgentService → Model (mocked)
    3. Model returns tool call
    4. AgentService → ToolExecutor → FileSystem
    5. Result returned, events published
    """
    # Setup workspace with test file
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    test_file = workspace / "readme.txt"
    test_file.write_text("Welcome to CodeHarness!\nThis is a test file.")

    # Setup filesystem and tools
    fs = FileSystem(workspace)
    tool_registry = ToolRegistry()
    for tool in create_builtin_tools(fs):
        tool_registry.register(tool)

    # Setup repositories (mocked)
    session_repo = AsyncMock(spec=SessionRepository)
    session_repo.get.return_value = None
    session_repo.create = AsyncMock()

    run_repo = AsyncMock(spec=RunRepository)
    run_repo.create = AsyncMock()
    run_repo.update_status = AsyncMock()

    # Setup model provider (mocked to return read_file tool call)
    model_provider = AsyncMock()
    model_provider.generate = AsyncMock(
        return_value=ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": "call_read_readme",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": '{"path": "readme.txt", "offset": 0, "limit": 200}',
                    },
                }
            ],
            usage=ModelUsage(prompt_tokens=50, completion_tokens=30, total_tokens=80),
            finish_reason="tool_calls",
        )
    )

    # Setup event tracking
    event_bus = EventBus()
    events = []

    for event_type in EventType:
        event_bus.subscribe(event_type, lambda e: events.append(e))

    # Setup tool executor
    tool_executor = ToolExecutor(tool_registry)

    # Create agent service
    service = AgentService(
        model_provider=model_provider,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        session_repo=session_repo,
        run_repo=run_repo,
        event_bus=event_bus,
    )

    # Execute request
    request = RunRequest(
        workspace_path=workspace,
        user_message="Please read the readme.txt file",
    )

    result = await service.execute(request)

    # Verify execution succeeded
    assert result.status == RunStatus.COMPLETED
    assert result.error is None

    # Verify repositories were called
    session_repo.create.assert_called_once()
    run_repo.create.assert_called_once()
    assert run_repo.update_status.call_count == 1

    # Verify events were published in correct order
    event_types = [e.type for e in events]
    assert event_types == [
        EventType.RUN_STARTED,
        EventType.MODEL_STARTED,
        EventType.MODEL_COMPLETED,
        EventType.TOOL_STARTED,
        EventType.TOOL_COMPLETED,
        EventType.RUN_COMPLETED,
    ]

    # Verify tool execution event contains correct data
    tool_started_event = next(e for e in events if e.type == EventType.TOOL_STARTED)
    assert tool_started_event.data["tool"] == "read_file"
    assert tool_started_event.data["arguments"]["path"] == "readme.txt"

    tool_completed_event = next(e for e in events if e.type == EventType.TOOL_COMPLETED)
    assert "Welcome to CodeHarness" in str(tool_completed_event.data["result"])


@pytest.mark.asyncio
async def test_end_to_end_write_file(tmp_path: Path):
    """
    E2E test: Agent creates a new file.
    """
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    # Setup
    fs = FileSystem(workspace)
    tool_registry = ToolRegistry()
    for tool in create_builtin_tools(fs):
        tool_registry.register(tool)

    session_repo = AsyncMock(spec=SessionRepository)
    session_repo.get.return_value = None
    session_repo.create = AsyncMock()

    run_repo = AsyncMock(spec=RunRepository)
    run_repo.create = AsyncMock()
    run_repo.update_status = AsyncMock()

    # Mock model to return write_file tool call
    model_provider = AsyncMock()
    model_provider.generate = AsyncMock(
        return_value=ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": "call_write",
                    "type": "function",
                    "function": {
                        "name": "write_file",
                        "arguments": '{"path": "new_file.txt", "content": "Hello World", "expected_hash": null}',
                    },
                }
            ],
            usage=ModelUsage(prompt_tokens=40, completion_tokens=20, total_tokens=60),
            finish_reason="tool_calls",
        )
    )

    event_bus = EventBus()
    tool_executor = ToolExecutor(tool_registry, permission_mode=PermissionMode.WORKSPACE_WRITE)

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
        user_message="Create a file called new_file.txt with content 'Hello World'",
    )

    result = await service.execute(request)

    # Verify
    assert result.status == RunStatus.COMPLETED
    assert result.error is None

    # Verify file was created
    new_file = workspace / "new_file.txt"
    assert new_file.exists()
    assert new_file.read_text() == "Hello World"


@pytest.mark.asyncio
async def test_end_to_end_multiple_tools(tmp_path: Path):
    """
    E2E test: Agent calls multiple tools in sequence.
    """
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "file1.txt").write_text("Content 1")
    (workspace / "file2.txt").write_text("Content 2")

    # Setup
    fs = FileSystem(workspace)
    tool_registry = ToolRegistry()
    for tool in create_builtin_tools(fs):
        tool_registry.register(tool)

    session_repo = AsyncMock(spec=SessionRepository)
    session_repo.get.return_value = None
    session_repo.create = AsyncMock()

    run_repo = AsyncMock(spec=RunRepository)
    run_repo.create = AsyncMock()
    run_repo.update_status = AsyncMock()

    # Mock model to return multiple tool calls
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
                        "arguments": '{"path": "file1.txt"}',
                    },
                },
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": '{"path": "file2.txt"}',
                    },
                },
            ],
            usage=ModelUsage(prompt_tokens=60, completion_tokens=40, total_tokens=100),
            finish_reason="tool_calls",
        )
    )

    event_bus = EventBus()
    events = []
    event_bus.subscribe(EventType.TOOL_COMPLETED, lambda e: events.append(e))

    tool_executor = ToolExecutor(tool_registry)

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
        user_message="Read both files",
    )

    result = await service.execute(request)

    # Verify both tools executed
    assert result.status == RunStatus.COMPLETED
    assert len(events) == 2

    # Verify correct files were read
    assert "Content 1" in str(events[0].data["result"])
    assert "Content 2" in str(events[1].data["result"])
