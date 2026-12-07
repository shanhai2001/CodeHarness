"""Model provider interface and implementations."""
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import asdict, dataclass
from typing import Any, Protocol


@dataclass
class ModelMessage:
    """Message in conversation."""

    role: str  # "system", "user", "assistant", "tool"
    content: str | None = None
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None
    name: str | None = None


@dataclass
class ModelUsage:
    """Token usage information."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass
class ModelResponse:
    """Response from model."""

    content: str | None
    tool_calls: list[dict] | None
    usage: ModelUsage | None
    finish_reason: str  # "stop", "tool_calls", "length", etc.


def model_request_payload(
    provider: "ModelProvider",
    messages: list[ModelMessage],
    tools: list[dict] | None,
    *,
    stream: bool,
    temperature: float = 0.7,
    max_tokens: int | None = None,
) -> dict[str, Any]:
    """Build the exact request payload when the provider supports it."""
    builder = getattr(provider, "build_request", None)
    if callable(builder):
        return builder(
            messages=messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=stream,
        )
    return {
        "provider": getattr(provider, "provider_id", None),
        "model": getattr(provider, "model", None),
        "messages": messages,
        "tools": tools,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "reasoning_effort": getattr(provider, "reasoning_effort", None),
        "omit_temperature": getattr(provider, "omit_temperature", None),
        "stream": stream,
    }


def model_response_payload(response: ModelResponse) -> dict[str, Any]:
    """Return the complete response received from the model."""
    return {
        "content": response.content,
        "tool_calls": response.tool_calls,
        "finish_reason": response.finish_reason,
        "usage": asdict(response.usage) if response.usage is not None else None,
    }


class ModelProvider(Protocol):
    """Protocol for LLM model providers."""

    async def generate(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        """
        Generate completion.

        Args:
            messages: Conversation history
            tools: Available tools (OpenAI function format)
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Returns:
            Model response
        """
        ...

    def build_request(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        *,
        stream: bool = False,
    ) -> dict[str, Any]:
        """Return the provider request payload for tracing."""
        ...

    def stream_response(
        self, messages: list[ModelMessage], tools: list[dict] | None = None,
        temperature: float = 0.7, max_tokens: int | None = None,
    ) -> AsyncGenerator[str | ModelResponse, None]:
        """Yield text deltas followed by one complete model response."""
        ...

    async def generate_stream(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """
        Generate completion with streaming.

        Args:
            messages: Conversation history
            tools: Available tools
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Yields:
            Content chunks
        """
        ...

    def supported_reasoning_controls(self) -> set[str]:
        """
        Return supported reasoning control types.

        Returns:
            Set of control types: {"effort", "toggle"}
            - "effort": Supports effort levels (low, medium, high, etc.)
            - "toggle": Supports on/off toggle
        """
        ...
