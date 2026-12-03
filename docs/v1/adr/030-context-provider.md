# ADR-030: Context Provider Integration

**Status**: Accepted
**Date**: 2026-12-02
**Related**: runtime.md P1-09, security.md P1-09, contracts.md P1-09

## Context

V0.1 requires extensibility for injecting additional context into agent prompts beyond messages and tool schemas. Use cases include:
- Project documentation references
- Relevant code snippets
- External API specifications
- User preferences or task context
- Future: MCP resources, Skill context, long-term memory retrieval (V0.2+)

ContextProvider must integrate with the existing RuntimeRunner, respect checkpoint boundaries, avoid external information leakage through persistence or model calls, and maintain fail-closed security for credential protection.

## Decision

### 1. Protocol Definition

`ContextProvider` protocol in `contracts/context.py`:

```python
class ContextProvider(Protocol):
    async def provide(self, request: ContextRequest) -> list[ContextItem]:
        """Gather context items. May perform I/O, must respect cancellation."""
```

**ContextRequest** fields (frozen Pydantic model):
- `run_id`: StrictStr
- `session_id`: StrictStr
- `workspace_id`: StrictStr
- `user_message`: StrictStr
- `max_items`: int (default 10)
- `max_bytes_per_item`: int (default 2000)

**ContextItem** fields (frozen Pydantic model):
- `source`: StrictStr (provider name, file path, etc.)
- `content`: StrictStr (reference data content)
- `trust_level`: Literal["trusted", "untrusted"]
- `metadata`: dict[str, Any] (default empty dict)

**ReferenceBlock** in `messages.py` (injected into user messages by context builder):
```python
class ReferenceBlock:
    type: Literal["reference"] = "reference"
    source: StrictStr
    content: StrictStr
    trust_level: Literal["trusted", "untrusted"]
    metadata: dict[str, Any]
```

### 2. RuntimeRunner Integration

**Construction**: `RuntimeRunner.__init__` accepts optional `context_providers: Sequence[Any]` and `context_data_guard: Callable[[Any], bool] | None`. When `context_providers` is non-empty, `context_data_guard` is **required** (raises ValueError if missing). Guard is synchronous callable returning bool.

**Invocation Timing**:
- Providers called within `_model` node when `context_snapshot` is None in graph state.
- Fresh runs (`_is_recovery=False`): providers invoked on first model call.
- Recovery runs (`_is_recovery=True`): if `context_snapshot` is None but `context_providers` configured and `thread_id` exists, fail closed with `PERSISTENCE_FAILED` (prevents blind re-invocation after crash).

**Fail-Closed Audit**:
- New items audited via `context_data_guard(item.model_dump(mode="json"))` before checkpoint write or model call.
- Recovered snapshot items re-audited before model call; rejection returns `PERSISTENCE_FAILED`.
- Guard rejection during gather returns `MODEL_ERROR`.
- Guard is synchronous bool function; False means rejection (fail closed).
- Guard cannot recognize unknown secrets; caller must supply all known credential values.

**Concurrency & Cleanup**:
- Providers invoked concurrently via individual `asyncio.create_task()` calls.
- External cancellation propagates to all providers.
- Provider self-cancellation (raises CancelledError) or failure cancels all sibling providers immediately.
- First provider failure or timeout cancels remaining tasks with bounded 1-second cleanup wait.
- Cleanup failure (tasks don't stop within 1 second) raises `ContextError` and tracks unconfirmed tasks in `_unsettled_context_providers`.
- All provider failures cause explicit `ContextError`; no silent degradation or partial context.

### 3. Snapshot & Recovery

**Snapshot Structure**:
`context_snapshot` is a list in graph state: `list[dict]` where each dict is `ContextItem.model_dump(mode="json")`.

**Persistence**:
- `context_snapshot` added to LangGraph TypedDict state schema as `list[dict] | None`.
- Empty list `[]` persists as `[]` (not None).
- Snapshot written to checkpoint on first model node completion if providers configured.

**Recovery**:
- On recovery (`_is_recovery=True`), if `context_snapshot` is None but providers configured and thread_id exists, fail with `PERSISTENCE_FAILED` (prevents blind re-invocation).
- If `context_snapshot` exists, deserialize items and **re-audit** via `context_data_guard` before model call.
- Audit failure on recovery returns `PERSISTENCE_FAILED`.
- Providers **not re-invoked** on recovery (snapshot reused).

### 4. Security Boundaries

**Trust Propagation**:
- `trust_level="trusted"` only for items from verified configuration or internal system context.
- External URLs, MCP responses, model-generated references → `trust_level="untrusted"`.
- Trust field preserved through snapshot/recovery; **does not escalate** via persistence.

**Credential Protection**:
- `context_data_guard` enforces fail-closed credential audit: known API keys, tokens, secrets rejected before model call or checkpoint write.
- Guard applied to: (1) freshly gathered items, (2) items recovered from snapshot.
- Non-persistent runs (no checkpointer) also require audit when providers configured.
- Unknown credentials cannot be detected; guard scope limited to caller-provided known values.

**Metadata**:
- `metadata` dict preserved in items; not stripped before model call (sent as part of ReferenceBlock).
- Caller must ensure metadata does not contain sensitive values requiring redaction.

### 5. Implementation Constraints

**No Silent Failures**:
- Provider exceptions (timeout, network error, invalid return) cause `ContextError` and cancel all siblings.
- All provider failures stop run with `CONTEXT_ERROR` stop reason.
- Audit rejection returns `MODEL_ERROR` (gather path) or `PERSISTENCE_FAILED` (recovery path).

**No Implicit Escalation**:
- ContextProvider is trusted, cooperative in-process code; runs with full process privileges without technical isolation.
- Providers receive immutable request data; must not call back into RuntimeRunner, access Workspace, execute tools, or trigger side effects by contract.
- No permission boundaries enforce these constraints; providers must be supplied by trusted composition root.

**Budget Enforcement**:
- Runtime enforces `max_items` (default 10, hard limit in runner: reject if > 10 providers or items > request.max_items).
- Runtime enforces `max_bytes_per_item` (default 2000, check UTF-8 byte length).
- Runtime enforces total bytes limit (100000 bytes across all items).
- Over-budget causes `ContextError`, not silent truncation.

## Consequences

**Positive**:
- Clean extension point for V0.2 Mem0 integration, V0.3 MCP/Skill, without modifying core runtime.
- Explicit trust_level/metadata fields enable future policy decisions.
- Fail-closed credential audit prevents silent leakage through checkpoints or model calls.
- Snapshot reuse avoids redundant external calls on recovery, improving performance and consistency.

**Negative**:
- Providers called only when `context_snapshot` is None; dynamic re-fetch on later turns requires explicit run restart or future compaction strategy.
- Credential guard scope limited to known values; unknown secrets not detectable.

**Risks**:
- Provider hangs or resource leaks: mitigated by cancellation propagation and timeout enforcement at runner level.
- Checkpoint size growth with large context: V0.1 accepts limit; V0.2 compaction addresses.
- Trust field misuse (marking untrusted as trusted): `trust_level` is reference data for future policy; not enforced as security boundary in V0.1.

## Verification

**Tests (Python 3.10/3.14, 506 passed)**:
- Real RuntimeRunner + fake provider + real OpenAI SDK + httpx MockTransport capture actual HTTP request content.
- ReferenceBlock JSON encoding (format: `[REF] <JSON object>`), special characters, Unicode handling.
- Sync exception, non-coroutine, provider self-cancel propagates to all siblings confirmed.
- Empty snapshot persistence, non-empty snapshot recovery, fail-closed audit on recovery path.
- External cancel vs. provider self-cancel distinction.

**Coverage**:
- ✅ Protocol definition and integration contract
- ✅ First invocation when snapshot is None, later reuse when snapshot exists
- ✅ Concurrent gather with individual task creation
- ✅ Fail-closed credential audit (new items + recovered snapshot)
- ✅ Persistence and recovery of empty/non-empty snapshots
- ✅ Cleanup on error, cancel, non-coroutine

**Limitations**:
- ❌ Real external HTTP call not tested (only mocked transport)
- ❌ MCP/Skill integration deferred to V0.3
- ❌ Compaction strategy deferred to V0.2
- ❌ Dynamic re-fetch on later iterations (requires design decision)

**Real model smoke test**: qwen-plus with fixed short text, 256 token output limit, single request successful; no project content sent.

## Alternatives Considered

**A1: Inject context via pre-built messages**
- Rejected: loses structured metadata (source, trust_level, metadata), harder to filter or compress later.

**A2: Re-invoke providers on every iteration**
- Rejected: redundant I/O, inconsistent results on recovery, harder to reason about idempotency.

**A3: Store context in business DB, not checkpoint**
- Rejected: breaks checkpoint self-contained recovery, adds cross-DB consistency burden.

## Notes

- Snapshot is list, not dict with schema_version wrapper.
- Recovery detection uses `_is_recovery` flag set by `recover_tool()` and `resume()`, not iteration counter.
- Provider self-cancellation (raises CancelledError) cancels all sibling providers; external cancellation also cancels all providers.
- All provider failures cause explicit failure; no optional/required distinction in V0.1.
- Guard is synchronous bool function, not async.
- metadata preserved in ReferenceBlock, not stripped before model call.
