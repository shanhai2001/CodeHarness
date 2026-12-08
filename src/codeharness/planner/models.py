"""Planner data models and error types."""
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class TaskStatus(str, Enum):
    """Persisted task status."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PlanTask(BaseModel):
    """One task in a plan snapshot."""

    id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=2000)
    status: TaskStatus = TaskStatus.PENDING
    depends_on: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("id", "description")
    @classmethod
    def not_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("must not be blank")
        return normalized


class Plan(BaseModel):
    """A complete plan snapshot supplied by the model."""

    tasks: list[PlanTask] = Field(default_factory=list, max_length=100)


class PlanError(Exception):
    """A deterministic plan validation or persistence failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class TaskView(BaseModel):
    """A task with derived execution information."""

    id: str
    description: str
    status: TaskStatus
    depends_on: list[str] = Field(default_factory=list)
    derived_status: str
    waiting_on: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)


class PlanProgress(BaseModel):
    """Task counts by persisted status."""

    completed: int = 0
    total: int = 0
    failed: int = 0
    cancelled: int = 0


class PlanSnapshot(BaseModel):
    """The latest plan plus derived state, safe to return to clients."""

    run_id: str
    revision: int
    tasks: list[TaskView] = Field(default_factory=list)
    ready_tasks: list[str] = Field(default_factory=list)
    waiting_tasks: list[str] = Field(default_factory=list)
    blocked_tasks: list[str] = Field(default_factory=list)
    progress: PlanProgress = Field(default_factory=PlanProgress)
    explanation: str | None = None
    retired_task_ids: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None

    def as_event_payload(self) -> dict[str, Any]:
        """Return a JSON-safe plan payload for the run event stream."""
        return self.model_dump(mode="json")
