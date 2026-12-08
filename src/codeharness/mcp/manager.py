"""MCP connection lifecycle and tool discovery using the official Python SDK."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

from codeharness.mcp.adapter import McpToolAdapter, unique_tool_name
from codeharness.mcp.config import McpServerConfig, McpTransportType
from codeharness.workspace.tools import ToolRegistry

logger = logging.getLogger(__name__)

_MAX_TOOLS = 1000
_MAX_SCHEMA_BYTES = 1024 * 1024
_CLOSE_TIMEOUT_SECONDS = 5.0


def _exception_message(error: BaseException) -> str:
    """Flatten TaskGroup/ExceptionGroup errors for actionable status messages."""
    if isinstance(error, BaseExceptionGroup):
        return "; ".join(_exception_message(item) for item in error.exceptions)
    return f"{type(error).__name__}: {error}"


class McpConnectionError(RuntimeError):
    """The MCP server could not be connected or initialized."""


class McpToolUnavailableError(RuntimeError):
    """The requested MCP tool is disabled, untrusted, or disconnected."""


class McpTimeoutError(RuntimeError):
    """An MCP operation exceeded its bounded timeout."""


class McpConnectionState(StrEnum):
    """Connection state exposed to the management UI."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"
    DISABLED = "disabled"


@dataclass(frozen=True)
class McpTool:
    """A discovered MCP tool snapshot."""

    name: str
    description: str | None
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class McpServerStatus:
    """Current status of one configured MCP server."""

    name: str
    transport_type: McpTransportType
    enabled: bool
    trusted: bool
    state: McpConnectionState
    error: str | None
    tools: list[McpTool] = field(default_factory=list)

    @property
    def display_state(self) -> str:
        if not self.enabled:
            return McpConnectionState.DISABLED.value
        if not self.trusted:
            return "untrusted"
        return self.state.value


@dataclass
class _Command:
    kind: str
    future: asyncio.Future[Any]
    name: str | None = None
    arguments: dict[str, Any] | None = None


class _ServerRuntime:
    """Own one SDK context in a dedicated task.

    AnyIO cancel scopes require the transport and ClientSession contexts to be
    entered and exited by the same task. Tool calls arrive from LangGraph tasks,
    so they are serialized through this owner task.
    """

    def __init__(
        self,
        config: McpServerConfig,
        workspace_root: Path | None,
        http_client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self.workspace_root = workspace_root
        self._http_client_factory = http_client_factory
        self.state = McpConnectionState.DISCONNECTED
        self.error: str | None = None
        self.tools: list[McpTool] = []
        self._task: asyncio.Task[None] | None = None
        self._queue: asyncio.Queue[_Command | None] = asyncio.Queue()
        self._ready = asyncio.Event()
        self._lock = asyncio.Lock()
        self._session: ClientSession | None = None

    async def start(self) -> None:
        async with self._lock:
            if self._task is not None and not self._task.done():
                if self.state is McpConnectionState.CONNECTED:
                    return
                await self._wait_ready()
                return
            if not self.config.enabled:
                self.state = McpConnectionState.DISABLED
                return
            if not self.config.trusted:
                self.state = McpConnectionState.DISCONNECTED
                return
            self.state = McpConnectionState.CONNECTING
            self.error = None
            self.tools = []
            self._ready = asyncio.Event()
            self._queue = asyncio.Queue()
            self._task = asyncio.create_task(
                self._run(),
                name=f"mcp-server-{self.config.name}",
            )
            await self._wait_ready()

    async def _wait_ready(self) -> None:
        try:
            await asyncio.wait_for(
                self._ready.wait(),
                timeout=self.config.timeout + 1,
            )
        except TimeoutError as error:
            if self._task is not None:
                self._task.cancel()
            self.state = McpConnectionState.ERROR
            self.error = f"连接 MCP Server 超时（{self.config.timeout:g} 秒）"
            raise McpConnectionError(self.error) from error
        if self.state is McpConnectionState.ERROR:
            raise McpConnectionError(self.error or "MCP Server 连接失败")

    async def _run(self) -> None:
        try:
            if self.config.transport_type is McpTransportType.STDIO:
                transport = stdio_client(
                    StdioServerParameters(
                        command=self.config.command or "",
                        args=self.config.args,
                        env=self.config.resolved_env(),
                        cwd=self.config.resolved_cwd(),
                    )
                )
            elif self.config.transport_type is McpTransportType.SSE:
                sse_options: dict[str, Any] = {
                    "headers": self.config.resolved_headers() or None,
                    "timeout": self.config.timeout,
                    "sse_read_timeout": max(self.config.call_timeout, 300.0),
                }
                if self._http_client_factory is not None:
                    sse_options["httpx_client_factory"] = self._http_client_factory
                transport = sse_client(self.config.resolved_url(), **sse_options)
            else:
                http_options: dict[str, Any] = {
                    "headers": self.config.resolved_headers() or None,
                    "timeout": self.config.timeout,
                }
                if self._http_client_factory is not None:
                    http_options["httpx_client_factory"] = self._http_client_factory
                transport = streamablehttp_client(
                    self.config.resolved_url(),
                    **http_options,
                )

            async with transport as streams:
                read_stream, write_stream = streams[0], streams[1]
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    self.tools = await self._discover_tools(session)
                    self._session = session
                    self.state = McpConnectionState.CONNECTED
                    self.error = None
                    self._ready.set()
                    await self._command_loop(session)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._fail(error)
        finally:
            self._session = None
            if self.state is not McpConnectionState.ERROR:
                self.state = McpConnectionState.DISCONNECTED
            self._ready.set()
            self._fail_pending("MCP Server 已断开")

    async def _command_loop(self, session: ClientSession) -> None:
        while True:
            command = await self._queue.get()
            if command is None:
                return
            if command.kind == "refresh":
                try:
                    tools = await self._discover_tools(session)
                except Exception as error:
                    self._fail(error)
                    if not command.future.done():
                        command.future.set_exception(error)
                    return
                self.tools = tools
                if not command.future.done():
                    command.future.set_result(tools)
                continue
            if command.kind == "call":
                try:
                    result = await session.call_tool(
                        command.name or "",
                        command.arguments or {},
                        read_timeout_seconds=timedelta(seconds=self.config.call_timeout),
                    )
                except Exception as error:
                    if not command.future.done():
                        command.future.set_exception(error)
                    continue
                if not command.future.done():
                    command.future.set_result(result)

    async def _discover_tools(self, session: ClientSession) -> list[McpTool]:
        tools: list[McpTool] = []
        seen_names: set[str] = set()
        seen_cursors: set[str] = set()
        cursor: str | None = None
        while True:
            result = await session.list_tools(cursor=cursor)
            for tool in result.tools:
                if not tool.name or not tool.name.strip():
                    raise McpConnectionError("MCP Server 返回了空工具名称")
                if tool.name in seen_names:
                    raise McpConnectionError(f"MCP Server 返回了重复工具：{tool.name}")
                if not isinstance(tool.inputSchema, dict):
                    raise McpConnectionError(f"MCP 工具 {tool.name} 的 Schema 无效")
                schema_size = len(
                    json.dumps(tool.inputSchema, ensure_ascii=False).encode("utf-8")
                )
                if schema_size > _MAX_SCHEMA_BYTES:
                    raise McpConnectionError(f"MCP 工具 {tool.name} 的 Schema 超过 1MB")
                seen_names.add(tool.name)
                tools.append(
                    McpTool(
                        name=tool.name,
                        description=tool.description,
                        input_schema=tool.inputSchema,
                    )
                )
                if len(tools) > _MAX_TOOLS:
                    raise McpConnectionError("MCP 工具数量超过 1000 个限制")
            cursor = result.nextCursor
            if not cursor:
                break
            if cursor in seen_cursors:
                raise McpConnectionError("MCP Server 返回了重复分页游标")
            seen_cursors.add(cursor)
        return tools

    def _fail(self, error: BaseException) -> None:
        self.state = McpConnectionState.ERROR
        self.error = self.config.redact(_exception_message(error))
        self.tools = []
        self._ready.set()

    def _fail_pending(self, message: str) -> None:
        while not self._queue.empty():
            command = self._queue.get_nowait()
            if command is not None and not command.future.done():
                command.future.set_exception(McpConnectionError(message))

    async def stop(self) -> None:
        async with self._lock:
            task = self._task
            if task is None:
                self.state = McpConnectionState.DISCONNECTED
                return
            if not task.done():
                await self._queue.put(None)
                try:
                    await asyncio.wait_for(task, timeout=_CLOSE_TIMEOUT_SECONDS)
                except TimeoutError:
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
            self._task = None
            self._session = None
            self.tools = []
            self.state = McpConnectionState.DISCONNECTED
            self.error = None

    async def refresh_tools(self) -> list[McpTool]:
        if self.state is not McpConnectionState.CONNECTED:
            raise McpToolUnavailableError(f"MCP Server {self.config.name} 未连接")
        future: asyncio.Future[list[McpTool]] = asyncio.get_running_loop().create_future()
        await self._queue.put(_Command("refresh", future))
        try:
            return await asyncio.wait_for(future, timeout=self.config.timeout)
        except TimeoutError as error:
            raise McpTimeoutError(
                f"刷新 MCP Server {self.config.name} 工具超时"
            ) from error

    async def call_tool(
        self,
        original_tool_name: str,
        arguments: dict[str, Any],
    ) -> types.CallToolResult:
        if self.state is not McpConnectionState.CONNECTED:
            raise McpToolUnavailableError(f"MCP Server {self.config.name} 未连接")
        future: asyncio.Future[types.CallToolResult] = (
            asyncio.get_running_loop().create_future()
        )
        await self._queue.put(
            _Command(
                "call",
                future,
                name=original_tool_name,
                arguments=arguments,
            )
        )
        try:
            return await asyncio.wait_for(future, timeout=self.config.call_timeout)
        except TimeoutError as error:
            raise McpTimeoutError(
                f"MCP 工具 {original_tool_name} 调用超时；操作可能已产生副作用，不会自动重放"
            ) from error


class McpManager:
    """Manage MCP servers for one workspace runtime."""

    def __init__(
        self,
        configs: list[McpServerConfig],
        workspace_root: Path | None = None,
        http_client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.workspace_root = workspace_root
        self._http_client_factory = http_client_factory
        self._configs = {config.name: config for config in configs}
        self._runtimes = {
            config.name: _ServerRuntime(config, workspace_root, http_client_factory)
            for config in configs
        }

    @property
    def configs(self) -> list[McpServerConfig]:
        return list(self._configs.values())

    async def connect_all(self) -> None:
        for runtime in self._runtimes.values():
            if not runtime.config.enabled or not runtime.config.trusted:
                continue
            try:
                await runtime.start()
            except Exception as error:
                logger.warning(
                    "MCP server %s failed to connect: %s",
                    runtime.config.name,
                    runtime.config.redact(error),
                )

    async def disconnect_all(self) -> None:
        await asyncio.gather(
            *(runtime.stop() for runtime in self._runtimes.values()),
            return_exceptions=True,
        )

    async def disconnect(self, server_name: str) -> None:
        runtime = self._runtimes.get(server_name)
        if runtime is not None:
            await runtime.stop()

    async def reconnect(self, server_name: str) -> None:
        runtime = self._require_runtime(server_name)
        if not runtime.config.enabled or not runtime.config.trusted:
            raise McpToolUnavailableError("请先启用并确认信任此 MCP Server")
        await runtime.stop()
        await runtime.start()

    async def refresh_tools(self, server_name: str) -> list[McpTool]:
        runtime = self._require_runtime(server_name)
        if not runtime.config.enabled or not runtime.config.trusted:
            raise McpToolUnavailableError("请先启用并确认信任此 MCP Server")
        return await runtime.refresh_tools()

    async def register_tools(self, registry: ToolRegistry) -> int:
        registered = 0
        for server_name, runtime in self._runtimes.items():
            existing = {
                getattr(tool, "remote_name", None): (name, tool)
                for name, tool in list(registry._tools.items())
                if (
                    getattr(tool, "external_source", None) == "mcp"
                    and getattr(tool, "server_name", None) == server_name
                )
            }
            active_tools = (
                {
                    tool.name: tool
                    for tool in runtime.tools
                    if tool.name not in runtime.config.disabled_tools
                }
                if runtime.state is McpConnectionState.CONNECTED
                else {}
            )
            for remote_name, (name, _tool) in existing.items():
                if remote_name not in active_tools:
                    registry.unregister(name)
            if not active_tools:
                continue
            used_names = set(registry.tool_names())
            for remote_name, tool in active_tools.items():
                existing_entry = existing.get(remote_name)
                description = (
                    f"[Untrusted MCP server: {server_name}] "
                    f"{tool.description or tool.name}"
                )
                if (
                    existing_entry is not None
                    and existing_entry[1].description == description
                    and existing_entry[1].parameters == tool.input_schema
                ):
                    used_names.add(existing_entry[0])
                    continue
                if existing_entry is not None:
                    registry.unregister(existing_entry[0])
                exposed_name = unique_tool_name(server_name, remote_name, used_names)
                registry.register(
                    McpToolAdapter(
                        server_name=server_name,
                        original_name=remote_name,
                        description=tool.description,
                        input_schema=tool.input_schema,
                        exposed_name=exposed_name,
                        caller=self,
                    )
                )
                registered += 1
        return registered

    async def call_tool(
        self,
        server_name: str,
        original_tool_name: str,
        arguments: dict[str, Any],
    ) -> types.CallToolResult:
        runtime = self._require_runtime(server_name)
        if not runtime.config.enabled:
            raise McpToolUnavailableError(f"MCP Server {server_name} 已禁用")
        if not runtime.config.trusted:
            raise McpToolUnavailableError(f"MCP Server {server_name} 尚未确认信任")
        if original_tool_name in runtime.config.disabled_tools:
            raise McpToolUnavailableError(f"MCP 工具 {original_tool_name} 已禁用")
        return await runtime.call_tool(original_tool_name, arguments)

    def statuses(self) -> list[McpServerStatus]:
        return [
            McpServerStatus(
                name=name,
                transport_type=runtime.config.transport_type,
                enabled=runtime.config.enabled,
                trusted=runtime.config.trusted,
                state=runtime.state,
                error=runtime.error,
                tools=list(runtime.tools),
            )
            for name, runtime in self._runtimes.items()
        ]

    def status(self, server_name: str) -> McpServerStatus:
        runtime = self._require_runtime(server_name)
        return McpServerStatus(
            name=server_name,
            transport_type=runtime.config.transport_type,
            enabled=runtime.config.enabled,
            trusted=runtime.config.trusted,
            state=runtime.state,
            error=runtime.error,
            tools=list(runtime.tools),
        )

    def _require_runtime(self, server_name: str) -> _ServerRuntime:
        runtime = self._runtimes.get(server_name)
        if runtime is None:
            raise McpToolUnavailableError(f"MCP Server 不存在：{server_name}")
        return runtime


class McpRuntimeRegistry:
    """Keep one MCP manager per workspace runtime."""

    def __init__(
        self,
        config_loader: Callable[[str | None], Awaitable[list[McpServerConfig]]],
    ) -> None:
        self._config_loader = config_loader
        self._managers: dict[str, McpManager] = {}
        self._roots: dict[str, Path | None] = {}
        self._lock = asyncio.Lock()

    async def manager_for(
        self,
        workspace_id: str | None,
        workspace_root: Path | None,
    ) -> McpManager:
        key = workspace_id or "-"
        async with self._lock:
            existing = self._managers.get(key)
            if existing is not None and self._roots.get(key) == workspace_root:
                return existing
            if existing is not None:
                await existing.disconnect_all()
            configs = await self._config_loader(workspace_id)
            manager = McpManager(configs, workspace_root)
            self._managers[key] = manager
            self._roots[key] = workspace_root
        await manager.connect_all()
        return manager

    async def invalidate(self, workspace_id: str | None) -> None:
        key = workspace_id or "-"
        async with self._lock:
            manager = self._managers.pop(key, None)
            self._roots.pop(key, None)
        if manager is not None:
            await manager.disconnect_all()

    async def close_all(self) -> None:
        async with self._lock:
            managers = list(self._managers.values())
            self._managers.clear()
            self._roots.clear()
        await asyncio.gather(
            *(manager.disconnect_all() for manager in managers),
            return_exceptions=True,
        )
