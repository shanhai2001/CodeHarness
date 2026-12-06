"""Models.dev API client for fetching model capabilities."""
import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)


class ModelsDevClient:
    """Client for Models.dev API."""

    API_URL = "https://models.dev/api.json"
    TIMEOUT_SECONDS = 60

    def __init__(self, cache_dir: Path) -> None:
        """
        Initialize Models.dev client.

        Args:
            cache_dir: Directory for caching API responses
        """
        self.cache_dir = cache_dir
        self.cache_file = cache_dir / "models_dev_cache.json"

    async def fetch_capabilities(self) -> dict[str, Any] | None:
        """
        Fetch model capabilities from Models.dev API.

        Returns:
            Parsed JSON data, or None if request fails
        """
        try:
            timeout = aiohttp.ClientTimeout(total=self.TIMEOUT_SECONDS)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(self.API_URL) as response:
                    if response.status != 200:
                        logger.warning(
                            "Models.dev API returned status %d", response.status
                        )
                        return None

                    data = await response.json()
                    if not isinstance(data, dict):
                        logger.warning("Models.dev API returned non-dict response")
                        return None

                    return data

        except asyncio.TimeoutError:
            logger.warning("Models.dev API request timed out after %ds", self.TIMEOUT_SECONDS)
            return None
        except aiohttp.ClientError as e:
            logger.warning("Models.dev API request failed: %s", e)
            return None
        except json.JSONDecodeError as e:
            logger.warning("Models.dev API returned invalid JSON: %s", e)
            return None
        except Exception as e:
            logger.error("Unexpected error fetching Models.dev capabilities: %s", e)
            return None

    def load_cache(self) -> dict[str, Any] | None:
        """
        Load capabilities from cache file.

        Returns:
            Cached data, or None if cache doesn't exist or is invalid
        """
        if not self.cache_file.exists():
            return None

        try:
            with open(self.cache_file, "r", encoding="utf-8") as f:
                cache = json.load(f)

            if not isinstance(cache, dict) or "data" not in cache or "timestamp" not in cache:
                logger.warning("Invalid cache file format")
                return None

            return cache

        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to load Models.dev cache: %s", e)
            return None

    def save_cache(self, data: dict[str, Any]) -> bool:
        """
        Save capabilities to cache file atomically.

        Args:
            data: Capabilities data to cache

        Returns:
            True if save succeeded, False otherwise
        """
        try:
            # Ensure cache directory exists
            self.cache_dir.mkdir(parents=True, exist_ok=True)

            # Prepare cache entry with timestamp
            cache = {
                "timestamp": time.time(),
                "data": data,
            }

            # Atomic write: write to temp file, then rename
            temp_file = self.cache_file.with_suffix(".tmp")
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False, indent=2)

            # Atomic replace
            temp_file.replace(self.cache_file)
            return True

        except (OSError, TypeError) as e:
            logger.error("Failed to save Models.dev cache: %s", e)
            return False

    def is_cache_expired(self, max_age_hours: float = 24.0) -> bool:
        """
        Check if cache is expired.

        Args:
            max_age_hours: Maximum cache age in hours

        Returns:
            True if cache is expired or doesn't exist
        """
        cache = self.load_cache()
        if cache is None:
            return True

        age_seconds = time.time() - cache["timestamp"]
        age_hours = age_seconds / 3600
        return age_hours >= max_age_hours

    async def get_capabilities(self, force_refresh: bool = False) -> dict[str, Any] | None:
        """
        Get model capabilities, using cache if available and not expired.

        Args:
            force_refresh: Force fetch from API even if cache is valid

        Returns:
            Capabilities data, or None if unavailable
        """
        # Try cache first if not forcing refresh
        if not force_refresh and not self.is_cache_expired():
            cache = self.load_cache()
            if cache is not None:
                logger.debug("Using cached Models.dev capabilities")
                return cache["data"]

        # Fetch from API
        logger.info("Fetching Models.dev capabilities from API")
        data = await self.fetch_capabilities()

        if data is not None:
            # Save to cache
            if self.save_cache(data):
                logger.info("Models.dev capabilities cached successfully")
            return data

        # Fallback to stale cache if fetch failed
        cache = self.load_cache()
        if cache is not None:
            logger.warning("Using stale Models.dev cache due to API failure")
            return cache["data"]

        logger.error("No Models.dev capabilities available (no cache, API failed)")
        return None
