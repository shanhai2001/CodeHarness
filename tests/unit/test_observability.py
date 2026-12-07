"""Tests for fail-open MLflow observability."""
import asyncio
import os
import socket
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import ValidationError

from codeharness.infrastructure.config import CodeHarnessConfig, ObservabilityConfig
from codeharness.observability import lifecycle, mlflow_adapter


class _FakeSpan:
    def __init__(self) -> None:
        self.attributes: dict[str, object] = {}
        self.statuses: list[str] = []
        self.inputs: object = None
        self.outputs: object = None

    def set_attribute(self, key: str, value: object) -> None:
        self.attributes[key] = value

    def set_attributes(self, attributes: dict[str, object]) -> None:
        self.attributes.update(attributes)

    def set_status(self, status: str) -> None:
        self.statuses.append(status)

    def set_inputs(self, inputs: object) -> None:
        self.inputs = inputs

    def set_outputs(self, outputs: object) -> None:
        self.outputs = outputs


class _FakeSpanManager:
    def __init__(self, span: _FakeSpan) -> None:
        self.span = span
        self.exit_args: tuple[object, object, object] | None = None

    def __enter__(self) -> _FakeSpan:
        return self.span

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.exit_args = (exc_type, exc_value, traceback)


class _FakeSdk:
    def __init__(self) -> None:
        self.manager: _FakeSpanManager | None = None

    def start_span(self, *, name: str, span_type: str) -> _FakeSpanManager:
        self.manager = _FakeSpanManager(_FakeSpan())
        return self.manager


@pytest.fixture(autouse=True)
def reset_observability(monkeypatch):
    lifecycle.stop()
    lifecycle._runtime = None
    lifecycle._embedded_apps.clear()
    lifecycle._status = lifecycle.ObservabilityStatus(
        enabled=False,
        mode="off",
        status="off",
    )
    mlflow_adapter._sdk = None
    mlflow_adapter._capture_content = True
    yield
    lifecycle.stop()
    lifecycle._runtime = None
    lifecycle._embedded_apps.clear()
    lifecycle._status = lifecycle.ObservabilityStatus(
        enabled=False,
        mode="off",
        status="off",
    )
    mlflow_adapter._sdk = None
    mlflow_adapter._capture_content = True


def test_observability_defaults_to_disabled_embedded():
    config = CodeHarnessConfig().observability
    assert config.enabled is False
    assert config.mode == "embedded"
    assert config.capture_content is True


def test_observability_loads_nested_environment(monkeypatch):
    monkeypatch.setenv("CODEHARNESS_OBSERVABILITY__ENABLED", "true")
    monkeypatch.setenv("CODEHARNESS_OBSERVABILITY__MODE", "managed")
    monkeypatch.setenv("CODEHARNESS_OBSERVABILITY__PORT", "5017")

    config = CodeHarnessConfig().observability
    assert config.enabled is True
    assert config.mode == "managed"
    assert config.port == 5017


def test_observability_rejects_unsafe_configuration():
    with pytest.raises(ValidationError, match="loopback"):
        ObservabilityConfig(host="0.0.0.0")
    assert ObservabilityConfig(capture_content=True).capture_content is True


def test_uninitialized_adapter_is_a_noop():
    assert mlflow_adapter.is_initialized() is False
    with mlflow_adapter.traced_span("agent.run", "AGENT") as span:
        assert span is None
        mlflow_adapter.annotate(span, **{"codeharness.outcome": "success"})


def test_trace_metrics_bound_failed_names_and_count_calls():
    with mlflow_adapter.run_trace_metrics() as metrics:
        mlflow_adapter.record_tool_call("run_shell", "error")
        mlflow_adapter.record_tool_call("read_file", "error")
        mlflow_adapter.record_tool_call("write_file", "success")
        mlflow_adapter.record_tool_call("grep", "error")
        mlflow_adapter.record_tool_call("run_shell", "error")
        mlflow_adapter.record_llm_call()

    assert isinstance(metrics, mlflow_adapter.TraceMetrics)
    assert metrics.tool_count == 5
    assert metrics.tool_error_count == 4
    assert metrics.llm_call_count == 1
    assert metrics.failed_tool_names == ["run_shell", "read_file", "grep"]


def test_attribute_whitelist_drops_secrets_and_unknown_fields():
    attributes = mlflow_adapter._safe_attributes(
        {
            "codeharness.tool.name": "read_file",
            "codeharness.raw_prompt": "secret prompt",
            "codeharness.tool.output": "secret source",
            "mlflow.chat.tokenUsage": {
                "input_tokens": 11,
                "output_tokens": 7,
                "total_tokens": 18,
            },
            "mlflow.chat.prompt": "secret prompt",
            "mlflow.llm.cost": {
                "input_cost": 0.01,
                "output_cost": 0.02,
                "total_cost": 0.03,
            },
        }
    )

    assert attributes["codeharness.tool.name"] == "read_file"
    assert attributes["mlflow.chat.tokenUsage"]["input_tokens"] == 11
    assert attributes["mlflow.llm.cost"]["total_cost"] == 0.03
    assert not any("secret" in str(value) for value in attributes.values())


def test_span_content_capture_is_complete_and_unredacted():
    sdk = _FakeSdk()
    mlflow_adapter._sdk = sdk
    payload = {
        "api_key": "sk-example-secret-token",
        "messages": [{"role": "user", "content": "x" * 50_000}],
    }

    with mlflow_adapter.traced_span("llm.call", "LLM") as span:
        mlflow_adapter.set_span_inputs(span, payload)
        mlflow_adapter.set_span_outputs(span, {"content": "complete response"})

    assert sdk.manager is not None
    assert sdk.manager.span.inputs == payload
    assert sdk.manager.span.outputs == {"content": "complete response"}


def test_span_content_capture_can_be_disabled():
    sdk = _FakeSdk()
    mlflow_adapter._sdk = sdk
    mlflow_adapter._capture_content = False

    with mlflow_adapter.traced_span("llm.call", "LLM") as span:
        mlflow_adapter.set_span_inputs(span, {"prompt": "hidden"})
        mlflow_adapter.set_span_outputs(span, {"content": "hidden"})

    assert sdk.manager is not None
    assert sdk.manager.span.inputs is None
    assert sdk.manager.span.outputs is None


@pytest.mark.parametrize(
    "value",
    [
        {"input_tokens": 1, "prompt": "secret", "total_tokens": 2},
        {"input_tokens": -1, "output_tokens": 2, "total_tokens": 1},
        {"input_tokens": 1, "output_tokens": 2, "total_tokens": True},
    ],
)
def test_invalid_standard_attribute_containers_are_dropped(value):
    attributes = mlflow_adapter._safe_attributes({"mlflow.chat.tokenUsage": value})
    assert attributes == {}


def test_business_exception_marks_error_without_leaking_message():
    sdk = _FakeSdk()
    mlflow_adapter._sdk = sdk

    with pytest.raises(RuntimeError, match="business failure"):
        with mlflow_adapter.traced_span(
            "tool.read_file",
            "TOOL",
            error_code="TOOL_FAILED",
        ) as span:
            mlflow_adapter.annotate(
                span,
                **{
                    "codeharness.tool.name": "read_file",
                    "codeharness.raw_prompt": "do not persist",
                },
            )
            raise RuntimeError("business failure with secret")

    assert sdk.manager is not None
    assert sdk.manager.span.attributes == {
        "codeharness.tool.name": "read_file",
        "codeharness.error.code": "TOOL_FAILED",
    }
    assert sdk.manager.span.statuses == ["ERROR"]
    assert sdk.manager.exit_args == (None, None, None)
    assert "secret" not in str(sdk.manager.span.attributes)


async def test_cancellation_marks_cancelled_and_propagates():
    sdk = _FakeSdk()
    mlflow_adapter._sdk = sdk

    with pytest.raises(asyncio.CancelledError):
        with mlflow_adapter.traced_span("agent.run", "AGENT"):
            raise asyncio.CancelledError()

    assert sdk.manager is not None
    assert sdk.manager.span.attributes["codeharness.outcome"] == "cancelled"
    assert sdk.manager.span.attributes["codeharness.error.code"] == "CANCELLED"
    assert sdk.manager.span.statuses == ["ERROR"]


def test_lifecycle_off_does_not_initialize_sdk(tmp_path: Path):
    status = lifecycle.start(
        ObservabilityConfig(enabled=False, mode="off"),
        tmp_path,
    )
    assert status.status == "off"
    assert mlflow_adapter.is_initialized() is False


def test_managed_process_exit_is_reported_as_degraded():
    class _Process:
        @staticmethod
        def poll() -> int:
            return 1

    class _Lock:
        released = False

        def release(self) -> None:
            self.released = True

    runtime = type(
        "Runtime",
        (),
        {"process": _Process(), "lock": _Lock()},
    )()
    lifecycle._runtime = runtime
    lifecycle._status = lifecycle.ObservabilityStatus(
        enabled=True,
        mode="managed",
        status="ready",
        url="http://127.0.0.1:5000",
        experiment_name="CodeHarness",
    )

    status = lifecycle.get_status()
    assert status.status == "degraded"
    assert status.enabled is True
    assert lifecycle._runtime is None
    assert runtime.lock.released is True


def test_embedded_mount_keeps_api_and_sse_routes_isolated(tmp_path: Path):
    app = FastAPI()

    @app.get("/api/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/events")
    async def events() -> StreamingResponse:
        async def stream():
            yield "event: ready\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    config = ObservabilityConfig(enabled=True, mode="embedded")
    assert lifecycle.mount_embedded(app, config, tmp_path) is True

    client = TestClient(
        app,
        base_url="http://127.0.0.1:8888",
        client=("127.0.0.1", 50000),
    )
    with client:
        status = lifecycle.start(config, tmp_path)
        assert status.status == "ready"
        assert status.url == "/observability/"

        assert client.get("/api/health").json() == {"ok": True}
        events_response = client.get("/api/events")
        assert events_response.status_code == 200
        assert "event: ready" in events_response.text
        assert client.get("/observability/health").status_code == 200

        page = client.get("/observability/")
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        assert "static-files/static/js/" in page.text

        remote = TestClient(
            app,
            base_url="http://127.0.0.1:8888",
            client=("203.0.113.10", 50000),
        )
        assert remote.get("/observability/").status_code == 403

    stopped = lifecycle.stop()
    assert stopped.status == "stopped"
    assert stopped.enabled is False


@pytest.mark.skipif(
    os.environ.get("CODEHARNESS_RUN_MANAGED_MLFLOW_TEST") != "1",
    reason="starts a managed MLflow subprocess",
)
def test_managed_server_starts_writes_trace_and_stops_process_group(tmp_path: Path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    config = ObservabilityConfig(
        enabled=True,
        mode="managed",
        port=port,
        startup_timeout_seconds=30,
    )
    status = lifecycle.start(config, tmp_path)
    assert status.status == "ready"
    runtime = lifecycle._runtime
    assert runtime is not None
    process_id = runtime.process.pid

    with mlflow_adapter.traced_span("agent.run", "AGENT") as span:
        mlflow_adapter.annotate(
            span,
            **{
                "codeharness.outcome": "success",
                "codeharness.tokens.total": 3,
            },
        )

    stopped = lifecycle.stop()
    assert stopped.status == "stopped"
    assert runtime.process.poll() is not None
    with pytest.raises(ProcessLookupError):
        os.killpg(process_id, 0)
