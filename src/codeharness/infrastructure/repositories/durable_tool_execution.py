"""Durable tool execution repository with atomic claim semantics.

This repository provides persistent, crash-safe tool execution tracking using
independent database sessions/transactions to ensure:

1. Atomic claim: Only one concurrent execution can claim a (run_id, tool_call_id)
2. Commit before side effects: RUNNING record committed before tool execution
3. Independent transactions: Does not interfere with outer request/graph sessions
4. Crash safety: Uncommitted executions remain in RUNNING/PREPARED state
5. Replay safety: Rejects identity conflicts, reuses terminal states, rejects non-terminal

Design constraints:
- Uses Database instance to create independent sessions per operation
- Leverages UNIQUE(run_id, tool_call_id) constraint for atomic claim
- Never commits/rolls back caller's session
- Requires run_id to exist (foreign key enforced)
- No cross-identity caching by parameter hash
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import ToolExecution, ToolExecutionStatus
from codeharness.infrastructure.tables import ToolExecutionTable


class ClaimResult(str, Enum):
    """Result of claiming a tool execution."""

    CLAIMED = "claimed"  # Successfully claimed, proceed with execution
    REUSE_SUCCESS = "reuse_success"  # Found SUCCEEDED, reuse result
    REUSE_FAILURE = "reuse_failure"  # Found FAILED, reuse error
    STATE_UNKNOWN = "state_unknown"  # Found PREPARED/RUNNING/UNKNOWN, cannot retry
    IDENTITY_CONFLICT = "identity_conflict"  # Same (run_id, tool_call_id) but different name/args
    CLAIM_FAILED = "claim_failed"  # Database error during claim (do not execute)


@dataclass
class ClaimOutcome:
    """Outcome of attempting to claim a tool execution."""

    result: ClaimResult
    execution: ToolExecution | None = None
    error_message: str | None = None


class DurableToolExecutionRepositoryProtocol(Protocol):
    """Protocol for durable tool execution repository."""

    async def try_claim(
        self,
        run_id: str,
        tool_call_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> ClaimOutcome:
        """
        Attempt to atomically claim a tool execution.

        Returns ClaimOutcome indicating whether to proceed with execution.
        If CLAIMED, the RUNNING record is already committed.
        """
        ...

    async def record_completion(
        self,
        execution_id: str,
        status: ToolExecutionStatus,
        result: str | None,
        error: str | None,
    ) -> bool:
        """
        Record execution completion in independent transaction.

        Returns False if commit fails (execution remains in UNKNOWN state).
        """
        ...


class DurableToolExecutionRepository:
    """
    Durable tool execution repository using independent database sessions.

    This repository ensures that tool execution state is persisted independently
    of the outer request/graph transaction, providing crash-safe execution tracking.
    """

    def __init__(self, database: Database) -> None:
        """
        Initialize repository with database instance.

        Args:
            database: Database instance for creating independent sessions
        """
        self._database = database

    async def try_claim(
        self,
        run_id: str,
        tool_call_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> ClaimOutcome:
        """
        Attempt to atomically claim a tool execution.

        This method:
        1. Checks for existing execution with same (run_id, tool_call_id)
        2. If exists: validates identity consistency and returns appropriate reuse/reject
        3. If not exists: inserts RUNNING record and commits
        4. Uses UNIQUE constraint to ensure only one concurrent claim succeeds

        Args:
            run_id: Run ID (must exist in database, foreign key enforced)
            tool_call_id: Tool call ID (identity component)
            tool_name: Tool name (must match if identity exists)
            arguments_hash: Arguments hash (must match if identity exists)

        Returns:
            ClaimOutcome with result and execution data

        Safety guarantees:
        - CLAIMED: RUNNING record committed, safe to execute side effects
        - REUSE_*: Terminal state found, do not execute
        - STATE_UNKNOWN: Non-terminal state found, do not execute (may be in-flight)
        - IDENTITY_CONFLICT: Same identity but different tool/args, do not execute
        - CLAIM_FAILED: Database error, do not execute
        """
        # Validate run_id is provided
        if not run_id:
            return ClaimOutcome(
                result=ClaimResult.CLAIM_FAILED,
                error_message="run_id is required for durable execution",
            )

        # Create independent session for claim operation
        async with self._database.get_session() as session:
            try:
                # Check for existing execution
                existing = await self._get_execution(session, run_id, tool_call_id)

                if existing:
                    # Identity exists - validate consistency
                    return self._validate_and_reuse(existing, tool_name, arguments_hash)

                # No existing execution - attempt to claim by inserting RUNNING record
                execution_id = f"exec_{uuid.uuid4().hex}"
                new_execution = ToolExecution(
                    id=execution_id,
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    tool_name=tool_name,
                    arguments_hash=arguments_hash,
                    status=ToolExecutionStatus.RUNNING,
                    result=None,
                    error=None,
                    created_at=datetime.utcnow(),
                    completed_at=None,
                )

                # Insert and commit in this independent transaction
                tool_exec_table = ToolExecutionTable(
                    id=new_execution.id,
                    run_id=new_execution.run_id,
                    tool_call_id=new_execution.tool_call_id,
                    tool_name=new_execution.tool_name,
                    arguments_hash=new_execution.arguments_hash,
                    status=new_execution.status.value,
                    result=new_execution.result,
                    error=new_execution.error,
                    created_at=new_execution.created_at,
                    completed_at=new_execution.completed_at,
                )
                session.add(tool_exec_table)

                # Commit before returning - this makes the claim visible
                await session.commit()

                return ClaimOutcome(
                    result=ClaimResult.CLAIMED,
                    execution=new_execution,
                )

            except IntegrityError as e:
                # Unique constraint violation or foreign key violation
                await session.rollback()

                # Check if it's because another concurrent claim succeeded
                # or because run_id doesn't exist
                try:
                    existing = await self._get_execution(session, run_id, tool_call_id)
                    if existing:
                        # Another concurrent claim succeeded
                        return self._validate_and_reuse(existing, tool_name, arguments_hash)
                except Exception:
                    pass

                # Could be missing run_id or other integrity issue
                return ClaimOutcome(
                    result=ClaimResult.CLAIM_FAILED,
                    error_message=f"Failed to claim execution: {str(e)}. Run may not exist or database constraint violated.",
                )

            except Exception as e:
                # Any other database error - fail safe
                await session.rollback()
                return ClaimOutcome(
                    result=ClaimResult.CLAIM_FAILED,
                    error_message=f"Database error during claim: {str(e)}",
                )

    async def record_completion(
        self,
        execution_id: str,
        status: ToolExecutionStatus,
        result: str | None,
        error: str | None,
    ) -> bool:
        """
        Record execution completion in independent transaction.

        Args:
            execution_id: Execution ID to update
            status: Final status (SUCCEEDED or FAILED)
            result: Execution result (JSON string)
            error: Error message if failed

        Returns:
            True if commit succeeded, False if commit failed
        """
        # Create independent session for completion recording
        async with self._database.get_session() as session:
            try:
                # Find and update execution
                stmt = select(ToolExecutionTable).where(ToolExecutionTable.id == execution_id)
                db_result = await session.execute(stmt)
                tool_exec = db_result.scalar_one_or_none()

                if not tool_exec:
                    # Execution record not found - this shouldn't happen
                    return False

                # Update status and completion data
                tool_exec.status = status.value
                tool_exec.result = result
                tool_exec.error = error
                tool_exec.completed_at = datetime.utcnow()

                # Commit in independent transaction
                await session.commit()
                return True

            except Exception:
                # Commit failed - execution remains in RUNNING state (UNKNOWN)
                await session.rollback()
                return False

    async def _get_execution(
        self, session: AsyncSession, run_id: str, tool_call_id: str
    ) -> ToolExecution | None:
        """Get existing execution by identity."""
        stmt = select(ToolExecutionTable).where(
            ToolExecutionTable.run_id == run_id,
            ToolExecutionTable.tool_call_id == tool_call_id,
        )
        result = await session.execute(stmt)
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

    def _validate_and_reuse(
        self, existing: ToolExecution, tool_name: str, arguments_hash: str
    ) -> ClaimOutcome:
        """Validate identity consistency and determine reuse strategy."""
        # Check tool name consistency
        if existing.tool_name != tool_name:
            return ClaimOutcome(
                result=ClaimResult.IDENTITY_CONFLICT,
                execution=existing,
                error_message=f"Tool call identity conflict: same call_id used for different tools ('{existing.tool_name}' vs '{tool_name}')",
            )

        # Check arguments consistency
        if existing.arguments_hash != arguments_hash:
            return ClaimOutcome(
                result=ClaimResult.IDENTITY_CONFLICT,
                execution=existing,
                error_message=f"Tool call identity conflict: same call_id used with different arguments",
            )

        # Identity matches - check status for reuse
        if existing.status == ToolExecutionStatus.SUCCEEDED:
            return ClaimOutcome(
                result=ClaimResult.REUSE_SUCCESS,
                execution=existing,
            )

        if existing.status == ToolExecutionStatus.FAILED:
            return ClaimOutcome(
                result=ClaimResult.REUSE_FAILURE,
                execution=existing,
            )

        # Non-terminal state: PREPARED, RUNNING, or UNKNOWN
        return ClaimOutcome(
            result=ClaimResult.STATE_UNKNOWN,
            execution=existing,
            error_message=f"Tool call is in non-terminal state '{existing.status.value}'. Cannot determine if execution completed. This may indicate crash recovery or concurrent execution.",
        )
