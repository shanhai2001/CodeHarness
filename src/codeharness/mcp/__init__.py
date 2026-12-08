"""MCP integration using the official Python SDK."""

from codeharness.mcp.adapter import (
    McpToolAdapter,
    adapt_call_result,
    normalize_tool_name,
    unique_tool_name,
)
from codeharness.mcp.config import (
    McpConfigError,
    McpServerConfig,
    McpTransportType,
    export_mcp_servers,
    merge_url_secrets,
    parse_mcp_servers,
)
from codeharness.mcp.manager import (
    McpConnectionError,
    McpConnectionState,
    McpManager,
    McpRuntimeRegistry,
    McpServerStatus,
    McpTimeoutError,
    McpTool,
    McpToolUnavailableError,
)

__all__ = [
    "McpConfigError",
    "McpConnectionError",
    "McpConnectionState",
    "McpManager",
    "McpRuntimeRegistry",
    "McpServerConfig",
    "McpServerStatus",
    "McpTimeoutError",
    "McpTool",
    "McpToolAdapter",
    "McpToolUnavailableError",
    "McpTransportType",
    "adapt_call_result",
    "export_mcp_servers",
    "merge_url_secrets",
    "normalize_tool_name",
    "parse_mcp_servers",
    "unique_tool_name",
]
