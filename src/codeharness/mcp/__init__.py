"""MCP (Model Context Protocol) client implementation."""
import asyncio
import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from codeharness.workspace.tools import ToolRegistry, ToolResult


class McpTransportType(Enum):
    """MCP transport types."""
    STDIO = "stdio"
    HTTP = "http"


@dataclass
class McpResource:
    """MCP resource definition."""

    uri: str
    name: str
    description: str | None = None
    mime_type: str | None = None


@dataclass
class McpTool:
    """MCP tool definition."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class McpPrompt:
    """MCP prompt template."""

    name: str
    description: str
    arguments: list[dict[str, Any]]


@dataclass
class McpServerConfig:
    """MCP server configuration."""

    name: str
    transport_type: McpTransportType
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    url: str | None = None
    trusted: bool = False
    timeout: float = 30.0


class McpClient:
    """
    MCP client for communicating with external context providers.

    Supports stdio and HTTP transports.
    """

    def __init__(self, config: McpServerConfig):
        """
        Initialize MCP client.

        Args:
            config: Server configuration
        """
        self.config = config
        self._process: asyncio.subprocess.Process | None = None
        self._http_client: httpx.AsyncClient | None = None

    async def connect(self) -> None:
        """
        Connect to MCP server.

        Raises:
            ConnectionError: If connection fails
        """
        if self.config.transport_type == McpTransportType.STDIO:
            await self._connect_stdio()
        elif self.config.transport_type == McpTransportType.HTTP:
            await self._connect_http()
        else:
            raise ValueError(f"Unsupported transport: {self.config.transport_type}")

    async def _connect_stdio(self) -> None:
        """Connect to stdio-based MCP server."""
        if not self.config.command:
            raise ValueError("Command required for stdio transport")

        try:
            self._process = await asyncio.create_subprocess_exec(
                self.config.command,
                *(self.config.args or []),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self.config.env,
            )
        except Exception as e:
            raise ConnectionError(f"Failed to start MCP server: {e}")

    async def _connect_http(self) -> None:
        """Connect to HTTP-based MCP server."""
        if not self.config.url:
            raise ValueError("URL required for HTTP transport")

        self._http_client = httpx.AsyncClient(
            base_url=self.config.url,
            timeout=self.config.timeout,
        )

        # Test connection
        try:
            response = await self._http_client.get("/health")
            response.raise_for_status()
        except Exception as e:
            raise ConnectionError(f"Failed to connect to MCP server: {e}")

    async def disconnect(self) -> None:
        """Disconnect from MCP server."""
        if self._process:
            self._process.terminate()
            await self._process.wait()
            self._process = None

        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    async def __aenter__(self):
        """Connect the client for use in an async context manager."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Disconnect the client when leaving an async context manager."""
        await self.disconnect()

    async def list_resources(self) -> list[McpResource]:
        """
        List available resources.

        Returns:
            List of resources
        """
        response = await self._send_request("resources/list", {})

        resources = []
        for item in response.get("resources", []):
            resources.append(McpResource(
                uri=item["uri"],
                name=item["name"],
                description=item.get("description"),
                mime_type=item.get("mimeType"),
            ))

        return resources

    async def read_resource(self, uri: str) -> str:
        """
        Read resource content.

        Args:
            uri: Resource URI

        Returns:
            Resource content
        """
        response = await self._send_request("resources/read", {"uri": uri})

        contents = response.get("contents", [])
        if not contents:
            return ""

        # Return first content item
        return contents[0].get("text", "")

    async def list_tools(self) -> list[McpTool]:
        """
        List available tools.

        Returns:
            List of tools
        """
        response = await self._send_request("tools/list", {})

        tools = []
        for item in response.get("tools", []):
            tools.append(McpTool(
                name=item["name"],
                description=item["description"],
                input_schema=item["inputSchema"],
            ))

        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """
        Call a tool.

        Args:
            name: Tool name
            arguments: Tool arguments

        Returns:
            Tool result
        """
        response = await self._send_request("tools/call", {
            "name": name,
            "arguments": arguments,
        })

        return response.get("content", [])

    async def list_prompts(self) -> list[McpPrompt]:
        """
        List available prompts.

        Returns:
            List of prompts
        """
        response = await self._send_request("prompts/list", {})

        prompts = []
        for item in response.get("prompts", []):
            prompts.append(McpPrompt(
                name=item["name"],
                description=item["description"],
                arguments=item.get("arguments", []),
            ))

        return prompts

    async def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> str:
        """
        Get prompt template.

        Args:
            name: Prompt name
            arguments: Prompt arguments

        Returns:
            Rendered prompt
        """
        response = await self._send_request("prompts/get", {
            "name": name,
            "arguments": arguments or {},
        })

        messages = response.get("messages", [])
        if not messages:
            return ""

        # Concatenate message contents
        return "\n".join(msg.get("content", {}).get("text", "") for msg in messages)

    async def _send_request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """
        Send JSON-RPC request to MCP server.

        Args:
            method: RPC method
            params: Method parameters

        Returns:
            Response result

        Raises:
            RuntimeError: If request fails
        """
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params,
        }

        if self.config.transport_type == McpTransportType.STDIO:
            return await self._send_stdio_request(request)
        else:
            return await self._send_http_request(request)

    async def _send_stdio_request(self, request: dict) -> dict[str, Any]:
        """Send request via stdio."""
        if not self._process or not self._process.stdin or not self._process.stdout:
            raise RuntimeError("Not connected to stdio server")

        # Send request
        request_line = json.dumps(request) + "\n"
        self._process.stdin.write(request_line.encode())
        await self._process.stdin.drain()

        # Read response
        try:
            response_line = await asyncio.wait_for(
                self._process.stdout.readline(),
                timeout=self.config.timeout,
            )
        except TimeoutError as error:
            raise RuntimeError("MCP stdio request timed out") from error
        if len(response_line) > 1024 * 1024:
            raise RuntimeError("MCP response exceeded 1MB")
        response = json.loads(response_line.decode())

        if "error" in response:
            raise RuntimeError(f"MCP error: {response['error']}")

        return response.get("result", {})

    async def _send_http_request(self, request: dict) -> dict[str, Any]:
        """Send request via HTTP."""
        if not self._http_client:
            raise RuntimeError("Not connected to HTTP server")

        response = await self._http_client.post("/rpc", json=request)
        response.raise_for_status()

        data = response.json()

        if "error" in data:
            raise RuntimeError(f"MCP error: {data['error']}")

        return data.get("result", {})


class McpToolAdapter:
    """Expose one untrusted MCP tool through the unified tool executor."""

    external_source = "mcp"

    def __init__(
        self,
        *,
        server_name: str,
        tool: McpTool,
        client: McpClient,
    ) -> None:
        self.server_name = server_name
        self.name = f"mcp__{server_name}__{tool.name}".replace("-", "_")
        self.description = (
            f"[Untrusted MCP server: {server_name}] {tool.description or tool.name}"
        )
        self.parameters = tool.input_schema
        self.remote_name = tool.name
        self.client = client
        self.external_untrusted = not client.config.trusted
        self.trust_reason = f"MCP tool '{self.remote_name}' from '{server_name}' requires approval"

    async def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        try:
            content = await self.client.call_tool(self.remote_name, arguments)
        except Exception as error:
            return ToolResult(status="error", error=f"MCP tool failed: {error}")
        serialized = json.dumps(content, ensure_ascii=False)
        if len(serialized.encode("utf-8")) > 1024 * 1024:
            return ToolResult(status="error", error="MCP tool response exceeded 1MB")
        return ToolResult(
            status="success",
            content={
                "untrusted": True,
                "server": self.server_name,
                "tool": self.remote_name,
                "content": content,
            },
        )

class McpClientManager:
    """Manage multiple MCP clients."""

    def __init__(self):
        """Initialize manager."""
        self._clients: dict[str, McpClient] = {}

    def add_client(self, name: str, config: McpServerConfig) -> None:
        """
        Add MCP client.

        Args:
            name: Client name
            config: Client configuration
        """
        self._clients[name] = McpClient(config)

    def get_client(self, name: str) -> McpClient | None:
        """
        Get client by name.

        Args:
            name: Client name

        Returns:
            Client if found
        """
        return self._clients.get(name)

    async def connect_all(self) -> None:
        """Connect all clients."""
        for client in self._clients.values():
            try:
                await client.connect()
            except ConnectionError:
                # Log but continue
                pass

    async def register_tools(self, registry: ToolRegistry) -> int:
        """Discover and register tools from all connected servers."""
        registered = 0
        for server_name, client in self._clients.items():
            for tool in await client.list_tools():
                registry.register(
                    McpToolAdapter(
                        server_name=server_name,
                        tool=tool,
                        client=client,
                    )
                )
                registered += 1
        return registered

    async def disconnect_all(self) -> None:
        """Disconnect all clients."""
        for client in self._clients.values():
            await client.disconnect()
