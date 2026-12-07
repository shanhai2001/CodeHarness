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


@pytest.mark.asyncio
async def test_stream_response_assembles_tool_calls():
    from types import SimpleNamespace as N
    from unittest.mock import AsyncMock
    from codeharness.agent.openai_provider import OpenAIProvider
    from codeharness.agent.model import ModelResponse

    async def stream():
        yield N(choices=[N(finish_reason=None, delta=N(content="Hello", tool_calls=[N(index=0, id="call1", type="function", function=N(name="read_file", arguments='{"path":'))]))])
        yield N(choices=[N(finish_reason="tool_calls", delta=N(content="!", tool_calls=[N(index=0, id=None, type=None, function=N(name=None, arguments='"a"}'))]))])

    provider = OpenAIProvider(api_key="test")
    provider.client.chat.completions.create = AsyncMock(return_value=stream())
    selected = provider.with_options("model-b", "high")
    events = [event async for event in selected.stream_response([ModelMessage(role="user", content="hi")])]
    assert events[:2] == ["Hello", "!"]
    assert isinstance(events[-1], ModelResponse)
    assert events[-1].content == "Hello!"
    assert events[-1].tool_calls[0]["function"]["arguments"] == '{"path":"a"}'
    assert provider.client.chat.completions.create.await_args.kwargs["model"] == "model-b"
    assert provider.client.chat.completions.create.await_args.kwargs["reasoning_effort"] == "high"
    assert "temperature" not in provider.client.chat.completions.create.await_args.kwargs
    assert provider.model != "model-b" and provider.reasoning_effort is None
    provider.client.chat.completions.create.return_value = stream()
    default_reasoning = provider.with_options("model-b", None, omit_temperature=True)
    _ = [event async for event in default_reasoning.stream_response([ModelMessage(role="user", content="hi")])]
    assert "temperature" not in provider.client.chat.completions.create.await_args.kwargs
    assert "reasoning_effort" not in provider.client.chat.completions.create.await_args.kwargs


@pytest.mark.asyncio
async def test_stream_response_preserves_final_usage_when_provider_returns_it():
    from types import SimpleNamespace as N
    from unittest.mock import AsyncMock
    from codeharness.agent.model import ModelResponse
    from codeharness.agent.openai_provider import OpenAIProvider

    async def stream():
        yield N(
            choices=[N(finish_reason=None, delta=N(content="Hello", tool_calls=[]))],
            usage=None,
        )
        yield N(
            choices=[],
            usage=N(prompt_tokens=12, completion_tokens=4, total_tokens=16),
        )
        yield N(
            choices=[N(finish_reason="stop", delta=N(content=None, tool_calls=[]))],
            usage=None,
        )

    provider = OpenAIProvider(api_key="test")
    provider.client.chat.completions.create = AsyncMock(return_value=stream())
    events = [
        event
        async for event in provider.stream_response(
            [ModelMessage(role="user", content="hi")]
        )
    ]
    response = events[-1]
    assert isinstance(response, ModelResponse)
    assert response.usage is not None
    assert response.usage.prompt_tokens == 12
    assert response.usage.completion_tokens == 4
    assert response.usage.total_tokens == 16


@pytest.mark.asyncio
async def test_stream_response_rejects_interrupted_tool_call():
    from types import SimpleNamespace as N
    from unittest.mock import AsyncMock
    from codeharness.agent.openai_provider import OpenAIProvider

    async def stream():
        yield N(choices=[N(finish_reason=None, delta=N(content=None, tool_calls=[N(index=0, id="call1", type="function", function=N(name="write_file", arguments="{"))]))])

    provider = OpenAIProvider(api_key="test")
    assert provider.client.max_retries == 0
    provider.client.chat.completions.create = AsyncMock(return_value=stream())
    with pytest.raises(ValueError, match="complete response"):
        _ = [event async for event in provider.stream_response([ModelMessage(role="user", content="hi")])]


@pytest.mark.asyncio
async def test_stream_response_closes_upstream_on_cancellation():
    from types import SimpleNamespace as N
    from unittest.mock import AsyncMock
    from codeharness.agent.openai_provider import OpenAIProvider

    class Stream:
        close = AsyncMock()
        def __aiter__(self):
            return self
        async def __anext__(self):
            return N(choices=[N(finish_reason=None, delta=N(content="partial", tool_calls=[]))])

    stream = Stream()
    provider = OpenAIProvider(api_key="test")
    provider.client.chat.completions.create = AsyncMock(return_value=stream)
    events = provider.stream_response([ModelMessage(role="user", content="hi")])
    assert await anext(events) == "partial"
    await events.aclose()
    stream.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_alibaba_toggle_is_sent_on_streamed_request():
    from types import SimpleNamespace as N
    from unittest.mock import AsyncMock
    from codeharness.agent.openai_provider import OpenAIProvider

    async def stream():
        yield N(choices=[N(finish_reason='stop', delta=N(content='done', tool_calls=[]))])

    provider = OpenAIProvider(api_key='test', provider_id='alibaba-cn')
    provider.client.chat.completions.create = AsyncMock(return_value=stream())
    result = [item async for item in provider.with_options('model', 'on').stream_response([ModelMessage(role='user', content='hi')])]
    assert result[0] == 'done'
    params = provider.client.chat.completions.create.await_args.kwargs
    assert params['extra_body'] == {'enable_thinking': True}
    assert 'reasoning_effort' not in params
