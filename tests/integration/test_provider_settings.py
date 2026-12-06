"""Provider settings, credentials and managed model runtime integration."""
import asyncio
import os
from datetime import datetime

import httpx
import pytest
from fastapi import FastAPI

from codeharness.agent.model import ModelResponse
from codeharness.agent.provider_service import ProviderDiscoveryResult
from codeharness.api.agent_runs import make_agent_router
from codeharness.api.settings import make_settings_router
from codeharness.infrastructure.credentials import LocalCredentialStore
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.infrastructure.repositories.provider import (
    ModelConfigurationRepository,
    ProviderRepository,
)
from codeharness.infrastructure.tables import AgentRunTable, RunTable, SessionTable


class FakeManagedProvider:
    async def stream_response(self, messages, tools=None, **kwargs):
        yield ModelResponse(
            content="managed response",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )

    def supported_reasoning_controls(self):
        return {"effort"}

    def with_options(self, model, effort, omit_temperature=False):
        return self


@pytest.mark.asyncio
async def test_provider_settings_crud_discovery_and_secret_redaction(tmp_path, monkeypatch):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: db, lambda: tmp_path))
    app.include_router(
        make_agent_router(
            lambda: db,
            lambda: tmp_path,
        )
    )

    async def discover(self, provider, api_key, headers):
        assert api_key == "secret-provider-key"
        assert headers == {"X-Environment": "test"}
        return ProviderDiscoveryResult(["model-a", "model-b"])

    async def enrich(self, provider, model_ids, *, force_refresh=False):
        return {
            model_id: {
                "reasoning_supported": model_id == "model-a",
                "reasoning_options": (
                    [{"id": "low", "label": "Low"}, {"id": "high", "label": "High"}]
                    if model_id == "model-a"
                    else None
                ),
                "reasoning_default": "high" if model_id == "model-a" else None,
                "metadata": {"source": "models.dev", "found": True},
            }
            for model_id in model_ids
        }

    monkeypatch.setattr(
        "codeharness.api.settings.ProviderDiscoveryService.discover_models",
        discover,
    )
    monkeypatch.setattr(
        "codeharness.api.settings.ProviderDiscoveryService.enrich_models",
        enrich,
    )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            created = await client.post(
                "/api/settings/providers",
                json={
                    "name": "本地网关",
                    "base_url": "http://127.0.0.1:9999/v1",
                    "api_key": "secret-provider-key",
                    "headers": {"X-Environment": "test"},
                },
            )
            assert created.status_code == 200, created.text
            payload = created.json()
            provider_id = payload["id"]
            assert payload["credential_configured"] is True
            assert "secret-provider-key" not in created.text

            discovered = await client.post(
                f"/api/settings/providers/{provider_id}/discover"
            )
            assert discovered.status_code == 200, discovered.text
            assert discovered.json()["created_count"] == 2

            listed = await client.get("/api/settings/providers")
            assert listed.status_code == 200
            assert "secret-provider-key" not in listed.text
            configured = listed.json()["providers"][0]
            assert {model["model_id"] for model in configured["models"]} == {
                "model-a",
                "model-b",
            }
            assert any(model["is_default"] for model in configured["models"])

            models = (await client.get("/api/model-options")).json()
            assert models["default_model"]
            model_a = next(item for item in models["models"] if item["model_id"] == "model-a")
            assert model_a["provider_name"] == "本地网关"
            assert [item["id"] for item in model_a["reasoning"]["options"]] == [
                "low",
                "high",
            ]
    finally:
        await db.close()

    credential_file = tmp_path / "provider-credentials.json"
    assert credential_file.exists()
    assert os.stat(credential_file).st_mode & 0o777 == 0o600
    stored = LocalCredentialStore(tmp_path).get(provider_id)
    assert stored["api_key"] == "secret-provider-key"
    assert stored["headers"] == {"X-Environment": "test"}


@pytest.mark.asyncio
async def test_same_model_id_is_isolated_by_provider_configuration(tmp_path, monkeypatch):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: db, lambda: tmp_path))

    async def enrich(self, provider, model_ids, *, force_refresh=False):
        return {
            model_id: {
                "reasoning_supported": False,
                "reasoning_options": None,
                "reasoning_default": None,
                "metadata": {"source": "models.dev", "found": True},
            }
            for model_id in model_ids
        }

    monkeypatch.setattr(
        "codeharness.api.settings.ProviderDiscoveryService.enrich_models",
        enrich,
    )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            provider_a = (
                await client.post(
                    "/api/settings/providers",
                    json={
                        "name": "供应商 A",
                        "base_url": "http://127.0.0.1:9001/v1",
                        "api_key": "secret-a",
                    },
                )
            ).json()
            provider_b = (
                await client.post(
                    "/api/settings/providers",
                    json={
                        "name": "供应商 B",
                        "base_url": "http://127.0.0.1:9002/v1",
                        "api_key": "secret-b",
                    },
                )
            ).json()

            model_a = (
                await client.post(
                    f"/api/settings/providers/{provider_a['id']}/models",
                    json={"model_id": "shared-model"},
                )
            ).json()["configuration_id"]
            model_b = (
                await client.post(
                    f"/api/settings/providers/{provider_b['id']}/models",
                    json={"model_id": "shared-model"},
                )
            ).json()["configuration_id"]
            assert model_a != model_b

            disabled_b = await client.patch(
                f"/api/settings/models/{model_b}",
                json={"enabled": False},
            )
            assert disabled_b.status_code == 200, disabled_b.text

            listed = (await client.get("/api/settings/providers")).json()["providers"]
            listed_a = next(item for item in listed if item["id"] == provider_a["id"])
            listed_b = next(item for item in listed if item["id"] == provider_b["id"])
            assert listed_a["models"][0]["model_id"] == "shared-model"
            assert listed_a["models"][0]["enabled"] is True
            assert listed_b["models"][0]["model_id"] == "shared-model"
            assert listed_b["models"][0]["enabled"] is False

            default_b = await client.patch(
                f"/api/settings/models/{model_b}",
                json={"is_default": True},
            )
            assert default_b.status_code == 200, default_b.text

            listed = (await client.get("/api/settings/providers")).json()["providers"]
            listed_a = next(item for item in listed if item["id"] == provider_a["id"])
            listed_b = next(item for item in listed if item["id"] == provider_b["id"])
            assert listed_a["models"][0]["is_default"] is False
            assert listed_b["models"][0]["is_default"] is True
            assert listed_b["models"][0]["enabled"] is True

            deleted_b = await client.delete(f"/api/settings/models/{model_b}")
            assert deleted_b.status_code == 204
            listed = (await client.get("/api/settings/providers")).json()["providers"]
            listed_a = next(item for item in listed if item["id"] == provider_a["id"])
            listed_b = next(item for item in listed if item["id"] == provider_b["id"])
            assert [model["id"] for model in listed_a["models"]] == [model_a]
            assert listed_b["models"] == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_managed_model_run_is_bound_to_provider_configuration(tmp_path, monkeypatch):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: db, lambda: tmp_path))
    app.include_router(
        make_agent_router(
            lambda: db,
            lambda: tmp_path,
        )
    )

    async def enrich(self, provider, model_ids, *, force_refresh=False):
        return {
            model_id: {
                "reasoning_supported": True,
                "reasoning_options": [
                    {"id": "low", "label": "Low"},
                    {"id": "high", "label": "High"},
                ],
                "reasoning_default": "high",
                "metadata": {"source": "models.dev", "found": True},
            }
            for model_id in model_ids
        }

    monkeypatch.setattr(
        "codeharness.api.settings.ProviderDiscoveryService.enrich_models",
        enrich,
    )
    monkeypatch.setattr(
        "codeharness.api.agent_runs.create_runtime_provider",
        lambda *args, **kwargs: FakeManagedProvider(),
    )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            provider = (
                await client.post(
                    "/api/settings/providers",
                    json={
                        "name": "测试供应商",
                        "base_url": "http://127.0.0.1:9999/v1",
                        "api_key": "test-secret",
                    },
                )
            ).json()
            added = await client.post(
                f"/api/settings/providers/{provider['id']}/models",
                json={"model_id": "wire-model"},
            )
            assert added.status_code == 200, added.text
            selection_id = added.json()["configuration_id"]

            options_response = await client.get("/api/model-options")
            assert options_response.status_code == 200, options_response.text
            options = options_response.json()
            assert options["default_model"] == selection_id
            assert options["models"][0]["model_id"] == "wire-model"

            run_id = "00000000-0000-0000-0000-000000000123"
            started = await client.post(
                "/api/workspaces/-/agent-runs",
                json={
                    "run_id": run_id,
                    "user_message": "hello",
                    "model_id": selection_id,
                    "reasoning_effort": "high",
                },
            )
            assert started.status_code == 200, started.text

            for _ in range(100):
                status = await client.get(f"/api/workspaces/-/agent-runs/{run_id}")
                if status.json()["status"] == "COMPLETED":
                    break
                await asyncio.sleep(0.01)
            assert status.json()["status"] == "COMPLETED"
            assert status.json()["model_config_id"] == selection_id
            assert status.json()["model_id"] == "wire-model"

        async with db.get_session() as session:
            settings = await AgentRunRepository(session).model_settings(run_id)
            assert settings == ("wire-model", "high", True, selection_id)
            stored_model = await ModelConfigurationRepository(session).get(selection_id)
            stored_provider = await ProviderRepository(session).get(provider["id"])
            assert stored_model is not None
            assert stored_provider is not None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_provider_delete_cascades_models_and_removes_credentials(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: db, lambda: tmp_path))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            provider = (
                await client.post(
                    "/api/settings/providers",
                    json={
                        "name": "待删除",
                        "base_url": "http://127.0.0.1:9999/v1",
                        "api_key": "delete-secret",
                    },
                )
            ).json()
            now = datetime.utcnow()
            async with db.get_session() as session:
                from codeharness.infrastructure.models import ConfiguredModel

                await ModelConfigurationRepository(session).create(
                    ConfiguredModel(
                        id="model-config",
                        provider_id=provider["id"],
                        model_id="wire-model",
                        display_name="wire-model",
                        enabled=True,
                        origin="manual",
                        availability="unknown",
                        is_default=True,
                        reasoning_supported=None,
                        reasoning_options=None,
                        reasoning_default=None,
                        metadata=None,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await session.commit()

            deleted = await client.delete(f"/api/settings/providers/{provider['id']}")
            assert deleted.status_code == 204

        async with db.get_session() as session:
            assert await ProviderRepository(session).get(provider["id"]) is None
            assert await ModelConfigurationRepository(session).get("model-config") is None
        assert LocalCredentialStore(tmp_path).get(provider["id"]) == {
            "api_key": "",
            "headers": {},
        }
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["CREATED", "RUNNING", "WAITING_USER"])
async def test_delete_rejects_models_used_by_unfinished_runs(tmp_path, status):
    db = Database(tmp_path / f"{status}.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: db, lambda: tmp_path))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            provider = (
                await client.post(
                    "/api/settings/providers",
                    json={
                        "name": f"活动供应商-{status}",
                        "base_url": "http://127.0.0.1:9999/v1",
                        "api_key": "active-secret",
                    },
                )
            ).json()
            now = datetime.utcnow()
            model_config_id = f"model-{status}"
            run_id = f"run-{status}"
            async with db.get_session() as session:
                from codeharness.infrastructure.models import ConfiguredModel

                await ModelConfigurationRepository(session).create(
                    ConfiguredModel(
                        id=model_config_id,
                        provider_id=provider["id"],
                        model_id="wire-model",
                        display_name="wire-model",
                        enabled=True,
                        origin="manual",
                        availability="unknown",
                        is_default=True,
                        reasoning_supported=None,
                        reasoning_options=None,
                        reasoning_default=None,
                        metadata=None,
                        created_at=now,
                        updated_at=now,
                    )
                )
                session.add(
                    SessionTable(
                        id=f"session-{status}",
                        workspace_id=None,
                        agent_id="agent",
                        thread_id=f"thread-{status}",
                        title=None,
                        created_at=now,
                        updated_at=now,
                        archived_at=None,
                    )
                )
                await session.flush()
                session.add(
                    RunTable(
                        id=run_id,
                        session_id=f"session-{status}",
                        status=status,
                        user_message="active",
                        result=None,
                        error=None,
                        usage_total_tokens=None,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await session.flush()
                session.add(
                    AgentRunTable(
                        run_id=run_id,
                        permission_mode="read-only",
                        model_id="wire-model",
                        provider_config_id=model_config_id,
                        reasoning_effort=None,
                        omit_temperature=True,
                    )
                )
                await session.commit()

            model_delete = await client.delete(f"/api/settings/models/{model_config_id}")
            assert model_delete.status_code == 409
            provider_delete = await client.delete(
                f"/api/settings/providers/{provider['id']}"
            )
            assert provider_delete.status_code == 409

            async with db.get_session() as session:
                assert await ModelConfigurationRepository(session).get(model_config_id)
                assert await ProviderRepository(session).get(provider["id"])

            async with db.get_session() as session:
                run = await session.get(RunTable, run_id)
                assert run is not None
                run.status = "COMPLETED"
                await session.commit()

            deleted = await client.delete(f"/api/settings/providers/{provider['id']}")
            assert deleted.status_code == 204
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unknown_metadata_refresh_preserves_confirmed_capabilities(tmp_path, monkeypatch):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_settings_router(lambda: db, lambda: tmp_path))
    app.include_router(
        make_agent_router(
            lambda: db,
            lambda: tmp_path,
        )
    )

    known = {
        "reasoning_supported": True,
        "reasoning_options": [
            {"id": "low", "label": "Low"},
            {"id": "high", "label": "High"},
        ],
        "reasoning_default": "high",
        "metadata": {
            "source": "models.dev",
            "found": True,
            "context_window": 128000,
            "tool_call": True,
        },
    }
    unknown = {
        "reasoning_supported": None,
        "reasoning_options": None,
        "reasoning_default": None,
        "metadata": {"source": "models.dev", "found": False},
    }

    async def known_enrich(self, provider, model_ids, *, force_refresh=False):
        return {model_id: known for model_id in model_ids}

    async def unknown_enrich(self, provider, model_ids, *, force_refresh=False):
        return {model_id: unknown for model_id in model_ids}

    async def discover(self, provider, api_key, headers):
        return ProviderDiscoveryResult(["wire-model"])

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            monkeypatch.setattr(
                "codeharness.api.settings.ProviderDiscoveryService.enrich_models",
                known_enrich,
            )
            provider = (
                await client.post(
                    "/api/settings/providers",
                    json={
                        "name": "元数据供应商",
                        "base_url": "http://127.0.0.1:9999/v1",
                        "api_key": "metadata-secret",
                    },
                )
            ).json()
            added = await client.post(
                f"/api/settings/providers/{provider['id']}/models",
                json={"model_id": "wire-model"},
            )
            assert added.status_code == 200, added.text
            model_config_id = added.json()["configuration_id"]

            monkeypatch.setattr(
                "codeharness.api.settings.ProviderDiscoveryService.enrich_models",
                unknown_enrich,
            )
            model_options_refresh = await client.post("/api/model-options/refresh")
            assert model_options_refresh.status_code == 200, model_options_refresh.text
            refreshed = await client.post(
                f"/api/settings/models/{model_config_id}/refresh"
            )
            assert refreshed.status_code == 200, refreshed.text

            monkeypatch.setattr(
                "codeharness.api.settings.ProviderDiscoveryService.discover_models",
                discover,
            )
            discovered = await client.post(
                f"/api/settings/providers/{provider['id']}/discover"
            )
            assert discovered.status_code == 200, discovered.text

            listed = (await client.get("/api/settings/providers")).json()
            model = listed["providers"][0]["models"][0]
            assert model["reasoning_supported"] is True
            assert [option["id"] for option in model["reasoning_options"]] == [
                "low",
                "high",
            ]
            assert model["reasoning_default"] == "high"
            assert model["metadata"]["context_window"] == 128000
            assert model["metadata"]["tool_call"] is True
    finally:
        await db.close()
