"""CodeHarness observability entry points."""
from codeharness.observability.mlflow_adapter import (
    annotate,
    initialize,
    is_initialized,
    mark_error,
    record_llm_call,
    record_tool_call,
    run_trace_metrics,
    set_span_inputs,
    set_span_outputs,
    shutdown,
    trace_identity,
    traced_span,
    update_trace_summary,
)

__all__ = [
    "annotate",
    "initialize",
    "is_initialized",
    "mark_error",
    "record_llm_call",
    "record_tool_call",
    "run_trace_metrics",
    "set_span_inputs",
    "set_span_outputs",
    "shutdown",
    "trace_identity",
    "traced_span",
    "update_trace_summary",
]
