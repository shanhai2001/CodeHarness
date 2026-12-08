"""Persistence for the subagent scheduling feature switch."""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.tables import SubagentSettingsTable


@dataclass(frozen=True)
class SubagentSettings:
    """Effective feature switch and where its value came from."""

    enabled: bool
    source: str


class SubagentSettingsRepository:
    """Read and update the single subagent feature setting."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, default_enabled: bool = False) -> SubagentSettings:
        row = await self._session.get(SubagentSettingsTable, "default")
        if row is None:
            return SubagentSettings(
                enabled=default_enabled,
                source="environment" if default_enabled else "default",
            )
        return SubagentSettings(enabled=row.enabled, source="settings")

    async def effective_enabled(self, default_enabled: bool = False) -> bool:
        return (await self.get(default_enabled)).enabled

    async def set_enabled(self, enabled: bool) -> SubagentSettings:
        now = datetime.utcnow()
        row = await self._session.get(SubagentSettingsTable, "default")
        if row is None:
            row = SubagentSettingsTable(
                id="default",
                enabled=enabled,
                updated_at=now,
            )
            self._session.add(row)
        else:
            row.enabled = enabled
            row.updated_at = now
        await self._session.flush()
        return SubagentSettings(enabled=enabled, source="settings")
