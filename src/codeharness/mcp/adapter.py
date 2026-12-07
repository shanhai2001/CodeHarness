"""Adapters from MCP tool results to CodeHarness tool results."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Protocol

from mcp import types

from codeharness.workspace.tools import ToolResult

_TOOL_NAME_INVALID = re.compile(r"[^A-Za-z0-9_-]+")
_MAX_TOOL_NAME = 64
_MAX_RESULT_BYTES = 1024 * 1024


class McpToolCaller(Protocol):
    """Minimal manager interface used by an MCP tool adapter."""

    async def call_tool(
        self,
        server_name: str,
        original_tool_name: str,
        arguments: dict[str, Any],
    ) -> types.CallToolResult:
        """Call a remote MCP tool."""
        ...


def normalize_tool_name(server_name: str, tool_name: str) -> str:
    """Build a provider-safe deterministic tool name."""
    server = _TOOL_NAME_INVALID.sub("_", server_name).strip("_") or "server"
    tool = _TOOL_NAME_INVALID.sub("_", tool_name).strip("_") or "tool"
    candidate = f"mcp__{server}__{tool}"
    if len(candidate) <= _MAX_TOOL_NAME:
        return candidate
    digest = hashlib.sha256(f"{server_name}\0{tool_name}".encode()).hexdigest()[:10]
    prefix = candidate[: _MAX_TOOL_NAME - len(digest) - 2].rstrip("_")
    return f"{prefix}__{digest}"


def unique_tool_name(server_name: str, tool_name: str, used: set[str]) -> str:
    """Resolve normalized name collisions without guessing the remote name later."""
    candidate = normalize_tool_name(server_name, tool_name)
    if candidate not in used:
        used.add(candidate)
        return candidate
    digest = hashlib.sha256(f"{server_name}\0{tool_name}".encode()).hexdigest()[:10]
    prefix = candidate[: _MAX_TOOL_NAME - len(digest) - 2].rstrip("_")
    resolved = f"{prefix}__{digest}"
    counter = 2
    while resolved in used:
        suffix = f"_{counter}"
        resolved = f"{prefix[: _MAX_TOOL_NAME - len(digest) - len(suffix) - 2]}__{digest}{suffix}"
        counter += 1
    used.add(resolved)
    return resolved


def _content_block(block: Any) -> dict[str, Any]:
    if isinstance(block, types.TextContent):
        return {"type": "text", "text": block.text}
    if isinstance(block, types.ImageContent):
        return {
            "type": "image",
            "mime_type": block.mimeType,
            "data_omitted": True,
            "encoded_bytes": len(block.data),
        }
    if isinstance(block, types.AudioContent):
        return {
            "type": "audio",
            "mime_type": block.mimeType,
            "data_omitted": True,
            "encoded_bytes": len(block.data),
        }
    if isinstance(block, types.ResourceLink):
        return {
            "type": "resource_link",
            "name": block.name,
            "uri": str(block.uri),
            "description": block.description,
            "mime_type": block.mimeType,
        }
    if isinstance(block, types.EmbeddedResource):
        resource = block.resource
        if isinstance(resource, types.TextResourceContents):
            return {
                "type": "resource",
                "uri": str(resource.uri),
                "mime_type": resource.mimeType,
                "text": resource.text,
            }
        return {
            "type": "resource",
            "uri": str(resource.uri),
            "mime_type": resource.mimeType,
            "data_omitted": True,
            "encoded_bytes": len(resource.blob),
        }
    return {"type": "unknown", "value": str(block)}


def _error_text(result: types.CallToolResult) -> str:
    texts = [
        block.text
        for block in result.content
        if isinstance(block, types.TextContent) and block.text.strip()
    ]
    return "\n".join(texts) or "MCP Server 返回了工具错误"


def adapt_call_result(result: types.CallToolResult) -> ToolResult:
    """Convert an MCP result into the existing ToolResult contract."""
    if result.isError:
        return ToolResult(status="error", error=_error_text(result))

    content = [_content_block(block) for block in result.content]
    if result.structuredContent is not None:
        payload: Any = {
            "untrusted": True,
            "structured_content": result.structuredContent,
            "content": content,
        }
    elif len(content) == 1 and content[0].get("type") == "text":
        payload = content[0]["text"]
    elif not content:
        payload = ""
    else:
        payload = {"untrusted": True, "content": content}

    serialized = (
        payload
        if isinstance(payload, str)
        else json.dumps(payload, ensure_ascii=False, default=str)
    )
    if len(serialized.encode("utf-8")) > _MAX_RESULT_BYTES:
        return ToolResult(status="error", error="MCP 工具结果超过 1MB 限制")
    return ToolResult(status="success", content=payload)


class McpToolAdapter:
    """Expose one MCP tool through the unified tool executor."""

    external_source = "mcp"
    # MCP tools are external and untrusted. Server trust controls connection;
    # every invocation still goes through the existing approval path.
    external_untrusted = True

    def __init__(
        self,
        *,
        server_name: str,
        original_name: str,
        description: str | None,
        input_schema: dict[str, Any],
        exposed_name: str,
        caller: McpToolCaller,
    ) -> None:
        self.server_name = server_name
        self.remote_name = original_name
        self.name = exposed_name
        self.description = (
            f"[Untrusted MCP server: {server_name}] "
            f"{description or original_name}"
        )
        self.parameters = input_schema
        self.caller = caller
        self.trust_reason = (
            f"MCP 工具 '{original_name}' 来自外部 Server '{server_name}'，"
            "每次调用都需要确认"
        )

    async def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        try:
            result = await self.caller.call_tool(
                self.server_name,
                self.remote_name,
                arguments,
            )
        except Exception as error:
            return ToolResult(status="error", error=f"MCP 工具调用失败：{error}")
        return adapt_call_result(result)
