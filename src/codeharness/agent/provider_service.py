"""Provider discovery, metadata enrichment and runtime connection helpers."""
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import aiohttp

from codeharness.agent.model_registry import ModelRegistry
from codeharness.agent.models_dev_client import ModelsDevClient
from codeharness.agent.openai_provider import OpenAIProvider
from codeharness.infrastructure.models import ConfiguredModel, ModelProvider


class ProviderConnectionError(RuntimeError):
    """A provider directory request failed in a user-actionable way."""


@dataclass(frozen=True)
class ProviderDiscoveryResult:
    model_ids: list[str]


def normalize_base_url(value: str) -> str:
    """Validate a provider base URL while preserving its path prefix."""
    normalized = value.strip().rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("API 地址必须是有效的 http 或 https URL")
    if parsed.username or parsed.password:
        raise ValueError("API 地址中不能包含用户名或密码")
    if parsed.query or parsed.fragment:
        raise ValueError("API 地址不能包含查询参数或片段")
    return normalized


def default_provider_name(base_url: str) -> str:
    hostname = (urlparse(base_url).hostname or "").lower()
    if hostname in {"127.0.0.1", "localhost", "::1"}:
        return "本地供应商"
    return hostname.removeprefix("api.") or "自定义供应商"


def validate_metadata_provider_id(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    normalized = value.strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", normalized):
        raise ValueError("Models.dev 供应商 ID 只能包含字母、数字、连字符和下划线")
    return normalized


def supported_controls_for(provider: ModelProvider) -> set[str]:
    identity = provider.metadata_provider_id or provider.preset_id
    return {"effort", "toggle"} if identity == "alibaba-cn" else {"effort"}


def confirmed_capability_updates(values: dict) -> dict:
    """Build capability updates without replacing known data with a failed lookup."""
    updates: dict = {}
    reasoning_supported = values.get("reasoning_supported")
    if reasoning_supported is not None:
        updates.update(
            reasoning_supported=reasoning_supported,
            reasoning_options=values.get("reasoning_options"),
            reasoning_default=values.get("reasoning_default"),
        )
    metadata = values.get("metadata")
    if isinstance(metadata, dict) and metadata.get("found") is not False:
        updates["metadata"] = metadata
    return updates


def create_runtime_provider(
    provider: ModelProvider,
    api_key: str,
    headers: dict[str, str],
    model: str,
) -> OpenAIProvider:
    return OpenAIProvider(
        api_key=api_key,
        base_url=provider.base_url,
        model=model,
        provider_id=provider.metadata_provider_id or provider.preset_id or "custom",
        default_headers=headers,
        supported_controls=supported_controls_for(provider),
    )


def context_window_for_model(model: ConfiguredModel | None) -> int:
    """Return a reliable database/model-directory context window or a safe fallback."""
    metadata = model.metadata if model is not None else None
    if isinstance(metadata, dict):
        for key in ("context_window", "context_length", "max_context_tokens"):
            value = metadata.get(key)
            if isinstance(value, int) and value > 1600:
                return value
        limits = metadata.get("limit")
        if isinstance(limits, dict):
            value = limits.get("context")
            if isinstance(value, int) and value > 1600:
                return value
    return 8000


class ProviderDiscoveryService:
    """Discover only the non-billable model directory and enrich metadata."""

    def __init__(self, data_dir: Path, timeout_seconds: int = 20) -> None:
        self.data_dir = data_dir
        self.timeout_seconds = timeout_seconds

    async def discover_models(
        self,
        provider: ModelProvider,
        api_key: str,
        headers: dict[str, str],
    ) -> ProviderDiscoveryResult:
        if provider.api_format != "openai-chat":
            raise ProviderConnectionError("当前版本仅支持 OpenAI Chat Completions 兼容协议")
        request_headers = dict(headers)
        if provider.auth_type == "bearer" and api_key:
            request_headers["Authorization"] = f"Bearer {api_key}"
        url = f"{provider.base_url.rstrip('/')}/models"
        timeout = aiohttp.ClientTimeout(total=self.timeout_seconds)
        try:
            async with aiohttp.ClientSession(
                timeout=timeout,
                trust_env=True,
                raise_for_status=False,
            ) as client:
                async with client.get(url, headers=request_headers, allow_redirects=False) as response:
                    if response.status in {401, 403}:
                        raise ProviderConnectionError("供应商拒绝了认证信息，请检查 API Key")
                    if response.status == 404:
                        raise ProviderConnectionError("该接口没有提供模型目录，请手动添加模型")
                    if response.status == 429:
                        raise ProviderConnectionError("供应商请求过于频繁，请稍后重试")
                    if 300 <= response.status < 400:
                        raise ProviderConnectionError("供应商返回了重定向；为避免凭据泄露，请使用最终 API 地址")
                    if response.status != 200:
                        raise ProviderConnectionError(f"模型目录请求失败（HTTP {response.status}）")
                    try:
                        payload = await response.json(content_type=None)
                    except (aiohttp.ContentTypeError, ValueError) as error:
                        raise ProviderConnectionError("供应商返回的模型目录不是有效 JSON") from error
        except TimeoutError as error:
            raise ProviderConnectionError("连接供应商超时，请检查地址或网络") from error
        except aiohttp.ClientError as error:
            raise ProviderConnectionError("无法连接供应商，请检查地址和网络") from error

        data = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(data, list):
            raise ProviderConnectionError("供应商返回的模型目录格式不受支持")
        model_ids = []
        for item in data:
            model_id = item.get("id") if isinstance(item, dict) else None
            if (
                isinstance(model_id, str)
                and model_id
                and model_id == model_id.strip()
                and len(model_id) <= 200
                and model_id not in model_ids
            ):
                model_ids.append(model_id)
        if not model_ids:
            raise ProviderConnectionError("供应商返回了空模型目录，请手动添加模型")
        return ProviderDiscoveryResult(model_ids=model_ids)

    async def enrich_models(
        self,
        provider: ModelProvider,
        model_ids: list[str],
        *,
        force_refresh: bool = False,
    ) -> dict[str, dict]:
        metadata_provider_id = provider.metadata_provider_id
        if not metadata_provider_id or not model_ids:
            return {
                model_id: {
                    "reasoning_supported": None,
                    "reasoning_options": None,
                    "reasoning_default": None,
                    "metadata": None,
                }
                for model_id in model_ids
            }
        registry = ModelRegistry(
            self.data_dir,
            supported_controls=supported_controls_for(provider),
        )
        ids = list(dict.fromkeys(model_ids))
        await registry.load_capabilities(
            force_refresh=force_refresh,
            provider_id=metadata_provider_id,
            model_ids=ids,
        )
        result = {}
        for model_id in ids:
            model_info = registry.get_model_info(metadata_provider_id, model_id)
            known = registry.has_model_metadata(metadata_provider_id, model_id)
            normalized_metadata = registry.get_model_metadata(metadata_provider_id, model_id)
            options = (
                [{"id": option.id, "label": option.label} for option in model_info.reasoning.options]
                if model_info.reasoning
                else None
            )
            result[model_id] = {
                "reasoning_supported": model_info.reasoning_supported if known else None,
                "reasoning_options": options,
                "reasoning_default": model_info.reasoning.default_option
                if model_info.reasoning
                else None,
                "metadata": {
                    "source": "models.dev",
                    "provider_id": metadata_provider_id,
                    "model_id": model_id,
                    "found": known,
                    **normalized_metadata,
                },
            }
        return result

    async def fetch_and_enrich(
        self,
        provider: ModelProvider,
        api_key: str,
        headers: dict[str, str],
    ) -> tuple[list[str], dict[str, dict]]:
        discovery = await self.discover_models(provider, api_key, headers)
        metadata = await self.enrich_models(provider, discovery.model_ids)
        return discovery.model_ids, metadata


def models_dev_cache_exists(data_dir: Path, provider_id: str | None) -> bool:
    if not provider_id:
        return False
    return ModelsDevClient(data_dir).load_v2_provider(provider_id) is not None
