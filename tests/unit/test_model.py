"""Tests for model provider and tool parsing."""
import json

import pytest

from codeharness.agent.model import ModelMessage, ModelUsage
from codeharness.agent.tool_parser import (
    parse_tool_calls,
    tool_definition_to_openai,
    validate_tool_arguments,
)
from codeharness.workspace.tools import ToolCall, ToolDefinition


def test_tool_definition_to_openai():
    """Test converting ToolDefinition to OpenAI format."""
    tool_def = ToolDefinition(
        name="test_tool",
        description="A test tool",
        parameters={
            "type": "object",
            "properties": {
                "arg1": {"type": "string"},
                "arg2": {"type": "integer", "default": 42},
            },
            "required": ["arg1"],
        },
    )

    result = tool_definition_to_openai(tool_def)

    assert result["type"] == "function"
    assert result["function"]["name"] == "test_tool"
    assert result["function"]["description"] == "A test tool"
    assert result["function"]["parameters"] == tool_def.parameters


def test_parse_tool_calls():
    """Test parsing OpenAI tool calls."""
    openai_calls = [
        {
            "id": "call_123",
            "type": "function",
            "function": {
                "name": "read_file",
                "arguments": json.dumps({"path": "test.txt", "offset": 0}),
            },
        },
        {
            "id": "call_456",
            "type": "function",
            "function": {"name": "list_files", "arguments": json.dumps({"path": "."})},
        },
    ]

    result = parse_tool_calls(openai_calls)

    assert len(result) == 2
    assert result[0].id == "call_123"
    assert result[0].name == "read_file"
    assert result[0].arguments == {"path": "test.txt", "offset": 0}
    assert result[1].id == "call_456"
    assert result[1].name == "list_files"


def test_parse_tool_calls_invalid_json():
    """Test parsing tool calls with invalid JSON."""
    openai_calls = [
        {
            "id": "call_123",
            "type": "function",
            "function": {"name": "test_tool", "arguments": "invalid json"},
        }
    ]

    result = parse_tool_calls(openai_calls)

    assert len(result) == 1
    assert result[0].arguments == {}


def test_validate_tool_arguments_with_required():
    """Test validating arguments with required parameters."""
    tool_def = ToolDefinition(
        name="test",
        description="test",
        parameters={
            "type": "object",
            "properties": {
                "required_arg": {"type": "string"},
                "optional_arg": {"type": "integer", "default": 10},
            },
            "required": ["required_arg"],
        },
    )

    # Valid arguments
    result = validate_tool_arguments(tool_def, {"required_arg": "value"})
    assert result["required_arg"] == "value"
    assert result["optional_arg"] == 10

    # Missing required argument
    with pytest.raises(ValueError, match="Missing required parameter"):
        validate_tool_arguments(tool_def, {})


def test_validate_tool_arguments_with_defaults():
    """Test argument validation fills defaults."""
    tool_def = ToolDefinition(
        name="test",
        description="test",
        parameters={
            "type": "object",
            "properties": {
                "arg1": {"type": "string"},
                "arg2": {"type": "integer", "default": 42},
                "arg3": {"type": "string", "default": "default"},
            },
        },
    )

    result = validate_tool_arguments(tool_def, {"arg1": "provided"})

    assert result["arg1"] == "provided"
    assert result["arg2"] == 42
    assert result["arg3"] == "default"


def test_validate_tool_arguments_override_defaults():
    """Test provided arguments override defaults."""
    tool_def = ToolDefinition(
        name="test",
        description="test",
        parameters={
            "type": "object",
            "properties": {"arg": {"type": "integer", "default": 10}},
        },
    )

    result = validate_tool_arguments(tool_def, {"arg": 20})
    assert result["arg"] == 20


def test_model_message_creation():
    """Test creating ModelMessage objects."""
    # Simple message
    msg = ModelMessage(role="user", content="Hello")
    assert msg.role == "user"
    assert msg.content == "Hello"
    assert msg.tool_calls is None

    # Assistant with tool calls
    msg = ModelMessage(
        role="assistant",
        content=None,
        tool_calls=[{"id": "call_1", "name": "tool", "arguments": {}}],
    )
    assert msg.role == "assistant"
    assert msg.content is None
    assert len(msg.tool_calls) == 1

    # Tool response
    msg = ModelMessage(role="tool", content="result", tool_call_id="call_1", name="tool_name")
    assert msg.role == "tool"
    assert msg.tool_call_id == "call_1"
    assert msg.name == "tool_name"


def test_model_usage_creation():
    """Test creating ModelUsage objects."""
    usage = ModelUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
    assert usage.prompt_tokens == 100
    assert usage.completion_tokens == 50
    assert usage.total_tokens == 150
