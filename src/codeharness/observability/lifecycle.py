"""Lifecycle for the optional, CodeHarness-owned MLflow tracking server."""
from __future__ import annotations

import importlib.util
import ipaddress
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from fastapi import FastAPI

from codeharness.infrastructure.config import ObservabilityConfig
from codeharness.infrastructure.run_lock import RunLock
from codeharness.observability import mlflow_adapter

log = logging.getLogger(__name__)

Status = Literal["off", "starting", "ready", "degraded", "stopped"]
_MAX_LOG_BYTES = 1_000_000


@dataclass(frozen=True)
class ObservabilityStatus:
    """User-visible monitoring state."""

    enabled: bool
    mode: str
    status: Status
    url: str | None = None
    experiment_name: str = "CodeHarness"
    detail: str | None = None


@dataclass
class _ManagedRuntime:
    process: subprocess.Popen
    lock: RunLock
    tracking_uri: str
    log_path: Path


_state_lock = threading.RLock()
_runtime: _ManagedRuntime | None = None
_embedded_apps: weakref.WeakSet[Any] = weakref.WeakSet()
_status = ObservabilityStatus(enabled=False, mode="off", status="off")


def get_status() -> ObservabilityStatus:
    global _runtime, _status
    with _state_lock:
        status = _status
        runtime = _runtime
    if (
        runtime is None
        or status.status != "ready"
        or runtime.process.poll() is None
    ):
        return status

    mlflow_adapter.shutdown()
    with _state_lock:
        if _runtime is not runtime:
            return _status
        runtime.lock.release()
        _runtime = None
        degraded = ObservabilityStatus(
            enabled=True,
            mode="managed",
            status="degraded",
            experiment_name=status.experiment_name,
            detail="MLflow 受管进程已退出；监控已关闭，Agent 仍在运行",
        )
        _status = degraded
    return degraded


def _set_status(status: ObservabilityStatus) -> ObservabilityStatus:
    global _status
    with _state_lock:
        _status = status
        return status


def _url_host(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def _base_url(config: ObservabilityConfig) -> str:
    return f"http://{_url_host(config.host)}:{config.port}"


def _port_available(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def _health_ready(url: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{url}/health", timeout=1.0) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def _is_loopback_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return value == "localhost"
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_loopback


def is_loopback_address(value: str) -> bool:
    """Public loopback check shared by the monitoring API and UI mount."""
    return _is_loopback_address(value)


def get_tracking_uri(data_dir: Path) -> str | None:
    """Return the initialized MLflow backend without exposing it to the UI."""
    status = get_status()
    if status.status != "ready":
        return None
    with _state_lock:
        runtime = _runtime
    if runtime is not None:
        return runtime.tracking_uri
    if status.mode == "embedded":
        database, _ = _prepare_data_dir(data_dir)
        return _tracking_store_uri(database)
    return None


def _is_loopback_client(scope: dict[str, Any]) -> bool:
    client = scope.get("client")
    if not client:
        return False
    return _is_loopback_address(str(client[0]))


async def _plain_response(
    send,
    status: int,
    body: bytes,
) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _wait_until_ready(
    url: str,
    process: subprocess.Popen,
    timeout_seconds: int,
) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        if _health_ready(url):
            return True
        time.sleep(0.25)
    return False


def _terminate_owned_process(
    process: subprocess.Popen,
    *,
    timeout: float,
) -> None:
    """Terminate the MLflow process tree owned by this application."""
    def signal_process(sig: int) -> None:
        if os.name == "posix":
            try:
                os.killpg(process.pid, sig)
                return
            except (ProcessLookupError, PermissionError):
                pass
        try:
            process.send_signal(sig)
        except (ProcessLookupError, OSError):
            pass

    def group_alive() -> bool:
        if os.name != "posix":
            return process.poll() is None
        try:
            os.killpg(process.pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    signal_process(signal.SIGTERM)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None and not group_alive():
            return
        time.sleep(0.1)
    signal_process(signal.SIGKILL)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        log.warning("MLflow process did not exit after kill")


def _drain_output(pipe, log_path: Path) -> None:
    """Consume child output and keep the diagnostic log bounded."""
    backup = log_path.with_suffix(".log.1")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    output = None
    try:
        output = log_path.open("a", encoding="utf-8", errors="replace")
        for line in pipe:
            if output.tell() >= _MAX_LOG_BYTES:
                output.close()
                os.replace(log_path, backup)
                output = log_path.open("a", encoding="utf-8", errors="replace")
            output.write(line)
            output.flush()
    except (OSError, ValueError):
        log.debug("MLflow log drain stopped", exc_info=False)
    finally:
        if output is not None:
            output.close()
        try:
            pipe.close()
        except OSError:
            pass


def _prepare_data_dir(data_dir: Path) -> tuple[Path, Path]:
    root = data_dir.expanduser().resolve() / "observability"
    artifacts = root / "artifacts"
    root.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    os.chmod(artifacts, 0o700)
    return root / "mlflow.db", artifacts


def _tracking_store_uri(database: Path) -> str:
    return f"sqlite:///{database}"


def _server_command(config: ObservabilityConfig, database: Path, artifacts: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "mlflow",
        "server",
        "--backend-store-uri",
        _tracking_store_uri(database),
        "--artifacts-destination",
        str(artifacts),
        "--host",
        config.host,
        "--port",
        str(config.port),
        "--workers",
        "1",
    ]


def mount_embedded(
    app: FastAPI,
    config: ObservabilityConfig,
    data_dir: Path,
) -> bool:
    """Mount the fixed-version MLflow ASGI app at `/observability/`.

    MLflow's server app is version-coupled. The mount is intentionally guarded and
    fail-open; if the installed package or route prefix changes, tracing is disabled
    rather than exposing an unverified catch-all route.
    """
    with _state_lock:
        if not config.enabled or config.mode != "embedded":
            return False
        if app in _embedded_apps:
            return True
        database, artifacts = _prepare_data_dir(data_dir)
        # These names are the locked MLflow 3.18.0 environment contract. They must
        # be set before importing mlflow.server because its Flask app is built at
        # module import time.
        os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
        os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
        os.environ["_MLFLOW_STATIC_PREFIX"] = "/observability"
        os.environ["_MLFLOW_SERVER_FILE_STORE"] = _tracking_store_uri(database)
        os.environ["_MLFLOW_SERVER_ARTIFACT_DESTINATION"] = str(artifacts)
        os.environ["_MLFLOW_SERVER_SERVE_ARTIFACTS"] = "true"
        try:
            from mlflow.server.fastapi_app import create_fastapi_app

            mlflow_app = create_fastapi_app()
        except Exception as error:
            log.warning(
                "MLflow embedded mount failed (%s)",
                type(error).__name__,
            )
            return False

        async def guarded(scope, receive, send):
            path = scope.get("path", "")
            if scope.get("type") == "websocket":
                await send({"type": "websocket.close", "code": 1000})
                return
            if scope.get("type") != "http" and scope.get("type") != "lifespan":
                return
            if scope.get("type") == "http" and not _is_loopback_client(scope):
                await _plain_response(send, 403, b"Forbidden")
                return
            if scope.get("type") == "lifespan" or path == "/observability" or path.startswith(
                "/observability/"
            ):
                await mlflow_app(scope, receive, send)
                return
            await _plain_response(send, 404, b"Not Found")

        app.mount("/", guarded)
        _embedded_apps.add(app)
        return True


def start(config: ObservabilityConfig, data_dir: Path) -> ObservabilityStatus:
    """Start the configured observation mode.

    This function performs blocking process startup and health checks. Callers on
    an event loop should run it in a worker thread.
    """
    global _runtime
    with _state_lock:
        if not config.enabled or config.mode == "off":
            mlflow_adapter.shutdown()
            return _set_status(
                ObservabilityStatus(
                    enabled=False,
                    mode="off",
                    status="off",
                    experiment_name=config.experiment_name,
                )
            )
        mlflow_adapter.ensure_loopback_no_proxy()
        if config.mode == "embedded":
            if not _embedded_apps:
                return _set_status(
                    ObservabilityStatus(
                        enabled=True,
                        mode="embedded",
                        status="degraded",
                        experiment_name=config.experiment_name,
                        detail="embedded 路由未挂载；Agent 继续运行，监控已关闭",
                    )
                )
            if importlib.util.find_spec("mlflow") is None:
                return _set_status(
                    ObservabilityStatus(
                        enabled=True,
                        mode="embedded",
                        status="degraded",
                        experiment_name=config.experiment_name,
                        detail="未安装 MLflow；Agent 继续运行，监控已关闭",
                    )
                )
            database, _ = _prepare_data_dir(data_dir)
            if not mlflow_adapter.initialize(
                _tracking_store_uri(database),
                config.experiment_name,
                capture_content=config.capture_content,
            ):
                return _set_status(
                    ObservabilityStatus(
                        enabled=True,
                        mode="embedded",
                        status="degraded",
                        experiment_name=config.experiment_name,
                        detail="MLflow SDK 初始化失败；Agent 继续运行，监控已关闭",
                    )
                )
            return _set_status(
                ObservabilityStatus(
                    enabled=True,
                    mode="embedded",
                    status="ready",
                    url="/observability/",
                    experiment_name=config.experiment_name,
                )
            )
        if _runtime is not None:
            return _status

        _set_status(
            ObservabilityStatus(
                enabled=True,
                mode="managed",
                status="starting",
                experiment_name=config.experiment_name,
            )
        )

        if importlib.util.find_spec("mlflow") is None:
            return _set_status(
                ObservabilityStatus(
                    enabled=True,
                    mode="managed",
                    status="degraded",
                    experiment_name=config.experiment_name,
                    detail="未安装 MLflow；Agent 继续运行，监控已关闭",
                )
            )
        if not _port_available(config.host, config.port):
            return _set_status(
                ObservabilityStatus(
                    enabled=True,
                    mode="managed",
                    status="degraded",
                    experiment_name=config.experiment_name,
                    detail=f"端口 {config.port} 已被占用；不会连接未知服务",
                )
            )

        database, artifacts = _prepare_data_dir(data_dir)
        mlflow_adapter.ensure_loopback_no_proxy()
        lock = RunLock(database.parent, "managed-server")
        if not lock.acquire():
            return _set_status(
                ObservabilityStatus(
                    enabled=True,
                    mode="managed",
                    status="degraded",
                    experiment_name=config.experiment_name,
                    detail="另一个 CodeHarness 实例正在管理 MLflow",
                )
            )

        environment = os.environ.copy()
        environment["MLFLOW_DISABLE_TELEMETRY"] = "true"
        environment["MLFLOW_DISABLE_AGENT_HINT"] = "1"
        process: subprocess.Popen | None = None
        try:
            process = subprocess.Popen(
                _server_command(config, database, artifacts),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=environment,
                start_new_session=True,
            )
            log_path = database.parent / "mlflow.log"
            if process.stdout is not None:
                threading.Thread(
                    target=_drain_output,
                    args=(process.stdout, log_path),
                    name="codeharness-mlflow-log",
                    daemon=True,
                ).start()

            url = _base_url(config)
            if not _wait_until_ready(
                url,
                process,
                timeout_seconds=config.startup_timeout_seconds,
            ):
                raise RuntimeError("MLflow 未在限定时间内就绪")
            if not mlflow_adapter.initialize(
                url,
                config.experiment_name,
                capture_content=config.capture_content,
            ):
                raise RuntimeError("MLflow SDK 初始化失败")
            _runtime = _ManagedRuntime(
                process=process,
                lock=lock,
                tracking_uri=url,
                log_path=log_path,
            )
            return _set_status(
                ObservabilityStatus(
                    enabled=True,
                    mode="managed",
                    status="ready",
                    url=url,
                    experiment_name=config.experiment_name,
                )
            )
        except Exception as error:
            if process is not None:
                _terminate_owned_process(process, timeout=5)
            lock.release()
            log.warning("MLflow managed startup failed (%s)", type(error).__name__)
            return _set_status(
                ObservabilityStatus(
                    enabled=True,
                    mode="managed",
                    status="degraded",
                    experiment_name=config.experiment_name,
                    detail="MLflow 启动失败；Agent 继续运行，监控已关闭",
                )
            )


def stop() -> ObservabilityStatus:
    """Flush traces and stop only the MLflow process owned by this app."""
    global _runtime
    with _state_lock:
        runtime = _runtime
        _runtime = None
    mlflow_adapter.shutdown()
    if runtime is None:
        previous = get_status()
        if previous.enabled or previous.status in {"starting", "ready", "degraded"}:
            return _set_status(
                ObservabilityStatus(
                    enabled=False,
                    mode=previous.mode,
                    status="stopped",
                    experiment_name=previous.experiment_name,
                )
            )
        return previous

    process = runtime.process
    _terminate_owned_process(process, timeout=10)
    runtime.lock.release()
    return _set_status(
        ObservabilityStatus(
            enabled=False,
            mode="managed",
            status="stopped",
            experiment_name=_status.experiment_name,
        )
    )
