"""Provider discovery uses only protocol-defined directory requests."""
from datetime import datetime

import pytest

from codeharness.agent.provider_service import (
    ProviderConnectionError,
    ProviderDiscoveryService,
    normalize_base_url,
    validate_metadata_provider_id,
)
from codeharness.infrastructure.models import ModelProvider


class FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return False

    async def json(self, content_type=None):
        return self.payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.request = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return False

    def get(self, url, *, headers, allow_redirects):
        self.request = {
            "url": url,
            "headers": headers,
            "allow_redirects": allow_redirects,
        }
        return self.response


def provider(base_url: str, *, auth_type: str = "bearer") -> ModelProvider:
    now = datetime.utcnow()
    return ModelProvider(
        id="provider",
        name="Mock",
        base_url=base_url,
        api_format="openai-chat",
        auth_type=auth_type,
        metadata_provider_id=None,
        enabled=True,
        preset_id=None,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.asyncio
async def test_discovery_preserves_path_and_deduplicates_models(tmp_path, monkeypatch):
    response = FakeResponse(
        200,
        {
            "data": [
                {"id": "model-a"},
                {"id": "model-a"},
                {"id": "model-b"},
                {"id": ""},
            ]
        },
    )
    session = FakeSession(response)
    monkeypatch.setattr(
        "codeharness.agent.provider_service.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    result = await ProviderDiscoveryService(tmp_path).discover_models(
        provider("https://gateway.example/custom/v1"),
        "secret",
        {"X-Environment": "test"},
    )
    assert result.model_ids == ["model-a", "model-b"]
    assert session.request["url"] == "https://gateway.example/custom/v1/models"
    assert session.request["headers"]["Authorization"] == "Bearer secret"
    assert session.request["headers"]["X-Environment"] == "test"
    assert session.request["allow_redirects"] is False


@pytest.mark.asyncio
async def test_discovery_distinguishes_authentication_failure(tmp_path, monkeypatch):
    session = FakeSession(FakeResponse(401, {"error": "unauthorized"}))
    monkeypatch.setattr(
        "codeharness.agent.provider_service.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    with pytest.raises(ProviderConnectionError, match="认证"):
        await ProviderDiscoveryService(tmp_path).discover_models(
            provider("https://gateway.example/v1"),
            "bad-key",
            {},
        )


def test_provider_url_and_metadata_id_validation():
    assert normalize_base_url(" https://api.example.com/v1/ ") == "https://api.example.com/v1"
    assert validate_metadata_provider_id(" alibaba-cn ") == "alibaba-cn"
    with pytest.raises(ValueError):
        normalize_base_url("file:///tmp/models")
    with pytest.raises(ValueError):
        normalize_base_url("https://user:secret@example.com/v1")
    with pytest.raises(ValueError):
        validate_metadata_provider_id("../openai")
