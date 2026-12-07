"""Fail-open MLflow tracing adapter used at shared execution boundaries."""
import asyncio
import base64
import contextlib
import logging
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_sdk: Any | None = None
_capture_content = True
_lock = threading.RLock()
_metrics: ContextVar["TraceMetrics | None"] = ContextVar(
    "codeharness_trace_metrics",
    default=None,
)
_MAX_ATTRIBUTE_LENGTH = 256
_LOOPBACK_NO_PROXY = ("127.0.0.1", "localhost", "::1")
_TOKEN_USAGE_KEYS = frozenset({"input_tokens", "output_tokens", "total_tokens"})
_COST_KEYS = frozenset({"input_cost", "output_cost", "total_cost"})
_NUMBER_ATTRIBUTES = frozenset(
    {
        "codeharness.tokens.total",
        "codeharness.model.attempt",
        "codeharness.model.ttft_ms",
        "codeharness.tool.output_bytes",
        "codeharness.context.input_tokens",
        "codeharness.context.input_limit",
        "codeharness.context.output_tokens",
        "codeharness.context.before_tokens",
        "codeharness.memory.top_k",
        "codeharness.memory.result_count",
        "codeharness.memory.injected_chars",
        "codeharness.memory.write_count",
        "codeharness.embedding.dimension",
        "codeharness.embedding.batch_size",
        "codeharness.approval.wait_ms",
    }
)
_BOOLEAN_ATTRIBUTES = frozenset(
    {
        "codeharness.model.streaming",
        "codeharness.context.compacted",
        "codeharness.memory.injected",
    }
)
_STRING_ATTRIBUTES = frozenset(
    {
        "codeharness.run_id",
        "codeharness.workspace_id",
        "codeharness.outcome",
        "codeharness.agent.attempt",
        "codeharness.provider.id",
        "codeharness.model.id",
        "codeharness.model.finish_reason",
        "codeharness.model.operation",
        "codeharness.tool.name",
        "codeharness.tool.call_id",
        "codeharness.tool.outcome",
        "codeharness.context.usage_source",
        "codeharness.context.strategy",
        "codeharness.memory.backend",
        "codeharness.memory.operation",
        "codeharness.embedding.model.id",
        "codeharness.approval.kind",
        "codeharness.approval.outcome",
        "codeharness.error.code",
    }
)


def initialize(
    tracking_uri: str,
    experiment_name: str,
    *,
    capture_content: bool = True,
) -> bool:
    """Initialize the global MLflow SDK once.

    Initialization failures never affect CodeHarness execution. The caller owns
    the tracking server lifecycle.
    """
    global _capture_content, _sdk
    with _lock:
        if _sdk is not None:
            _capture_content = capture_content
            return True
        ensure_loopback_no_proxy()
        os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
        os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
        os.environ.setdefault("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "true")
        os.environ.setdefault("MLFLOW_ASYNC_TRACE_LOGGING_MAX_QUEUE_SIZE", "1000")
        os.environ.setdefault("MLFLOW_ASYNC_TRACE_LOGGING_MAX_WORKERS", "2")
        try:
            import mlflow

            mlflow.set_tracking_uri(tracking_uri)
            mlflow.set_experiment(experiment_name)
            enable_async = getattr(getattr(mlflow, "config", None), "enable_async_logging", None)
            if callable(enable_async):
                enable_async()
            _sdk = mlflow
            _capture_content = capture_content
            return True
        except Exception as error:
            # Exception messages can include URLs or credentials; only log the type.
            log.warning("MLflow initialization failed (%s)", type(error).__name__)
            _sdk = None
            return False


def ensure_loopback_no_proxy() -> None:
    """Keep MLflow loopback traffic away from user-configured HTTP proxies."""
    for name in ("NO_PROXY", "no_proxy"):
        existing = [
            value.strip()
            for value in os.environ.get(name, "").split(",")
            if value.strip()
        ]
        combined = list(dict.fromkeys([*existing, *_LOOPBACK_NO_PROXY]))
        os.environ[name] = ",".join(combined)


def is_initialized() -> bool:
    return _sdk is not None


def shutdown() -> None:
    """Best-effort flush. The lifecycle owner terminates the server separately."""
    global _sdk
    with _lock:
        sdk = _sdk
        _sdk = None
    if sdk is None:
        return
    safe_call(getattr(sdk, "flush_trace_async_logging", None))


def safe_call(fn, *args, **kwargs):
    if fn is None:
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        log.debug("MLflow operation failed", exc_info=False)
        return None


def _clean_number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        return value if value >= 0 and value == value and value not in {float("inf"), float("-inf")} else None
    return None


def _clean_usage(value: Any) -> dict[str, int] | None:
    if not isinstance(value, dict) or set(value) != _TOKEN_USAGE_KEYS:
        return None
    cleaned: dict[str, int] = {}
    for key in _TOKEN_USAGE_KEYS:
        number = _clean_number(value.get(key))
        if not isinstance(number, int):
            return None
        cleaned[key] = number
    return cleaned


def _clean_cost(value: Any) -> dict[str, float] | None:
    if not isinstance(value, dict) or set(value) != _COST_KEYS:
        return None
    cleaned: dict[str, float] = {}
    for key in _COST_KEYS:
        number = _clean_number(value.get(key))
        if number is None:
            return None
        cleaned[key] = float(number)
    return cleaned


def _clean_value(key: str, value: Any) -> Any | None:
    if key == "mlflow.chat.tokenUsage":
        return _clean_usage(value)
    if key == "mlflow.llm.cost":
        return _clean_cost(value)
    if key in _BOOLEAN_ATTRIBUTES:
        return value if isinstance(value, bool) else None
    if key in _NUMBER_ATTRIBUTES:
        return _clean_number(value)
    if key not in _STRING_ATTRIBUTES:
        return None
    if isinstance(value, str):
        return value[:_MAX_ATTRIBUTE_LENGTH]
    return None


def _safe_attributes(attributes: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in attributes.items():
        value = _clean_value(key, value)
        if value is not None:
            cleaned[key] = value
    return cleaned


def annotate(span, **attributes: Any) -> None:
    if span is None or not attributes:
        return
    payload = _safe_attributes(attributes)
    if payload:
        safe_call(span.set_attributes, payload)


def _capture_value(value: Any, seen: set[int] | None = None) -> Any:
    """Convert common Python values into JSON-compatible payloads without truncation."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return _capture_value(model_dump(), seen)

    seen = seen or set()
    identity = id(value)
    if identity in seen:
        return repr(value)
    seen.add(identity)
    try:
        if isinstance(value, dict):
            return {
                str(key): _capture_value(item, seen)
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple, set, frozenset)):
            return [_capture_value(item, seen) for item in value]
        return str(value)
    finally:
        seen.discard(identity)


def set_span_inputs(span, inputs: Any) -> None:
    """Persist the complete span input when content capture is enabled."""
    if span is None or not _capture_content or inputs is None:
        return
    safe_call(span.set_inputs, _capture_value(inputs))


def set_span_outputs(span, outputs: Any) -> None:
    """Persist the complete span output when content capture is enabled."""
    if span is None or not _capture_content or outputs is None:
        return
    safe_call(span.set_outputs, _capture_value(outputs))


def mark_error(span, code: str) -> None:
    if span is None:
        return
    safe_call(span.set_attribute, "codeharness.error.code", code[:100])
    safe_call(span.set_status, "ERROR")


def trace_identity(
    run_id: str,
    session_id: str,
    workspace_id: str | None,
    attempt: str = "initial",
) -> None:
    """Attach low-cardinality business IDs to the active root trace."""
    sdk = _sdk
    if sdk is None:
        return
    metadata = {"mlflow.trace.session": session_id}
    tags = {
        "codeharness.run_id": run_id,
        "codeharness.session_id": session_id,
        "codeharness.agent.attempt": attempt,
    }
    if workspace_id:
        tags["codeharness.workspace_id"] = workspace_id
    safe_call(sdk.update_current_trace, metadata=metadata, tags=tags)


@dataclass
class TraceMetrics:
    """In-process counters used to summarize a root trace without N+1 reads."""

    tool_count: int = 0
    tool_error_count: int = 0
    llm_call_count: int = 0
    failed_tool_names: list[str] = field(default_factory=list)

    def record_tool(self, name: str, status: str) -> None:
        self.tool_count += 1
        if status != "success":
            self.tool_error_count += 1
            if name not in self.failed_tool_names and len(self.failed_tool_names) < 3:
                self.failed_tool_names.append(name)

    def record_llm(self) -> None:
        self.llm_call_count += 1


@contextmanager
def run_trace_metrics():
    """Collect trace counters in the current async task."""
    metrics = TraceMetrics()
    token = _metrics.set(metrics)
    try:
        yield metrics
    finally:
        _metrics.reset(token)


def record_tool_call(name: str, status: str) -> None:
    metrics = _metrics.get()
    if metrics is not None:
        metrics.record_tool(name, status)


def record_llm_call() -> None:
    metrics = _metrics.get()
    if metrics is not None:
        metrics.record_llm()


def update_trace_summary(
    metrics: TraceMetrics,
    *,
    outcome: str | None,
    model: str | None = None,
    error_code: str | None = None,
) -> None:
    """Attach bounded summary tags to the current root trace."""
    sdk = _sdk
    if sdk is None:
        return
    tags: dict[str, str] = {
        "codeharness.tool.count": str(metrics.tool_count),
        "codeharness.tool.error_count": str(metrics.tool_error_count),
        "codeharness.llm.call_count": str(metrics.llm_call_count),
    }
    if metrics.failed_tool_names:
        tags["codeharness.tool.failed_names"] = ",".join(
            metrics.failed_tool_names
        )
    if outcome:
        tags["codeharness.outcome"] = outcome.lower()
    if model:
        tags["codeharness.model.id"] = model[:_MAX_ATTRIBUTE_LENGTH]
    if error_code:
        tags["codeharness.error.code"] = error_code[:100]
    safe_call(sdk.update_current_trace, tags=tags)


@contextmanager
def _guarded_span(name: str, span_type: str, error_code: str):
    sdk = _sdk
    if sdk is None:
        yield None
        return

    manager = None
    span = None
    try:
        manager = sdk.start_span(name=name, span_type=span_type)
        span = manager.__enter__()
    except Exception:
        log.debug("MLflow span creation failed", exc_info=False)
        yield None
        return

    try:
        yield span
    except asyncio.CancelledError:
        annotate(span, **{"codeharness.outcome": "cancelled"})
        mark_error(span, "CANCELLED")
        raise
    except BaseException:
        mark_error(span, error_code)
        raise
    finally:
        # Deliberately do not pass the business exception to MLflow. The adapter
        # marks only a stable error code and never forwards prompts, arguments,
        # source code, tool output, or exception messages.
        safe_call(manager.__exit__, None, None, None)


def traced_span(name: str, span_type: str, *, error_code: str = "EXECUTION_ERROR"):
    if _sdk is None:
        return contextlib.nullcontext(None)
    return _guarded_span(name, span_type, error_code)
