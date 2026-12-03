"""Repository for session data access."""
from datetime import datetime
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import Session
from codeharness.infrastructure.tables import SessionTable


class SessionRepositoryProtocol(Protocol):
    """Protocol for session repository."""

    async def create(self, session: Session) -> None:
        """Create a new session."""
        ...

    async def get(self, session_id: str) -> Session | None:
        """Get session by ID."""
        ...

    async def list(
        self, workspace_id: str, limit: int = 100, include_archived: bool = False
    ) -> list[Session]:
        """List sessions for a workspace."""
        ...

    async def update_timestamp(self, session_id: str) -> None:
        """Update session timestamp."""
        ...

    async def archive(self, session_id: str) -> None:
        """Archive a session."""
        ...


class SessionRepository:
    """SQLAlchemy implementation of session repository."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Initialize repository.

        Args:
            session: SQLAlchemy async session
        """
        self._session = session

    async def create(self, session: Session) -> None:
        """Create a new session."""
        session_table = SessionTable(
            id=session.id,
            workspace_id=session.workspace_id,
            agent_id=session.agent_id,
            thread_id=session.thread_id,
            title=session.title,
            created_at=session.created_at,
            updated_at=session.updated_at,
            archived_at=session.archived_at,
        )
        self._session.add(session_table)
        await self._session.flush()

    async def get(self, session_id: str) -> Session | None:
        """Get session by ID."""
        stmt = select(SessionTable).where(SessionTable.id == session_id)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if not row:
            return None

        return Session(
            id=row.id,
            workspace_id=row.workspace_id,
            agent_id=row.agent_id,
            thread_id=row.thread_id,
            title=row.title,
            created_at=row.created_at,
            updated_at=row.updated_at,
            archived_at=row.archived_at,
        )

    async def list(
        self, workspace_id: str, limit: int = 100, include_archived: bool = False
    ) -> list[Session]:
        """List sessions for a workspace, ordered by updated_at descending."""
        stmt = select(SessionTable).where(SessionTable.workspace_id == workspace_id)

        if not include_archived:
            stmt = stmt.where(SessionTable.archived_at.is_(None))

        stmt = stmt.order_by(SessionTable.updated_at.desc()).limit(limit)

        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        return [
            Session(
                id=row.id,
                workspace_id=row.workspace_id,
                agent_id=row.agent_id,
                thread_id=row.thread_id,
                title=row.title,
                created_at=row.created_at,
                updated_at=row.updated_at,
                archived_at=row.archived_at,
            )
            for row in rows
        ]

    async def update_timestamp(self, session_id: str) -> None:
        """Update session timestamp to now."""
        stmt = (
            update(SessionTable)
            .where(SessionTable.id == session_id)
            .values(updated_at=datetime.utcnow())
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def archive(self, session_id: str) -> None:
        """Archive a session."""
        stmt = (
            update(SessionTable)
            .where(SessionTable.id == session_id)
            .values(archived_at=datetime.utcnow())
        )
        await self._session.execute(stmt)
        await self._session.flush()
