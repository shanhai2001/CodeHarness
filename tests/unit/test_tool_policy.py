"""Tests for permission-mode tool visibility."""
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from codeharness.agent.events import EventBus
from codeharness.agent.graph import AgentGraphBuilder
from codeharness.agent.model import ModelResponse
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.agent.tool_policy import visible_tool_definitions
from codeharness.infrastructure.models import PermissionMode
from codeharness.workspace.builtin_tools import create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolDefinition, ToolRegistry


def _definitions() -> list[ToolDefinition]:
    return [
        ToolDefinition(name="read_file", description="", parameters={}),
        ToolDefinition(name="write_file", description="", parameters={}),
        ToolDefinition(name="edit_file", description="", parameters={}),
    ]


def test_read_only_hides_write_tools():
    names = [item.name for item in visible_tool_definitions(_definitions(), PermissionMode.READ_ONLY)]

    assert names == ["read_file"]


@pytest.mark.parametrize("mode", [PermissionMode.WORKSPACE_WRITE, PermissionMode.TRUSTED])
def test_writable_modes_keep_all_tools(mode):
    names = [item.name for item in visible_tool_definitions(_definitions(), mode)]

    assert names == ["read_file", "write_file", "edit_file"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "expects_write_tools"),
    [(PermissionMode.READ_ONLY, False), (PermissionMode.WORKSPACE_WRITE, True)],
)
async def test_model_tool_list_follows_permission_mode(tmp_path, mode, expects_write_tools):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    registry = ToolRegistry()
    for tool in create_builtin_tools(FileSystem(workspace)):
        registry.register(tool)

    provider = AsyncMock()
    provider.model = "gpt-4o"
    provider.generate.return_value = ModelResponse(
        content="ok", tool_calls=None, usage=None, finish_reason="stop"
    )
    builder = AgentGraphBuilder(
        provider,
        registry,
        ToolExecutor(registry, permission_mode=mode),
        EventBus(),
    )
    state = {
        "messages": [HumanMessage(content="hello")],
        "activated_skills": [],
        "context_messages": [HumanMessage(content="hello")],
        "pending_tool_calls": [],
        "iteration": 0,
        "max_iterations": 5,
        "workspace_id": "ws",
        "session_id": "session",
        "run_id": "run",
        "total_tokens": 0,
        "error": None,
    }

    await builder.build().ainvoke(state, {"configurable": {"thread_id": "run"}})

    tools = provider.generate.call_args.kwargs["tools"]
    names = {item["function"]["name"] for item in tools}
    assert "read_file" in names
    assert ("write_file" in names) is expects_write_tools
    assert ("edit_file" in names) is expects_write_tools
