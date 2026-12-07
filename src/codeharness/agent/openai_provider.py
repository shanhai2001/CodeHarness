"""OpenAI model provider implementation."""
import copy
import json
from typing import AsyncGenerator, AsyncIterator

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion, ChatCompletionChunk

from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage


class OpenAIProvider:
    """OpenAI-compatible model provider."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o",
        provider_id: str = "openai",
        default_headers: dict[str, str] | None = None,
        supported_controls: set[str] | None = None,
    ) -> None:
        """
        Initialize OpenAI provider.

        Args:
            api_key: API key
            base_url: Base URL for API
            model: Model name
        """
        # Network failures can leave request state unknown; do not replay automatically.
        self.client = AsyncOpenAI(
            api_key=api_key or "not-needed",
            base_url=base_url,
            default_headers=default_headers or {},
            max_retries=0,
        )
        self.model = model
        self.provider_id = provider_id
        self._supported_controls = (
            supported_controls
            if supported_controls is not None
            else ({"effort", "toggle"} if provider_id == "alibaba-cn" else {"effort"})
        )
        self.reasoning_effort: str | None = None
        self.omit_temperature = False

    def supported_reasoning_controls(self) -> set[str]:
        return set(self._supported_controls)

    def _apply_options(self, params: dict) -> None:
        if self.reasoning_effort in {"on", "off"}:
            if "toggle" not in self.supported_reasoning_controls():
                raise ValueError("Provider does not support reasoning toggle")
            params["extra_body"] = {"enable_thinking": self.reasoning_effort == "on"}
        elif self.reasoning_effort is not None:
            params["reasoning_effort"] = self.reasoning_effort
            params.pop("temperature", None)
        if self.omit_temperature:
            params.pop("temperature", None)

    def with_options(self, model: str, reasoning_effort: str | None, omit_temperature: bool = False) -> "OpenAIProvider":
        """Create an isolated run configuration while sharing the HTTP client."""
        provider = copy.copy(self)
        provider.model = model
        provider.reasoning_effort = reasoning_effort
        provider.omit_temperature = omit_temperature
        return provider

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

        if max_tokens:
            params["max_tokens"] = max_tokens

        self._apply_options(params)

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

        if max_tokens:
            params["max_tokens"] = max_tokens

        self._apply_options(params)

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

    async def stream_response(
        self, messages: list[ModelMessage], tools: list[dict] | None = None,
        temperature: float = 0.7, max_tokens: int | None = None,
    ) -> AsyncGenerator[str | ModelResponse, None]:
        """Yield text deltas, then the complete response including tool calls.

        An interrupted stream raises; incomplete tool calls are never returned for execution.
        """
        params = {"model": self.model, "messages": [self._convert_message(m) for m in messages],
                  "temperature": temperature, "stream": True}
        if max_tokens is not None:
            params["max_tokens"] = max_tokens
        self._apply_options(params)
        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"
        stream = await self.client.chat.completions.create(**params)
        text_parts: list[str] = []
        calls: dict[int, dict] = {}
        finish_reason = None
        usage = None
        try:
            async for chunk in stream:
                stream_usage = getattr(chunk, "usage", None)
                if stream_usage is not None:
                    usage = ModelUsage(
                        prompt_tokens=stream_usage.prompt_tokens,
                        completion_tokens=stream_usage.completion_tokens,
                        total_tokens=stream_usage.total_tokens,
                    )
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta
                if delta.content:
                    text_parts.append(delta.content)
                    yield delta.content
                for part in delta.tool_calls or []:
                    call = calls.setdefault(part.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    if part.id:
                        call["id"] += part.id
                    if part.type:
                        call["type"] = part.type
                    if part.function:
                        call["function"]["name"] += part.function.name or ""
                        call["function"]["arguments"] += part.function.arguments or ""
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
        finally:
            close = getattr(stream, "close", None)
            if close is not None:
                await close()
        if finish_reason not in {"stop", "tool_calls"}:
            raise ValueError("Model stream ended without a complete response")
        if any(not c["id"] or not c["function"]["name"] for c in calls.values()):
            raise ValueError("Model stream returned an incomplete tool call")
        if bool(calls) != (finish_reason == "tool_calls"):
            raise ValueError("Model stream returned inconsistent tool calls")
        for call in calls.values():
            try:
                arguments = json.loads(call["function"]["arguments"])
            except (ValueError, TypeError) as error:
                raise ValueError("Model stream returned invalid tool arguments") from error
            if not isinstance(arguments, dict):
                raise ValueError("Model stream tool arguments must be an object")
        yield ModelResponse(
            content="".join(text_parts) or None,
            tool_calls=[calls[i] for i in sorted(calls)] or None,
            usage=usage,
            finish_reason=finish_reason,
        )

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
