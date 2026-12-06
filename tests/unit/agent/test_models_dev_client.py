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
        mock_session.return_value.__aenter__.return_value.get.side_effect = Exception("Timeout")
        
        result = await client.fetch_capabilities()
        assert result is None


@pytest.mark.asyncio
async def test_fetch_capabilities_non_200(client):
    """Test non-200 status code."""
    with patch("aiohttp.ClientSession") as mock_session:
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


def test_is_cache_expired_no_cache(client):
    """Test expiration check with no cache."""
    assert client.is_cache_expired() is True


def test_is_cache_expired_fresh(client):
    """Test expiration check with fresh cache."""
    test_data = {"test": "data"}
    client.save_cache(test_data)
    
    assert client.is_cache_expired(max_age_hours=24.0) is False


def test_is_cache_expired_stale(client):
    """Test expiration check with stale cache."""
    test_data = {"test": "data"}
    client.save_cache(test_data)
    
    # Modify timestamp to be 25 hours old
    cache = client.load_cache()
    cache["timestamp"] = time.time() - (25 * 3600)
    
    with open(client.cache_file, "w") as f:
        json.dump(cache, f)
    
    assert client.is_cache_expired(max_age_hours=24.0) is True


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
async def test_get_capabilities_refreshes_expired(client):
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
        result = await client.get_capabilities()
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
        result = await client.get_capabilities()
        assert result == stale_data


@pytest.mark.asyncio
async def test_get_capabilities_no_cache_no_api(client):
    """Test when both cache and API are unavailable."""
    with patch.object(client, "fetch_capabilities", return_value=None):
        result = await client.get_capabilities()
        assert result is None
