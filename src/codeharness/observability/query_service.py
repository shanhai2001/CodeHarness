"""Read-only MLflow trace queries translated into CodeHarness DTOs."""
from __future__ import annotations

import base64
import math
import re
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from codeharness.observability.dto import (
    OverviewSummary,
    SpanNode,
    TokenUsage,
    TopFailingTool,
    TraceAttempt,
    TraceCleanupResult,
    TraceDetail,
    TraceOutcome,
    TracePage,
    TraceStatus,
    TraceSummary,
    TrendPoint,
)

RANGE_MILLIS = {
    "1h": 60 * 60 * 1000,
    "24h": 24 * 60 * 60 * 1000,
    "7d": 7 * 24 * 60 * 60 * 1000,
    "30d": 30 * 24 * 60 * 60 * 1000,
}
_DEFAULT_RANGE = "24h"
_SUMMARY_SCAN_LIMIT = 2_000
_SPAN_LIMIT = 500
_ATTRIBUTE_LENGTH = 256
_TREND_BUCKETS = 12
_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:@+/-]{1,300}$")
_TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,300}$")
_HIDDEN_TRACE_SPANS = frozenset({"context.build"})

_SAFE_ATTRIBUTE_KEYS = frozenset(
    {
        "codeharness.agent.attempt",
        "codeharness.approval.kind",
        "codeharness.approval.outcome",
        "codeharness.approval.wait_ms",
        "codeharness.context.before_tokens",
        "codeharness.context.compacted",
        "codeharness.context.input_limit",
        "codeharness.context.input_tokens",
        "codeharness.context.output_tokens",
        "codeharness.context.strategy",
        "codeharness.context.usage_source",
        "codeharness.embedding.batch_size",
        "codeharness.embedding.dimension",
        "codeharness.embedding.model.id",
        "codeharness.error.code",
        "codeharness.memory.backend",
        "codeharness.memory.injected",
        "codeharness.memory.injected_chars",
        "codeharness.memory.operation",
        "codeharness.memory.result_count",
        "codeharness.memory.top_k",
        "codeharness.memory.write_count",
        "codeharness.model.attempt",
        "codeharness.model.finish_reason",
        "codeharness.model.id",
        "codeharness.model.operation",
        "codeharness.model.streaming",
        "codeharness.model.ttft_ms",
        "codeharness.outcome",
        "codeharness.provider.id",
        "codeharness.tokens.total",
        "codeharness.tool.call_id",
        "codeharness.tool.name",
        "codeharness.tool.outcome",
        "codeharness.tool.output_bytes",
    }
)

_TOOL_LABELS = {
    "ask_user": "询问用户",
    "edit_file": "编辑文件",
    "grep": "搜索代码",
    "list_files": "列出文件",
    "read_file": "读取文件",
    "read_tool_result": "读取工具结果",
    "remember_memory": "写入记忆",
    "run_shell": "执行命令",
    "write_file": "写入文件",
}

_SPAN_LABELS = {
    "agent.run": "Agent 执行",
    "context.build": "构建上下文",
    "context.compact": "压缩上下文",
    "embedding.generate": "生成向量",
    "llm.call": "模型调用",
    "memory.retrieve": "检索记忆",
    "memory.write": "写入记忆",
}


class TraceNotFound(LookupError):
    """The requested trace does not exist in the configured experiment."""


class ObservabilityQueryError(RuntimeError):
    """MLflow could not answer a monitoring query."""


def _enum_value(value: Any) -> str:
    raw = getattr(value, "value", value)
    return str(raw) if raw is not None else ""


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer():
        return int(value) if value >= 0 else None
    return None


def _tag_int(value: Any) -> int | None:
    if isinstance(value, str):
        try:
            return _int_or_none(int(value, 10))
        except ValueError:
            return None
    return _int_or_none(value)


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if number >= 0 and math.isfinite(number) else None
    return None


def _token_usage(value: Any) -> TokenUsage | None:
    if not isinstance(value, dict):
        return None
    input_tokens = _int_or_none(value.get("input_tokens"))
    output_tokens = _int_or_none(value.get("output_tokens"))
    total_tokens = _int_or_none(value.get("total_tokens"))
    if input_tokens is None and output_tokens is None and total_tokens is None:
        return None
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
    )


def _trace_status(value: Any) -> TraceStatus:
    normalized = _enum_value(value).upper()
    if normalized == "OK":
        return "ok"
    if normalized == "ERROR":
        return "error"
    if normalized in {"IN_PROGRESS", "RUNNING"}:
        return "in_progress"
    return "unknown"


def _trace_outcome(status: TraceStatus, value: Any) -> TraceOutcome:
    normalized = str(value).strip().lower() if value is not None else ""
    if normalized == "completed":
        return "completed"
    if normalized == "failed":
        return "failed"
    if normalized == "cancelled":
        return "cancelled"
    if normalized == "waiting_user":
        return "waiting_user"
    if status == "ok":
        return "completed"
    if status == "error":
        return "failed"
    return "unknown"


def _trace_attempt(value: Any) -> TraceAttempt:
    normalized = str(value).strip().lower() if value is not None else ""
    if normalized in {"initial", "resume"}:
        return normalized  # type: ignore[return-value]
    return "unknown"


def _summary_from_trace(trace: Any) -> TraceSummary:
    info = trace.info
    tags = dict(getattr(info, "tags", None) or {})
    metadata = dict(getattr(info, "trace_metadata", None) or {})
    status = _trace_status(getattr(info, "status", None))
    outcome = _trace_outcome(status, tags.get("codeharness.outcome"))
    if outcome == "cancelled":
        status = "error"

    usage = _token_usage(getattr(info, "token_usage", None))
    cost = getattr(info, "cost", None)
    total_cost = None
    if isinstance(cost, dict):
        total_cost = _float_or_none(cost.get("total_cost"))
    failed_tool_names = [
        name.strip()
        for name in (tags.get("codeharness.tool.failed_names") or "").split(",")
        if name.strip()
    ][:3]

    timestamp_ms = _int_or_none(getattr(info, "timestamp_ms", None))
    if timestamp_ms is None:
        timestamp_ms = _int_or_none(getattr(info, "request_time", None)) or 0

    return TraceSummary(
        trace_id=str(getattr(info, "trace_id", "")),
        timestamp_ms=timestamp_ms,
        duration_ms=_int_or_none(getattr(info, "execution_time_ms", None)),
        status=status,
        outcome=outcome,
        attempt=_trace_attempt(tags.get("codeharness.agent.attempt")),
        run_id=tags.get("codeharness.run_id"),
        session_id=tags.get("codeharness.session_id") or metadata.get(
            "mlflow.trace.session"
        ),
        workspace_id=tags.get("codeharness.workspace_id"),
        model=tags.get("codeharness.model.id"),
        input_tokens=usage.input_tokens if usage else None,
        output_tokens=usage.output_tokens if usage else None,
        total_tokens=usage.total_tokens if usage else None,
        total_cost=total_cost,
        cost_status="known" if total_cost is not None else "unknown",
        tool_count=_tag_int(tags.get("codeharness.tool.count")),
        tool_error_count=_tag_int(tags.get("codeharness.tool.error_count")),
        llm_call_count=_tag_int(tags.get("codeharness.llm.call_count")),
        display_name=tags.get("mlflow.traceName") or "Agent 执行",
        error_code=tags.get("codeharness.error.code") or None,
        failed_tool_names=failed_tool_names,
    )


def _display_name_for_span(name: str, span_type: str) -> str:
    if name in _SPAN_LABELS:
        return _SPAN_LABELS[name]
    if name.startswith("tool."):
        tool_name = name.split(".", 1)[1]
        return _TOOL_LABELS.get(tool_name, tool_name)
    if span_type in {"CHAT_MODEL", "LLM"}:
        return "模型调用"
    if span_type == "RETRIEVER":
        return "检索"
    if span_type == "EMBEDDING":
        return "向量化"
    return name


def _safe_attributes(attributes: Any) -> dict[str, str | int | float | bool]:
    if not isinstance(attributes, dict):
        return {}
    result: dict[str, str | int | float | bool] = {}
    for key, value in attributes.items():
        if key not in _SAFE_ATTRIBUTE_KEYS:
            continue
        if isinstance(value, bool):
            result[key] = value
        elif isinstance(value, int):
            result[key] = value
        elif isinstance(value, float) and math.isfinite(value):
            result[key] = value
        elif isinstance(value, str):
            result[key] = value[:_ATTRIBUTE_LENGTH]
    return result


def _encode_cursor(value: Any) -> str | None:
    if value is None or value == b"" or value == "":
        return None
    raw = value if isinstance(value, bytes) else str(value).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(value: str | None) -> bytes | None:
    if not value:
        return None
    try:
        return base64.urlsafe_b64decode(value.encode("ascii"))
    except (ValueError, UnicodeError) as error:
        raise ValueError("无效的分页游标") from error


def _quote_filter(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _validate_id(name: str, value: str | None) -> None:
    if value is not None and not _ID_PATTERN.fullmatch(value):
        raise ValueError(f"{name} 包含不支持的字符")


def _percentile(values: list[int], fraction: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * fraction) - 1))
    return ordered[index]


class ObservabilityQueryService:
    """Translate MLflow's public trace API into stable CodeHarness responses."""

    def __init__(
        self,
        tracking_uri: str,
        experiment_name: str,
        *,
        client_factory: Callable[[], Any] | None = None,
        now_ms: Callable[[], int] | None = None,
        cache_ttl_seconds: float = 30.0,
    ) -> None:
        self.tracking_uri = tracking_uri
        self.experiment_name = experiment_name
        self._client_factory = client_factory
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self._cache_ttl_seconds = cache_ttl_seconds
        self._experiment_lock = threading.Lock()
        self._experiment_id: str | None = None
        self._cache_lock = threading.Lock()
        self._summary_cache: dict[
            tuple[str, str | None], tuple[float, OverviewSummary]
        ] = {}

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._summary_cache.clear()

    def _client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory()
        from mlflow import MlflowClient

        return MlflowClient(tracking_uri=self.tracking_uri)

    def _get_experiment_id(self) -> str | None:
        with self._experiment_lock:
            if self._experiment_id is not None:
                return self._experiment_id
        try:
            experiment = self._client().get_experiment_by_name(self.experiment_name)
        except Exception as error:
            raise ObservabilityQueryError("无法读取监控实验") from error
        if experiment is None:
            return None
        with self._experiment_lock:
            self._experiment_id = str(experiment.experiment_id)
            return self._experiment_id

    def _range_window(
        self,
        range_name: str,
        start_ms: int | None,
        end_ms: int | None,
    ) -> tuple[int, int, str]:
        normalized = range_name or _DEFAULT_RANGE
        if normalized not in RANGE_MILLIS:
            raise ValueError("不支持的时间范围")
        end = end_ms if end_ms is not None else self._now_ms()
        start = start_ms if start_ms is not None else end - RANGE_MILLIS[normalized]
        if start < 0 or end <= start:
            raise ValueError("时间范围无效")
        return start, end, normalized

    def _filter_string(
        self,
        *,
        start_ms: int,
        end_ms: int,
        status: str | None,
        outcome: str | None,
        session_id: str | None,
        run_id: str | None,
        workspace_id: str | None,
        model: str | None,
    ) -> str:
        for name, value in (
            ("session_id", session_id),
            ("run_id", run_id),
            ("workspace_id", workspace_id),
            ("model", model),
        ):
            _validate_id(name, value)

        parts = [
            f"timestamp_ms >= {start_ms}",
            f"timestamp_ms < {end_ms}",
        ]
        if status:
            normalized = status.lower()
            if normalized == "ok":
                parts.append("status = 'OK'")
            elif normalized == "error":
                parts.append("status = 'ERROR'")
            elif normalized == "in_progress":
                parts.append("status = 'IN_PROGRESS'")
            elif normalized == "cancelled":
                parts.append("status = 'ERROR'")
                if outcome and outcome != "cancelled":
                    raise ValueError("状态与结果筛选冲突")
                outcome = "cancelled"
            else:
                raise ValueError("不支持的状态筛选")
        if outcome:
            normalized_outcome = outcome.lower()
            if normalized_outcome not in {"completed", "failed", "cancelled"}:
                raise ValueError("不支持的结果筛选")
            parts.append(
                "tags.`codeharness.outcome` = "
                + _quote_filter(normalized_outcome)
            )
        if session_id:
            quoted_session = _quote_filter(session_id)
            parts.append(
                f"metadata.mlflow.trace.session = {quoted_session}"
            )
        tag_filters = (
            ("codeharness.run_id", run_id),
            ("codeharness.workspace_id", workspace_id),
            ("codeharness.model.id", model),
        )
        for tag_name, value in tag_filters:
            if value:
                parts.append(f"tags.`{tag_name}` = {_quote_filter(value)}")
        return " AND ".join(parts)

    def _search(
        self,
        *,
        filter_string: str,
        max_results: int,
        cursor: str | None,
        include_spans: bool = False,
    ) -> Any:
        experiment_id = self._get_experiment_id()
        if experiment_id is None:
            return None
        try:
            return self._client().search_traces(
                locations=[experiment_id],
                filter_string=filter_string,
                max_results=max_results,
                order_by=["timestamp_ms DESC"],
                page_token=_decode_cursor(cursor),
                include_spans=include_spans,
            )
        except ValueError:
            raise
        except Exception as error:
            raise ObservabilityQueryError("无法查询执行记录") from error

    def list_traces(
        self,
        *,
        range_name: str = _DEFAULT_RANGE,
        start_ms: int | None = None,
        end_ms: int | None = None,
        limit: int = 50,
        cursor: str | None = None,
        status: str | None = None,
        outcome: str | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        workspace_id: str | None = None,
        model: str | None = None,
    ) -> TracePage:
        if limit < 1 or limit > 100:
            raise ValueError("limit 必须在 1 到 100 之间")
        start, end, _ = self._range_window(range_name, start_ms, end_ms)
        filter_string = self._filter_string(
            start_ms=start,
            end_ms=end,
            status=status,
            outcome=outcome,
            session_id=session_id,
            run_id=run_id,
            workspace_id=workspace_id,
            model=model,
        )
        page = self._search(
            filter_string=filter_string,
            max_results=limit,
            cursor=cursor,
        )
        if page is None:
            return TracePage(items=[])

        items = [_summary_from_trace(trace) for trace in page]
        next_cursor = _encode_cursor(getattr(page, "token", None))
        return TracePage(
            items=items,
            next_cursor=next_cursor,
            has_more=bool(next_cursor),
        )

    def get_summary(
        self,
        *,
        range_name: str = _DEFAULT_RANGE,
        workspace_id: str | None = None,
    ) -> OverviewSummary:
        start, end, normalized = self._range_window(range_name, None, None)
        _validate_id("workspace_id", workspace_id)
        cache_key = (normalized, workspace_id)
        now = time.monotonic()
        with self._cache_lock:
            cached = self._summary_cache.get(cache_key)
            if cached and now - cached[0] < self._cache_ttl_seconds:
                return cached[1].model_copy(deep=True)

        filter_string = self._filter_string(
            start_ms=start,
            end_ms=end,
            status=None,
            outcome=None,
            session_id=None,
            run_id=None,
            workspace_id=workspace_id,
            model=None,
        )
        page = self._search(
            filter_string=filter_string,
            max_results=_SUMMARY_SCAN_LIMIT,
            cursor=None,
        )
        traces = [_summary_from_trace(trace) for trace in page] if page else []
        result = self._build_summary(
            traces,
            range_name=normalized,
            start_ms=start,
            end_ms=end,
            truncated=bool(page and getattr(page, "token", None)),
        )
        with self._cache_lock:
            self._summary_cache[cache_key] = (now, result.model_copy(deep=True))
        return result

    def _build_summary(
        self,
        traces: list[TraceSummary],
        *,
        range_name: str,
        start_ms: int,
        end_ms: int,
        truncated: bool,
    ) -> OverviewSummary:
        success = sum(trace.outcome == "completed" for trace in traces)
        failed = sum(trace.outcome == "failed" for trace in traces)
        cancelled = sum(trace.outcome == "cancelled" for trace in traces)
        terminal = success + failed + cancelled
        durations = [
            trace.duration_ms
            for trace in traces
            if trace.duration_ms is not None
        ]

        tool_calls = 0
        tool_errors = 0
        tool_metrics_available = False
        token_totals = [
            trace.total_tokens
            for trace in traces
            if trace.total_tokens is not None
        ]
        failing_tools: Counter[str] = Counter()
        for trace in traces:
            if trace.tool_count is not None:
                tool_metrics_available = True
                tool_calls += trace.tool_count
            if trace.tool_error_count is not None:
                tool_metrics_available = True
                tool_errors += trace.tool_error_count
            for name in trace.failed_tool_names:
                failing_tools[name] += 1

        bucket_width = max(1, math.ceil((end_ms - start_ms) / _TREND_BUCKETS))
        buckets: list[dict[str, int]] = [
            {"total": 0, "failed": 0} for _ in range(_TREND_BUCKETS)
        ]
        for trace in traces:
            index = min(
                _TREND_BUCKETS - 1,
                max(0, (trace.timestamp_ms - start_ms) // bucket_width),
            )
            buckets[index]["total"] += 1
            if trace.outcome == "failed":
                buckets[index]["failed"] += 1

        return OverviewSummary(
            range=range_name,
            range_start_ms=start_ms,
            range_end_ms=end_ms,
            generated_at=datetime.now(UTC).isoformat(),
            source_count=len(traces),
            truncated=truncated,
            total_executions=len(traces),
            success_count=success,
            failed_count=failed,
            cancelled_count=cancelled,
            in_progress_count=sum(
                trace.status == "in_progress" for trace in traces
            ),
            success_rate=(success / terminal) if terminal else None,
            p50_duration_ms=_percentile(durations, 0.50),
            p95_duration_ms=_percentile(durations, 0.95),
            total_tokens=sum(token_totals) if token_totals else None,
            tool_calls=tool_calls if tool_metrics_available else None,
            tool_success_rate=(
                max(0.0, 1.0 - tool_errors / tool_calls)
                if tool_metrics_available and tool_calls > 0
                else None
            ),
            top_failing_tools=[
                TopFailingTool(name=name, failed_count=count)
                for name, count in failing_tools.most_common(5)
            ],
            trend=[
                TrendPoint(
                    bucket_start_ms=start_ms + index * bucket_width,
                    total=values["total"],
                    failed=values["failed"],
                )
                for index, values in enumerate(buckets)
            ],
        )

    def get_trace(self, trace_id: str) -> TraceDetail:
        if not _TRACE_ID_PATTERN.fullmatch(trace_id):
            raise ValueError("无效的 Trace ID")
        try:
            trace = self._client().get_trace(trace_id)
        except Exception as error:
            if (
                getattr(error, "status_code", None) == 404
                or getattr(error, "error_code", None)
                == "RESOURCE_DOES_NOT_EXIST"
            ):
                raise TraceNotFound(trace_id) from error
            raise ObservabilityQueryError("无法读取执行详情") from error

        summary = _summary_from_trace(trace)
        raw_spans = list(getattr(trace.data, "spans", None) or [])
        root_outcome = None
        root_error = None
        for span in raw_spans:
            attributes = getattr(span, "attributes", None) or {}
            if not attributes and isinstance(span, dict):
                attributes = span.get("attributes") or {}
            if not getattr(span, "parent_id", None):
                root_outcome = attributes.get("codeharness.outcome")
                root_error = attributes.get("codeharness.error.code")
                break
        if root_outcome:
            summary.outcome = _trace_outcome(summary.status, root_outcome)
            if summary.outcome == "cancelled":
                summary.status = "error"
        if root_error:
            summary.error_code = str(root_error)

        spans, truncated = self._span_nodes(raw_spans)
        return TraceDetail(
            trace=summary,
            spans=spans,
            spans_truncated=truncated,
        )

    def _span_nodes(self, raw_spans: list[Any]) -> tuple[list[SpanNode], bool]:
        truncated = len(raw_spans) > _SPAN_LIMIT
        selected = raw_spans[:_SPAN_LIMIT]
        by_id = {
            str(getattr(span, "span_id", "")): span
            for span in selected
        }
        children: dict[str, list[Any]] = defaultdict(list)
        roots: list[Any] = []
        for span in selected:
            parent_id = getattr(span, "parent_id", None)
            if parent_id and str(parent_id) in by_id:
                children[str(parent_id)].append(span)
            else:
                roots.append(span)

        def start_value(span: Any) -> int:
            return _int_or_none(getattr(span, "start_time_ns", None)) or 0

        roots.sort(key=start_value)
        for values in children.values():
            values.sort(key=start_value)

        result: list[SpanNode] = []

        def visit(span: Any, depth: int) -> None:
            span_id = str(getattr(span, "span_id", ""))
            attributes = getattr(span, "attributes", None) or {}
            if not isinstance(attributes, dict):
                attributes = {}
            start_ns = _int_or_none(getattr(span, "start_time_ns", None)) or 0
            end_ns = _int_or_none(getattr(span, "end_time_ns", None)) or start_ns
            status = _enum_value(getattr(getattr(span, "status", None), "status_code", None))
            span_type = _enum_value(getattr(span, "span_type", None)) or "UNKNOWN"
            name = str(getattr(span, "name", "") or "unknown")
            if name in _HIDDEN_TRACE_SPANS:
                for child in children.get(span_id, []):
                    visit(child, depth)
                return
            model = attributes.get("codeharness.model.id")
            tool_name = attributes.get("codeharness.tool.name")
            cost = attributes.get("mlflow.llm.cost")
            result.append(
                SpanNode(
                    span_id=span_id,
                    parent_id=(
                        str(span.parent_id)
                        if getattr(span, "parent_id", None)
                        else None
                    ),
                    name=name,
                    display_name=_display_name_for_span(name, span_type),
                    span_type=span_type,
                    status=status or "UNSET",
                    start_time_ms=start_ns // 1_000_000,
                    duration_ms=max(0, (end_ns - start_ns) // 1_000_000),
                    depth=depth,
                    model=str(model) if isinstance(model, str) else None,
                    tool_name=(
                        str(tool_name)
                        if isinstance(tool_name, str)
                        else (name.split(".", 1)[1] if name.startswith("tool.") else None)
                    ),
                    token_usage=_token_usage(
                        attributes.get("mlflow.chat.tokenUsage")
                    ),
                    cost={
                        key: float(value)
                        for key, value in cost.items()
                        if key in {"input_cost", "output_cost", "total_cost"}
                        and _float_or_none(value) is not None
                    }
                    if isinstance(cost, dict)
                    else None,
                    error_code=(
                        str(attributes.get("codeharness.error.code"))
                        if attributes.get("codeharness.error.code") is not None
                        else None
                    ),
                    attributes=_safe_attributes(attributes),
                    inputs=getattr(span, "inputs", None),
                    outputs=getattr(span, "outputs", None),
                )
            )
            for child in children.get(span_id, []):
                visit(child, depth + 1)

        for root in roots:
            visit(root, 0)
        return result, truncated

    def cleanup_traces(self, retention_days: int) -> TraceCleanupResult:
        """Delete traces older than the configured retention window."""
        if retention_days < 1 or retention_days > 3650:
            raise ValueError("保留天数必须在 1 到 3650 之间")
        cutoff_ms = self._now_ms() - retention_days * 24 * 60 * 60 * 1000
        experiment_id = self._get_experiment_id()
        if experiment_id is None:
            return TraceCleanupResult(
                deleted_count=0,
                cutoff_ms=cutoff_ms,
                retention_days=retention_days,
            )
        try:
            deleted_count = self._client().delete_traces(
                experiment_id=experiment_id,
                max_timestamp_millis=cutoff_ms,
            )
        except Exception as error:
            raise ObservabilityQueryError("无法清理执行记录") from error
        self.clear_cache()
        return TraceCleanupResult(
            deleted_count=int(deleted_count or 0),
            cutoff_ms=cutoff_ms,
            retention_days=retention_days,
        )
