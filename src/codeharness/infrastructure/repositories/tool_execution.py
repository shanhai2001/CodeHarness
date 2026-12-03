"""Repository for tool execution data access."""
from datetime import datetime
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import ToolExecution, ToolExecutionStatus
from codeharness.infrastructure.tables import ToolExecutionTable


class ToolExecutionRepositoryProtocol(Protocol):
    """Protocol for tool execution repository."""

    async def prepare(self, execution: ToolExecution) -> None:
        """Record tool execution preparation."""
        ...

    async def mark_running(self, execution_id: str) -> None:
        """Mark tool execution as running."""
        ...

    async def complete(
        self, execution_id: str, status: ToolExecutionStatus, result: str | None, error: str | None
    ) -> None:
        """Mark tool execution as completed."""
        ...

    async def get(self, run_id: str, tool_call_id: str) -> ToolExecution | None:
        """Get tool execution by run_id and tool_call_id."""
        ...

    async def list_by_run(self, run_id: str) -> list[ToolExecution]:
        """List all tool executions for a run."""
        ...


class ToolExecutionRepository:
    """SQLAlchemy implementation of tool execution repository."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Initialize repository.

        Args:
            session: SQLAlchemy async session
        """
        self._session = session

    async def prepare(self, execution: ToolExecution) -> None:
        """Record tool execution preparation."""
        tool_exec_table = ToolExecutionTable(
            id=execution.id,
            run_id=execution.run_id,
            tool_call_id=execution.tool_call_id,
            tool_name=execution.tool_name,
            arguments_hash=execution.arguments_hash,
            status=execution.status.value,
            result=execution.result,
            error=execution.error,
            created_at=execution.created_at,
            completed_at=execution.completed_at,
        )
        self._session.add(tool_exec_table)
        await self._session.flush()

    async def mark_running(self, execution_id: str) -> None:
        """Mark tool execution as running."""
        stmt = (
            update(ToolExecutionTable)
            .where(ToolExecutionTable.id == execution_id)
            .values(status=ToolExecutionStatus.RUNNING.value)
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def complete(
        self,
        execution_id: str,
        status: ToolExecutionStatus,
        result: str | None,
        error: str | None,
    ) -> None:
        """Mark tool execution as completed with result or error."""
        stmt = (
            update(ToolExecutionTable)
            .where(ToolExecutionTable.id == execution_id)
            .values(
                status=status.value,
                result=result,
                error=error,
                completed_at=datetime.utcnow(),
            )
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def get(self, run_id: str, tool_call_id: str) -> ToolExecution | None:
        """Get tool execution by run_id and tool_call_id."""
        stmt = select(ToolExecutionTable).where(
            ToolExecutionTable.run_id == run_id,
            ToolExecutionTable.tool_call_id == tool_call_id,
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if not row:
            return None

        return ToolExecution(
            id=row.id,
            run_id=row.run_id,
            tool_call_id=row.tool_call_id,
            tool_name=row.tool_name,
            arguments_hash=row.arguments_hash,
            status=ToolExecutionStatus(row.status),
            result=row.result,
            error=row.error,
            created_at=row.created_at,
            completed_at=row.completed_at,
        )

    async def list_by_run(self, run_id: str) -> list[ToolExecution]:
        """List all tool executions for a run, ordered by created_at."""
        stmt = (
            select(ToolExecutionTable)
            .where(ToolExecutionTable.run_id == run_id)
            .order_by(ToolExecutionTable.created_at)
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        return [
            ToolExecution(
                id=row.id,
                run_id=row.run_id,
                tool_call_id=row.tool_call_id,
                tool_name=row.tool_name,
                arguments_hash=row.arguments_hash,
                status=ToolExecutionStatus(row.status),
                result=row.result,
                error=row.error,
                created_at=row.created_at,
                completed_at=row.completed_at,
            )
            for row in rows
        ]
