"""Token estimation and hard context budgeting."""
import json
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import BaseMessage

from codeharness.agent.langchain_utils import langchain_to_model_message
from codeharness.agent.tool_parser import tool_definition_to_openai
from codeharness.workspace.tools import ToolDefinition

try:
    import tiktoken
except ImportError:  # pragma: no cover - fallback for minimal installations
    tiktoken = None


class ContextBudgetExceeded(ValueError):
    """The request cannot fit even after compaction."""


@dataclass(frozen=True)
class BudgetPlan:
    """Token allocation for one model request."""

    context_window: int
    input_limit: int
    output_reserve: int
    messages: int
    tools: int
    total_input: int

    @property
    def remaining_input(self) -> int:
        return max(0, self.input_limit - self.total_input)


class TokenCounter:
    """Count model text and tool schemas with tiktoken when available."""

    def __init__(self, model: str = "gpt-4o") -> None:
        self.model = model
        self._encoding = None
        if tiktoken is not None:
            try:
                self._encoding = tiktoken.encoding_for_model(model)
            except Exception:
                # Some tiktoken models fetch their vocabulary lazily. Offline CLI
                # operations must still use the deterministic conservative fallback.
                self._encoding = None

    def count_text(self, text: str) -> int:
        if not text:
            return 0
        if self._encoding is not None:
            return len(self._encoding.encode(text))
        ascii_count = sum(1 for char in text if ord(char) < 128)
        non_ascii = len(text) - ascii_count
        return max(1, (ascii_count + 3) // 4 + non_ascii)

    def count_message(self, message: BaseMessage) -> int:
        model_message = langchain_to_model_message(message)
        payload: dict[str, Any] = {
            "role": model_message.role,
            "content": model_message.content or "",
        }
        if model_message.tool_calls:
            payload["tool_calls"] = model_message.tool_calls
        if model_message.tool_call_id:
            payload["tool_call_id"] = model_message.tool_call_id
        if model_message.name:
            payload["name"] = model_message.name
        return self.count_text(json.dumps(payload, ensure_ascii=False)) + 4

    def count_messages(self, messages: list[BaseMessage]) -> int:
        return sum(self.count_message(message) for message in messages)

    def count_tools(self, tools: list[ToolDefinition]) -> int:
        serializable = [tool_definition_to_openai(tool) for tool in tools]
        return self.count_text(json.dumps(serializable, ensure_ascii=False))


class BudgetPlanner:
    """Allocate context window space across messages, tools and model output."""

    def __init__(
        self,
        context_window: int = 8000,
        *,
        output_reserve: int = 1024,
        reserve_tokens: int = 256,
    ) -> None:
        if context_window <= output_reserve + reserve_tokens:
            raise ValueError("Context window is too small for output and safety reserves")
        self.context_window = context_window
        self.output_reserve = output_reserve
        self.reserve_tokens = reserve_tokens

    @property
    def input_limit(self) -> int:
        return self.context_window - self.output_reserve - self.reserve_tokens

    def plan(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
        counter: TokenCounter | None = None,
    ) -> BudgetPlan:
        token_counter = counter or TokenCounter()
        message_tokens = token_counter.count_messages(messages)
        tool_tokens = token_counter.count_tools(tools)
        return BudgetPlan(
            context_window=self.context_window,
            input_limit=self.input_limit,
            output_reserve=self.output_reserve,
            messages=message_tokens,
            tools=tool_tokens,
            total_input=message_tokens + tool_tokens,
        )

    def require_fit(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
        counter: TokenCounter | None = None,
    ) -> BudgetPlan:
        plan = self.plan(messages, tools, counter)
        if plan.total_input > plan.input_limit:
            raise ContextBudgetExceeded(
                "Estimated context exceeds the token budget; "
                f"messages={plan.messages}, tools={plan.tools}, "
                f"input_limit={plan.input_limit}"
            )
        return plan
