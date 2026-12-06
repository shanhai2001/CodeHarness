"""Tests for hook system."""
import pytest
import asyncio

from codeharness.hooks import (
    AuditLoggerHook,
    Hook,
    HookContext,
    HookEvent,
    HookRegistry,
    RateLimitHook,
    ValidationHook,
    create_audit_hooks,
    create_rate_limit_hook,
    create_validation_hook,
)


def test_hook_context_get_set():
    """Test hook context get/set."""
    context = HookContext(
        event=HookEvent.BEFORE_TOOL_CALL,
        data={"tool": "read_file"},
    )

    assert context.get("tool") == "read_file"
    assert context.get("missing", "default") == "default"

    context.set("result", "success")
    assert context.get("result") == "success"


@pytest.mark.asyncio
async def test_hook_execute_sync():
    """Test executing synchronous hook."""
    called = []

    def handler(ctx: HookContext):
        called.append(ctx.get("value"))

    hook = Hook(
        name="test",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=handler,
    )

    context = HookContext(event=HookEvent.BEFORE_TOOL_CALL, data={"value": 42})
    await hook.execute(context)

    assert called == [42]


@pytest.mark.asyncio
async def test_hook_execute_async():
    """Test executing asynchronous hook."""
    called = []

    async def handler(ctx: HookContext):
        await asyncio.sleep(0.01)
        called.append(ctx.get("value"))

    hook = Hook(
        name="test",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=handler,
    )

    context = HookContext(event=HookEvent.BEFORE_TOOL_CALL, data={"value": 42})
    await hook.execute(context)

    assert called == [42]


@pytest.mark.asyncio
async def test_hook_disabled():
    """Test disabled hook is not executed."""
    called = []

    def handler(ctx: HookContext):
        called.append("executed")

    hook = Hook(
        name="test",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=handler,
        enabled=False,
    )

    context = HookContext(event=HookEvent.BEFORE_TOOL_CALL, data={})
    await hook.execute(context)

    assert called == []


def test_hook_registry_register():
    """Test registering hooks."""
    registry = HookRegistry()

    hook = Hook(
        name="test",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=lambda ctx: None,
    )

    registry.register(hook)

    hooks = registry.get_hooks(HookEvent.BEFORE_TOOL_CALL)
    assert len(hooks) == 1
    assert hooks[0].name == "test"


def test_hook_registry_unregister_by_event():
    """Test unregistering hook from specific event."""
    registry = HookRegistry()

    hook = Hook(
        name="test",
        event=HookEvent.BEFORE_TOOL_CALL,
        handler=lambda ctx: None,
    )

    registry.register(hook)
    registry.unregister("test", HookEvent.BEFORE_TOOL_CALL)

    hooks = registry.get_hooks(HookEvent.BEFORE_TOOL_CALL)
    assert len(hooks) == 0


def test_hook_registry_unregister_all():
    """Test unregistering hook from all events."""
    registry = HookRegistry()

    hook1 = Hook(name="test", event=HookEvent.BEFORE_TOOL_CALL, handler=lambda ctx: None)
    hook2 = Hook(name="test", event=HookEvent.AFTER_TOOL_CALL, handler=lambda ctx: None)

    registry.register(hook1)
    registry.register(hook2)
    registry.unregister("test")

    assert len(registry.get_hooks(HookEvent.BEFORE_TOOL_CALL)) == 0
    assert len(registry.get_hooks(HookEvent.AFTER_TOOL_CALL)) == 0


@pytest.mark.asyncio
async def test_hook_registry_trigger():
    """Test triggering hooks."""
    registry = HookRegistry()

    results = []

    def handler(ctx: HookContext):
        results.append(ctx.get("value"))

    hook = Hook(name="test", event=HookEvent.BEFORE_TOOL_CALL, handler=handler)
    registry.register(hook)

    context = await registry.trigger(HookEvent.BEFORE_TOOL_CALL, {"value": 42})

    assert results == [42]
    assert context.get("value") == 42


@pytest.mark.asyncio
async def test_hook_registry_trigger_multiple():
    """Test triggering multiple hooks."""
    registry = HookRegistry()

    results = []

    def handler1(ctx: HookContext):
        results.append(1)

    def handler2(ctx: HookContext):
        results.append(2)

    registry.register(Hook(name="h1", event=HookEvent.BEFORE_TOOL_CALL, handler=handler1))
    registry.register(Hook(name="h2", event=HookEvent.BEFORE_TOOL_CALL, handler=handler2))

    await registry.trigger(HookEvent.BEFORE_TOOL_CALL)

    assert results == [1, 2]


@pytest.mark.asyncio
async def test_hook_registry_trigger_with_error():
    """Test that one hook error doesn't stop others."""
    registry = HookRegistry()

    results = []

    def failing_handler(ctx: HookContext):
        raise RuntimeError("Hook failed")

    def success_handler(ctx: HookContext):
        results.append("success")

    registry.register(Hook(name="fail", event=HookEvent.BEFORE_TOOL_CALL, handler=failing_handler))
    registry.register(Hook(name="success", event=HookEvent.BEFORE_TOOL_CALL, handler=success_handler))

    context = await registry.trigger(HookEvent.BEFORE_TOOL_CALL)

    # Second hook should still execute
    assert results == ["success"]
    # Error should be recorded in context
    assert "hook_error_fail" in context.data


def test_hook_registry_clear():
    """Test clearing all hooks."""
    registry = HookRegistry()

    registry.register(Hook(name="test", event=HookEvent.BEFORE_TOOL_CALL, handler=lambda ctx: None))
    registry.clear()

    assert len(registry.get_hooks(HookEvent.BEFORE_TOOL_CALL)) == 0


@pytest.mark.asyncio
async def test_audit_logger_hook():
    """Test audit logger hook."""
    logger = AuditLoggerHook()

    # Before tool call
    context = HookContext(
        event=HookEvent.BEFORE_TOOL_CALL,
        data={"tool_name": "read_file", "arguments": {"path": "test.txt"}},
    )
    await logger.before_tool_call(context)

    # After tool call
    context = HookContext(
        event=HookEvent.AFTER_TOOL_CALL,
        data={"tool_name": "read_file", "result": "file content"},
    )
    await logger.after_tool_call(context)

    logs = logger.get_logs()
    assert len(logs) == 2
    assert logs[0]["event"] == "before_tool_call"
    assert logs[1]["event"] == "after_tool_call"


@pytest.mark.asyncio
async def test_rate_limit_hook():
    """Test rate limit hook."""
    limiter = RateLimitHook(max_calls_per_minute=2)

    context = HookContext(
        event=HookEvent.BEFORE_TOOL_CALL,
        data={"tool_name": "test_tool"},
    )

    # First two calls should succeed
    await limiter.before_tool_call(context)
    await limiter.before_tool_call(context)

    # Third call should fail
    with pytest.raises(RuntimeError, match="Rate limit exceeded"):
        await limiter.before_tool_call(context)


@pytest.mark.asyncio
async def test_validation_hook():
    """Test validation hook."""
    validator = ValidationHook()

    # Add validator that checks for required field
    validator.add_validator("read_file", lambda args: "path" in args)

    # Valid arguments
    context = HookContext(
        event=HookEvent.BEFORE_TOOL_CALL,
        data={"tool_name": "read_file", "arguments": {"path": "test.txt"}},
    )
    await validator.before_tool_call(context)

    # Invalid arguments
    context = HookContext(
        event=HookEvent.BEFORE_TOOL_CALL,
        data={"tool_name": "read_file", "arguments": {}},
    )
    with pytest.raises(ValueError, match="Invalid arguments"):
        await validator.before_tool_call(context)


def test_create_audit_hooks():
    """Test creating audit hooks."""
    logger = AuditLoggerHook()
    hooks = create_audit_hooks(logger)

    assert len(hooks) == 2
    assert hooks[0].event == HookEvent.BEFORE_TOOL_CALL
    assert hooks[1].event == HookEvent.AFTER_TOOL_CALL


def test_create_rate_limit_hook():
    """Test creating rate limit hook."""
    limiter = RateLimitHook()
    hook = create_rate_limit_hook(limiter)

    assert hook.name == "rate_limit"
    assert hook.event == HookEvent.BEFORE_TOOL_CALL


def test_create_validation_hook():
    """Test creating validation hook."""
    validator = ValidationHook()
    hook = create_validation_hook(validator)

    assert hook.name == "validation"
    assert hook.event == HookEvent.BEFORE_TOOL_CALL
