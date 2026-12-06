"""Model provider interface and implementations."""
from dataclasses import dataclass
from typing import Any, AsyncGenerator, AsyncIterator, Protocol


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
