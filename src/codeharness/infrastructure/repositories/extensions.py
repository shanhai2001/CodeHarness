"""Persistence for installed skills and MCP servers."""
import json
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import StoredMcpServer, StoredSkill
from codeharness.infrastructure.tables import McpServerTable, SkillTable


class SkillRepository:
    """SQLite-backed skill definitions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def install(
        self,
        *,
        skill_id: str,
        name: str,
        version: str,
        definition: dict,
    ) -> StoredSkill:
        existing = await self._session.scalar(select(SkillTable).where(SkillTable.name == name))
        if existing is None:
            existing = SkillTable(
                id=skill_id,
                name=name,
                version=version,
                definition=json.dumps(definition, ensure_ascii=False),
                installed_at=datetime.utcnow(),
            )
            self._session.add(existing)
        else:
            existing.version = version
            existing.definition = json.dumps(definition, ensure_ascii=False)
            existing.installed_at = datetime.utcnow()
        await self._session.flush()
        return StoredSkill(
            id=existing.id,
            name=existing.name,
            version=existing.version,
            definition=json.loads(existing.definition),
            installed_at=existing.installed_at,
        )

    async def get(self, name: str) -> StoredSkill | None:
        row = await self._session.scalar(select(SkillTable).where(SkillTable.name == name))
        return (
            StoredSkill(
                id=row.id,
                name=row.name,
                version=row.version,
                definition=json.loads(row.definition),
                installed_at=row.installed_at,
            )
            if row
            else None
        )

    async def list(self) -> list[StoredSkill]:
        rows = (await self._session.scalars(select(SkillTable).order_by(SkillTable.name))).all()
        return [
            StoredSkill(
                id=row.id,
                name=row.name,
                version=row.version,
                definition=json.loads(row.definition),
                installed_at=row.installed_at,
            )
            for row in rows
        ]

    async def delete(self, name: str) -> bool:
        result = await self._session.execute(
            delete(SkillTable).where(SkillTable.name == name).returning(SkillTable.id)
        )
        return result.scalar_one_or_none() is not None


class McpServerRepository:
    """SQLite-backed MCP server connection settings."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(
        self,
        *,
        server_id: str,
        name: str,
        config: dict,
        trusted: bool,
        enabled: bool = True,
    ) -> StoredMcpServer:
        existing = await self._session.scalar(
            select(McpServerTable).where(McpServerTable.name == name)
        )
        if existing is None:
            existing = McpServerTable(
                id=server_id,
                name=name,
                config=json.dumps(config, ensure_ascii=False),
                trusted=trusted,
                enabled=enabled,
                created_at=datetime.utcnow(),
            )
            self._session.add(existing)
        else:
            existing.config = json.dumps(config, ensure_ascii=False)
            existing.trusted = trusted
            existing.enabled = enabled
        await self._session.flush()
        return StoredMcpServer(
            id=existing.id,
            name=existing.name,
            config=json.loads(existing.config),
            trusted=existing.trusted,
            enabled=existing.enabled,
            created_at=existing.created_at,
        )

    async def get(self, name: str) -> StoredMcpServer | None:
        row = await self._session.scalar(
            select(McpServerTable).where(McpServerTable.name == name)
        )
        return (
            StoredMcpServer(
                id=row.id,
                name=row.name,
                config=json.loads(row.config),
                trusted=row.trusted,
                enabled=row.enabled,
                created_at=row.created_at,
            )
            if row
            else None
        )

    async def list(self, *, enabled_only: bool = False) -> list[StoredMcpServer]:
        statement = select(McpServerTable).order_by(McpServerTable.name)
        if enabled_only:
            statement = statement.where(McpServerTable.enabled.is_(True))
        rows = (await self._session.scalars(statement)).all()
        return [
            StoredMcpServer(
                id=row.id,
                name=row.name,
                config=json.loads(row.config),
                trusted=row.trusted,
                enabled=row.enabled,
                created_at=row.created_at,
            )
            for row in rows
        ]

    async def delete(self, name: str) -> bool:
        result = await self._session.execute(
            delete(McpServerTable)
            .where(McpServerTable.name == name)
            .returning(McpServerTable.id)
        )
        return result.scalar_one_or_none() is not None
