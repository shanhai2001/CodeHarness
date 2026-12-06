"""Tests for Models.dev API client."""
import json
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from codeharness.agent.models_dev_client import ModelsDevClient


@pytest.fixture
def temp_cache_dir():
    """Create a temporary cache directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def client(temp_cache_dir):
    """Create a Models.dev client."""
    return ModelsDevClient(temp_cache_dir)


@pytest.mark.asyncio
async def test_fetch_capabilities_success(client):
    """Test successful API fetch."""
    mock_data = {"openai": {"models": {}}}
    
    with patch("aiohttp.ClientSession") as mock_session:
        mock_session.return_value.__aenter__.return_value.get = MagicMock()
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value=mock_data)
        
        mock_session.return_value.__aenter__.return_value.get.return_value.__aenter__.return_value = mock_response
        
        result = await client.fetch_capabilities()
        assert result == mock_data


@pytest.mark.asyncio
async def test_fetch_capabilities_timeout(client):
    """Test API timeout handling."""
    with patch("aiohttp.ClientSession") as mock_session:
        mock_session.return_value.__aenter__.return_value.get = MagicMock(side_effect=TimeoutError())
        
        result = await client.fetch_capabilities()
        assert result is None


@pytest.mark.asyncio
async def test_fetch_capabilities_non_200(client):
    """Test non-200 status code."""
    with patch("aiohttp.ClientSession") as mock_session:
        mock_session.return_value.__aenter__.return_value.get = MagicMock()
        mock_response = AsyncMock()
        mock_response.status = 500
        
        mock_session.return_value.__aenter__.return_value.get.return_value.__aenter__.return_value = mock_response
        
        result = await client.fetch_capabilities()
        assert result is None


def test_save_and_load_cache(client):
    """Test cache save and load."""
    test_data = {"openai": {"models": {"gpt-4o": {}}}}
    
    # Save cache
    assert client.save_cache(test_data) is True
    
    # Load cache
    cache = client.load_cache()
    assert cache is not None
    assert "timestamp" in cache
    assert cache["data"] == test_data


def test_load_cache_missing(client):
    """Test loading non-existent cache."""
    cache = client.load_cache()
    assert cache is None


def test_load_cache_invalid_json(client):
    """Test loading corrupted cache."""
    # Write invalid JSON
    client.cache_file.parent.mkdir(parents=True, exist_ok=True)
    client.cache_file.write_text("{invalid json")
    
    cache = client.load_cache()
    assert cache is None


@pytest.mark.asyncio
async def test_get_capabilities_uses_cache(client):
    """Test that get_capabilities uses cache when fresh."""
    test_data = {"openai": {"models": {}}}
    client.save_cache(test_data)
    
    # Should use cache without calling API
    with patch.object(client, "fetch_capabilities") as mock_fetch:
        result = await client.get_capabilities()
        assert result == test_data
        mock_fetch.assert_not_called()


@pytest.mark.asyncio
async def test_get_capabilities_refreshes_only_when_requested(client):
    """Test that get_capabilities refreshes expired cache."""
    old_data = {"old": "data"}
    new_data = {"new": "data"}
    
    # Save old cache
    client.save_cache(old_data)
    
    # Make it expired
    cache = client.load_cache()
    cache["timestamp"] = time.time() - (25 * 3600)
    with open(client.cache_file, "w") as f:
        json.dump(cache, f)
    
    # Mock API to return new data
    with patch.object(client, "fetch_capabilities", return_value=new_data):
        result = await client.get_capabilities(force_refresh=True)
        assert result == new_data


@pytest.mark.asyncio
async def test_get_capabilities_fallback_to_stale(client):
    """Test fallback to stale cache when API fails."""
    stale_data = {"stale": "data"}
    
    # Save stale cache
    client.save_cache(stale_data)
    cache = client.load_cache()
    cache["timestamp"] = time.time() - (25 * 3600)
    with open(client.cache_file, "w") as f:
        json.dump(cache, f)
    
    # Mock API failure
    with patch.object(client, "fetch_capabilities", return_value=None):
        result = await client.get_capabilities(force_refresh=True)
        assert result == stale_data


@pytest.mark.asyncio
async def test_get_capabilities_no_cache_no_api(client):
    """Test when both cache and API are unavailable."""
    with patch.object(client, "fetch_capabilities", return_value=None):
        result = await client.get_capabilities(force_refresh=True)
        assert result is None


@pytest.mark.asyncio
async def test_old_cache_does_not_trigger_refresh(client):
    client.save_cache({"openai": {"models": {}}})
    cache = client.load_cache()
    cache["timestamp"] = 1
    client.cache_file.write_text(json.dumps(cache))
    with patch.object(client, "fetch_capabilities", new_callable=AsyncMock) as fetch:
        assert await client.get_capabilities() == cache["data"]
        fetch.assert_not_awaited()


def test_invalid_timestamp_is_rejected(client):
    client.cache_file.write_text(json.dumps({"timestamp": "bad", "data": {}}))
    assert client.load_cache() is None


@pytest.mark.asyncio
async def test_fetch_once_per_configured_provider(client):
    with patch.object(client, "fetch_capabilities", new_callable=AsyncMock, return_value={"openai": {}}) as fetch:
        assert await client.ensure_provider("openai")
        assert await client.ensure_provider("openai")
        assert await client.ensure_provider("other")
        assert fetch.await_count == 2
        assert client.load_cache()["providers"] == ["openai", "other"]


@pytest.mark.asyncio
async def test_failed_new_provider_fetch_preserves_cache_and_retries(client):
    client.save_cache({"old": {}}, ["old"])
    with patch.object(client, "fetch_capabilities", new_callable=AsyncMock, return_value=None) as fetch:
        assert not await client.ensure_provider("new")
        assert not await client.ensure_provider("new")
        assert fetch.await_count == 2
        assert client.load_cache()["providers"] == ["old"]


@pytest.mark.asyncio
async def test_models_use_v2_once_and_refresh_for_new_model(client):
    data = {'id': 'openai', 'models': {'a': {'capabilities': {'reasoning': {'supported': False}}}, 'b': {'capabilities': {'reasoning': {'supported': False}}}}}
    with patch.object(client, 'fetch_capabilities', new_callable=AsyncMock, return_value=data) as fetch:
        assert await client.ensure_models('openai', ['a'])
        assert await client.ensure_models('openai', ['a'])
        assert await client.ensure_models('openai', ['a', 'b'])
        assert fetch.await_count == 2
        assert client.load_v2_provider('openai')['checked_models'] == ['a', 'b']


@pytest.mark.asyncio
async def test_v2_failure_falls_back_to_v1_and_preserves_existing_providers(client):
    client.save_cache({'other': {'models': {}}})
    v1 = {'openai': {'models': {'a': {'reasoning': True}}}}
    with patch.object(client, 'fetch_capabilities', new_callable=AsyncMock, side_effect=[None, v1]) as fetch:
        assert await client.ensure_models('openai', ['a'])
        assert fetch.await_count == 2
        assert set(client.load_cache()['data']) == {'openai', 'other'}


@pytest.mark.asyncio
async def test_invalid_provider_id_cannot_escape_cache_dir(client):
    with patch.object(client, 'fetch_capabilities', new_callable=AsyncMock) as fetch:
        assert not await client.ensure_models('../other', ['a'])
        fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_v2_and_failed_v1_is_retried_next_time(client):
    partial = {'id': 'openai', 'models': {}}
    with patch.object(client, 'fetch_capabilities', new_callable=AsyncMock, side_effect=[partial, None, partial, None]) as fetch:
        assert not await client.ensure_models('openai', ['missing'])
        assert not await client.ensure_models('openai', ['missing'])
        assert fetch.await_count == 4
