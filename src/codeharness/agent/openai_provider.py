"""OpenAI model provider implementation."""
from typing import AsyncIterator

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion, ChatCompletionChunk

from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage


class OpenAIProvider:
    """OpenAI-compatible model provider."""

    def __init__(
        self, api_key: str, base_url: str = "https://api.openai.com/v1", model: str = "gpt-4o"
    ) -> None:
        """
        Initialize OpenAI provider.

        Args:
            api_key: API key
            base_url: Base URL for API
            model: Model name
        """
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.reasoning_effort = None
        self.omit_temperature = False

    def supported_reasoning_controls(self) -> set[str]:
        """
        Return supported reasoning control types.

        OpenAI Chat Completions API supports effort-based reasoning control
        via the reasoning_effort parameter.

        Returns:
            {"effort"} - Only effort levels are supported
        """
        return {"effort"}

    def with_options(self, model: str, reasoning_effort: str | None, omit_temperature: bool):
        """Return a run-specific provider without changing the shared client."""
        from copy import copy

        provider = copy(self)
        provider.model = model
        provider.reasoning_effort = reasoning_effort
        provider.omit_temperature = omit_temperature
        return provider

    def _apply_options(self, params: dict) -> None:
        if self.omit_temperature:
            params.pop("temperature", None)
        if self.reasoning_effort is not None:
            params["reasoning_effort"] = self.reasoning_effort

    async def generate(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        """Generate completion."""
        # Convert messages to OpenAI format
        openai_messages = [self._convert_message(msg) for msg in messages]

        # Build request parameters
        params: dict = {
            "model": self.model,
            "messages": openai_messages,
            "temperature": temperature,
        }

        self._apply_options(params)

        if max_tokens:
            params["max_tokens"] = max_tokens

        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"

        # Call API
        response: ChatCompletion = await self.client.chat.completions.create(**params)

        # Extract first choice
        choice = response.choices[0]
        message = choice.message

        # Parse tool calls
        tool_calls = None
        if message.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in message.tool_calls
            ]

        # Parse usage
        usage = None
        if response.usage:
            usage = ModelUsage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
            )

        return ModelResponse(
            content=message.content,
            tool_calls=tool_calls,
            usage=usage,
            finish_reason=choice.finish_reason,
        )

    async def generate_stream(
        self,
        messages: list[ModelMessage],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Generate completion with streaming."""
        # Convert messages
        openai_messages = [self._convert_message(msg) for msg in messages]

        # Build request parameters
        params: dict = {
            "model": self.model,
            "messages": openai_messages,
            "temperature": temperature,
            "stream": True,
        }

        self._apply_options(params)

        if max_tokens:
            params["max_tokens"] = max_tokens

        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"

        # Stream response
        stream = await self.client.chat.completions.create(**params)
        async for chunk in stream:
            chunk: ChatCompletionChunk
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content

    def _convert_message(self, msg: ModelMessage) -> dict:
        """Convert ModelMessage to OpenAI format."""
        result: dict = {"role": msg.role}

        if msg.content:
            result["content"] = msg.content

        if msg.tool_calls:
            result["tool_calls"] = msg.tool_calls

        if msg.tool_call_id:
            result["tool_call_id"] = msg.tool_call_id

        if msg.name:
            result["name"] = msg.name

        return result
