"""Tests for LangGraph StateGraph implementation."""
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.graph import AgentGraphBuilder
from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.models import PermissionMode, RunStatus, Workspace
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.workspace.builtin_tools import create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry
from codeharness.workspace.tools import ToolCall, ToolResult
from codeharness.agent.nodes import tool_node
from codeharness.workspace.builtin_tools import AskUserTool


def test_ask_user_validates_choice_answers():
    tool = AskUserTool()
    arguments = {"question": "Which?", "kind": "single_choice", "options": ["A", "B"]}
    assert tool.execute(arguments, {"user_answer": "A"}).content == "A"
    assert tool.execute(arguments, {"user_answer": "C"}).status == "error"
    assert tool.execute(arguments, {}).status == "error"


@pytest.mark.asyncio
async def test_ask_user_interrupt_survives_checkpointer_reopen(tmp_path):
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.types import Command
    from langchain_core.messages import HumanMessage

    provider = AsyncMock()
    provider.generate.side_effect = [
        ModelResponse(content=None, tool_calls=[{"id": "question-1", "type": "function", "function": {"name": "ask_user", "arguments": '{"question":"Which?","kind":"single_choice","options":["A","B"]}'}}], usage=None, finish_reason="tool_calls"),
        ModelResponse(content="Done", tool_calls=None, usage=None, finish_reason="stop"),
    ]
    registry = ToolRegistry()
    registry.register(AskUserTool())
    builder = AgentGraphBuilder(provider, registry, ToolExecutor(registry), EventBus())
    config = {"configurable": {"thread_id": "run-1"}}
    state = {"messages": [HumanMessage(content="Hello")], "pending_tool_calls": [],
             "iteration": 0, "max_iterations": 10, "workspace_id": "ws",
             "session_id": "session", "run_id": "run-1", "total_tokens": 0, "error": None}
    path = str(tmp_path / "checkpoints.sqlite")
    async with AsyncSqliteSaver.from_conn_string(path) as saver:
        graph = builder.build(checkpointer=saver)
        paused = await graph.ainvoke(state, config)
        assert paused["__interrupt__"][0].value["question"] == "Which?"
        assert provider.generate.await_count == 1
    async with AsyncSqliteSaver.from_conn_string(path) as saver:
        graph = builder.build(checkpointer=saver)
        completed = await graph.ainvoke(Command(resume="A"), config)
        assert completed["messages"][-1].content == "Done"
        assert any(getattr(m, "tool_call_id", None) == "question-1" and m.content == "A" for m in completed["messages"])


@pytest.mark.asyncio
async def test_service_persists_and_resumes_waiting_run(tmp_path):
    from codeharness.infrastructure.database import Database

    db = Database(tmp_path / "app.sqlite")
    await db.initialize()
    provider = AsyncMock()
    provider.generate.side_effect = [
        ModelResponse(content=None, tool_calls=[{"id": "q1", "type": "function", "function": {"name": "ask_user", "arguments": '{"question":"Which?","kind":"single_choice","options":["A","B"]}'}}], usage=None, finish_reason="tool_calls"),
        ModelResponse(content="Finished", tool_calls=None, usage=None, finish_reason="stop"),
    ]
    registry = ToolRegistry()
    registry.register(AskUserTool())
    checkpoint = str(tmp_path / "checkpoint.sqlite")
    try:
        async with db.get_session() as session:
            await WorkspaceRepository(session).create(Workspace(id="ws", name="test", root_path=str(tmp_path), permission_mode=PermissionMode.READ_ONLY, created_at=datetime.now()))
            await session.commit()
            service = AgentServiceV2(provider, registry, ToolExecutor(registry), SessionRepository(session), RunRepository(session), EventBus(), checkpoint)
            paused = await service.execute(RunRequest(workspace_path=tmp_path, workspace_id="ws", user_message="hello"))
            assert paused.status == RunStatus.WAITING_USER
            assert paused.question["question"] == "Which?"
            await session.commit()
        async with db.get_session() as session:
            service = AgentServiceV2(provider, registry, ToolExecutor(registry), SessionRepository(session), RunRepository(session), EventBus(), checkpoint)
            with pytest.raises(ValueError, match="Invalid user answer"):
                await service.resume_interrupted(paused.run_id, "C")
            assert (await RunRepository(session).get(paused.run_id)).status == RunStatus.WAITING_USER
            done = await service.resume_interrupted(paused.run_id, "A")
            assert done.status == RunStatus.COMPLETED
            assert done.assistant_message == "Finished"
            with pytest.raises(ValueError, match="not waiting"):
                await service.resume_interrupted(paused.run_id, "A")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_service_commits_run_before_durable_tool_execution(tmp_path):
    from codeharness.infrastructure.database import Database
    from codeharness.infrastructure.repositories.durable_tool_execution import DurableToolExecutionRepository

    (tmp_path / "example.txt").write_text("example")
    db = Database(tmp_path / "app.sqlite")
    await db.initialize()
    provider = AsyncMock()
    provider.generate.side_effect = [
        ModelResponse(content=None, tool_calls=[{"id": "read-1", "type": "function", "function": {"name": "read_file", "arguments": '{"path":"example.txt"}'}}], usage=None, finish_reason="tool_calls"),
        ModelResponse(content="done", tool_calls=None, usage=None, finish_reason="stop"),
    ]
    registry = ToolRegistry()
    for tool in create_builtin_tools(FileSystem(tmp_path)):
        registry.register(tool)
    try:
        async with db.get_session() as session:
            await WorkspaceRepository(session).create(Workspace(id="ws", name="test", root_path=str(tmp_path), permission_mode=PermissionMode.READ_ONLY, created_at=datetime.now()))
            await session.commit()
            executor = ToolExecutor(registry, durable_tool_execution_repo=DurableToolExecutionRepository(db))
            service = AgentServiceV2(provider, registry, executor, SessionRepository(session), RunRepository(session), EventBus(), str(tmp_path / "check.sqlite"))
            result = await service.execute(RunRequest(workspace_path=tmp_path, workspace_id="ws", user_message="read file"))
            assert result.status == RunStatus.COMPLETED
            assert provider.generate.await_count == 2
            tool_messages = provider.generate.await_args.kwargs["messages"]
            assert any(m.role == "tool" and "example" in m.content for m in tool_messages)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_tool_node_processes_one_call_before_checkpoint():
    executor = AsyncMock()
    executor.execute.return_value = ToolResult(status="success", content="ok")
    calls = [ToolCall(id="one", name="read_file", arguments={}),
             ToolCall(id="two", name="read_file", arguments={})]
    state = {"pending_tool_calls": calls, "run_id": "run", "session_id": "session",
             "workspace_id": "workspace"}

    result = await tool_node(state, executor, EventBus())

    assert result["pending_tool_calls"] == calls[1:]
    assert len(result["messages"]) == 1
    executor.execute.assert_awaited_once()
    assert executor.execute.await_args.args[0].id == "one"


@pytest.mark.asyncio
async def test_graph_streams_model_chunks():
    from langchain_core.messages import HumanMessage

    class Provider:
        async def stream_response(self, **kwargs):
            yield "Hello"
            yield " world"
            yield ModelResponse(content="Hello world", tool_calls=None, usage=None, finish_reason="stop")

    registry = ToolRegistry()
    bus = EventBus()
    chunks = []
    bus.subscribe(EventType.MODEL_STREAM_CHUNK, lambda event: chunks.append(event.data["text"]))
    graph = AgentGraphBuilder(Provider(), registry, ToolExecutor(registry), bus, stream_model=True).build()
    result = await graph.ainvoke({"messages": [HumanMessage(content="hi")], "pending_tool_calls": [],
                                  "iteration": 0, "max_iterations": 5, "workspace_id": "ws", "session_id": "s",
                                  "run_id": "r", "total_tokens": 0, "error": None})
    assert chunks == ["Hello", " world"]
    assert result["messages"][-1].content == "Hello world"


@pytest.mark.asyncio
async def test_agent_graph_builds():
    """Test that StateGraph builds without errors."""
    # Setup minimal components
    model_provider = AsyncMock()
    tool_registry = ToolRegistry()
    tool_executor = ToolExecutor(tool_registry)
    event_bus = EventBus()

    # Build graph
    builder = AgentGraphBuilder(
        model_provider=model_provider,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        event_bus=event_bus,
    )

    graph = builder.build()

    # Verify graph exists
    assert graph is not None


@pytest.mark.asyncio
async def test_agent_service_v2_single_turn(tmp_path: Path):
    """Test AgentServiceV2 with single-turn execution."""
    # Setup workspace
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "test.txt").write_text("Test content")

    # Setup database
    from codeharness.infrastructure.database import Database

    db_path = workspace / ".codeharness" / "app.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = Database(db_path)
    await db.initialize()

    try:
        async with db.get_session() as db_session:
            # Create workspace
            workspace_repo = WorkspaceRepository(db_session)
            workspace_model = Workspace(
                id="test-workspace",
                name="Test Workspace",
                root_path=str(workspace),
                permission_mode=PermissionMode.WORKSPACE_WRITE,
                created_at=datetime.now(),
            )
            await workspace_repo.create(workspace_model)
            await db_session.commit()

            # Setup repositories
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)

            # Setup tools
            fs = FileSystem(workspace)
            tool_registry = ToolRegistry()
            for tool in create_builtin_tools(fs):
                tool_registry.register(tool)

            tool_executor = ToolExecutor(tool_registry)

            # Mock model provider
            model_provider = AsyncMock()
            model_provider.generate = AsyncMock(
                return_value=ModelResponse(
                    content="Hello! How can I help?",
                    tool_calls=None,
                    usage=ModelUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                    finish_reason="stop",
                )
            )

            # Setup event bus
            event_bus = EventBus()
            events = []
            for event_type in EventType:
                event_bus.subscribe(event_type, lambda e: events.append(e))

            # Create service
            service = AgentServiceV2(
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
                workspace_id="test-workspace",
            )

            result = await service.execute(request)
            await db_session.commit()

            # Debug: Print error if any
            if result.status == RunStatus.FAILED:
                print(f"\n!!! Test failed with error: {result.error}")

            # Verify
            assert result.status == RunStatus.COMPLETED, f"Expected COMPLETED but got {result.status}. Error: {result.error}"
            assert result.assistant_message == "Hello! How can I help?"
            assert result.error is None
            assert result.total_tokens == 15

            # Verify events
            event_types = [e.type for e in events]
            assert EventType.RUN_STARTED in event_types
            assert EventType.MODEL_STARTED in event_types
            assert EventType.MODEL_COMPLETED in event_types
            assert EventType.RUN_COMPLETED in event_types

    finally:
        await db.close()


@pytest.mark.asyncio
async def test_agent_service_v2_with_tool_call(tmp_path: Path):
    """Test AgentServiceV2 with tool execution."""
    # Setup workspace
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "data.txt").write_text("Important data here")

    # Setup database
    from codeharness.infrastructure.database import Database

    db_path = workspace / ".codeharness" / "app.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = Database(db_path)
    await db.initialize()

    try:
        async with db.get_session() as db_session:
            # Create workspace
            workspace_repo = WorkspaceRepository(db_session)
            workspace_model = Workspace(
                id="test-workspace",
                name="Test Workspace",
                root_path=str(workspace),
                permission_mode=PermissionMode.WORKSPACE_WRITE,
                created_at=datetime.now(),
            )
            await workspace_repo.create(workspace_model)
            await db_session.commit()

            # Setup repositories
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)

            # Setup tools
            fs = FileSystem(workspace)
            tool_registry = ToolRegistry()
            for tool in create_builtin_tools(fs):
                tool_registry.register(tool)

            tool_executor = ToolExecutor(tool_registry)

            # Mock model provider - first returns tool call, then final response
            call_count = 0

            async def mock_generate(*args, **kwargs):
                nonlocal call_count
                call_count += 1

                if call_count == 1:
                    # First call: return tool call
                    return ModelResponse(
                        content=None,
                        tool_calls=[
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "read_file",
                                    "arguments": '{"path": "data.txt"}',
                                },
                            }
                        ],
                        usage=ModelUsage(prompt_tokens=20, completion_tokens=10, total_tokens=30),
                        finish_reason="tool_calls",
                    )
                else:
                    # Second call: final response
                    return ModelResponse(
                        content="The file contains: Important data here",
                        tool_calls=None,
                        usage=ModelUsage(prompt_tokens=30, completion_tokens=15, total_tokens=45),
                        finish_reason="stop",
                    )

            model_provider = AsyncMock()
            model_provider.generate = mock_generate

            # Setup event bus
            event_bus = EventBus()
            events = []
            for event_type in EventType:
                event_bus.subscribe(event_type, lambda e: events.append(e))

            # Create service
            service = AgentServiceV2(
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
                user_message="Read data.txt",
                workspace_id="test-workspace",
            )

            result = await service.execute(request)
            await db_session.commit()

            # Verify
            assert result.status == RunStatus.COMPLETED
            assert "Important data here" in result.assistant_message
            assert result.error is None
            assert result.total_tokens == 75  # 30 + 45

            # Verify events include tool execution
            event_types = [e.type for e in events]
            assert EventType.TOOL_STARTED in event_types
            assert EventType.TOOL_COMPLETED in event_types

    finally:
        await db.close()


@pytest.mark.asyncio
async def test_agent_service_v2_max_iterations(tmp_path: Path):
    """Test that max iterations limit is enforced."""
    # Setup workspace
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    # Setup database
    from codeharness.infrastructure.database import Database

    db_path = workspace / ".codeharness" / "app.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = Database(db_path)
    await db.initialize()

    try:
        async with db.get_session() as db_session:
            # Create workspace
            workspace_repo = WorkspaceRepository(db_session)
            workspace_model = Workspace(
                id="test-workspace",
                name="Test Workspace",
                root_path=str(workspace),
                permission_mode=PermissionMode.WORKSPACE_WRITE,
                created_at=datetime.now(),
            )
            await workspace_repo.create(workspace_model)
            await db_session.commit()

            # Setup repositories
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)

            # Setup tools
            fs = FileSystem(workspace)
            tool_registry = ToolRegistry()
            for tool in create_builtin_tools(fs):
                tool_registry.register(tool)

            tool_executor = ToolExecutor(tool_registry)

            # Mock model that always returns tool calls (would loop forever)
            model_provider = AsyncMock()
            model_provider.generate = AsyncMock(
                return_value=ModelResponse(
                    content=None,
                    tool_calls=[
                        {
                            "id": "call_loop",
                            "type": "function",
                            "function": {
                                "name": "list_files",
                                "arguments": '{"path": "."}',
                            },
                        }
                    ],
                    usage=ModelUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                    finish_reason="tool_calls",
                )
            )

            # Setup event bus
            event_bus = EventBus()

            # Create service
            service = AgentServiceV2(
                model_provider=model_provider,
                tool_registry=tool_registry,
                tool_executor=tool_executor,
                session_repo=session_repo,
                run_repo=run_repo,
                event_bus=event_bus,
            )

            # Execute with low max_iterations
            request = RunRequest(
                workspace_path=workspace,
                user_message="List files",
                workspace_id="test-workspace",
            )

            result = await service.execute(request, max_iterations=3)
            await db_session.commit()

            # Verify it stops at max iterations
            assert result.status == RunStatus.COMPLETED
            # Should stop after 3 iterations even though model wants to continue

    finally:
        await db.close()
