# Migration Guide: V0.1 to V0.2

This guide helps you migrate from CodeHarness V0.1 to V0.2.

## Overview

V0.2 adds multi-turn conversation support while maintaining **full backward compatibility** with V0.1. All V0.1 code continues to work without changes.

## What's New

- **Multi-turn conversations**: Continue conversations across multiple turns
- **Interactive mode**: REPL-style interface
- **Session management**: Save and resume conversation history
- **StateGraph**: LangGraph-based execution
- **Context management**: Automatic token window management
- **Enhanced CLI**: Rich rendering with colors and progress indicators

## Backward Compatibility

✅ **V0.1 code works without changes**
- `AgentService` still available
- Same API and behavior
- All V0.1 tests passing
- Zero breaking changes

## Migration Options

### Option 1: Keep Using V0.1 (Recommended for Stability)

If you're happy with single-turn execution, **no changes needed**:

```python
from codeharness.agent.service import AgentService, RunRequest

# This still works exactly as before
service = AgentService(...)
result = await service.execute(request)
```

### Option 2: Migrate to V0.2 (For Multi-turn)

If you want multi-turn conversations:

**Before (V0.1)**:
```python
from codeharness.agent.service import AgentService, RunRequest

service = AgentService(
    model_provider=model_provider,
    tool_registry=tool_registry,
    tool_executor=tool_executor,
    session_repo=session_repo,
    run_repo=run_repo,
    event_bus=event_bus,
)

request = RunRequest(
    workspace_path=workspace_path,
    user_message="What files are here?",
    workspace_id="my-workspace",
)

result = await service.execute(request)
```

**After (V0.2)**:
```python
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest

# Same initialization, different class
service = AgentServiceV2(
    model_provider=model_provider,
    tool_registry=tool_registry,
    tool_executor=tool_executor,
    session_repo=session_repo,
    run_repo=run_repo,
    event_bus=event_bus,
    # Optional: custom checkpoint path
    checkpoint_path="./checkpoints.db",
)

# First turn - same as V0.1
request1 = RunRequest(
    workspace_path=workspace_path,
    user_message="What files are here?",
    workspace_id="my-workspace",
)
result1 = await service.execute(request1)

# Second turn - NEW in V0.2: load history
request2 = RunRequest(
    workspace_path=workspace_path,
    user_message="Read main.py",
    workspace_id="my-workspace",
    session_id=result1.run_id,  # Link to previous turn
)
result2 = await service.execute(request2, load_history=True)
```

### Option 3: Use Both (Gradual Migration)

You can use both V0.1 and V0.2 in the same codebase:

```python
from codeharness.agent.service import AgentService
from codeharness.agent.service_v2 import AgentServiceV2

# V0.1 for simple tasks
simple_service = AgentService(...)
simple_result = await simple_service.execute(simple_request)

# V0.2 for conversations
conversation_service = AgentServiceV2(...)
result1 = await conversation_service.execute(request1)
result2 = await conversation_service.execute(request2, load_history=True)
```

## CLI Changes

### V0.1 Commands (Still Work)

```bash
# Single command execution
codeharness start "What does this code do?"
```

### V0.2 Commands (New)

```bash
# Interactive mode
codeharness interactive

# List sessions
codeharness sessions

# Resume session (coming soon)
codeharness resume <session-id>
```

## Key API Differences

### RunRequest

**V0.1**: Only needed `workspace_path`, `user_message`, `workspace_id`

**V0.2**: Same, plus optional `session_id` for continuation:
```python
request = RunRequest(
    workspace_path=workspace_path,
    user_message="Continue...",
    workspace_id="my-workspace",
    session_id="previous-session-id",  # NEW
)
```

### AgentService.execute()

**V0.1**:
```python
result = await service.execute(request)
```

**V0.2**:
```python
# Same for single turn
result = await service.execute(request)

# NEW: Load history for multi-turn
result = await service.execute(request, load_history=True)
```

### New Methods in V0.2

```python
# Resume a session
result = await service.resume(
    session_id="existing-session",
    user_message="Continue from here"
)
```

## Database Changes

V0.2 uses the **same database schema** as V0.1, with one addition:
- Checkpoint storage (optional, for resume capability)

**Migration**: None needed! Existing databases work as-is.

## Testing

V0.2 includes **all V0.1 tests** plus 9 new tests:

```bash
# Run V0.1 tests (still passing)
pytest tests/unit/test_service.py

# Run V0.2 tests
pytest tests/unit/test_graph.py
pytest tests/unit/test_session_manager.py

# Run all
pytest
```

## Common Migration Patterns

### Pattern 1: Single Request → Multi-turn

**Before (V0.1)**:
```python
result = await service.execute(
    RunRequest(
        workspace_path=workspace,
        user_message="Read and explain main.py",
        workspace_id="ws1",
    )
)
```

**After (V0.2)** - Split into conversation:
```python
# Turn 1: Read
result1 = await service.execute(
    RunRequest(
        workspace_path=workspace,
        user_message="Read main.py",
        workspace_id="ws1",
    )
)

# Turn 2: Explain (with context from Turn 1)
result2 = await service.execute(
    RunRequest(
        workspace_path=workspace,
        user_message="Explain what it does",
        workspace_id="ws1",
        session_id=result1.run_id,
    ),
    load_history=True,
)
```

### Pattern 2: CLI Script → Interactive

**Before (V0.1)**:
```bash
codeharness start "Task 1"
codeharness start "Task 2"
codeharness start "Task 3"
```

**After (V0.2)**:
```bash
codeharness interactive
# Then interactively:
> Task 1
> Task 2 (with context from 1)
> Task 3 (with context from 1 and 2)
```

## Performance Considerations

### Token Usage

V0.2 with `load_history=True` sends more tokens (includes history):
- **V0.1**: Only current message
- **V0.2**: Current message + history

**Optimization**: Context is automatically trimmed to fit token limits (default 8000 tokens).

### Response Time

- **V0.1**: ~Same as before
- **V0.2 (single turn)**: Slight overhead (~5-10ms) for StateGraph
- **V0.2 (multi-turn)**: Additional overhead for history loading (~20-50ms)

## Troubleshooting

### "Module 'service_v2' not found"

Make sure you've installed the latest version:
```bash
pip install -e ".[dev]"
```

### "Session history is empty"

If `load_history=True` returns no history:
- Check that `session_id` is correct
- Ensure previous runs completed successfully
- Verify database connection

### "Context window exceeded"

If you get token limit errors:
- Context is automatically trimmed to 8000 tokens
- Adjust with `ContextWindowManager(max_tokens=...)`
- Or use fewer history turns

## Best Practices

1. **Start with V0.1** for simple automation
2. **Upgrade to V0.2** when you need conversations
3. **Test both** if migrating gradually
4. **Use interactive mode** for exploratory tasks
5. **Use programmatic API** for automation

## Need Help?

- Check [README.md](README.md) for examples
- See [QUICKSTART.md](QUICKSTART.md) for setup
- Review tests in `tests/unit/test_graph.py`
- Run demo: `python examples/demo_v2.py`

## Summary

✅ **V0.1 still works** - no forced migration  
✅ **V0.2 adds features** - opt-in multi-turn  
✅ **Zero breaking changes** - gradual adoption  
✅ **Same tools** - no tool changes  
✅ **Better UX** - interactive mode  

Migrate at your own pace! 🚀
