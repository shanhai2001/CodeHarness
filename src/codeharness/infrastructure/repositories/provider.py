"""Persistence for user-configured providers and models."""
import json
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import ConfiguredModel, ModelProvider
from codeharness.infrastructure.tables import ConfiguredModelTable, ModelProviderTable


def _provider_from_row(row: ModelProviderTable) -> ModelProvider:
    return ModelProvider(
        id=row.id,
        name=row.name,
        base_url=row.base_url,
        api_format=row.api_format,
        auth_type=row.auth_type,
        metadata_provider_id=row.metadata_provider_id,
        enabled=row.enabled,
        preset_id=row.preset_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _model_from_row(row: ConfiguredModelTable) -> ConfiguredModel:
    try:
        options = json.loads(row.reasoning_options) if row.reasoning_options else None
    except (TypeError, json.JSONDecodeError):
        options = None
    try:
        metadata = json.loads(row.model_metadata) if row.model_metadata else None
    except (TypeError, json.JSONDecodeError):
        metadata = None
    return ConfiguredModel(
        id=row.id,
        provider_id=row.provider_id,
        model_id=row.model_id,
        display_name=row.display_name,
        enabled=row.enabled,
        origin=row.origin,
        availability=row.availability,
        is_default=row.is_default,
        reasoning_supported=row.reasoning_supported,
        reasoning_options=options if isinstance(options, list) else None,
        reasoning_default=row.reasoning_default,
        metadata=metadata if isinstance(metadata, dict) else None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class ProviderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, *, enabled_only: bool = False) -> list[ModelProvider]:
        statement = select(ModelProviderTable).order_by(ModelProviderTable.created_at)
        if enabled_only:
            statement = statement.where(ModelProviderTable.enabled.is_(True))
        rows = (await self._session.scalars(statement)).all()
        return [_provider_from_row(row) for row in rows]

    async def get(self, provider_id: str) -> ModelProvider | None:
        row = await self._session.get(ModelProviderTable, provider_id)
        return _provider_from_row(row) if row else None

    async def create(self, provider: ModelProvider) -> None:
        self._session.add(
            ModelProviderTable(
                id=provider.id,
                name=provider.name,
                base_url=provider.base_url,
                api_format=provider.api_format,
                auth_type=provider.auth_type,
                metadata_provider_id=provider.metadata_provider_id,
                enabled=provider.enabled,
                preset_id=provider.preset_id,
                created_at=provider.created_at,
                updated_at=provider.updated_at,
            )
        )
        await self._session.flush()

    async def update(self, provider_id: str, values: dict) -> ModelProvider | None:
        values["updated_at"] = datetime.utcnow()
        result = await self._session.execute(
            update(ModelProviderTable)
            .where(ModelProviderTable.id == provider_id)
            .values(**values)
            .returning(ModelProviderTable.id)
        )
        if result.scalar_one_or_none() is None:
            return None
        return await self.get(provider_id)

    async def delete(self, provider_id: str) -> bool:
        result = await self._session.execute(
            delete(ModelProviderTable)
            .where(ModelProviderTable.id == provider_id)
            .returning(ModelProviderTable.id)
        )
        return result.scalar_one_or_none() is not None


class ModelConfigurationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(
        self,
        *,
        provider_id: str | None = None,
        enabled_only: bool = False,
    ) -> list[ConfiguredModel]:
        statement = select(ConfiguredModelTable).order_by(
            ConfiguredModelTable.is_default.desc(),
            ConfiguredModelTable.display_name,
        )
        if provider_id is not None:
            statement = statement.where(ConfiguredModelTable.provider_id == provider_id)
        if enabled_only:
            statement = statement.where(ConfiguredModelTable.enabled.is_(True))
        rows = (await self._session.scalars(statement)).all()
        return [_model_from_row(row) for row in rows]

    async def get(self, model_config_id: str) -> ConfiguredModel | None:
        row = await self._session.get(ConfiguredModelTable, model_config_id)
        return _model_from_row(row) if row else None

    async def get_by_provider_model(self, provider_id: str, model_id: str) -> ConfiguredModel | None:
        row = await self._session.scalar(
            select(ConfiguredModelTable).where(
                ConfiguredModelTable.provider_id == provider_id,
                ConfiguredModelTable.model_id == model_id,
            )
        )
        return _model_from_row(row) if row else None

    async def get_default(self) -> ConfiguredModel | None:
        row = await self._session.scalar(
            select(ConfiguredModelTable)
            .join(ModelProviderTable, ConfiguredModelTable.provider_id == ModelProviderTable.id)
            .where(
                ConfiguredModelTable.enabled.is_(True),
                ModelProviderTable.enabled.is_(True),
            )
            .order_by(ConfiguredModelTable.is_default.desc(), ConfiguredModelTable.created_at)
            .limit(1)
        )
        return _model_from_row(row) if row else None

    async def create(self, model: ConfiguredModel) -> None:
        if model.is_default:
            await self._session.execute(update(ConfiguredModelTable).values(is_default=False))
        self._session.add(
            ConfiguredModelTable(
                id=model.id,
                provider_id=model.provider_id,
                model_id=model.model_id,
                display_name=model.display_name,
                enabled=model.enabled,
                origin=model.origin,
                availability=model.availability,
                is_default=model.is_default,
                reasoning_supported=model.reasoning_supported,
                reasoning_options=json.dumps(model.reasoning_options, ensure_ascii=False)
                if model.reasoning_options is not None
                else None,
                reasoning_default=model.reasoning_default,
                model_metadata=json.dumps(model.metadata, ensure_ascii=False)
                if model.metadata is not None
                else None,
                created_at=model.created_at,
                updated_at=model.updated_at,
            )
        )
        await self._session.flush()

    async def update(self, model_config_id: str, values: dict) -> ConfiguredModel | None:
        if "metadata" in values:
            metadata = values.pop("metadata")
            values["model_metadata"] = (
                json.dumps(metadata, ensure_ascii=False) if metadata is not None else None
            )
        if "reasoning_options" in values:
            options = values.pop("reasoning_options")
            values["reasoning_options"] = (
                json.dumps(options, ensure_ascii=False) if options is not None else None
            )
        if values.get("is_default") is True:
            await self._session.execute(update(ConfiguredModelTable).values(is_default=False))
        values["updated_at"] = datetime.utcnow()
        result = await self._session.execute(
            update(ConfiguredModelTable)
            .where(ConfiguredModelTable.id == model_config_id)
            .values(**values)
            .returning(ConfiguredModelTable.id)
        )
        if result.scalar_one_or_none() is None:
            return None
        return await self.get(model_config_id)

    async def set_default(self, model_config_id: str) -> ConfiguredModel | None:
        model = await self.get(model_config_id)
        if model is None:
            return None
        await self._session.execute(update(ConfiguredModelTable).values(is_default=False))
        return await self.update(model_config_id, {"is_default": True, "enabled": True})

    async def delete(self, model_config_id: str) -> bool:
        result = await self._session.execute(
            delete(ConfiguredModelTable)
            .where(ConfiguredModelTable.id == model_config_id)
            .returning(ConfiguredModelTable.id)
        )
        return result.scalar_one_or_none() is not None
