"""Persistence for long-term memories, extraction jobs and context snapshots."""
import json
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import (
    ContextSnapshot,
    Memory,
    MemoryJob,
    MemoryJobStatus,
    MemoryScope,
    MemorySettings,
    MemoryStatus,
    RunStatus,
)
from codeharness.infrastructure.tables import (
    ContextSnapshotTable,
    MemoryJobTable,
    MemorySettingsTable,
    MemoryTable,
    RunTable,
    SessionTable,
)

logger = logging.getLogger(__name__)


def _load_string_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []


def _memory_from_row(row: MemoryTable) -> Memory:
    return Memory(
        id=row.id,
        workspace_id=row.workspace_id,
        session_id=row.session_id,
        scope=MemoryScope(row.scope),
        scope_id=row.scope_id,
        type=row.type,
        content=row.content,
        source=row.source,
        source_run_id=row.source_run_id,
        evidence_refs=_load_string_list(row.evidence_refs),
        status=MemoryStatus(row.status),
        backend_id=row.backend_id,
        confidence=row.confidence,
        applicable_conditions=row.applicable_conditions,
        embedding_fingerprint=row.embedding_fingerprint,
        version=row.version,
        last_accessed_at=row.last_accessed_at,
        expires_at=row.expires_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _snapshot_from_row(row: ContextSnapshotTable) -> ContextSnapshot:
    return ContextSnapshot(
        id=row.id,
        session_id=row.session_id,
        run_id=row.run_id,
        summary=row.summary,
        snapshot_data=row.snapshot_data,
        source_message_count=row.source_message_count,
        first_kept_message_index=row.first_kept_message_index,
        previous_snapshot_id=row.previous_snapshot_id,
        tokens_before=row.tokens_before,
        tokens_after=row.tokens_after,
        model_id=row.model_id,
        schema_version=row.schema_version,
        created_at=row.created_at,
    )


def _job_from_row(row: MemoryJobTable) -> MemoryJob:
    return MemoryJob(
        id=row.id,
        workspace_id=row.workspace_id,
        session_id=row.session_id,
        run_id=row.run_id,
        status=MemoryJobStatus(row.status),
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        error=row.error,
        locked_at=row.locked_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class MemoryRepository:
    """SQLite-backed memory metadata. Vectors live exclusively in Mem0/Qdrant."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, memory: Memory) -> Memory:
        self._session.add(
            MemoryTable(
                id=memory.id,
                workspace_id=memory.workspace_id,
                session_id=memory.session_id,
                scope=memory.scope.value,
                scope_id=memory.scope_id,
                type=memory.type,
                content=memory.content,
                source=memory.source,
                source_run_id=memory.source_run_id,
                evidence_refs=json.dumps(memory.evidence_refs, ensure_ascii=False),
                status=memory.status.value,
                backend_id=memory.backend_id,
                confidence=memory.confidence,
                applicable_conditions=memory.applicable_conditions,
                embedding_fingerprint=memory.embedding_fingerprint,
                version=memory.version,
                last_accessed_at=memory.last_accessed_at,
                expires_at=memory.expires_at,
                embedding=None,
                created_at=memory.created_at,
                updated_at=memory.updated_at,
            )
        )
        await self._session.flush()
        return memory

    async def get(self, memory_id: str) -> Memory | None:
        row = await self._session.get(MemoryTable, memory_id)
        return _memory_from_row(row) if row else None

    async def get_by_source_content(
        self,
        source_run_id: str,
        content: str,
    ) -> Memory | None:
        row = await self._session.scalar(
            select(MemoryTable).where(
                MemoryTable.source_run_id == source_run_id,
                MemoryTable.content == content,
            )
        )
        return _memory_from_row(row) if row else None

    async def get_by_backend_id(self, backend_id: str) -> Memory | None:
        row = await self._session.scalar(
            select(MemoryTable).where(MemoryTable.backend_id == backend_id)
        )
        return _memory_from_row(row) if row else None

    async def find_equivalent(
        self,
        *,
        scope_id: str,
        content: str,
    ) -> Memory | None:
        """Find an existing candidate or verified record with identical content."""
        row = await self._session.scalar(
            select(MemoryTable)
            .where(
                MemoryTable.scope_id == scope_id,
                MemoryTable.content == content,
                MemoryTable.status.in_(
                    [
                        MemoryStatus.CANDIDATE.value,
                        MemoryStatus.VERIFIED.value,
                    ]
                ),
            )
            .order_by(
                (MemoryTable.status == MemoryStatus.VERIFIED.value).desc(),
                MemoryTable.updated_at.desc(),
            )
            .limit(1)
        )
        return _memory_from_row(row) if row else None

    async def list(
        self,
        workspace_id: str,
        *,
        scope: MemoryScope | None = None,
        status: MemoryStatus | None = None,
        session_id: str | None = None,
        user_scope_id: str | None = None,
        limit: int = 200,
    ) -> list[Memory]:
        statement = select(MemoryTable)
        if scope is not None:
            statement = statement.where(MemoryTable.scope == scope.value)
            if scope is MemoryScope.PROJECT:
                statement = statement.where(
                    MemoryTable.workspace_id == workspace_id
                )
            else:
                statement = statement.where(
                    MemoryTable.scope_id
                    == f"user:{user_scope_id or 'local'}"
                )
        else:
            statement = statement.where(
                or_(
                    MemoryTable.workspace_id == workspace_id,
                    MemoryTable.scope_id == f"user:{user_scope_id or 'local'}",
                )
            )
        if status is not None:
            statement = statement.where(MemoryTable.status == status.value)
        if session_id is not None:
            statement = statement.where(
                or_(
                    MemoryTable.session_id == session_id,
                    MemoryTable.session_id.is_(None),
                )
            )
        statement = statement.order_by(MemoryTable.updated_at.desc()).limit(limit)
        rows = (await self._session.scalars(statement)).all()
        return [_memory_from_row(row) for row in rows]

    async def update(
        self,
        memory_id: str,
        **values,
    ) -> Memory | None:
        normalized = dict(values)
        if "status" in normalized and isinstance(normalized["status"], MemoryStatus):
            normalized["status"] = normalized["status"].value
        if "scope" in normalized and isinstance(normalized["scope"], MemoryScope):
            normalized["scope"] = normalized["scope"].value
        if "evidence_refs" in normalized:
            normalized["evidence_refs"] = json.dumps(
                normalized["evidence_refs"],
                ensure_ascii=False,
            )
        if normalized:
            normalized["updated_at"] = datetime.utcnow()
            normalized["version"] = MemoryTable.version + 1
            result = await self._session.execute(
                update(MemoryTable)
                .where(MemoryTable.id == memory_id)
                .values(**normalized)
                .returning(MemoryTable.id)
            )
            if result.scalar_one_or_none() is None:
                return None
        return await self.get(memory_id)

    async def delete(self, memory_id: str) -> bool:
        result = await self._session.execute(
            delete(MemoryTable)
            .where(MemoryTable.id == memory_id)
            .returning(MemoryTable.id)
        )
        return result.scalar_one_or_none() is not None

    async def touch_accessed(self, memory_id: str, accessed_at: datetime) -> None:
        """Record retrieval without treating a read as a content edit."""
        await self._session.execute(
            update(MemoryTable)
            .where(MemoryTable.id == memory_id)
            .values(last_accessed_at=accessed_at)
        )

    async def reset_verified_for_embedding(
        self,
        embedding_fingerprint: str,
    ) -> int:
        """Return memories in older vector spaces to the approval queue."""
        result = await self._session.execute(
            update(MemoryTable)
            .where(
                MemoryTable.status == MemoryStatus.VERIFIED.value,
                or_(
                    MemoryTable.embedding_fingerprint.is_(None),
                    MemoryTable.embedding_fingerprint
                    != embedding_fingerprint,
                ),
            )
            .values(
                status=MemoryStatus.CANDIDATE.value,
                backend_id=None,
                embedding_fingerprint=None,
                updated_at=datetime.utcnow(),
                version=MemoryTable.version + 1,
            )
        )
        return result.rowcount

    async def metrics(
        self,
        *,
        workspace_id: str,
        user_scope_id: str,
    ) -> dict:
        """Return workspace-scoped usage and recovery aggregates."""
        memory_filter = or_(
            MemoryTable.workspace_id == workspace_id,
            MemoryTable.scope_id == f"user:{user_scope_id}",
        )
        memory_rows = (
            await self._session.execute(
                select(MemoryTable.status, func.count())
                .where(memory_filter)
                .group_by(MemoryTable.status)
            )
        ).all()
        memory_counts = dict(memory_rows)
        accessed = await self._session.scalar(
            select(func.count())
            .select_from(MemoryTable)
            .where(
                memory_filter,
                MemoryTable.status == MemoryStatus.VERIFIED.value,
                MemoryTable.last_accessed_at.is_not(None),
            )
        )

        snapshot_join = ContextSnapshotTable.session_id == SessionTable.id
        snapshots = (
            await self._session.execute(
                select(
                    func.count(ContextSnapshotTable.id),
                    func.coalesce(func.sum(ContextSnapshotTable.tokens_before), 0),
                    func.coalesce(func.sum(ContextSnapshotTable.tokens_after), 0),
                )
                .select_from(ContextSnapshotTable)
                .join(SessionTable, snapshot_join)
                .where(SessionTable.workspace_id == workspace_id)
            )
        ).one()

        job_join = MemoryJobTable.session_id == SessionTable.id
        job_rows = (
            await self._session.execute(
                select(MemoryJobTable.status, func.count())
                .select_from(MemoryJobTable)
                .join(SessionTable, job_join)
                .where(SessionTable.workspace_id == workspace_id)
                .group_by(MemoryJobTable.status)
            )
        ).all()
        job_counts = dict(job_rows)
        average_extraction_ms = await self._session.scalar(
            select(
                func.avg(
                    (
                        func.julianday(MemoryJobTable.updated_at)
                        - func.julianday(MemoryJobTable.created_at)
                    )
                    * 86400000.0
                )
            )
            .select_from(MemoryJobTable)
            .join(SessionTable, job_join)
            .where(
                SessionTable.workspace_id == workspace_id,
                MemoryJobTable.status.in_(
                    [
                        "completed",
                        "failed",
                    ]
                ),
            )
        )

        run_rows = (
            await self._session.execute(
                select(RunTable.status, func.count())
                .select_from(RunTable)
                .join(SessionTable, RunTable.session_id == SessionTable.id)
                .where(
                    SessionTable.workspace_id == workspace_id,
                    RunTable.status.in_(
                        [
                            RunStatus.COMPLETED.value,
                            RunStatus.FAILED.value,
                        ]
                    ),
                )
                .group_by(RunTable.status)
            )
        ).all()
        run_counts = dict(run_rows)
        terminal_runs = sum(run_counts.values())
        verified = int(memory_counts.get("verified", 0))
        return {
            "memories": {
                "candidate": int(memory_counts.get("candidate", 0)),
                "verified": verified,
                "deprecated": int(memory_counts.get("deprecated", 0)),
                "accessed": int(accessed or 0),
                "access_coverage": (
                    float(accessed or 0) / verified if verified else None
                ),
            },
            "context": {
                "snapshots": int(snapshots[0]),
                "tokens_before": int(snapshots[1] or 0),
                "tokens_after": int(snapshots[2] or 0),
                "tokens_saved": max(
                    0,
                    int(snapshots[1] or 0) - int(snapshots[2] or 0),
                ),
            },
            "extraction": {
                "pending": int(job_counts.get("pending", 0)),
                "processing": int(job_counts.get("processing", 0)),
                "completed": int(job_counts.get("completed", 0)),
                "failed": int(job_counts.get("failed", 0)),
                "average_latency_ms": (
                    float(average_extraction_ms)
                    if average_extraction_ms is not None
                    else None
                ),
            },
            "tasks": {
                "completed": int(run_counts.get(RunStatus.COMPLETED.value, 0)),
                "failed": int(run_counts.get(RunStatus.FAILED.value, 0)),
                "success_rate": (
                    int(run_counts.get(RunStatus.COMPLETED.value, 0))
                    / terminal_runs
                    if terminal_runs
                    else None
                ),
            },
        }


class MemorySettingsRepository:
    """Single-row database configuration for long-term memory."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self) -> MemorySettings:
        row = await self._session.get(MemorySettingsTable, "default")
        if row is None:
            now = datetime.utcnow()
            return MemorySettings(
                id="default",
                enabled=False,
                embedding_model_config_id=None,
                embedding_dimensions=None,
                extraction_model_config_id=None,
                user_scope_id="local",
                created_at=now,
                updated_at=now,
            )
        return MemorySettings(
            id=row.id,
            enabled=row.enabled,
            embedding_model_config_id=row.embedding_model_config_id,
            embedding_dimensions=row.embedding_dimensions,
            extraction_model_config_id=row.extraction_model_config_id,
            user_scope_id=row.user_scope_id,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def update(self, **values) -> MemorySettings:
        allowed = {
            "enabled",
            "embedding_model_config_id",
            "embedding_dimensions",
            "extraction_model_config_id",
            "user_scope_id",
        }
        normalized = {key: value for key, value in values.items() if key in allowed}
        now = datetime.utcnow()
        normalized["updated_at"] = now
        row = await self._session.get(MemorySettingsTable, "default")
        if row is None:
            row = MemorySettingsTable(
                id="default",
                enabled=False,
                embedding_model_config_id=None,
                embedding_dimensions=None,
                extraction_model_config_id=None,
                user_scope_id="local",
                created_at=now,
                updated_at=now,
            )
            self._session.add(row)
            await self._session.flush()
        await self._session.execute(
            update(MemorySettingsTable)
            .where(MemorySettingsTable.id == "default")
            .values(**normalized)
        )
        await self._session.flush()
        return await self.get()


class MemoryJobRepository:
    """Durable queue for extracting candidates after completed runs."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(
        self,
        *,
        workspace_id: str,
        session_id: str,
        run_id: str,
    ) -> MemoryJob:
        existing = await self._session.scalar(
            select(MemoryJobTable).where(MemoryJobTable.run_id == run_id)
        )
        if existing is not None:
            return _job_from_row(existing)
        now = datetime.utcnow()
        row = MemoryJobTable(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            session_id=session_id,
            run_id=run_id,
            status=MemoryJobStatus.PENDING.value,
            attempts=0,
            max_attempts=3,
            error=None,
            locked_at=None,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        await self._session.flush()
        return _job_from_row(row)

    async def enqueue_best_effort(
        self,
        *,
        workspace_id: str,
        session_id: str,
        run_id: str,
    ) -> MemoryJob | None:
        """Queue extraction without allowing queue failures to fail the run."""
        try:
            async with self._session.begin_nested():
                return await self.enqueue(
                    workspace_id=workspace_id,
                    session_id=session_id,
                    run_id=run_id,
                )
        except Exception:
            logger.exception(
                "Failed to enqueue memory extraction for run %s",
                run_id,
            )
            return None

    async def recover_stale(self, *, older_than_seconds: int = 300) -> int:
        cutoff = datetime.utcnow() - timedelta(seconds=older_than_seconds)
        failed = await self._session.execute(
            update(MemoryJobTable)
            .where(
                MemoryJobTable.status == MemoryJobStatus.PROCESSING.value,
                MemoryJobTable.locked_at < cutoff,
                MemoryJobTable.attempts >= MemoryJobTable.max_attempts,
            )
            .values(
                status=MemoryJobStatus.FAILED.value,
                locked_at=None,
                updated_at=datetime.utcnow(),
                error="Extraction interrupted after the final allowed attempt",
            )
        )
        recovered = await self._session.execute(
            update(MemoryJobTable)
            .where(
                MemoryJobTable.status == MemoryJobStatus.PROCESSING.value,
                MemoryJobTable.locked_at < cutoff,
                MemoryJobTable.attempts < MemoryJobTable.max_attempts,
            )
            .values(
                status=MemoryJobStatus.PENDING.value,
                locked_at=None,
                updated_at=datetime.utcnow(),
                error="Recovered an interrupted extraction job",
            )
        )
        return failed.rowcount + recovered.rowcount

    async def claim_next(self) -> MemoryJob | None:
        row = await self._session.scalar(
            select(MemoryJobTable)
            .where(
                MemoryJobTable.status == MemoryJobStatus.PENDING.value,
                MemoryJobTable.attempts < MemoryJobTable.max_attempts,
            )
            .order_by(MemoryJobTable.created_at)
            .limit(1)
        )
        if row is None:
            return None
        now = datetime.utcnow()
        result = await self._session.execute(
            update(MemoryJobTable)
            .where(
                MemoryJobTable.id == row.id,
                MemoryJobTable.status == MemoryJobStatus.PENDING.value,
            )
            .values(
                status=MemoryJobStatus.PROCESSING.value,
                attempts=MemoryJobTable.attempts + 1,
                locked_at=now,
                updated_at=now,
            )
            .returning(MemoryJobTable.id)
        )
        if result.scalar_one_or_none() is None:
            return None
        refreshed = await self._session.get(MemoryJobTable, row.id)
        return _job_from_row(refreshed) if refreshed else None

    async def complete(self, job_id: str) -> None:
        await self._session.execute(
            update(MemoryJobTable)
            .where(MemoryJobTable.id == job_id)
            .values(
                status=MemoryJobStatus.COMPLETED.value,
                locked_at=None,
                error=None,
                updated_at=datetime.utcnow(),
            )
        )

    async def fail(self, job_id: str, error: str) -> None:
        row = await self._session.get(MemoryJobTable, job_id)
        if row is None:
            return
        terminal = row.attempts >= row.max_attempts
        await self._session.execute(
            update(MemoryJobTable)
            .where(MemoryJobTable.id == job_id)
            .values(
                status=(
                    MemoryJobStatus.FAILED.value
                    if terminal
                    else MemoryJobStatus.PENDING.value
                ),
                locked_at=None,
                error=error[:4000],
                updated_at=datetime.utcnow(),
            )
        )

    async def get(self, job_id: str) -> MemoryJob | None:
        row = await self._session.get(MemoryJobTable, job_id)
        return _job_from_row(row) if row else None

    async def list_recent(
        self,
        *,
        workspace_id: str | None = None,
        limit: int = 50,
    ) -> list[MemoryJob]:
        statement = select(MemoryJobTable)
        if workspace_id is not None:
            statement = statement.where(
                MemoryJobTable.workspace_id == workspace_id
            )
        rows = (
            await self._session.scalars(
                statement.order_by(MemoryJobTable.updated_at.desc()).limit(limit)
            )
        ).all()
        return [_job_from_row(row) for row in rows]

    async def retry(self, job_id: str) -> MemoryJob | None:
        result = await self._session.execute(
            update(MemoryJobTable)
            .where(
                MemoryJobTable.id == job_id,
                MemoryJobTable.status == MemoryJobStatus.FAILED.value,
            )
            .values(
                status=MemoryJobStatus.PENDING.value,
                attempts=0,
                locked_at=None,
                error=None,
                updated_at=datetime.utcnow(),
            )
        )
        if result.rowcount != 1:
            return None
        return await self.get(job_id)


class ContextSnapshotRepository:
    """Persist compaction revisions and the latest context view."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def commit(self) -> None:
        """Durably commit a snapshot before the runtime switches context views."""
        await self._session.commit()

    async def save(
        self,
        *,
        session_id: str,
        run_id: str,
        snapshot_data: str,
        summary: str | None = None,
        source_message_count: int = 0,
        first_kept_message_index: int | None = None,
        tokens_before: int | None = None,
        tokens_after: int | None = None,
        model_id: str | None = None,
        schema_version: int = 1,
    ) -> ContextSnapshot:
        previous = await self.latest(session_id)
        existing = await self._session.scalar(
            select(ContextSnapshotTable).where(ContextSnapshotTable.run_id == run_id)
        )
        now = datetime.utcnow()
        previous_snapshot_id = (
            previous.id
            if previous is not None and previous.run_id != run_id
            else None
        )
        if existing is not None:
            if summary is not None:
                existing.summary = summary
            existing.snapshot_data = snapshot_data
            existing.source_message_count = source_message_count
            existing.first_kept_message_index = first_kept_message_index
            existing.previous_snapshot_id = previous_snapshot_id or existing.previous_snapshot_id
            existing.tokens_before = tokens_before
            existing.tokens_after = tokens_after
            existing.model_id = model_id
            existing.schema_version = schema_version
            existing.created_at = now
            await self._session.flush()
            return _snapshot_from_row(existing)

        row = ContextSnapshotTable(
            id=f"snapshot_{uuid.uuid4()}",
            session_id=session_id,
            run_id=run_id,
            summary=summary,
            snapshot_data=snapshot_data,
            source_message_count=source_message_count,
            first_kept_message_index=first_kept_message_index,
            previous_snapshot_id=previous_snapshot_id,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            model_id=model_id,
            schema_version=schema_version,
            created_at=now,
        )
        self._session.add(row)
        await self._session.flush()
        return _snapshot_from_row(row)

    async def latest(self, session_id: str) -> ContextSnapshot | None:
        row = await self._session.scalar(
            select(ContextSnapshotTable)
            .where(ContextSnapshotTable.session_id == session_id)
            .order_by(ContextSnapshotTable.created_at.desc())
            .limit(1)
        )
        return _snapshot_from_row(row) if row else None

    async def get(self, snapshot_id: str) -> ContextSnapshot | None:
        row = await self._session.get(ContextSnapshotTable, snapshot_id)
        return _snapshot_from_row(row) if row else None
