"""Tests for durable tool execution repository with atomic claim semantics.

These tests verify:
1. Atomic claim via UNIQUE constraint
2. Independent transaction isolation
3. Commit before side effects
4. Concurrent execution safety
5. Identity conflict detection
6. Terminal state reuse
7. Non-terminal state rejection
8. Crash recovery scenarios
"""

import asyncio
import pytest
import tempfile
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock

from sqlalchemy import text

from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import ToolExecutionStatus
from codeharness.infrastructure.repositories.durable_tool_execution import (
    DurableToolExecutionRepository,
    ClaimResult,
)
from codeharness.infrastructure.repositories.run import RunRepository
from codeharness.infrastructure.repositories.session import SessionRepository
from codeharness.infrastructure.repositories.workspace import WorkspaceRepository
from codeharness.infrastructure.models import (
    Workspace,
    Session,
    Run,
    RunStatus,
    PermissionMode,
)


@pytest.fixture
async def test_database():
    """Create a temporary test database with shorter timeout for faster tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        db = Database(db_path)
        await db.initialize()

        # Override busy_timeout to 500ms for faster lock timeout in tests
        async with db.get_session() as session:
            await session.execute(text("PRAGMA busy_timeout=500"))
            await session.commit()

        yield db
        await db.close()


@pytest.fixture
async def setup_test_run(test_database):
    """Create workspace, session, and run for testing."""
    async with test_database.get_session() as session:
        # Create workspace
        workspace_repo = WorkspaceRepository(session)
        workspace = Workspace(
            id="ws_test",
            name="Test Workspace",
            root_path="/tmp/test",
            permission_mode=PermissionMode.READ_ONLY,
            created_at=datetime.utcnow(),
        )
        await workspace_repo.create(workspace)

        # Create session
        session_repo = SessionRepository(session)
        test_session = Session(
            id="sess_test",
            workspace_id="ws_test",
            agent_id="agent_test",
            thread_id="thread_test",
            title="Test Session",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await session_repo.create(test_session)

        # Create run
        run_repo = RunRepository(session)
        run = Run(
            id="run_test",
            session_id="sess_test",
            status=RunStatus.RUNNING,
            user_message="test",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await run_repo.create(run)

        await session.commit()

    return "run_test"


@pytest.mark.asyncio
async def test_atomic_claim_success(test_database, setup_test_run):
    """Test successful atomic claim of tool execution."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # First claim should succeed
    outcome = await repo.try_claim(
        run_id=run_id,
        tool_call_id="call_1",
        tool_name="read_file",
        arguments_hash="hash_1",
    )

    assert outcome.result == ClaimResult.CLAIMED
    assert outcome.execution is not None
    assert outcome.execution.status == ToolExecutionStatus.RUNNING
    assert outcome.execution.tool_name == "read_file"
    assert outcome.execution.arguments_hash == "hash_1"

    # Verify record is committed and visible in independent session
    async with test_database.get_session() as session:
        result = await session.execute(
            text("SELECT status, tool_name FROM tool_executions WHERE run_id = :run_id AND tool_call_id = :tool_call_id"),
            {"run_id": run_id, "tool_call_id": "call_1"},
        )
        row = result.fetchone()
        assert row is not None
        assert row[0] == "RUNNING"
        assert row[1] == "read_file"


@pytest.mark.asyncio
async def test_concurrent_claim_only_one_succeeds(test_database, setup_test_run):
    """Test that only one concurrent claim succeeds for same identity."""
    run_id = setup_test_run
    repo1 = DurableToolExecutionRepository(test_database)
    repo2 = DurableToolExecutionRepository(test_database)

    # Simulate concurrent claims
    results = await asyncio.gather(
        repo1.try_claim(run_id, "call_concurrent", "read_file", "hash_1"),
        repo2.try_claim(run_id, "call_concurrent", "read_file", "hash_1"),
        return_exceptions=True,
    )

    # One should succeed with CLAIMED, one should get STATE_UNKNOWN (found RUNNING)
    claimed_count = sum(1 for r in results if isinstance(r, Exception) is False and r.result == ClaimResult.CLAIMED)
    state_unknown_count = sum(1 for r in results if isinstance(r, Exception) is False and r.result == ClaimResult.STATE_UNKNOWN)

    assert claimed_count == 1, "Exactly one claim should succeed"
    assert state_unknown_count == 1, "Other claim should find RUNNING state"


@pytest.mark.asyncio
async def test_identity_reuse_terminal_success(test_database, setup_test_run):
    """Test reusing terminal SUCCEEDED state."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # First claim and complete
    outcome1 = await repo.try_claim(run_id, "call_2", "read_file", "hash_2")
    assert outcome1.result == ClaimResult.CLAIMED

    success = await repo.record_completion(
        execution_id=outcome1.execution.id,
        status=ToolExecutionStatus.SUCCEEDED,
        result='{"content": "test"}',
        error=None,
    )
    assert success is True

    # Second claim should reuse
    outcome2 = await repo.try_claim(run_id, "call_2", "read_file", "hash_2")
    assert outcome2.result == ClaimResult.REUSE_SUCCESS
    assert outcome2.execution.status == ToolExecutionStatus.SUCCEEDED
    assert outcome2.execution.result == '{"content": "test"}'


@pytest.mark.asyncio
async def test_identity_reuse_terminal_failure(test_database, setup_test_run):
    """Test reusing terminal FAILED state."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # First claim and fail
    outcome1 = await repo.try_claim(run_id, "call_3", "read_file", "hash_3")
    assert outcome1.result == ClaimResult.CLAIMED

    success = await repo.record_completion(
        execution_id=outcome1.execution.id,
        status=ToolExecutionStatus.FAILED,
        result=None,
        error="File not found",
    )
    assert success is True

    # Second claim should reuse failure
    outcome2 = await repo.try_claim(run_id, "call_3", "read_file", "hash_3")
    assert outcome2.result == ClaimResult.REUSE_FAILURE
    assert outcome2.execution.status == ToolExecutionStatus.FAILED
    assert outcome2.execution.error == "File not found"


@pytest.mark.asyncio
async def test_identity_conflict_different_tool_name(test_database, setup_test_run):
    """Test rejection when same identity used with different tool name."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # First claim
    outcome1 = await repo.try_claim(run_id, "call_4", "read_file", "hash_4")
    assert outcome1.result == ClaimResult.CLAIMED

    # Second claim with different tool name
    outcome2 = await repo.try_claim(run_id, "call_4", "write_file", "hash_4")
    assert outcome2.result == ClaimResult.IDENTITY_CONFLICT
    assert "different tools" in outcome2.error_message.lower()


@pytest.mark.asyncio
async def test_identity_conflict_different_arguments(test_database, setup_test_run):
    """Test rejection when same identity used with different arguments."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # First claim
    outcome1 = await repo.try_claim(run_id, "call_5", "read_file", "hash_5a")
    assert outcome1.result == ClaimResult.CLAIMED

    # Second claim with different arguments
    outcome2 = await repo.try_claim(run_id, "call_5", "read_file", "hash_5b")
    assert outcome2.result == ClaimResult.IDENTITY_CONFLICT
    assert "different arguments" in outcome2.error_message.lower()


@pytest.mark.asyncio
async def test_state_unknown_non_terminal_running(test_database, setup_test_run):
    """Test rejection when finding non-terminal RUNNING state."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # First claim (creates RUNNING)
    outcome1 = await repo.try_claim(run_id, "call_6", "read_file", "hash_6")
    assert outcome1.result == ClaimResult.CLAIMED

    # Second claim should find RUNNING and reject
    outcome2 = await repo.try_claim(run_id, "call_6", "read_file", "hash_6")
    assert outcome2.result == ClaimResult.STATE_UNKNOWN
    assert "non-terminal state" in outcome2.error_message.lower()


@pytest.mark.asyncio
async def test_missing_run_id_rejected(test_database, setup_test_run):
    """Test that missing run_id is rejected."""
    repo = DurableToolExecutionRepository(test_database)

    outcome = await repo.try_claim(
        run_id="",
        tool_call_id="call_7",
        tool_name="read_file",
        arguments_hash="hash_7",
    )

    assert outcome.result == ClaimResult.CLAIM_FAILED
    assert "run_id is required" in outcome.error_message.lower()


@pytest.mark.asyncio
async def test_nonexistent_run_rejected(test_database):
    """Test that non-existent run_id is rejected (foreign key violation)."""
    repo = DurableToolExecutionRepository(test_database)

    outcome = await repo.try_claim(
        run_id="run_nonexistent",
        tool_call_id="call_8",
        tool_name="read_file",
        arguments_hash="hash_8",
    )

    assert outcome.result == ClaimResult.CLAIM_FAILED
    assert "run may not exist" in outcome.error_message.lower() or "constraint violated" in outcome.error_message.lower()


@pytest.mark.asyncio
async def test_independent_sessions_isolation(test_database, setup_test_run):
    """Test that durable repo uses independent sessions with proper isolation.

    This test verifies:
    1. Uncommitted writes in outer session are not visible to independent sessions (read isolation)
    2. Durable repo can commit independently of outer session state
    3. SQLite single-writer constraint is respected (outer write blocks independent writes)
    """
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # Test 1: Durable repo commits are visible even when outer session has uncommitted reads
    async with test_database.get_session() as outer_session:
        # Outer session does a read (no write lock)
        from codeharness.infrastructure.tables import RunTable
        result = await outer_session.execute(
            text("SELECT id FROM runs WHERE id = :run_id"),
            {"run_id": run_id},
        )
        _ = result.fetchone()

        # Durable repo can write independently (no write lock conflict)
        outcome = await repo.try_claim(
            run_id=run_id,
            tool_call_id="call_independent",
            tool_name="read_file",
            arguments_hash="hash_independent",
        )

        # Should succeed - independent transaction can acquire write lock
        assert outcome.result == ClaimResult.CLAIMED

        # Outer session can be rolled back without affecting durable commit
        await outer_session.rollback()

    # Verify durable claim was committed independently
    async with test_database.get_session() as verify_session:
        result = await verify_session.execute(
            text("SELECT COUNT(*) FROM tool_executions WHERE tool_call_id = :call_id"),
            {"call_id": "call_independent"},
        )
        count = result.scalar()
        assert count == 1

    # Test 2: Uncommitted writes are not visible (fail closed on write conflicts)
    async with test_database.get_session() as outer_write_session:
        from codeharness.infrastructure.tables import ToolExecutionTable

        # Outer session writes but doesn't commit (holds write lock)
        uncommitted_exec = ToolExecutionTable(
            id="exec_uncommitted",
            run_id=run_id,
            tool_call_id="call_outer",
            tool_name="write_file",
            arguments_hash="hash_outer",
            status="PREPARED",
            created_at=datetime.utcnow(),
        )
        outer_write_session.add(uncommitted_exec)
        await outer_write_session.flush()  # Acquires write lock

        # Independent session should see the uncommitted write is NOT visible in reads
        async with test_database.get_session() as independent_read_session:
            result = await independent_read_session.execute(
                text("SELECT COUNT(*) FROM tool_executions WHERE tool_call_id = :call_id"),
                {"call_id": "call_outer"},
            )
            count = result.scalar()
            assert count == 0, "Uncommitted writes should not be visible"

        # SQLite single-writer: Independent write will block/timeout during outer write lock
        # This is expected behavior - we fail closed rather than allowing unsafe concurrent writes
        outcome = await repo.try_claim(
            run_id=run_id,
            tool_call_id="call_blocked",
            tool_name="read_file",
            arguments_hash="hash_blocked",
        )

        # Should fail because outer session holds write lock (SQLite single-writer constraint)
        # This is CORRECT behavior - we fail closed on lock conflicts
        assert outcome.result == ClaimResult.CLAIM_FAILED
        assert "database" in outcome.error_message.lower() or "claim" in outcome.error_message.lower()

        # Rollback outer session
        await outer_write_session.rollback()

    # After outer rollback, independent writes should work again
    outcome_after = await repo.try_claim(
        run_id=run_id,
        tool_call_id="call_after_rollback",
        tool_name="read_file",
        arguments_hash="hash_after",
    )
    assert outcome_after.result == ClaimResult.CLAIMED


@pytest.mark.asyncio
async def test_completion_commit_success(test_database, setup_test_run):
    """Test successful completion recording."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    outcome = await repo.try_claim(run_id, "call_9", "read_file", "hash_9")
    assert outcome.result == ClaimResult.CLAIMED

    success = await repo.record_completion(
        execution_id=outcome.execution.id,
        status=ToolExecutionStatus.SUCCEEDED,
        result='{"data": 123}',
        error=None,
    )

    assert success is True

    # Verify completion is persisted
    async with test_database.get_session() as session:
        result = await session.execute(
            text("SELECT status, result FROM tool_executions WHERE id = :id"),
            {"id": outcome.execution.id},
        )
        row = result.fetchone()
        assert row[0] == "SUCCEEDED"
        assert row[1] == '{"data": 123}'


@pytest.mark.asyncio
async def test_completion_nonexistent_execution(test_database, setup_test_run):
    """Test completion recording for nonexistent execution."""
    repo = DurableToolExecutionRepository(test_database)

    success = await repo.record_completion(
        execution_id="exec_nonexistent",
        status=ToolExecutionStatus.SUCCEEDED,
        result="test",
        error=None,
    )

    assert success is False


@pytest.mark.asyncio
async def test_two_independent_database_sessions(test_database, setup_test_run):
    """Test that two separate database sessions can safely interact."""
    run_id = setup_test_run

    # Create two independent repo instances
    repo1 = DurableToolExecutionRepository(test_database)
    repo2 = DurableToolExecutionRepository(test_database)

    # Repo1 claims and completes
    outcome1 = await repo1.try_claim(run_id, "call_10", "read_file", "hash_10")
    assert outcome1.result == ClaimResult.CLAIMED

    success1 = await repo1.record_completion(
        execution_id=outcome1.execution.id,
        status=ToolExecutionStatus.SUCCEEDED,
        result="result1",
        error=None,
    )
    assert success1 is True

    # Repo2 should see the completed execution
    outcome2 = await repo2.try_claim(run_id, "call_10", "read_file", "hash_10")
    assert outcome2.result == ClaimResult.REUSE_SUCCESS
    assert outcome2.execution.result == "result1"


@pytest.mark.asyncio
async def test_crash_simulation_running_state_preserved(test_database, setup_test_run):
    """Test that RUNNING state is preserved if completion fails (crash simulation)."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # Claim execution
    outcome = await repo.try_claim(run_id, "call_11", "read_file", "hash_11")
    assert outcome.result == ClaimResult.CLAIMED
    execution_id = outcome.execution.id

    # Simulate crash: don't call record_completion

    # Verify RUNNING state is preserved
    async with test_database.get_session() as session:
        result = await session.execute(
            text("SELECT status FROM tool_executions WHERE id = :id"),
            {"id": execution_id},
        )
        status = result.scalar()
        assert status == "RUNNING"

    # Another claim should find RUNNING and reject
    outcome2 = await repo.try_claim(run_id, "call_11", "read_file", "hash_11")
    assert outcome2.result == ClaimResult.STATE_UNKNOWN


@pytest.mark.asyncio
async def test_no_cross_identity_caching(test_database, setup_test_run):
    """Test that results are not cached across different identities (even with same hash)."""
    run_id = setup_test_run
    repo = DurableToolExecutionRepository(test_database)

    # Execute call_12 with hash_same
    outcome1 = await repo.try_claim(run_id, "call_12", "read_file", "hash_same")
    assert outcome1.result == ClaimResult.CLAIMED
    await repo.record_completion(
        outcome1.execution.id,
        ToolExecutionStatus.SUCCEEDED,
        "result_12",
        None,
    )

    # Execute call_13 with same hash but different call_id - should not reuse
    outcome2 = await repo.try_claim(run_id, "call_13", "read_file", "hash_same")
    assert outcome2.result == ClaimResult.CLAIMED  # New execution, not reuse
    assert outcome2.execution.id != outcome1.execution.id


@pytest.mark.asyncio
async def test_different_runs_different_identities(test_database, setup_test_run):
    """Test that same tool_call_id in different runs are different identities."""
    run_id1 = setup_test_run

    # Create second run
    async with test_database.get_session() as session:
        from codeharness.infrastructure.repositories.run import RunRepository
        run_repo = RunRepository(session)
        run2 = Run(
            id="run_test2",
            session_id="sess_test",
            status=RunStatus.RUNNING,
            user_message="test2",
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await run_repo.create(run2)
        await session.commit()

    repo = DurableToolExecutionRepository(test_database)

    # Claim in run1
    outcome1 = await repo.try_claim(run_id1, "call_shared", "read_file", "hash_shared")
    assert outcome1.result == ClaimResult.CLAIMED

    # Claim same tool_call_id in run2 - should succeed (different identity)
    outcome2 = await repo.try_claim("run_test2", "call_shared", "read_file", "hash_shared")
    assert outcome2.result == ClaimResult.CLAIMED
    assert outcome2.execution.id != outcome1.execution.id
