"""MCP server management API."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

from codeharness.infrastructure.repositories import McpServerRepository, WorkspaceRepository
from codeharness.mcp import (
    McpConfigError,
    McpRuntimeRegistry,
    McpServerConfig,
    McpServerStatus,
    export_mcp_servers,
    merge_url_secrets,
    parse_mcp_servers,
)

logger = logging.getLogger(__name__)


class McpServerInput(BaseModel):
    """A single MCP server form value."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    type: Literal["stdio", "http", "sse"] | None = None
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = False
    disabledTools: list[str] = Field(default_factory=list)
    trusted: bool = False

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        if value != value.strip() or not value:
            raise ValueError("服务器名称不能包含首尾空格且不能为空")
        return value


class McpServerCreate(BaseModel):
    """Create one server or import a standard ``mcpServers`` object."""

    server: McpServerInput | None = None
    mcpServers: dict[str, Any] | None = None
    trusted: bool = False
    overwrite: bool = False
    workspace_id: str | None = None


class McpServerUpdate(BaseModel):
    """Patch mutable MCP server fields."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    type: Literal["stdio", "http", "sse"] | None = None
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] | None = None
    enabled: bool | None = None
    disabledTools: list[str] | None = None
    trusted: bool | None = None


class McpActionRequest(BaseModel):
    """Reconnect or refresh an MCP server."""

    action: Literal["reconnect", "refresh"]


class McpToolResponse(BaseModel):
    """One discovered MCP tool."""

    name: str
    original_name: str
    description: str | None
    enabled: bool
    input_schema: dict[str, Any]


class McpServerResponse(BaseModel):
    """Sanitized MCP server and runtime status."""

    name: str
    type: str
    enabled: bool
    trusted: bool
    status: str
    error: str | None
    tool_count: int
    tools: list[McpToolResponse] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)


def _server_response(
    config: McpServerConfig,
    status: McpServerStatus | None,
) -> McpServerResponse:
    tools = status.tools if status is not None else []
    disabled = set(config.disabled_tools)
    return McpServerResponse(
        name=config.name,
        type=config.transport_type.value,
        enabled=config.enabled,
        trusted=config.trusted,
        status=status.display_state if status is not None else (
            "disabled" if not config.enabled else "untrusted" if not config.trusted else "disconnected"
        ),
        error=status.error if status is not None else None,
        tool_count=len(tools),
        tools=[
            McpToolResponse(
                name=tool.name,
                original_name=tool.name,
                description=tool.description,
                enabled=tool.name not in disabled,
                input_schema=tool.input_schema,
            )
            for tool in tools
        ],
        config=config.sanitized_dict(),
    )


def _input_config(
    value: McpServerInput,
    *,
    trusted: bool,
) -> McpServerConfig:
    if value.type is None:
        if value.command and not value.url:
            transport = "stdio"
        elif value.url and not value.command:
            transport = "http"
        else:
            raise McpConfigError("无法根据 command 或 url 唯一推断连接类型")
    else:
        transport = value.type
    try:
        return McpServerConfig(
            name=value.name,
            type=transport,
            command=value.command,
            args=value.args,
            env=value.env,
            cwd=value.cwd,
            url=value.url,
            headers=value.headers,
            enabled=value.enabled,
            disabledTools=value.disabledTools,
            trusted=trusted,
        )
    except ValueError as error:
        raise McpConfigError(str(error)) from error


def _patched_config(
    existing: McpServerConfig,
    request: McpServerUpdate,
) -> McpServerConfig:
    def merge_secret_values(
        current: dict[str, str],
        incoming: dict[str, str],
    ) -> dict[str, str]:
        return {
            key: current.get(key, value) if value == "***" else value
            for key, value in incoming.items()
        }

    values = existing.storage_dict()
    values["name"] = existing.name
    fields = request.model_fields_set
    if "type" in fields:
        values["type"] = request.type
    if "command" in fields:
        values["command"] = request.command
    if "args" in fields:
        values["args"] = request.args or []
    if "env" in fields:
        values["env"] = merge_secret_values(existing.env, request.env or {})
    if "cwd" in fields:
        values["cwd"] = request.cwd
    if "url" in fields:
        values["url"] = merge_url_secrets(existing.url, request.url)
    if "headers" in fields:
        values["headers"] = merge_secret_values(existing.headers, request.headers or {})
    if "disabledTools" in fields:
        values["disabledTools"] = request.disabledTools or []
    values["enabled"] = (
        request.enabled if "enabled" in fields else existing.enabled
    )
    values["trusted"] = (
        request.trusted if "trusted" in fields else existing.trusted
    )
    try:
        updated = McpServerConfig.model_validate(values)
    except ValueError as error:
        raise McpConfigError(str(error)) from error

    connection_changed = (
        existing.connection_fingerprint() != updated.connection_fingerprint()
    )
    if connection_changed and request.trusted is not True:
        updated = updated.model_copy(update={"trusted": False, "enabled": False})
    if updated.enabled and not updated.trusted:
        raise McpConfigError("启用 MCP Server 前必须确认信任")
    return updated


async def load_mcp_configs(database, workspace_id: str | None) -> list[McpServerConfig]:
    """Load global MCP settings for a workspace runtime."""
    del workspace_id
    if database is None:
        return []
    async with database.get_session() as session:
        stored = await McpServerRepository(session).list()
    configs: list[McpServerConfig] = []
    for item in stored:
        try:
            configs.append(
                McpServerConfig.from_stored(
                    name=item.name,
                    config=item.config,
                    trusted=item.trusted,
                    enabled=item.enabled,
                )
            )
        except Exception as error:
            logger.warning("Ignoring invalid MCP server %s: %s", item.name, error)
    return configs


def make_mcp_router(
    get_database,
    get_data_dir=lambda: Path.home() / ".codeharness",
    registry: McpRuntimeRegistry | None = None,
) -> APIRouter:
    """Build MCP management routes."""
    del get_data_dir
    router = APIRouter(prefix="/api/mcp")

    def database():
        value = get_database()
        if value is None:
            raise HTTPException(status_code=503, detail="数据库尚未初始化")
        return value

    async def workspace_root(workspace_id: str | None) -> Path | None:
        if not workspace_id:
            return Path.cwd()
        async with database().get_session() as session:
            workspace = await WorkspaceRepository(session).get(workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
        return Path(workspace.root_path)

    async def manager(workspace_id: str | None):
        if registry is None:
            raise HTTPException(status_code=503, detail="MCP Runtime 尚未初始化")
        return await registry.manager_for(
            workspace_id,
            await workspace_root(workspace_id),
        )

    async def stored_configs() -> list[McpServerConfig]:
        return await load_mcp_configs(database(), None)

    async def save_config(config: McpServerConfig) -> None:
        async with database().get_session() as session:
            await McpServerRepository(session).upsert(
                server_id=str(uuid.uuid4()),
                name=config.name,
                config=config.storage_dict(),
                trusted=config.trusted,
                enabled=config.enabled,
            )
            await session.commit()

    @router.get("/servers")
    async def list_servers(workspace_id: str | None = Query(default=None)):
        runtime = await manager(workspace_id)
        statuses = {status.name: status for status in runtime.statuses()}
        configs = await stored_configs()
        return {
            "workspace_id": workspace_id,
            "servers": [
                _server_response(config, statuses.get(config.name))
                for config in configs
            ],
        }

    @router.post("/servers")
    async def create_servers(request: McpServerCreate):
        if (request.server is None) == (request.mcpServers is None):
            raise HTTPException(
                status_code=422,
                detail="请提供单个 server 或 mcpServers 导入对象",
            )
        try:
            if request.server is not None:
                configs = [
                    _input_config(
                        request.server,
                        trusted=request.trusted or request.server.trusted,
                    )
                ]
            else:
                configs = parse_mcp_servers({"mcpServers": request.mcpServers or {}})
                configs = [
                    config.model_copy(update={"trusted": request.trusted})
                    for config in configs
                ]
        except McpConfigError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

        if any(config.enabled and not config.trusted for config in configs):
            raise HTTPException(
                status_code=422,
                detail="启用 MCP Server 前必须确认信任",
            )

        async with database().get_session() as session:
            repo = McpServerRepository(session)
            for config in configs:
                existing = await repo.get(config.name)
                if existing is not None and not request.overwrite:
                    raise HTTPException(
                        status_code=409,
                        detail=f"MCP Server 已存在：{config.name}",
                    )
            for config in configs:
                await repo.upsert(
                    server_id=str(uuid.uuid4()),
                    name=config.name,
                    config=config.storage_dict(),
                    trusted=config.trusted,
                    enabled=config.enabled,
                )
            await session.commit()

        if registry is not None:
            await registry.invalidate(request.workspace_id)
        runtime = await manager(request.workspace_id)
        statuses = {status.name: status for status in runtime.statuses()}
        return {
            "servers": [
                _server_response(config, statuses.get(config.name))
                for config in configs
            ]
        }

    @router.patch("/servers/{name}")
    async def update_server(
        name: str,
        request: McpServerUpdate,
        workspace_id: str | None = Query(default=None),
    ):
        async with database().get_session() as session:
            stored = await McpServerRepository(session).get(name)
        if stored is None:
            raise HTTPException(status_code=404, detail="MCP Server 不存在")
        try:
            existing = McpServerConfig.from_stored(
                name=stored.name,
                config=stored.config,
                trusted=stored.trusted,
                enabled=stored.enabled,
            )
            updated = _patched_config(existing, request)
        except (McpConfigError, ValueError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        await save_config(updated)
        if registry is not None:
            await registry.invalidate(workspace_id)
        runtime = await manager(workspace_id)
        return _server_response(updated, runtime.status(name))

    @router.delete("/servers/{name}", status_code=204)
    async def delete_server(
        name: str,
        workspace_id: str | None = Query(default=None),
    ):
        if registry is not None:
            await registry.invalidate(workspace_id)
        async with database().get_session() as session:
            deleted = await McpServerRepository(session).delete(name)
            await session.commit()
        if not deleted:
            raise HTTPException(status_code=404, detail="MCP Server 不存在")

    @router.post("/servers/{name}/actions")
    async def server_action(
        name: str,
        request: McpActionRequest,
        workspace_id: str | None = Query(default=None),
    ):
        runtime = await manager(workspace_id)
        try:
            if request.action == "reconnect":
                await runtime.reconnect(name)
            else:
                await runtime.refresh_tools(name)
        except Exception as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return _server_response(runtime._configs[name], runtime.status(name))

    @router.get("/export")
    async def export_servers():
        return export_mcp_servers(await stored_configs())

    return router
