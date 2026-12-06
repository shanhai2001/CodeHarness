"""Tests for MCP client."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from codeharness.mcp import (
    McpClient,
    McpClientManager,
    McpServerConfig,
    McpTransportType,
)


@pytest.fixture
def stdio_config():
    """Create stdio config."""
    return McpServerConfig(
        name="test-stdio",
        transport_type=McpTransportType.STDIO,
        command="node",
        args=["server.js"],
        trusted=True,
    )


@pytest.fixture
def http_config():
    """Create HTTP config."""
    return McpServerConfig(
        name="test-http",
        transport_type=McpTransportType.HTTP,
        url="http://localhost:8080",
        trusted=False,
    )


@pytest.mark.asyncio
async def test_mcp_client_connect_stdio(stdio_config):
    """Test connecting to stdio MCP server."""
    client = McpClient(stdio_config)

    mock_process = MagicMock()
    mock_process.stdin = MagicMock()
    mock_process.stdout = MagicMock()

    with patch("asyncio.create_subprocess_exec", return_value=mock_process):
        await client.connect()

    assert client._process is not None


@pytest.mark.asyncio
async def test_mcp_client_connect_http(http_config):
    """Test connecting to HTTP MCP server."""
    client = McpClient(http_config)

    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=mock_response)

        await client.connect()

    assert client._http_client is not None


@pytest.mark.asyncio
async def test_mcp_client_list_resources(http_config):
    """Test listing resources."""
    client = McpClient(http_config)

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "result": {
            "resources": [
                {
                    "uri": "file://test.txt",
                    "name": "test.txt",
                    "description": "Test file",
                    "mimeType": "text/plain",
                }
            ]
        }
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.post = AsyncMock(return_value=mock_response)

        await client.connect()
        resources = await client.list_resources()

    assert len(resources) == 1
    assert resources[0].name == "test.txt"
    assert resources[0].uri == "file://test.txt"


@pytest.mark.asyncio
async def test_mcp_client_read_resource(http_config):
    """Test reading resource."""
    client = McpClient(http_config)

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "result": {
            "contents": [
                {"text": "Hello, world!"}
            ]
        }
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.post = AsyncMock(return_value=mock_response)

        await client.connect()
        content = await client.read_resource("file://test.txt")

    assert content == "Hello, world!"


@pytest.mark.asyncio
async def test_mcp_client_list_tools(http_config):
    """Test listing tools."""
    client = McpClient(http_config)

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "result": {
            "tools": [
                {
                    "name": "query_db",
                    "description": "Query database",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                    },
                }
            ]
        }
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.post = AsyncMock(return_value=mock_response)

        await client.connect()
        tools = await client.list_tools()

    assert len(tools) == 1
    assert tools[0].name == "query_db"


@pytest.mark.asyncio
async def test_mcp_client_call_tool(http_config):
    """Test calling a tool."""
    client = McpClient(http_config)

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "result": {
            "content": [{"text": "Query result"}]
        }
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.post = AsyncMock(return_value=mock_response)

        await client.connect()
        result = await client.call_tool("query_db", {"query": "SELECT * FROM users"})

    assert result == [{"text": "Query result"}]


@pytest.mark.asyncio
async def test_mcp_client_disconnect(http_config):
    """Test disconnecting."""
    client = McpClient(http_config)

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.aclose = AsyncMock()

        await client.connect()
        await client.disconnect()

    assert client._http_client is None


@pytest.mark.asyncio
async def test_mcp_client_context_manager(http_config):
    """Test using client as context manager."""
    client = McpClient(http_config)

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.aclose = AsyncMock()

        async with client:
            assert client._http_client is not None

    assert client._http_client is None


def test_mcp_client_manager_add_client(stdio_config):
    """Test adding client to manager."""
    manager = McpClientManager()

    manager.add_client("test", stdio_config)

    client = manager.get_client("test")
    assert client is not None
    assert client.config.name == "test-stdio"


def test_mcp_client_manager_get_nonexistent():
    """Test getting non-existent client."""
    manager = McpClientManager()

    client = manager.get_client("nonexistent")

    assert client is None


@pytest.mark.asyncio
async def test_mcp_client_manager_connect_all(stdio_config, http_config):
    """Test connecting all clients."""
    manager = McpClientManager()
    manager.add_client("stdio", stdio_config)
    manager.add_client("http", http_config)

    with patch("asyncio.create_subprocess_exec") as mock_stdio:
        with patch("httpx.AsyncClient") as mock_http:
            mock_process = MagicMock()
            mock_process.stdin = MagicMock()
            mock_process.stdout = MagicMock()
            mock_stdio.return_value = mock_process

            mock_client = mock_http.return_value
            mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))

            await manager.connect_all()

    # Both clients should be connected
    stdio_client = manager.get_client("stdio")
    http_client = manager.get_client("http")

    assert stdio_client._process is not None
    assert http_client._http_client is not None


@pytest.mark.asyncio
async def test_mcp_client_manager_disconnect_all(http_config):
    """Test disconnecting all clients."""
    manager = McpClientManager()
    manager.add_client("test", http_config)

    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client = mock_client_class.return_value
        mock_client.get = AsyncMock(return_value=MagicMock(raise_for_status=MagicMock()))
        mock_client.aclose = AsyncMock()

        await manager.connect_all()
        await manager.disconnect_all()

    client = manager.get_client("test")
    assert client._http_client is None
