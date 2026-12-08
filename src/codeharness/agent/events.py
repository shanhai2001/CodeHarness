"""Event system for agent execution."""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class EventType(str, Enum):
    """Event types."""

    RUN_STARTED = "run.started"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"

    MODEL_STARTED = "model.started"
    MODEL_COMPLETED = "model.completed"
    MODEL_STREAM_CHUNK = "model.stream.chunk"

    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"

    INTERACTION_REQUESTED = "interaction.requested"
    INTERACTION_ANSWERED = "interaction.answered"

    SUBAGENT_STARTED = "subagent.started"
    SUBAGENT_COMPLETED = "subagent.completed"
    SUBAGENT_FAILED = "subagent.failed"
    SUBAGENT_APPROVAL_REQUESTED = "subagent.approval.requested"
    SUBAGENT_APPROVAL_ANSWERED = "subagent.approval.answered"

    PLAN_UPDATED = "plan.updated"


@dataclass
class Event:
    """Agent execution event."""

    type: EventType
    timestamp: datetime
    data: dict[str, Any]


class EventBus:
    """Simple in-memory event bus."""

    def __init__(self) -> None:
        """Initialize event bus."""
        self._handlers: dict[EventType, list] = {}

    def subscribe(self, event_type: EventType, handler) -> None:
        """
        Subscribe to an event type.

        Args:
            event_type: Type of event to listen for
            handler: Callable that takes an Event
        """
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def publish(self, event: Event) -> None:
        """
        Publish an event to all subscribers.

        Args:
            event: Event to publish
        """
        if event.type in self._handlers:
            for handler in self._handlers[event.type]:
                try:
                    handler(event)
                except Exception:
                    # Don't let handler errors break the system
                    pass

    def clear(self) -> None:
        """Clear all subscriptions."""
        self._handlers.clear()
