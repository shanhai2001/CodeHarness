"""Stable, frontend-facing observability data transfer objects."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TraceStatus = Literal["ok", "error", "in_progress", "unknown"]
TraceOutcome = Literal[
    "completed", "failed", "cancelled", "waiting_user", "unknown"
]
TraceAttempt = Literal["initial", "resume", "unknown"]
CostStatus = Literal["known", "unknown"]


class TokenUsage(BaseModel):
    """Token counters exposed to the UI."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class TraceSummary(BaseModel):
    """A compact trace row that can be rendered without loading spans."""

    trace_id: str
    timestamp_ms: int
    duration_ms: int | None = None
    status: TraceStatus = "unknown"
    outcome: TraceOutcome = "unknown"
    attempt: TraceAttempt = "unknown"
    run_id: str | None = None
    session_id: str | None = None
    workspace_id: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    total_cost: float | None = None
    cost_status: CostStatus = "unknown"
    tool_count: int | None = None
    tool_error_count: int | None = None
    llm_call_count: int | None = None
    display_name: str = "Agent 执行"
    error_code: str | None = None
    failed_tool_names: list[str] = Field(default_factory=list, exclude=True)


class SpanNode(BaseModel):
    """One trace step with metadata and complete captured input/output."""

    span_id: str
    parent_id: str | None = None
    name: str
    display_name: str
    span_type: str = "UNKNOWN"
    status: str = "UNSET"
    start_time_ms: int
    duration_ms: int
    depth: int = Field(default=0, ge=0)
    model: str | None = None
    tool_name: str | None = None
    token_usage: TokenUsage | None = None
    cost: dict[str, float] | None = None
    error_code: str | None = None
    attributes: dict[str, str | int | float | bool] = Field(default_factory=dict)
    inputs: Any | None = None
    outputs: Any | None = None


class TraceDetail(BaseModel):
    """Trace summary plus the ordered span tree."""

    trace: TraceSummary
    spans: list[SpanNode]
    spans_truncated: bool = False


class TracePage(BaseModel):
    """Cursor-based trace list response."""

    items: list[TraceSummary]
    next_cursor: str | None = None
    has_more: bool = False
    degraded: bool = False


class TraceCleanupResult(BaseModel):
    """Result of deleting traces older than the configured retention period."""

    deleted_count: int
    cutoff_ms: int
    retention_days: int


class TopFailingTool(BaseModel):
    """A tool name and its failure count in the summary window."""

    name: str
    failed_count: int


class TrendPoint(BaseModel):
    """One bucketed execution count for the overview chart."""

    bucket_start_ms: int
    total: int
    failed: int


class OverviewSummary(BaseModel):
    """Aggregated monitoring metrics for a bounded time range."""

    range: str
    range_start_ms: int
    range_end_ms: int
    generated_at: str
    source_count: int = 0
    truncated: bool = False
    total_executions: int = 0
    success_count: int = 0
    failed_count: int = 0
    cancelled_count: int = 0
    in_progress_count: int = 0
    success_rate: float | None = None
    p50_duration_ms: int | None = None
    p95_duration_ms: int | None = None
    total_tokens: int | None = None
    tool_calls: int | None = None
    tool_success_rate: float | None = None
    top_failing_tools: list[TopFailingTool] = Field(default_factory=list)
    trend: list[TrendPoint] = Field(default_factory=list)
    degraded: bool = False
