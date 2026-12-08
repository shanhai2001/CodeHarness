"""Repository for run data access."""
import json
from datetime import datetime
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import Run, RunStatus
from codeharness.infrastructure.tables import RunTable


class RunRepositoryProtocol(Protocol):
    """Protocol for run repository."""

    async def create(self, run: Run) -> None:
        """Create a new run."""
        ...

    async def get(self, run_id: str) -> Run | None:
        """Get run by ID."""
        ...

    async def update_status(
        self, run_id: str, status: RunStatus, error: str | None = None
    ) -> None:
        """Update run status."""
        ...

    async def update_result(
        self,
        run_id: str,
        status: RunStatus,
        result: str | None = None,
        total_tokens: int | None = None,
        error: str | None = None,
    ) -> None:
        """Update run with complete execution result."""
        ...

    async def get_active_run(self, session_id: str) -> Run | None:
        """Get active run for a session."""
        ...

    async def list_by_session(
        self, session_id: str, limit: int | None = 50, exclude_run_id: str | None = None
    ) -> list[Run]:
        """List runs for a session."""
        ...

    async def list_children(
        self,
        parent_run_id: str,
        limit: int | None = 50,
    ) -> list[Run]:
        """List child runs for a parent run."""
        ...


class RunRepository:
    """SQLAlchemy implementation of run repository."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Initialize repository.

        Args:
            session: SQLAlchemy async session
        """
        self._session = session

    async def claim_waiting(self, run_id: str) -> bool:
        """Atomically claim a waiting run and commit before resuming side effects."""
        stmt = (update(RunTable).where(RunTable.id == run_id, RunTable.status == RunStatus.WAITING_USER.value)
                .values(status=RunStatus.RUNNING.value, updated_at=datetime.utcnow()))
        result = await self._session.execute(stmt)
        await self._session.commit()
        return result.rowcount == 1

    async def commit(self) -> None:
        await self._session.commit()

    async def create(self, run: Run) -> None:
        """Create a new run."""
        run_table = RunTable(
            id=run.id,
            session_id=run.session_id,
            status=run.status.value,
            user_message=run.user_message,
            result=run.result,
            error=run.error,
            usage_total_tokens=run.usage_total_tokens,
            created_at=run.created_at,
            updated_at=run.updated_at,
            parent_run_id=run.parent_run_id,
            agent_type=run.agent_type,
            isolation=run.isolation,
            worktree_path=run.worktree_path,
            worktree_branch=run.worktree_branch,
            worktree_base_commit=run.worktree_base_commit,
            worktree_changed_files=json.dumps(
                run.worktree_changed_files,
                ensure_ascii=False,
            ),
            worktree_cleaned=run.worktree_cleaned,
            worktree_warnings=json.dumps(
                run.worktree_warnings,
                ensure_ascii=False,
            ),
        )
        self._session.add(run_table)
        await self._session.flush()

    async def get(self, run_id: str) -> Run | None:
        """Get run by ID."""
        stmt = select(RunTable).where(RunTable.id == run_id)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if not row:
            return None

        return self._to_model(row)

    async def update_status(
        self, run_id: str, status: RunStatus, error: str | None = None
    ) -> None:
        """Update run status and optionally error message."""
        values = {
            "status": status.value,
            "updated_at": datetime.utcnow(),
        }
        if error is not None:
            values["error"] = error

        stmt = update(RunTable).where(RunTable.id == run_id).values(**values)
        await self._session.execute(stmt)
        await self._session.flush()

    async def update_result(
        self,
        run_id: str,
        status: RunStatus,
        result: str | None = None,
        total_tokens: int | None = None,
        error: str | None = None,
    ) -> None:
        """
        Update run with complete execution result.

        Updates status, result, tokens, and error in a single operation.
        Does not commit - caller manages transaction.

        Args:
            run_id: Run ID
            status: Final status
            result: Assistant message/result
            total_tokens: Total tokens used
            error: Error message if failed
        """
        values = {
            "status": status.value,
            "updated_at": datetime.utcnow(),
        }
        if result is not None:
            values["result"] = result
        if total_tokens is not None:
            values["usage_total_tokens"] = total_tokens
        if error is not None:
            values["error"] = error

        stmt = update(RunTable).where(RunTable.id == run_id).values(**values)
        await self._session.execute(stmt)
        await self._session.flush()

    async def get_active_run(self, session_id: str) -> Run | None:
        """
        Get active run for a session.

        Active means status is RUNNING or WAITING_USER.
        """
        stmt = (
            select(RunTable)
            .where(RunTable.session_id == session_id)
            .where(RunTable.status.in_(["RUNNING", "WAITING_USER"]))
            .order_by(RunTable.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if not row:
            return None

        return self._to_model(row)

    async def list_by_session(
        self, session_id: str, limit: int | None = 50, exclude_run_id: str | None = None
    ) -> list[Run]:
        """
        List runs for a session, ordered by created_at descending.

        Args:
            session_id: Session ID
            limit: Maximum number of runs
            exclude_run_id: Optional run ID to exclude (for preventing duplicates)

        Returns:
            List of runs
        """
        stmt = select(RunTable).where(RunTable.session_id == session_id)

        if exclude_run_id:
            stmt = stmt.where(RunTable.id != exclude_run_id)

        stmt = stmt.order_by(RunTable.created_at.desc())
        if limit is not None:
            stmt = stmt.limit(limit)

        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        return [self._to_model(row) for row in rows]

    async def list_children(
        self,
        parent_run_id: str,
        limit: int | None = 50,
    ) -> list[Run]:
        """List child runs belonging to one parent run."""
        stmt = (
            select(RunTable)
            .where(RunTable.parent_run_id == parent_run_id)
            .order_by(RunTable.created_at.desc())
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_model(row) for row in result.scalars().all()]

    async def update_worktree_metadata(
        self,
        run_id: str,
        *,
        isolation: str,
        worktree_path: str | None,
        branch: str | None,
        base_commit: str | None,
        changed_files: list[str],
        cleaned: bool,
        warnings: list[str],
    ) -> None:
        """Persist the observed isolation result without changing run status."""
        await self._session.execute(
            update(RunTable)
            .where(RunTable.id == run_id)
            .values(
                isolation=isolation,
                worktree_path=worktree_path,
                worktree_branch=branch,
                worktree_base_commit=base_commit,
                worktree_changed_files=json.dumps(
                    changed_files,
                    ensure_ascii=False,
                ),
                worktree_cleaned=cleaned,
                worktree_warnings=json.dumps(
                    warnings,
                    ensure_ascii=False,
                ),
                updated_at=datetime.utcnow(),
            )
        )
        await self._session.flush()

    @staticmethod
    def _to_model(row) -> Run:
        changed_files = _json_list(row.worktree_changed_files)
        warnings = _json_list(row.worktree_warnings)
        return Run(
            id=row.id,
            session_id=row.session_id,
            status=RunStatus(row.status),
            user_message=row.user_message,
            result=row.result,
            error=row.error,
            usage_total_tokens=row.usage_total_tokens,
            created_at=row.created_at,
            updated_at=row.updated_at,
            parent_run_id=row.parent_run_id,
            agent_type=row.agent_type,
            isolation=row.isolation,
            worktree_path=row.worktree_path,
            worktree_branch=row.worktree_branch,
            worktree_base_commit=row.worktree_base_commit,
            worktree_changed_files=changed_files,
            worktree_cleaned=bool(row.worktree_cleaned),
            worktree_warnings=warnings,
        )


def _json_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, str)]
