"""Repository for workspace data access."""
from datetime import datetime
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import PermissionMode, Workspace
from codeharness.infrastructure.tables import WorkspaceTable


class WorkspaceRepositoryProtocol(Protocol):
    """Protocol for workspace repository."""

    async def create(self, workspace: Workspace) -> None:
        """Create a new workspace."""
        ...

    async def get(self, workspace_id: str) -> Workspace | None:
        """Get workspace by ID."""
        ...

    async def get_by_root_path(self, root_path: str) -> Workspace | None:
        """Get workspace by root path."""
        ...

    async def list(self, include_archived: bool = False) -> list[Workspace]:
        """List all workspaces."""
        ...

    async def update_permission(
        self,
        workspace_id: str,
        permission_mode: PermissionMode,
    ) -> bool:
        """Update a workspace's permission mode."""
        ...

    async def set_archived(self, workspace_id: str, archived: bool) -> bool:
        """Archive or restore a workspace without deleting its data."""
        ...


class WorkspaceRepository:
    """SQLAlchemy implementation of workspace repository."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Initialize repository.

        Args:
            session: SQLAlchemy async session
        """
        self._session = session

    async def create(self, workspace: Workspace) -> None:
        """Create a new workspace."""
        workspace_table = WorkspaceTable(
            id=workspace.id,
            name=workspace.name,
            root_path=workspace.root_path,
            permission_mode=workspace.permission_mode.value,
            created_at=workspace.created_at,
            archived_at=workspace.archived_at,
        )
        self._session.add(workspace_table)
        await self._session.flush()

    async def get(self, workspace_id: str) -> Workspace | None:
        """Get workspace by ID."""
        stmt = select(WorkspaceTable).where(WorkspaceTable.id == workspace_id)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if not row:
            return None

        return Workspace(
            id=row.id,
            name=row.name,
            root_path=row.root_path,
            permission_mode=PermissionMode(row.permission_mode),
            created_at=row.created_at,
            archived_at=row.archived_at,
        )

    async def get_by_root_path(self, root_path: str) -> Workspace | None:
        """Get workspace by root path."""
        stmt = select(WorkspaceTable).where(WorkspaceTable.root_path == root_path)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if not row:
            return None

        return Workspace(
            id=row.id,
            name=row.name,
            root_path=row.root_path,
            permission_mode=PermissionMode(row.permission_mode),
            created_at=row.created_at,
            archived_at=row.archived_at,
        )

    async def list(self, include_archived: bool = False) -> list[Workspace]:
        """List all workspaces."""
        stmt = select(WorkspaceTable)

        if not include_archived:
            stmt = stmt.where(WorkspaceTable.archived_at.is_(None))

        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        return [
            Workspace(
                id=row.id,
                name=row.name,
                root_path=row.root_path,
                permission_mode=PermissionMode(row.permission_mode),
                created_at=row.created_at,
                archived_at=row.archived_at,
            )
            for row in rows
        ]

    async def update_permission(
        self,
        workspace_id: str,
        permission_mode: PermissionMode,
    ) -> bool:
        """Update a workspace's permission mode."""
        result = await self._session.execute(
            update(WorkspaceTable)
            .where(WorkspaceTable.id == workspace_id)
            .values(permission_mode=permission_mode.value)
            .returning(WorkspaceTable.id)
        )
        return result.scalar_one_or_none() is not None

    async def set_archived(self, workspace_id: str, archived: bool) -> bool:
        """Archive or restore a workspace without deleting its data."""
        result = await self._session.execute(
            update(WorkspaceTable)
            .where(WorkspaceTable.id == workspace_id)
            .values(archived_at=datetime.utcnow() if archived else None)
            .returning(WorkspaceTable.id)
        )
        return result.scalar_one_or_none() is not None
