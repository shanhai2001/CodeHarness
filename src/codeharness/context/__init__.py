"""Context layer - budgeting, compaction and long-term memory."""

from codeharness.context.compaction import (
    CompactionResult,
    ContextCompactor,
    deserialize_messages,
    serialize_messages,
)
from codeharness.context.memory import MemoryService, SensitiveMemoryError
from codeharness.context.token_counter import (
    BudgetPlan,
    BudgetPlanner,
    ContextBudgetExceeded,
    TokenCounter,
)

__all__ = [
    "BudgetPlan",
    "BudgetPlanner",
    "CompactionResult",
    "ContextBudgetExceeded",
    "ContextCompactor",
    "MemoryService",
    "SensitiveMemoryError",
    "TokenCounter",
    "deserialize_messages",
    "serialize_messages",
]
