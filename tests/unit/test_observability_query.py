"""Tests for the CodeHarness-facing MLflow query layer."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from codeharness.api import observability as observability_api
from codeharness.infrastructure.config import ObservabilityConfig
from codeharness.observability.dto import (
    OverviewSummary,
    TraceCleanupResult,
    TracePage,
)
from codeharness.observability.query_service import (
    ObservabilityQueryService,
    TraceNotFound,
)


class _Page(list):
    def __init__(self, items, token=None):
        super().__init__(items)
        self.token = token


def _trace(
    trace_id: str,
    *,
    timestamp_ms: int = 1_700_000_000_000,
    duration_ms: int | None = 100,
    status: str = "OK",
    tags: dict[str, str] | None = None,
    token_usage: dict[str, int] | None = None,
    cost: dict[str, float] | None = None,
    spans: list | None = None,
):
    info = SimpleNamespace(
        trace_id=trace_id,
        timestamp_ms=timestamp_ms,
        request_time=timestamp_ms,
        execution_time_ms=duration_ms,
        status=status,
        tags=tags or {},
        trace_metadata={"mlflow.trace.session": "session-from-metadata"},
        token_usage=token_usage,
        cost=cost,
    )
    return SimpleNamespace(
        info=info,
        data=SimpleNamespace(spans=spans or []),
    )


def _span(
    span_id: str,
    *,
    parent_id: str | None,
    name: str,
    span_type: str,
    start_ns: int,
    end_ns: int,
    status: str = "OK",
    attributes: dict | None = None,
    inputs: object = None,
    outputs: object = None,
):
    return SimpleNamespace(
        span_id=span_id,
        parent_id=parent_id,
        name=name,
        span_type=span_type,
        status=SimpleNamespace(status_code=status),
        start_time_ns=start_ns,
        end_time_ns=end_ns,
        attributes=attributes or {},
        inputs=inputs,
        outputs=outputs,
    )


class _FakeClient:
    def __init__(self, traces=None, pages=None):
        self.traces = {trace.info.trace_id: trace for trace in (traces or [])}
        self.pages = list(pages or [])
        self.search_calls: list[dict] = []

    def get_experiment_by_name(self, name: str):
        assert name == "CodeHarness"
        return SimpleNamespace(experiment_id="1")

    def search_traces(self, **kwargs):
        self.search_calls.append(kwargs)
        if self.pages:
            return self.pages.pop(0)
        return _Page(list(self.traces.values()))

    def get_trace(self, trace_id: str):
        if trace_id not in self.traces:
            error = RuntimeError("not found")
            error.status_code = 404  # type: ignore[attr-defined]
            raise error
        return self.traces[trace_id]

    def delete_traces(self, **kwargs):
        self.delete_calls = getattr(self, "delete_calls", [])
        self.delete_calls.append(kwargs)
        return 7


def test_list_traces_maps_summary_cursor_and_filters():
    trace = _trace(
        "tr-1",
        tags={
            "mlflow.traceName": "agent.run",
            "codeharness.run_id": "run-1",
            "codeharness.session_id": "session-1",
            "codeharness.workspace_id": "workspace-1",
            "codeharness.agent.attempt": "resume",
            "codeharness.outcome": "completed",
            "codeharness.model.id": "qwen-plus",
            "codeharness.tool.count": "3",
            "codeharness.tool.error_count": "1",
            "codeharness.llm.call_count": "2",
            "codeharness.tool.failed_names": "run_shell,read_file",
            "codeharness.error.code": "",
        },
        token_usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        cost={"input_cost": 0.01, "output_cost": 0.02, "total_cost": 0.03},
    )
    client = _FakeClient(pages=[_Page([trace], token=b'{"offset": 1}')])
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
        now_ms=lambda: 1_700_000_100_000,
    )

    page = service.list_traces(
        limit=20,
        workspace_id="workspace-1",
        session_id="session-1",
        run_id="run-1",
        model="qwen-plus",
        status="ok",
    )

    assert page.has_more is True
    assert page.next_cursor is not None
    assert page.items[0].trace_id == "tr-1"
    assert page.items[0].outcome == "completed"
    assert page.items[0].attempt == "resume"
    assert page.items[0].session_id == "session-1"
    assert page.items[0].total_tokens == 15
    assert page.items[0].total_cost == 0.03
    assert page.items[0].tool_count == 3
    assert page.items[0].tool_error_count == 1
    assert page.items[0].llm_call_count == 2
    assert page.items[0].display_name == "agent.run"
    assert page.items[0].failed_tool_names == ["run_shell", "read_file"]
    assert "failed_tool_names" not in page.items[0].model_dump()

    call = client.search_calls[0]
    assert call["locations"] == ["1"]
    assert call["include_spans"] is False
    assert "status = 'OK'" in call["filter_string"]
    assert "tags.`codeharness.workspace_id` = 'workspace-1'" in call["filter_string"]
    assert "metadata.mlflow.trace.session = 'session-1'" in call["filter_string"]
    assert "tags.`codeharness.run_id` = 'run-1'" in call["filter_string"]
    assert "tags.`codeharness.model.id` = 'qwen-plus'" in call["filter_string"]
    assert call["order_by"] == ["timestamp_ms DESC"]


def test_summary_aggregates_tool_metrics_trend_and_cache():
    traces = [
        _trace(
            "tr-1",
            timestamp_ms=1_700_000_000_000,
            duration_ms=100,
            tags={
                "codeharness.outcome": "completed",
                "codeharness.tool.count": "3",
                "codeharness.tool.error_count": "1",
                "codeharness.tool.failed_names": "run_shell",
            },
            token_usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        ),
        _trace(
            "tr-2",
            timestamp_ms=1_700_000_100_000,
            duration_ms=300,
            tags={
                "codeharness.outcome": "failed",
                "codeharness.tool.count": "2",
                "codeharness.tool.error_count": "1",
                "codeharness.tool.failed_names": "run_shell",
            },
            token_usage={"input_tokens": 20, "output_tokens": 10, "total_tokens": 30},
        ),
        _trace(
            "tr-3",
            timestamp_ms=1_700_000_200_000,
            duration_ms=200,
            tags={
                "codeharness.outcome": "cancelled",
            },
        ),
    ]
    client = _FakeClient(traces=traces, pages=[_Page(traces), _Page(traces)])
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
        now_ms=lambda: 1_700_000_300_000,
    )

    summary = service.get_summary(range_name="1h")
    cached = service.get_summary(range_name="1h")

    assert summary.total_executions == 3
    assert summary.success_count == 1
    assert summary.failed_count == 1
    assert summary.cancelled_count == 1
    assert summary.success_rate == pytest.approx(1 / 3)
    assert summary.p50_duration_ms == 200
    assert summary.p95_duration_ms == 300
    assert summary.total_tokens == 45
    assert summary.tool_calls == 5
    assert summary.tool_success_rate == pytest.approx(0.6)
    assert summary.top_failing_tools[0].name == "run_shell"
    assert summary.top_failing_tools[0].failed_count == 2
    assert len(summary.trend) == 12
    assert sum(point.total for point in summary.trend) == 3
    assert cached.total_executions == 3
    assert len(client.search_calls) == 1


def test_summary_keeps_missing_token_usage_unknown():
    trace = _trace("tr-no-tokens", tags={"codeharness.outcome": "completed"})
    client = _FakeClient(traces=[trace])
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
        now_ms=lambda: 1_700_000_100_000,
    )

    summary = service.get_summary(range_name="1h")

    assert summary.total_tokens is None


def test_trace_detail_builds_tree_and_returns_complete_content():
    start = 1_700_000_000_000_000_000
    root = _span(
        "span-root",
        parent_id=None,
        name="agent.run",
        span_type="AGENT",
        start_ns=start,
        end_ns=start + 500_000_000,
        attributes={
            "codeharness.outcome": "failed",
            "codeharness.error.code": "AGENT_FAILED",
        },
    )
    child = _span(
        "span-child",
        parent_id="span-root",
        name="tool.run_shell",
        span_type="TOOL",
        start_ns=start + 100_000_000,
        end_ns=start + 250_000_000,
        status="ERROR",
        attributes={
            "codeharness.tool.name": "run_shell",
            "codeharness.tool.outcome": "error",
            "codeharness.tool.output_bytes": 42,
            "codeharness.raw_prompt": "secret prompt",
            "mlflow.chat.tokenUsage": {
                "input_tokens": 1,
                "output_tokens": 2,
                "total_tokens": 3,
            },
            "mlflow.llm.cost": {
                "input_cost": 0.01,
                "output_cost": 0.02,
                "total_cost": 0.03,
            },
        },
        inputs={
            "tool": "run_shell",
            "arguments": {"command": "cat .env"},
        },
        outputs={
            "status": "error",
            "error": "permission denied",
        },
    )
    trace = _trace("tr-detail", spans=[child, root])
    client = _FakeClient(traces=[trace])
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
    )

    detail = service.get_trace("tr-detail")

    assert detail.trace.outcome == "failed"
    assert detail.trace.error_code == "AGENT_FAILED"
    assert [span.span_id for span in detail.spans] == ["span-root", "span-child"]
    assert detail.spans[1].depth == 1
    assert detail.spans[1].display_name == "执行命令"
    assert detail.spans[1].tool_name == "run_shell"
    assert detail.spans[1].token_usage.total_tokens == 3
    assert detail.spans[1].cost == {
        "input_cost": 0.01,
        "output_cost": 0.02,
        "total_cost": 0.03,
    }
    assert "codeharness.raw_prompt" not in detail.spans[1].attributes
    assert detail.spans[1].attributes["codeharness.tool.output_bytes"] == 42
    assert detail.spans[1].inputs == {
        "tool": "run_shell",
        "arguments": {"command": "cat .env"},
    }
    assert detail.spans[1].outputs == {
        "status": "error",
        "error": "permission denied",
    }


def test_trace_detail_hides_context_build_but_keeps_compaction():
    start = 1_700_000_000_000_000_000
    root = _span(
        "span-root",
        parent_id=None,
        name="agent.run",
        span_type="AGENT",
        start_ns=start,
        end_ns=start + 100_000_000,
    )
    context = _span(
        "span-context",
        parent_id="span-root",
        name="context.build",
        span_type="CHAIN",
        start_ns=start + 10_000_000,
        end_ns=start + 80_000_000,
    )
    compact = _span(
        "span-compact",
        parent_id="span-context",
        name="context.compact",
        span_type="CHAIN",
        start_ns=start + 20_000_000,
        end_ns=start + 60_000_000,
    )
    trace = _trace("tr-hidden-context", spans=[root, context, compact])
    client = _FakeClient(traces=[trace])
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
    )

    detail = service.get_trace("tr-hidden-context")

    assert [span.name for span in detail.spans] == ["agent.run", "context.compact"]
    assert [span.depth for span in detail.spans] == [0, 1]


def test_trace_detail_maps_native_chat_model_span():
    start = 1_700_000_000_000_000_000
    root = _span(
        "span-root",
        parent_id=None,
        name="agent.run",
        span_type="AGENT",
        start_ns=start,
        end_ns=start + 100_000_000,
    )
    model = _span(
        "span-model",
        parent_id="span-root",
        name="ChatCompletion",
        span_type="CHAT_MODEL",
        start_ns=start + 10_000_000,
        end_ns=start + 80_000_000,
    )
    trace = _trace("tr-chat-model", spans=[root, model])
    client = _FakeClient(traces=[trace])
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
    )

    detail = service.get_trace("tr-chat-model")

    assert detail.spans[1].span_type == "CHAT_MODEL"
    assert detail.spans[1].display_name == "模型调用"


def test_cleanup_deletes_traces_before_retention_cutoff():
    client = _FakeClient()
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
        now_ms=lambda: 1_700_000_000_000,
    )

    result = service.cleanup_traces(30)

    assert result == TraceCleanupResult(
        deleted_count=7,
        cutoff_ms=1_700_000_000_000 - 30 * 24 * 60 * 60 * 1000,
        retention_days=30,
    )
    assert client.delete_calls == [
        {
            "experiment_id": "1",
            "max_timestamp_millis": result.cutoff_ms,
        }
    ]


def test_missing_trace_and_invalid_filters_are_distinct():
    client = _FakeClient()
    service = ObservabilityQueryService(
        "sqlite:///test.db",
        "CodeHarness",
        client_factory=lambda: client,
    )

    with pytest.raises(TraceNotFound):
        service.get_trace("tr-missing")
    with pytest.raises(ValueError, match="不支持的字符"):
        service.list_traces(workspace_id="bad' OR status = 'OK")


def test_observability_api_is_loopback_only(monkeypatch):
    service = SimpleNamespace(
        get_summary=lambda **_kwargs: OverviewSummary(
            range="24h",
            range_start_ms=1,
            range_end_ms=2,
            generated_at="2026-12-07T00:00:00+00:00",
        ),
        list_traces=lambda **_kwargs: TracePage(items=[]),
        get_trace=lambda trace_id: (_ for _ in ()).throw(TraceNotFound(trace_id)),
        cleanup_traces=lambda retention_days: TraceCleanupResult(
            deleted_count=0,
            cutoff_ms=1,
            retention_days=retention_days,
        ),
    )
    monkeypatch.setattr(
        observability_api,
        "_current_service",
        lambda *_args: service,
    )
    app = FastAPI()
    app.include_router(
        observability_api.make_observability_router(
            lambda: SimpleNamespace(),
            lambda: ObservabilityConfig(enabled=True),
        )
    )

    local = TestClient(
        app,
        base_url="http://127.0.0.1:8888",
        client=("127.0.0.1", 50000),
    )
    response = local.get("/api/observability/summary")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert local.get("/api/observability/traces").status_code == 200
    assert local.get("/api/observability/traces/tr-missing").status_code == 404
    assert local.post("/api/observability/cleanup").status_code == 200

    remote = TestClient(
        app,
        base_url="http://127.0.0.1:8888",
        client=("203.0.113.10", 50000),
    )
    assert remote.get("/api/observability/traces").status_code == 403
