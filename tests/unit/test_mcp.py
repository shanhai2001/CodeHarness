"""Tests for MCP configuration, adaptation, and official SDK lifecycle."""
from __future__ import annotations

import asyncio
import json
import socket
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import uvicorn
from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from codeharness.agent.events import EventBus
from codeharness.agent.model import ModelResponse
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, RunStatus, Workspace
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.mcp import (
    McpConfigError,
    McpConnectionState,
    McpManager,
    McpServerConfig,
    adapt_call_result,
    normalize_tool_name,
    parse_mcp_servers,
    unique_tool_name,
)
from codeharness.workspace.tools import ToolCall, ToolRegistry


def write_stdio_server(path: Path) -> Path:
    path.write_text(
        "from mcp.server.fastmcp import FastMCP\n"
        "\n"
        "server = FastMCP('test-server')\n"
        "\n"
        "@server.tool()\n"
        "def echo(text: str) -> str:\n"
        "    return f'echo:{text}'\n"
        "\n"
        "@server.tool()\n"
        "def structured(value: int) -> dict:\n"
        "    return {'value': value, 'ok': True}\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    server.run(transport='stdio')\n",
        encoding="utf-8",
    )
    return path


def test_parse_import_infers_transport_and_defaults_disabled() -> None:
    configs = parse_mcp_servers(
        {
            "mcpServers": {
                "local": {
                    "command": "python",
                    "args": ["server.py"],
                },
                "remote": {
                    "url": "https://example.com/mcp",
                    "headers": {"Authorization": "${MCP_TOKEN}"},
                    "enabled": True,
                },
            }
        }
    )

    assert [config.name for config in configs] == ["local", "remote"]
    assert configs[0].transport_type.value == "stdio"
    assert configs[0].enabled is False
    assert configs[1].transport_type.value == "http"
    assert configs[1].enabled is True
    assert configs[1].trusted is False


def test_parse_import_rejects_unknown_or_ambiguous_transport() -> None:
    with pytest.raises(McpConfigError, match="未知|无效"):
        parse_mcp_servers(
            {"mcpServers": {"bad": {"type": "websocket", "url": "https://example.com"}}}
        )
    with pytest.raises(McpConfigError, match="无法仅根据"):
        parse_mcp_servers({"mcpServers": {"bad": {"enabled": True}}})


def test_parse_import_accepts_sse_transport() -> None:
    configs = parse_mcp_servers(
        {
            "mcpServers": {
                "amap": {
                    "type": "sse",
                    "url": "https://mcp.amap.com/sse?key=${AMAP_API_KEY}",
                }
            }
        }
    )

    assert len(configs) == 1
    assert configs[0].transport_type.value == "sse"
    assert configs[0].enabled is False
    assert configs[0].trusted is False


def test_url_environment_reference_resolution_and_redaction(monkeypatch) -> None:
    monkeypatch.setenv("AMAP_API_KEY", "secret-amap-key")
    config = McpServerConfig(
        name="amap",
        type="sse",
        url="https://mcp.amap.com/sse?key=${AMAP_API_KEY}",
        trusted=True,
        enabled=True,
    )

    assert config.resolved_url() == "https://mcp.amap.com/sse?key=secret-amap-key"
    assert config.sanitized_dict()["url"] == "https://mcp.amap.com/sse?key=${AMAP_API_KEY}"
    assert "secret-amap-key" not in config.redact("failed secret-amap-key")


def test_url_literal_secret_is_sanitized_and_redacted() -> None:
    config = McpServerConfig(
        name="amap",
        type="sse",
        url="https://mcp.amap.com/sse?key=literal-key&city=beijing",
        trusted=True,
        enabled=True,
    )

    sanitized = config.sanitized_dict()["url"]
    query = parse_qs(urlparse(sanitized).query)
    assert query["key"] == ["***"]
    assert query["city"] == ["beijing"]
    assert "literal-key" not in sanitized
    assert "literal-key" not in config.redact("failed literal-key")


def test_env_reference_resolution_and_redaction(monkeypatch) -> None:
    monkeypatch.setenv("MCP_TOKEN", "super-secret")
    config = McpServerConfig(
        name="remote",
        type="http",
        url="https://example.com/mcp",
        headers={"Authorization": "${MCP_TOKEN}"},
        trusted=True,
        enabled=True,
    )

    assert config.resolved_headers() == {"Authorization": "super-secret"}
    assert "super-secret" not in config.redact("failed super-secret")
    assert config.sanitized_dict()["headers"] == {"Authorization": "${MCP_TOKEN}"}


def test_env_reference_missing_is_explicit(monkeypatch) -> None:
    monkeypatch.delenv("MCP_MISSING", raising=False)
    config = McpServerConfig(
        name="local",
        type="stdio",
        command="python",
        env={"TOKEN": "${MCP_MISSING}"},
    )
    with pytest.raises(McpConfigError, match="MCP_MISSING"):
        config.resolved_env()


def test_tool_name_normalization_and_collision() -> None:
    long_server = "server" * 30
    long_tool = "tool" * 30
    name = normalize_tool_name(long_server, long_tool)
    assert len(name) <= 64
    assert name.startswith("mcp__")

    used: set[str] = set()
    first = unique_tool_name("same", "tool", used)
    second = unique_tool_name("same", "tool", used)
    assert first != second
    assert first in used
    assert second in used


def test_adapt_text_structured_and_multimedia_results() -> None:
    text = adapt_call_result(
        types.CallToolResult(content=[types.TextContent(type="text", text="hello")])
    )
    assert text.status == "success"
    assert text.content == "hello"

    structured = adapt_call_result(
        types.CallToolResult(
            content=[types.TextContent(type="text", text="ignored")],
            structuredContent={"answer": 42},
        )
    )
    assert structured.status == "success"
    assert structured.content["structured_content"] == {"answer": 42}

    image = adapt_call_result(
        types.CallToolResult(
            content=[
                types.ImageContent(
                    type="image",
                    data="aGVsbG8=",
                    mimeType="image/png",
                )
            ]
        )
    )
    assert image.status == "success"
    assert image.content["content"][0]["data_omitted"] is True
    assert "aGVsbG8=" not in json.dumps(image.content)

    failed = adapt_call_result(
        types.CallToolResult(
            content=[types.TextContent(type="text", text="remote failed")],
            isError=True,
        )
    )
    assert failed.status == "error"
    assert failed.error == "remote failed"


@pytest.mark.asyncio
async def test_manager_discovers_calls_and_disconnects_stdio(tmp_path: Path) -> None:
    server = write_stdio_server(tmp_path / "server.py")
    config = McpServerConfig(
        name="local",
        type="stdio",
        command=sys.executable,
        args=[str(server)],
        trusted=True,
        enabled=True,
        call_timeout=15,
    )
    manager = McpManager([config], tmp_path)
    try:
        await manager.connect_all()
        status = manager.status("local")
        assert status.state is McpConnectionState.CONNECTED
        assert {tool.name for tool in status.tools} == {"echo", "structured"}

        registry = ToolRegistry()
        assert await manager.register_tools(registry) == 2
        assert registry.has_tool("mcp__local__echo")
        adapter = registry.get("mcp__local__echo")
        assert adapter is not None
        result = await adapter.execute({"text": "hi"}, {})
        assert result.status == "success"
        assert result.content["structured_content"]["result"] == "echo:hi"

        assert await manager.register_tools(registry) == 0
    finally:
        await manager.disconnect_all()
    assert manager.status("local").state is McpConnectionState.DISCONNECTED


@pytest.mark.asyncio
async def test_untrusted_and_disabled_tools_are_not_registered(tmp_path: Path) -> None:
    server = write_stdio_server(tmp_path / "server.py")
    untrusted = McpServerConfig(
        name="untrusted",
        type="stdio",
        command=sys.executable,
        args=[str(server)],
        trusted=False,
        enabled=True,
    )
    disabled = McpServerConfig(
        name="disabled",
        type="stdio",
        command=sys.executable,
        args=[str(server)],
        trusted=True,
        enabled=True,
        disabledTools=["echo"],
    )
    manager = McpManager([untrusted, disabled], tmp_path)
    try:
        await manager.connect_all()
        registry = ToolRegistry()
        await manager.register_tools(registry)
        assert not any(name.startswith("mcp__untrusted__") for name in registry.tool_names())
        assert not registry.has_tool("mcp__disabled__echo")
        assert registry.has_tool("mcp__disabled__structured")
        assert manager.status("untrusted").display_state == "untrusted"
    finally:
        await manager.disconnect_all()


@pytest.mark.asyncio
async def test_registry_replaces_server_snapshot_and_requires_approval(tmp_path: Path) -> None:
    server = write_stdio_server(tmp_path / "server.py")
    config = McpServerConfig(
        name="local",
        type="stdio",
        command=sys.executable,
        args=[str(server)],
        trusted=True,
        enabled=True,
        call_timeout=15,
    )
    manager = McpManager([config], tmp_path)
    try:
        await manager.connect_all()
        registry = ToolRegistry()
        await manager.register_tools(registry)
        assert registry.has_tool("mcp__local__echo")
        assert registry.has_tool("mcp__local__structured")

        runtime = manager._runtimes["local"]
        runtime.config = config.model_copy(update={"disabled_tools": ["echo"]})
        await manager.register_tools(registry)
        assert not registry.has_tool("mcp__local__echo")
        assert registry.has_tool("mcp__local__structured")

        executor = ToolExecutor(registry, permission_mode=PermissionMode.READ_ONLY)
        call = ToolCall(
            id="call_mcp",
            name="mcp__local__structured",
            arguments={"value": 7},
        )
        denied = await executor.execute(call, "workspace", {"run_id": "run"})
        assert denied.status == "error"
        assert "MCP 工具" in denied.error

        approved = await executor.execute(
            call,
            "workspace",
            {"run_id": "run"},
            approved=True,
        )
        assert approved.status == "success"
        assert json.loads(approved.content) == {"value": 7, "ok": True}
    finally:
        await manager.disconnect_all()


@pytest.mark.asyncio
async def test_agent_runtime_executes_mcp_tool_after_approval(tmp_path: Path) -> None:
    server = write_stdio_server(tmp_path / "server.py")
    config = McpServerConfig(
        name="local",
        type="stdio",
        command=sys.executable,
        args=[str(server)],
        trusted=True,
        enabled=True,
        call_timeout=15,
    )
    manager = McpManager([config], tmp_path)
    database = Database(tmp_path / "agent-mcp.db")
    await database.initialize()
    try:
        await manager.connect_all()
        registry = ToolRegistry()
        await manager.register_tools(registry)
        provider = AsyncMock()
        provider.generate.side_effect = [
            ModelResponse(
                content=None,
                tool_calls=[
                    {
                        "id": "mcp-call-1",
                        "type": "function",
                        "function": {
                            "name": "mcp__local__echo",
                            "arguments": '{"text":"runtime"}',
                        },
                    }
                ],
                usage=None,
                finish_reason="tool_calls",
            ),
            ModelResponse(
                content="MCP runtime completed",
                tool_calls=None,
                usage=None,
                finish_reason="stop",
            ),
        ]
        async with database.get_session() as session:
            await WorkspaceRepository(session).create(
                Workspace(
                    id="workspace",
                    name="Workspace",
                    root_path=str(tmp_path),
                    permission_mode=PermissionMode.READ_ONLY,
                    created_at=datetime.now(),
                )
            )
            await session.commit()
            service = AgentServiceV2(
                provider,
                registry,
                ToolExecutor(registry, permission_mode=PermissionMode.READ_ONLY),
                SessionRepository(session),
                RunRepository(session),
                EventBus(),
                str(tmp_path / "checkpoints.db"),
                mcp_manager=manager,
                mcp_manager_owned=False,
            )
            paused = await service.execute(
                RunRequest(
                    workspace_path=tmp_path,
                    workspace_id="workspace",
                    user_message="call the MCP echo tool",
                )
            )
            assert paused.status is RunStatus.WAITING_USER
            completed = await service.resume_interrupted(paused.run_id, "批准")
            assert completed.status is RunStatus.COMPLETED
            assert completed.assistant_message == "MCP runtime completed"
            assert provider.generate.await_count == 2
            tool_messages = [
                message
                for message in provider.generate.await_args.kwargs["messages"]
                if message.role == "tool"
            ]
            assert "echo:runtime" in str(tool_messages[-1].content)
    finally:
        await manager.disconnect_all()
        await database.close()


@pytest.mark.asyncio
async def test_manager_discovers_and_calls_streamable_http() -> None:
    server = FastMCP(
        "http-test",
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )

    @server.tool()
    def echo(text: str) -> str:
        return f"http:{text}"

    app = server.streamable_http_app()

    def http_client_factory(**kwargs):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            **kwargs,
        )

    config = McpServerConfig(
        name="remote",
        type="http",
        url="http://127.0.0.1/mcp",
        trusted=True,
        enabled=True,
        call_timeout=15,
    )
    manager = McpManager([config], http_client_factory=http_client_factory)
    async with app.router.lifespan_context(app):
        try:
            await manager.connect_all()
            assert manager.status("remote").state is McpConnectionState.CONNECTED
            registry = ToolRegistry()
            assert await manager.register_tools(registry) == 1
            adapter = registry.get("mcp__remote__echo")
            assert adapter is not None
            result = await adapter.execute({"text": "hi"}, {})
            assert result.status == "success"
            assert "http:hi" in json.dumps(result.content)
        finally:
            await manager.disconnect_all()


@asynccontextmanager
async def run_sse_server():
    server = FastMCP(
        "sse-test",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )

    @server.tool()
    def echo(text: str) -> str:
        return f"sse:{text}"

    app = server.sse_app()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
    except PermissionError:
        pytest.skip("当前环境禁止绑定回环端口，无法启动真实 SSE 测试服务")
    port = sock.getsockname()[1]
    sock.close()

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    uvicorn_server = uvicorn.Server(config)
    task = asyncio.create_task(uvicorn_server.serve())
    for _ in range(200):
        if uvicorn_server.started:
            break
        await asyncio.sleep(0.025)
    if not uvicorn_server.started:
        uvicorn_server.should_exit = True
        await task
        raise RuntimeError("SSE 测试服务启动失败")
    try:
        yield f"http://127.0.0.1:{port}/sse"
    finally:
        uvicorn_server.should_exit = True
        await task


@pytest.mark.asyncio
async def test_manager_discovers_calls_and_disconnects_sse() -> None:
    async with run_sse_server() as url:
        config = McpServerConfig(
            name="remote",
            type="sse",
            url=url,
            trusted=True,
            enabled=True,
            call_timeout=15,
        )
        manager = McpManager([config])
        try:
            await manager.connect_all()
            assert manager.status("remote").state is McpConnectionState.CONNECTED
            assert {tool.name for tool in manager.status("remote").tools} == {"echo"}

            registry = ToolRegistry()
            assert await manager.register_tools(registry) == 1
            adapter = registry.get("mcp__remote__echo")
            assert adapter is not None
            result = await adapter.execute({"text": "hi"}, {})
            assert result.status == "success"
            assert "sse:hi" in json.dumps(result.content)
        finally:
            await manager.disconnect_all()
        assert manager.status("remote").state is McpConnectionState.DISCONNECTED


@pytest.mark.asyncio
async def test_untrusted_sse_is_not_connected_or_registered() -> None:
    config = McpServerConfig(
        name="untrusted-sse",
        type="sse",
        url="http://127.0.0.1:1/sse",
        trusted=False,
        enabled=True,
        timeout=1,
    )
    manager = McpManager([config])
    try:
        await manager.connect_all()
        registry = ToolRegistry()
        await manager.register_tools(registry)
        assert manager.status("untrusted-sse").state is McpConnectionState.DISCONNECTED
        assert manager.status("untrusted-sse").display_state == "untrusted"
        assert not any(
            name.startswith("mcp__untrusted-sse__") for name in registry.tool_names()
        )
    finally:
        await manager.disconnect_all()
