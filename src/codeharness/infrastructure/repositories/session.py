"""Repository for session data access."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import Session
from codeharness.infrastructure.tables import RunTable, SessionTable, WorkspaceTable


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

    async def search(self, query: str, limit: int = 50) -> list[Session]:
        """Search session titles and run text across active workspaces."""
        ...

    async def list_recent(self, limit: int | None = None) -> list[Session]:
        """List active sessions across active workspaces, newest first."""
        ...

    async def update_timestamp(self, session_id: str) -> None:
        """Update session timestamp."""
        ...

    async def archive(self, session_id: str) -> None:
        """Archive a session."""
        ...

    async def rename(self, workspace_id: str, session_id: str, title: str) -> bool:
        """Rename an active session within its workspace."""
        ...

    async def set_archived(self, workspace_id: str, session_id: str, archived: bool) -> bool:
        """Archive or restore a session within its workspace."""
        ...

    async def list_archived(self, limit: int = 100) -> list[Session]:
        """List archived sessions across all workspaces."""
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

    async def list_recent(self, limit: int | None = None) -> list[Session]:
        """List active sessions across active workspaces, newest first."""
        stmt = (
            select(SessionTable)
            .outerjoin(WorkspaceTable, SessionTable.workspace_id == WorkspaceTable.id)
            .where(SessionTable.archived_at.is_(None), WorkspaceTable.archived_at.is_(None))
            .order_by(SessionTable.updated_at.desc())
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        result = await self._session.execute(stmt)
        return [Session(id=row.id, workspace_id=row.workspace_id, agent_id=row.agent_id,
                        thread_id=row.thread_id, title=row.title, created_at=row.created_at,
                        updated_at=row.updated_at, archived_at=row.archived_at)
                for row in result.scalars().all()]

    async def list_archived(self, limit: int = 100) -> list[Session]:
        """List archived sessions across all workspaces."""
        stmt = (
            select(SessionTable)
            .where(SessionTable.archived_at.is_not(None))
            .order_by(SessionTable.archived_at.desc()).limit(limit)
        )
        result = await self._session.execute(stmt)
        return [Session(id=row.id, workspace_id=row.workspace_id, agent_id=row.agent_id,
                        thread_id=row.thread_id, title=row.title, created_at=row.created_at,
                        updated_at=row.updated_at, archived_at=row.archived_at)
                for row in result.scalars().all()]

    async def search(self, query: str, limit: int = 50) -> list[Session]:
        """Search session titles and run text across active workspaces."""
        matching_run = (
            select(RunTable.id)
            .where(RunTable.session_id == SessionTable.id)
            .where(or_(RunTable.user_message.icontains(query, autoescape=True), RunTable.result.icontains(query, autoescape=True)))
            .exists()
        )
        stmt = (
            select(SessionTable)
            .outerjoin(WorkspaceTable, SessionTable.workspace_id == WorkspaceTable.id)
            .where(SessionTable.archived_at.is_(None), WorkspaceTable.archived_at.is_(None))
            .where(or_(SessionTable.title.icontains(query, autoescape=True), matching_run))
            .order_by(SessionTable.updated_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [
            Session(
                id=row.id, workspace_id=row.workspace_id, agent_id=row.agent_id,
                thread_id=row.thread_id, title=row.title, created_at=row.created_at,
                updated_at=row.updated_at, archived_at=row.archived_at,
            )
            for row in result.scalars().all()
        ]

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

    async def rename(self, workspace_id: str, session_id: str, title: str) -> bool:
        """Rename an active session within its workspace."""
        stmt = (
            update(SessionTable)
            .where(SessionTable.id == session_id, SessionTable.workspace_id == workspace_id, SessionTable.archived_at.is_(None))
            .values(title=title, updated_at=datetime.utcnow())
            .returning(SessionTable.id)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def set_archived(self, workspace_id: str, session_id: str, archived: bool) -> bool:
        """Archive or restore a session within its workspace."""
        stmt = (
            update(SessionTable)
            .where(SessionTable.id == session_id, SessionTable.workspace_id == workspace_id)
            .values(archived_at=datetime.utcnow() if archived else None)
            .returning(SessionTable.id)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None
