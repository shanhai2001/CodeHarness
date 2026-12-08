"""API tests for MCP server management."""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from codeharness.api.mcp import (
    McpServerUpdate,
    _patched_config,
    load_mcp_configs,
    make_mcp_router,
)
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Workspace
from codeharness.infrastructure.repositories import WorkspaceRepository
from codeharness.mcp import McpRuntimeRegistry, McpServerConfig


def write_stdio_server(path: Path) -> Path:
    path.write_text(
        "from mcp.server.fastmcp import FastMCP\n"
        "server = FastMCP('test-server')\n"
        "@server.tool()\n"
        "def echo(text: str) -> str:\n"
        "    return f'echo:{text}'\n"
        "@server.tool()\n"
        "def structured(value: int) -> dict:\n"
        "    return {'value': value, 'ok': True}\n"
        "if __name__ == '__main__':\n"
        "    server.run(transport='stdio')\n",
        encoding="utf-8",
    )
    return path


def test_patch_preserves_literal_secret_when_placeholder_is_submitted() -> None:
    existing = McpServerConfig(
        name="local",
        type="stdio",
        command="python",
        env={"TOKEN": "literal-secret"},
        trusted=True,
        enabled=False,
    )

    updated = _patched_config(existing, McpServerUpdate(env={"TOKEN": "***"}))

    assert updated.env["TOKEN"] == "literal-secret"
    assert updated.sanitized_dict()["env"]["TOKEN"] == "***"


def test_patch_preserves_literal_url_secret_when_placeholder_is_submitted() -> None:
    existing = McpServerConfig(
        name="amap",
        type="sse",
        url="https://mcp.amap.com/sse?key=literal-key&city=beijing",
        trusted=True,
        enabled=False,
    )

    updated = _patched_config(
        existing,
        McpServerUpdate(url="https://mcp.amap.com/sse?key=***&city=shanghai"),
    )

    assert updated.url == "https://mcp.amap.com/sse?key=literal-key&city=shanghai"
    assert updated.sanitized_dict()["url"] == (
        "https://mcp.amap.com/sse?key=***&city=shanghai"
    )


@asynccontextmanager
async def mcp_client(tmp_path: Path):
    database = Database(tmp_path / "mcp-api.db")
    await database.initialize()
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    async with database.get_session() as session:
        await WorkspaceRepository(session).create(
            Workspace(
                id="workspace",
                name="Workspace",
                root_path=str(workspace_root),
                permission_mode=PermissionMode.READ_ONLY,
                created_at=datetime.now(),
            )
        )
        await session.commit()

    registry = McpRuntimeRegistry(
        lambda workspace_id: load_mcp_configs(database, workspace_id)
    )
    app = FastAPI()
    app.include_router(
        make_mcp_router(lambda: database, lambda: tmp_path, registry)
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client, registry
    finally:
        await registry.close_all()
        await database.close()


@pytest.mark.asyncio
async def test_mcp_api_crud_refresh_and_export(tmp_path: Path) -> None:
    server = write_stdio_server(tmp_path / "server.py")
    async with mcp_client(tmp_path) as (client, _registry):
        empty = await client.get(
            "/api/mcp/servers",
            params={"workspace_id": "workspace"},
        )
        assert empty.status_code == 200
        assert empty.json()["servers"] == []

        created = await client.post(
            "/api/mcp/servers",
            json={
                "server": {
                    "name": "local",
                    "type": "stdio",
                    "command": sys.executable,
                    "args": [str(server)],
                    "enabled": True,
                    "trusted": True,
                },
                "workspace_id": "workspace",
            },
        )
        assert created.status_code == 200, created.text
        item = created.json()["servers"][0]
        assert item["status"] == "connected"
        assert item["tool_count"] == 2
        assert item["config"]["env"] == {}

        patched = await client.patch(
            "/api/mcp/servers/local",
            params={"workspace_id": "workspace"},
            json={"disabledTools": ["echo"]},
        )
        assert patched.status_code == 200, patched.text
        tools = {tool["original_name"]: tool for tool in patched.json()["tools"]}
        assert tools["echo"]["enabled"] is False
        assert tools["structured"]["enabled"] is True

        refreshed = await client.post(
            "/api/mcp/servers/local/actions",
            params={"workspace_id": "workspace"},
            json={"action": "refresh"},
        )
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["status"] == "connected"

        exported = await client.get("/api/mcp/export")
        assert exported.status_code == 200
        assert exported.json()["mcpServers"]["local"]["type"] == "stdio"
        assert exported.json()["mcpServers"]["local"]["command"] == sys.executable

        deleted = await client.delete(
            "/api/mcp/servers/local",
            params={"workspace_id": "workspace"},
        )
        assert deleted.status_code == 204
        assert (
            await client.get(
                "/api/mcp/servers",
                params={"workspace_id": "workspace"},
            )
        ).json()["servers"] == []


@pytest.mark.asyncio
async def test_mcp_api_rejects_enable_without_trust(tmp_path: Path) -> None:
    async with mcp_client(tmp_path) as (client, _registry):
        rejected_create = await client.post(
            "/api/mcp/servers",
            json={
                "server": {
                    "name": "local",
                    "type": "stdio",
                    "command": sys.executable,
                    "args": ["-c", "print('unused')"],
                    "enabled": True,
                    "trusted": False,
                },
                "workspace_id": "workspace",
            },
        )
        assert rejected_create.status_code == 422
        assert "信任" in rejected_create.json()["detail"]

        created = await client.post(
            "/api/mcp/servers",
            json={
                "server": {
                    "name": "local",
                    "type": "stdio",
                    "command": sys.executable,
                    "args": ["-c", "print('unused')"],
                    "enabled": False,
                    "trusted": False,
                },
                "workspace_id": "workspace",
            },
        )
        assert created.status_code == 200
        rejected = await client.patch(
            "/api/mcp/servers/local",
            params={"workspace_id": "workspace"},
            json={"enabled": True},
        )
        assert rejected.status_code == 422
        assert "信任" in rejected.json()["detail"]


@pytest.mark.asyncio
async def test_mcp_api_accepts_and_exports_sse_configuration(tmp_path: Path) -> None:
    async with mcp_client(tmp_path) as (client, _registry):
        created = await client.post(
            "/api/mcp/servers",
            json={
                "server": {
                    "name": "amap",
                    "type": "sse",
                    "url": "https://mcp.amap.com/sse?key=${AMAP_API_KEY}",
                    "enabled": False,
                    "trusted": False,
                },
                "workspace_id": "workspace",
            },
        )
        assert created.status_code == 200, created.text
        item = created.json()["servers"][0]
        assert item["type"] == "sse"
        assert item["status"] == "disabled"
        assert item["config"]["url"] == "https://mcp.amap.com/sse?key=${AMAP_API_KEY}"

        exported = await client.get("/api/mcp/export")
        assert exported.status_code == 200
        exported_server = exported.json()["mcpServers"]["amap"]
        assert exported_server["type"] == "sse"
        assert exported_server["url"] == "https://mcp.amap.com/sse?key=${AMAP_API_KEY}"
