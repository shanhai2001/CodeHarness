"""Hook system for intercepting and extending behavior."""
import asyncio
import importlib
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Coroutine


class HookEvent(Enum):
    """Hook event types."""

    # Agent lifecycle
    BEFORE_RUN = "before_run"
    AFTER_RUN = "after_run"
    RUN_FAILED = "run_failed"

    # Tool execution
    BEFORE_TOOL_CALL = "before_tool_call"
    AFTER_TOOL_CALL = "after_tool_call"
    TOOL_FAILED = "tool_failed"

    # Model interaction
    BEFORE_MODEL_CALL = "before_model_call"
    AFTER_MODEL_CALL = "after_model_call"
    MODEL_FAILED = "model_failed"

    # Context management
    BEFORE_CONTEXT_BUILD = "before_context_build"
    AFTER_CONTEXT_BUILD = "after_context_build"


@dataclass
class HookContext:
    """Context passed to hooks."""

    event: HookEvent
    data: dict[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        """Get data value."""
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Set data value."""
        self.data[key] = value


HookHandler = Callable[[HookContext], Coroutine[Any, Any, None] | None]


@dataclass
class Hook:
    """Hook definition."""

    name: str
    event: HookEvent
    handler: HookHandler
    enabled: bool = True
    timeout: float = 10.0

    async def execute(self, context: HookContext) -> None:
        """
        Execute hook handler.

        Args:
            context: Hook context
        """
        if not self.enabled:
            return

        result = self.handler(context)

        # Handle both sync and async handlers
        if result is not None:
            await asyncio.wait_for(result, timeout=self.timeout)


class HookRegistry:
    """Registry for managing hooks."""

    def __init__(self):
        """Initialize empty registry."""
        self._hooks: dict[HookEvent, list[Hook]] = {}

    def register(self, hook: Hook) -> None:
        """
        Register a hook.

        Args:
            hook: Hook to register
        """
        if hook.event not in self._hooks:
            self._hooks[hook.event] = []

        self._hooks[hook.event].append(hook)

    def unregister(self, name: str, event: HookEvent | None = None) -> None:
        """
        Unregister hook(s) by name.

        Args:
            name: Hook name
            event: Optional event type to filter
        """
        if event:
            # Remove from specific event
            if event in self._hooks:
                self._hooks[event] = [h for h in self._hooks[event] if h.name != name]
        else:
            # Remove from all events
            for event_type in self._hooks:
                self._hooks[event_type] = [h for h in self._hooks[event_type] if h.name != name]

    def get_hooks(self, event: HookEvent) -> list[Hook]:
        """
        Get hooks for event.

        Args:
            event: Event type

        Returns:
            List of hooks for event
        """
        return self._hooks.get(event, [])

    async def trigger(self, event: HookEvent, data: dict[str, Any] | None = None) -> HookContext:
        """
        Trigger hooks for event.

        Args:
            event: Event type
            data: Event data

        Returns:
            Hook context (potentially modified by hooks)
        """
        context = HookContext(event=event, data=data or {})

        hooks = self.get_hooks(event)

        for hook in hooks:
            try:
                await hook.execute(context)
            except TimeoutError:
                context.set(f"hook_timeout_{hook.name}", True)
            except Exception as e:
                # Log error but continue with other hooks
                context.set(f"hook_error_{hook.name}", str(e))

        return context

    def clear(self) -> None:
        """Clear all hooks."""
        self._hooks.clear()

    def load_python_hooks(self, configurations: list[dict[str, Any]]) -> int:
        """Load user-trusted Python hook classes from explicit configuration."""
        loaded = 0
        for config in configurations:
            if not config.get("enabled", True) or config.get("type") != "python":
                continue
            module = importlib.import_module(str(config["module"]))
            hook_class = getattr(module, str(config["class"]))
            instance = hook_class()
            timeout = float(config.get("timeout", 10))
            for event_name in config.get("events", []):
                event = HookEvent(str(event_name))
                handler = getattr(instance, str(event_name), None)
                if handler is None:
                    continue
                self.register(
                    Hook(
                        name=f"{config['name']}:{event_name}",
                        event=event,
                        handler=handler,
                        timeout=timeout,
                    )
                )
                loaded += 1
        return loaded


# Built-in hooks

class AuditLoggerHook:
    """
    Built-in hook for auditing tool calls.

    Logs all tool executions for security and debugging.
    """

    def __init__(self, log_file: str | None = None):
        """
        Initialize audit logger.

        Args:
            log_file: Optional log file path
        """
        self.log_file = log_file
        self.logs: list[dict[str, Any]] = []

    async def before_tool_call(self, context: HookContext) -> None:
        """Log before tool call."""
        log_entry = {
            "event": "before_tool_call",
            "tool": context.get("tool_name"),
            "arguments": context.get("arguments"),
            "timestamp": context.get("timestamp"),
        }
        self.logs.append(log_entry)

    async def after_tool_call(self, context: HookContext) -> None:
        """Log after tool call."""
        log_entry = {
            "event": "after_tool_call",
            "tool": context.get("tool_name"),
            "result": context.get("result"),
            "duration": context.get("duration"),
            "timestamp": context.get("timestamp"),
        }
        self.logs.append(log_entry)

    def get_logs(self) -> list[dict[str, Any]]:
        """Get audit logs."""
        return self.logs.copy()


class RateLimitHook:
    """
    Built-in hook for rate limiting tool calls.

    Prevents tools from being called too frequently.
    """

    def __init__(self, max_calls_per_minute: int = 60):
        """
        Initialize rate limiter.

        Args:
            max_calls_per_minute: Maximum calls per minute
        """
        self.max_calls_per_minute = max_calls_per_minute
        self.call_history: dict[str, list[float]] = {}

    async def before_tool_call(self, context: HookContext) -> None:
        """Check rate limit before tool call."""
        import time

        tool_name = context.get("tool_name")
        if not tool_name:
            return

        now = time.time()

        # Initialize history for this tool
        if tool_name not in self.call_history:
            self.call_history[tool_name] = []

        # Remove calls older than 1 minute
        self.call_history[tool_name] = [
            t for t in self.call_history[tool_name]
            if now - t < 60
        ]

        # Check limit
        if len(self.call_history[tool_name]) >= self.max_calls_per_minute:
            raise RuntimeError(f"Rate limit exceeded for {tool_name}")

        # Record this call
        self.call_history[tool_name].append(now)


class ValidationHook:
    """
    Built-in hook for validating tool arguments.

    Ensures tool arguments meet requirements before execution.
    """

    def __init__(self, validators: dict[str, Callable[[dict], bool]] | None = None):
        """
        Initialize validation hook.

        Args:
            validators: Dict of tool_name -> validation function
        """
        self.validators = validators or {}

    def add_validator(self, tool_name: str, validator: Callable[[dict], bool]) -> None:
        """
        Add validator for tool.

        Args:
            tool_name: Tool name
            validator: Validation function
        """
        self.validators[tool_name] = validator

    async def before_tool_call(self, context: HookContext) -> None:
        """Validate tool arguments."""
        tool_name = context.get("tool_name")
        arguments = context.get("arguments", {})

        if tool_name in self.validators:
            validator = self.validators[tool_name]

            if not validator(arguments):
                raise ValueError(f"Invalid arguments for {tool_name}")


def create_audit_hooks(logger: AuditLoggerHook) -> list[Hook]:
    """
    Create audit logger hooks.

    Args:
        logger: Audit logger instance

    Returns:
        List of hooks
    """
    return [
        Hook(
            name="audit_before_tool",
            event=HookEvent.BEFORE_TOOL_CALL,
            handler=logger.before_tool_call,
        ),
        Hook(
            name="audit_after_tool",
            event=HookEvent.AFTER_TOOL_CALL,
            handler=logger.after_tool_call,
        ),
    ]


def create_rate_limit_hook(limiter: RateLimitHook) -> Hook:
    """
    Create rate limit hook.

    Args:
        limiter: Rate limiter instance

    Returns:
        Hook
    """
    return Hook(
        name="rate_limit",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=limiter.before_tool_call,
    )


def create_validation_hook(validator: ValidationHook) -> Hook:
    """
    Create validation hook.

    Args:
        validator: Validator instance

    Returns:
        Hook
    """
    return Hook(
        name="validation",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=validator.before_tool_call,
    )
