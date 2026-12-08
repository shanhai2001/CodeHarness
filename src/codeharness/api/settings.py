"""Provider and model management API."""
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError

from codeharness.agent.provider_catalog import PROVIDER_PRESETS, get_provider_preset
from codeharness.agent.provider_service import (
    ProviderConnectionError,
    ProviderDiscoveryService,
    confirmed_capability_updates,
    default_provider_name,
    normalize_base_url,
    validate_metadata_provider_id,
)
from codeharness.infrastructure.config import CodeHarnessConfig
from codeharness.infrastructure.credentials import LocalCredentialStore
from codeharness.infrastructure.models import ConfiguredModel, ModelProvider
from codeharness.infrastructure.repositories import (
    ModelConfigurationRepository,
    ProviderRepository,
    SubagentSettingsRepository,
)
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository


class ProviderCreate(BaseModel):
    preset_id: str | None = Field(default=None, max_length=100)
    name: str = Field(default="", max_length=100)
    base_url: str = Field(default="", max_length=2000)
    api_format: str = "openai-chat"
    auth_type: str = "bearer"
    metadata_provider_id: str | None = Field(default=None, max_length=100)
    api_key: str = Field(default="", max_length=10000, repr=False)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 30:
            raise ValueError("自定义请求头不能超过 30 个")
        for key, header_value in value.items():
            if not key or len(key) > 200 or "\n" in key or "\r" in key:
                raise ValueError("请求头名称无效")
            if len(header_value) > 10000 or "\n" in header_value or "\r" in header_value:
                raise ValueError("请求头值无效")
        return value


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    base_url: str | None = Field(default=None, max_length=2000)
    auth_type: str | None = None
    metadata_provider_id: str | None = Field(default=None, max_length=100)
    api_key: str | None = Field(default=None, max_length=10000, repr=False)
    clear_api_key: bool = False
    headers: dict[str, str] | None = None
    enabled: bool | None = None


class ModelCreate(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    display_name: str = Field(default="", max_length=200)
    is_default: bool = False

    @field_validator("model_id")
    @classmethod
    def validate_model_id(cls, value: str) -> str:
        normalized = value.strip()
        if normalized != value or not normalized:
            raise ValueError("模型 ID 不能包含首尾空格")
        return normalized


class ModelUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    enabled: bool | None = None
    is_default: bool | None = None


class ProviderResponse(BaseModel):
    id: str
    preset_id: str | None
    name: str
    base_url: str
    api_format: str
    auth_type: str
    metadata_provider_id: str | None
    enabled: bool
    credential_configured: bool
    created_at: datetime
    updated_at: datetime
    models: list[dict] = Field(default_factory=list)


class DiscoveryResponse(BaseModel):
    provider_id: str
    discovered_count: int
    created_count: int
    updated_count: int
    metadata_available: bool
    message: str


class SubagentSettingsResponse(BaseModel):
    enabled: bool
    source: str
    max_concurrent: int
    max_total: int
    timeout_seconds: int


class SubagentSettingsUpdate(BaseModel):
    enabled: bool


def _provider_response(
    provider: ModelProvider,
    models: list[ConfiguredModel],
    credential_store: LocalCredentialStore,
) -> ProviderResponse:
    return ProviderResponse(
        id=provider.id,
        preset_id=provider.preset_id,
        name=provider.name,
        base_url=provider.base_url,
        api_format=provider.api_format,
        auth_type=provider.auth_type,
        metadata_provider_id=provider.metadata_provider_id,
        enabled=provider.enabled,
        credential_configured=credential_store.has_secret(provider.id),
        created_at=provider.created_at,
        updated_at=provider.updated_at,
        models=[
            {
                "id": model.id,
                "provider_id": model.provider_id,
                "model_id": model.model_id,
                "display_name": model.display_name,
                "enabled": model.enabled,
                "origin": model.origin,
                "availability": model.availability,
                "is_default": model.is_default,
                "reasoning_supported": model.reasoning_supported,
                "reasoning_options": model.reasoning_options,
                "reasoning_default": model.reasoning_default,
                "metadata": model.metadata,
            }
            for model in models
        ],
    )


def make_settings_router(
    get_database,
    get_data_dir=lambda: Path.home() / ".codeharness",
) -> APIRouter:
    router = APIRouter(prefix="/api/settings")

    def database():
        value = get_database()
        if value is None:
            raise HTTPException(status_code=503, detail="数据库尚未初始化")
        return value

    def credentials() -> LocalCredentialStore:
        return LocalCredentialStore(Path(get_data_dir()))

    async def provider_or_404(provider_id: str) -> ModelProvider:
        async with database().get_session() as session:
            provider = await ProviderRepository(session).get(provider_id)
        if provider is None:
            raise HTTPException(status_code=404, detail="供应商不存在")
        return provider

    async def save_model_metadata(
        provider: ModelProvider,
        model_ids: list[str],
        metadata: dict[str, dict],
        *,
        origin: str,
    ) -> tuple[int, int]:
        created = 0
        updated = 0
        async with database().get_session() as session:
            repo = ModelConfigurationRepository(session)
            current_default = await repo.get_default()
            for model_id in model_ids:
                existing = await repo.get_by_provider_model(provider.id, model_id)
                values = metadata.get(model_id, {})
                if existing is None:
                    now = datetime.utcnow()
                    configured_metadata = values.get("metadata")
                    metadata_name = (
                        configured_metadata.get("name")
                        if isinstance(configured_metadata, dict)
                        else None
                    )
                    await repo.create(
                        ConfiguredModel(
                            id=str(uuid.uuid4()),
                            provider_id=provider.id,
                            model_id=model_id,
                            display_name=(
                                metadata_name
                                if isinstance(metadata_name, str) and metadata_name.strip()
                                else model_id
                            ),
                            enabled=True,
                            origin=origin,
                            availability="available",
                            is_default=current_default is None,
                            reasoning_supported=values.get("reasoning_supported"),
                            reasoning_options=values.get("reasoning_options"),
                            reasoning_default=values.get("reasoning_default"),
                            metadata=values.get("metadata"),
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    current_default = await repo.get_default()
                    created += 1
                else:
                    await repo.update(
                        existing.id,
                        {"availability": "available"}
                        | confirmed_capability_updates(values),
                    )
                    updated += 1
            await session.commit()
        return created, updated

    @router.get("/providers")
    async def list_providers():
        async with database().get_session() as session:
            providers = await ProviderRepository(session).list()
            models_repo = ModelConfigurationRepository(session)
            response = [
                _provider_response(
                    provider,
                    await models_repo.list(provider_id=provider.id),
                    credentials(),
                )
                for provider in providers
            ]
        return {
            "presets": [preset.as_dict() for preset in PROVIDER_PRESETS],
            "providers": response,
        }

    @router.get("/subagents", response_model=SubagentSettingsResponse)
    async def get_subagent_settings():
        config = CodeHarnessConfig().subagents
        async with database().get_session() as session:
            setting = await SubagentSettingsRepository(session).get(config.enabled)
        return SubagentSettingsResponse(
            enabled=setting.enabled,
            source=setting.source,
            max_concurrent=config.max_concurrent,
            max_total=config.max_total,
            timeout_seconds=config.timeout_seconds,
        )

    @router.patch("/subagents", response_model=SubagentSettingsResponse)
    async def update_subagent_settings(request: SubagentSettingsUpdate):
        config = CodeHarnessConfig().subagents
        async with database().get_session() as session:
            setting = await SubagentSettingsRepository(session).set_enabled(
                request.enabled
            )
            await session.commit()
        return SubagentSettingsResponse(
            enabled=setting.enabled,
            source=setting.source,
            max_concurrent=config.max_concurrent,
            max_total=config.max_total,
            timeout_seconds=config.timeout_seconds,
        )

    @router.post("/providers", response_model=ProviderResponse)
    async def create_provider(request: ProviderCreate):
        preset = get_provider_preset(request.preset_id)
        if request.preset_id and preset is None:
            raise HTTPException(status_code=400, detail="未知的供应商预设")
        base_url_value = request.base_url or (preset.base_url if preset else "")
        try:
            base_url = normalize_base_url(base_url_value)
            metadata_provider_id = validate_metadata_provider_id(
                request.metadata_provider_id
                if request.metadata_provider_id is not None
                else (preset.metadata_provider_id if preset else None)
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        api_format = request.api_format
        auth_type = request.auth_type or (preset.auth_type if preset else "bearer")
        if api_format != "openai-chat":
            raise HTTPException(status_code=422, detail="当前版本仅支持 OpenAI Chat Completions 兼容协议")
        if auth_type not in {"bearer", "none"}:
            raise HTTPException(status_code=422, detail="认证方式必须为 bearer 或 none")
        name = (request.name or (preset.name if preset else "") or default_provider_name(base_url)).strip()
        if not name:
            raise HTTPException(status_code=422, detail="供应商名称不能为空")
        now = datetime.utcnow()
        provider = ModelProvider(
            id=str(uuid.uuid4()),
            name=name,
            base_url=base_url,
            api_format=api_format,
            auth_type=auth_type,
            metadata_provider_id=metadata_provider_id,
            enabled=request.enabled,
            preset_id=request.preset_id,
            created_at=now,
            updated_at=now,
        )
        try:
            async with database().get_session() as session:
                await ProviderRepository(session).create(provider)
                await session.commit()
        except IntegrityError as error:
            raise HTTPException(status_code=409, detail="供应商配置冲突") from error
        credentials().set(provider.id, api_key=request.api_key, headers=request.headers)
        return _provider_response(provider, [], credentials())

    @router.patch("/providers/{provider_id}", response_model=ProviderResponse)
    async def update_provider(provider_id: str, request: ProviderUpdate):
        provider = await provider_or_404(provider_id)
        values: dict = {}
        if request.name is not None:
            name = request.name.strip()
            if not name:
                raise HTTPException(status_code=422, detail="供应商名称不能为空")
            values["name"] = name
        if request.base_url is not None:
            try:
                values["base_url"] = normalize_base_url(request.base_url)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        if request.auth_type is not None:
            if request.auth_type not in {"bearer", "none"}:
                raise HTTPException(status_code=422, detail="认证方式必须为 bearer 或 none")
            values["auth_type"] = request.auth_type
        if "metadata_provider_id" in request.model_fields_set:
            try:
                values["metadata_provider_id"] = validate_metadata_provider_id(
                    request.metadata_provider_id
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        if request.enabled is not None:
            values["enabled"] = request.enabled
        async with database().get_session() as session:
            repo = ProviderRepository(session)
            updated = await repo.update(provider_id, values) if values else provider
            if updated is None:
                raise HTTPException(status_code=404, detail="供应商不存在")
            await session.commit()
            models = await ModelConfigurationRepository(session).list(provider_id=provider_id)
        credentials().set(
            provider_id,
            api_key=request.api_key,
            headers=request.headers,
            clear_api_key=request.clear_api_key,
        )
        return _provider_response(updated, models, credentials())

    @router.delete("/providers/{provider_id}", status_code=204)
    async def delete_provider(provider_id: str):
        await provider_or_404(provider_id)
        async with database().get_session() as session:
            repo = ProviderRepository(session)
            models = await ModelConfigurationRepository(session).list(provider_id=provider_id)
            if await AgentRunRepository(session).has_active_model_configuration(
                [model.id for model in models]
            ):
                raise HTTPException(
                    status_code=409,
                    detail="供应商正被未结束的运行使用，请等待运行结束后再删除",
                )
            deleted_default = any(model.is_default for model in models)
            if not await repo.delete(provider_id):
                raise HTTPException(status_code=404, detail="供应商不存在")
            await session.commit()
            if deleted_default:
                replacement = await ModelConfigurationRepository(session).get_default()
                if replacement:
                    await ModelConfigurationRepository(session).set_default(replacement.id)
                    await session.commit()
        credentials().delete(provider_id)

    @router.post("/providers/{provider_id}/discover", response_model=DiscoveryResponse)
    async def discover_provider_models(provider_id: str, force_refresh: bool = False):
        provider = await provider_or_404(provider_id)
        stored = credentials().get(provider_id)
        service = ProviderDiscoveryService(Path(get_data_dir()))
        try:
            discovery = await service.discover_models(
                provider,
                stored["api_key"],
                stored["headers"],
            )
            metadata = await service.enrich_models(
                provider,
                discovery.model_ids,
                force_refresh=force_refresh,
            )
        except ProviderConnectionError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        created, updated = await save_model_metadata(
            provider,
            discovery.model_ids,
            metadata,
            origin="discovered",
        )
        discovered = set(discovery.model_ids)
        async with database().get_session() as session:
            repo = ModelConfigurationRepository(session)
            for model in await repo.list(provider_id=provider_id):
                if model.origin == "discovered" and model.model_id not in discovered:
                    await repo.update(model.id, {"availability": "not_found"})
            await session.commit()
        metadata_available = any(
            value.get("metadata") is not None and value["metadata"].get("found")
            for value in metadata.values()
        )
        return DiscoveryResponse(
            provider_id=provider_id,
            discovered_count=len(discovery.model_ids),
            created_count=created,
            updated_count=updated,
            metadata_available=metadata_available,
            message=(
                f"已发现 {len(discovery.model_ids)} 个模型"
                + ("，并补全了能力信息" if metadata_available else "；能力信息暂不可用，可稍后刷新")
            ),
        )

    @router.post("/providers/{provider_id}/models", response_model=dict)
    async def add_manual_model(provider_id: str, request: ModelCreate):
        provider = await provider_or_404(provider_id)
        async with database().get_session() as session:
            if await ModelConfigurationRepository(session).get_by_provider_model(
                provider_id, request.model_id
            ):
                raise HTTPException(status_code=409, detail="该供应商下已存在此模型")
        service = ProviderDiscoveryService(Path(get_data_dir()))
        metadata = await service.enrich_models(provider, [request.model_id])
        await save_model_metadata(
            provider,
            [request.model_id],
            metadata,
            origin="manual",
        )
        async with database().get_session() as session:
            repo = ModelConfigurationRepository(session)
            model = await repo.get_by_provider_model(provider_id, request.model_id)
            if model is None:
                raise HTTPException(status_code=500, detail="模型保存失败")
            values: dict = {}
            if request.display_name.strip():
                values["display_name"] = request.display_name.strip()
            if request.is_default:
                values["is_default"] = True
                values["enabled"] = True
            if values:
                model = await repo.set_default(model.id) if request.is_default else await repo.update(model.id, values)
            await session.commit()
        return {"model_id": model.model_id, "configuration_id": model.id}

    @router.patch("/models/{model_config_id}", response_model=dict)
    async def update_model(model_config_id: str, request: ModelUpdate):
        async with database().get_session() as session:
            repo = ModelConfigurationRepository(session)
            model = await repo.get(model_config_id)
            if model is None:
                raise HTTPException(status_code=404, detail="模型配置不存在")
            values = request.model_dump(exclude_none=True)
            updated = await repo.set_default(model_config_id) if request.is_default else await repo.update(model_config_id, values)
            if updated is None:
                raise HTTPException(status_code=404, detail="模型配置不存在")
            if request.enabled is False and model.is_default:
                replacement = await repo.get_default()
                if replacement:
                    updated = await repo.set_default(replacement.id)
            await session.commit()
        return {"id": updated.id, "enabled": updated.enabled, "is_default": updated.is_default}

    @router.post("/models/{model_config_id}/refresh", response_model=dict)
    async def refresh_model_capability(model_config_id: str):
        async with database().get_session() as session:
            model = await ModelConfigurationRepository(session).get(model_config_id)
        if model is None:
            raise HTTPException(status_code=404, detail="模型配置不存在")
        provider = await provider_or_404(model.provider_id)
        service = ProviderDiscoveryService(Path(get_data_dir()))
        metadata = await service.enrich_models(provider, [model.model_id], force_refresh=True)
        values = metadata.get(model.model_id, {})
        async with database().get_session() as session:
            repo = ModelConfigurationRepository(session)
            updated = await repo.update(
                model.id,
                confirmed_capability_updates(values),
            )
            await session.commit()
        return {"updated": updated is not None}

    @router.delete("/models/{model_config_id}", status_code=204)
    async def delete_model(model_config_id: str):
        async with database().get_session() as session:
            repo = ModelConfigurationRepository(session)
            model = await repo.get(model_config_id)
            if model is None:
                raise HTTPException(status_code=404, detail="模型配置不存在")
            if await AgentRunRepository(session).has_active_model_configuration(
                [model_config_id]
            ):
                raise HTTPException(
                    status_code=409,
                    detail="模型正被未结束的运行使用，请等待运行结束后再删除",
                )
            if not await repo.delete(model_config_id):
                raise HTTPException(status_code=404, detail="模型配置不存在")
            if model.is_default:
                replacement = await repo.get_default()
                if replacement:
                    await repo.set_default(replacement.id)
            await session.commit()

    return router
