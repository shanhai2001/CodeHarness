"""Tests for the persisted subagent feature switch."""
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from codeharness.api.settings import make_settings_router
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.repositories import SubagentSettingsRepository


@pytest.mark.asyncio
async def test_setting_overrides_environment_default(tmp_path: Path):
    database = Database(tmp_path / "settings.db")
    await database.initialize()
    try:
        async with database.get_session() as session:
            repo = SubagentSettingsRepository(session)
            inherited = await repo.get(default_enabled=True)
            assert inherited.enabled is True
            assert inherited.source == "environment"

            updated = await repo.set_enabled(False)
            await session.commit()
            assert updated.enabled is False
            assert updated.source == "settings"

        async with database.get_session() as session:
            persisted = await SubagentSettingsRepository(session).get(
                default_enabled=True
            )
        assert persisted.enabled is False
        assert persisted.source == "settings"
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_settings_api_reads_and_updates_subagent_switch(tmp_path: Path):
    database = Database(tmp_path / "settings-api.db")
    await database.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: database))
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            initial = await client.get("/api/settings/subagents")
            assert initial.status_code == 200
            assert initial.json()["enabled"] is False
            assert initial.json()["max_concurrent"] == 4

            updated = await client.patch(
                "/api/settings/subagents",
                json={"enabled": True},
            )
            assert updated.status_code == 200
            assert updated.json()["enabled"] is True
            assert updated.json()["source"] == "settings"

            reread = await client.get("/api/settings/subagents")
            assert reread.json()["enabled"] is True
    finally:
        await database.close()
