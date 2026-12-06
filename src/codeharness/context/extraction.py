"""Durable, non-blocking extraction of completed run memories."""
import asyncio
import logging
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.context.mem0_adapter import MemoryBackendError
from codeharness.context.memory import SensitiveMemoryError
from codeharness.context.runtime import MemoryConfigurationError, build_memory_runtime
from codeharness.infrastructure.models import (
    MemoryJob,
    MemoryScope,
    RunStatus,
)
from codeharness.infrastructure.repositories import (
    MemoryJobRepository,
    RunRepository,
    SessionRepository,
)

logger = logging.getLogger(__name__)


class MemoryExtractionService:
    """Process one claimed job in a durable, idempotent transaction."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        data_dir: Path,
    ) -> None:
        self.session = session
        self.data_dir = data_dir
        self.jobs = MemoryJobRepository(session)

    async def process(self, job: MemoryJob) -> int:
        run = await RunRepository(self.session).get(job.run_id)
        if run is None:
            raise ValueError("Completed run no longer exists")
        if run.status is not RunStatus.COMPLETED:
            raise ValueError("Only completed runs can produce memories")
        if not run.user_message and not run.result:
            return 0
        session = await SessionRepository(self.session).get(run.session_id)
        if session is None or session.workspace_id != job.workspace_id:
            raise ValueError("Run workspace does not match extraction job")

        runtime = await build_memory_runtime(
            self.session,
            self.data_dir,
            require_enabled=True,
        )
        if runtime.backend is None:
            raise MemoryConfigurationError("Memory backend is unavailable")
        staging_scope = f"extraction:{job.id}"
        messages: list[dict[str, str]] = []
        if run.user_message:
            messages.append({"role": "user", "content": run.user_message[:50000]})
        if run.result:
            messages.append({"role": "assistant", "content": run.result[:50000]})
        extracted = await runtime.backend.extract_candidates(
            scope_key=staging_scope,
            messages=messages,
            metadata={
                "status": "candidate",
                "source_run_id": job.run_id,
                "source_session_id": job.session_id,
                "workspace_id": job.workspace_id,
            },
        )
        created = 0
        for item in extracted:
            try:
                await runtime.service.add_candidate(
                    workspace_id=job.workspace_id,
                    content=item.content,
                    scope=MemoryScope.PROJECT,
                    source="automatic_extraction",
                    source_run_id=job.run_id,
                    session_id=job.session_id,
                    evidence_refs=[f"run:{job.run_id}", f"backend:{item.backend_id}"],
                )
                created += 1
            except (SensitiveMemoryError, ValueError):
                # One unsafe extracted sentence must not discard the rest of the
                # candidates for the completed run.
                continue
        for item in extracted:
            await runtime.backend.delete(backend_id=item.backend_id)
        return created


class MemoryExtractionWorker:
    """Poll completed-run jobs with one owner per application process."""

    def __init__(
        self,
        *,
        session_factory,
        data_dir: Path,
        poll_interval: float = 2.0,
    ) -> None:
        self.session_factory = session_factory
        self.data_dir = data_dir
        self.poll_interval = poll_interval
        self._stop = asyncio.Event()

    async def run_once(self) -> bool:
        async with self.session_factory() as session:
            jobs = MemoryJobRepository(session)
            await jobs.recover_stale()
            await session.commit()
            job = await jobs.claim_next()
            await session.commit()
            if job is None:
                return False
            try:
                await MemoryExtractionService(
                    session,
                    data_dir=self.data_dir,
                ).process(job)
                await jobs.complete(job.id)
                await session.commit()
            except Exception as error:
                await session.rollback()
                error_text = (
                    str(error)
                    if isinstance(
                        error,
                        (MemoryConfigurationError, MemoryBackendError, ValueError),
                    )
                    else f"{type(error).__name__}: {error}"
                )
                await jobs.fail(job.id, error_text)
                await session.commit()
                logger.warning("Memory extraction job %s failed: %s", job.id, error_text)
            return True

    async def run(self) -> None:
        while not self._stop.is_set():
            try:
                processed = await self.run_once()
            except Exception:
                logger.exception("Memory extraction worker iteration failed")
                processed = False
            if processed:
                continue
            try:
                await asyncio.wait_for(
                    self._stop.wait(),
                    timeout=self.poll_interval,
                )
            except TimeoutError:
                pass

    def stop(self) -> None:
        self._stop.set()
