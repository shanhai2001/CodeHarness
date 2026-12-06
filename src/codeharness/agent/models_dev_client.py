"""Models.dev API client for fetching model capabilities."""
import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)


def valid_v2_reasoning(value: Any) -> bool:
    """Distinguish an explicit capability declaration from malformed V2 data."""
    if not isinstance(value, dict) or not isinstance(value.get("supported"), bool):
        return False
    if "toggle" in value and not isinstance(value["toggle"], bool):
        return False
    if "effort" in value and (not isinstance(value["effort"], list) or not all(isinstance(item, str) and item for item in value["effort"])):
        return False
    return True


class ModelsDevClient:
    """Client for Models.dev API."""

    API_URL = "https://models.dev/api.json"
    V2_URL = "https://models.dev/experimental/v2.0/providers/{provider_id}.json"
    TIMEOUT_SECONDS = 60

    def __init__(self, cache_dir: Path) -> None:
        """
        Initialize Models.dev client.

        Args:
            cache_dir: Directory for caching API responses
        """
        self.cache_dir = cache_dir
        self.cache_file = cache_dir / "models_dev_cache.json"

    async def fetch_capabilities(self, url: str | None = None) -> dict[str, Any] | None:
        """
        Fetch model capabilities from Models.dev API.

        Returns:
            Parsed JSON data, or None if request fails
        """
        try:
            timeout = aiohttp.ClientTimeout(total=self.TIMEOUT_SECONDS)
            async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
                async with session.get(url or self.API_URL) as response:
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

            if not isinstance(cache, dict) or not isinstance(cache.get("data"), dict) or not isinstance(cache.get("timestamp"), (int, float)):
                logger.warning("Invalid cache file format")
                return None

            return cache

        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to load Models.dev cache: %s", e)
            return None

    def save_cache(self, data: dict[str, Any], providers: list[str] | None = None) -> bool:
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
            previous = self.load_cache()
            cache = {
                "timestamp": time.time(),
                "data": data,
                "providers": providers if providers is not None else (previous or {}).get("providers", []),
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

    def _v2_cache_file(self, provider_id: str) -> Path:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", provider_id):
            raise ValueError("Invalid Models.dev provider ID")
        return self.cache_dir / f"models_dev_v2_{provider_id}.json"

    def load_v2_provider(self, provider_id: str) -> dict[str, Any] | None:
        try:
            cache = json.loads(self._v2_cache_file(provider_id).read_text(encoding="utf-8"))
            data = cache.get("data") if isinstance(cache, dict) else None
            if isinstance(data, dict) and data.get("id") == provider_id and isinstance(data.get("models"), dict):
                return cache
        except (OSError, ValueError, TypeError):
            pass
        return None

    async def ensure_models(self, provider_id: str, model_ids: list[str], force_refresh: bool = False) -> bool:
        """Fetch on a new configured model or explicit refresh; preserve last good cache on failure."""
        try:
            path = self._v2_cache_file(provider_id)
        except ValueError:
            logger.warning("Invalid Models.dev provider ID")
            return False
        cache = self.load_v2_provider(provider_id)
        checked = cache.get("checked_models", []) if cache else []
        if not isinstance(checked, list):
            checked = []
        if cache and not force_refresh and all(model in checked for model in model_ids):
            return True
        fallback_models = cache.get("v1_fallback_models", []) if cache else []
        if not isinstance(fallback_models, list):
            fallback_models = []
        available: list[str] = []
        data = await self.fetch_capabilities(self.V2_URL.format(provider_id=provider_id))
        if isinstance(data, dict) and data.get("id") == provider_id and isinstance(data.get("models"), dict):
            def has_reasoning_record(model_id: str) -> bool:
                model = data["models"].get(model_id)
                capabilities = model.get("capabilities") if isinstance(model, dict) else None
                reasoning = capabilities.get("reasoning") if isinstance(capabilities, dict) else None
                return valid_v2_reasoning(reasoning)

            available = [model for model in model_ids if has_reasoning_record(model)]
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                entry = {"timestamp": time.time(), "data": data,
                         "checked_models": list(dict.fromkeys([*checked, *available])),
                         "v1_fallback_models": [item for item in fallback_models if item not in available]}
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
                temp.replace(path)
            except OSError as error:
                logger.warning("Could not save Models.dev V2 cache: %s", error)
                return False
            if len(available) == len(model_ids):
                return True
        fallback = await self.fetch_capabilities()
        if isinstance(fallback, dict) and isinstance(fallback.get(provider_id), dict):
            previous = self.load_cache()
            merged = dict(previous["data"]) if previous else {}
            merged[provider_id] = fallback[provider_id]
            if not self.save_cache(merged):
                return False
            latest = self.load_v2_provider(provider_id) or {"timestamp": time.time(), "data": {"id": provider_id, "models": {}}, "checked_models": []}
            latest["checked_models"] = list(dict.fromkeys([*latest.get("checked_models", []), *model_ids]))
            fallback_ids = [model for model in model_ids if model not in available]
            latest["v1_fallback_models"] = list(dict.fromkeys([*latest.get("v1_fallback_models", []), *fallback_ids]))
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(latest, ensure_ascii=False), encoding="utf-8")
                temp.replace(path)
            except OSError as error:
                logger.warning("Could not save Models.dev V1 fallback marker: %s", error)
                return False
            return True
        return False

    async def ensure_provider(self, provider_id: str) -> bool:
        """Refresh once when a configured provider has not been seen before."""
        cache = self.load_cache()
        providers = (cache or {}).get("providers", [])
        if not isinstance(providers, list):
            providers = []
        if provider_id in providers:
            return True
        data = await self.fetch_capabilities()
        if data is None:
            return False
        return self.save_cache(data, [*providers, provider_id])

    async def get_capabilities(self, force_refresh: bool = False) -> dict[str, Any] | None:
        """Use the saved catalog until an explicit refresh is requested."""
        if not force_refresh:
            cache = self.load_cache()
            return cache["data"] if cache is not None else None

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
