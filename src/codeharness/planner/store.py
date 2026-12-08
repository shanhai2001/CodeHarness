"""Storage contract for the latest plan snapshot of one run."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class StoredPlan:
    """The persisted plan snapshot, excluding derived state."""

    run_id: str
    revision: int
    tasks: list[dict[str, Any]] = field(default_factory=list)
    retired_task_ids: list[str] = field(default_factory=list)
    explanation: str | None = None
    updated_at: datetime | None = None


class PlanStore(Protocol):
    """Persistence operations required by PlanManager."""

    async def load(self, run_id: str) -> StoredPlan | None:
        """Return the latest snapshot or None when the run has no plan."""
        ...

    async def save(
        self,
        run_id: str,
        *,
        tasks: list[dict[str, Any]],
        retired_task_ids: list[str],
        explanation: str | None,
        expected_revision: int,
    ) -> StoredPlan:
        """Atomically replace the plan, raising PlanError on revision conflict."""
        ...
