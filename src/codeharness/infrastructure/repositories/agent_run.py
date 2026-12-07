"""Persistence for agent-run authorization and ordered stream events."""
import json
import uuid
from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.infrastructure.models import PermissionMode, RunStatus
from codeharness.infrastructure.tables import AgentRunTable, EventTable, RunTable


class AgentRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        run_id: str,
        mode: PermissionMode,
        model_id: str | None = None,
        reasoning_effort: str | None = None,
        omit_temperature: bool = False,
        provider_config_id: str | None = None,
        skill_ids: list[str] | None = None,
    ) -> None:
        if mode not in (PermissionMode.READ_ONLY, PermissionMode.WORKSPACE_WRITE):
            raise ValueError("Unsupported agent permission mode")
        self._session.add(
            AgentRunTable(
                run_id=run_id,
                permission_mode=mode.value,
                model_id=model_id,
                provider_config_id=provider_config_id,
                reasoning_effort=reasoning_effort,
                omit_temperature=omit_temperature,
                skill_ids=json.dumps(skill_ids or [], ensure_ascii=False),
            )
        )
        await self._session.flush()

    async def mode(self, run_id: str) -> PermissionMode | None:
        value = await self._session.scalar(select(AgentRunTable.permission_mode).where(AgentRunTable.run_id == run_id))
        return PermissionMode(value) if value else None

    async def model_settings(self, run_id: str) -> tuple[str | None, str | None, bool, str | None]:
        row = await self._session.get(AgentRunTable, run_id)
        return (
            row.model_id,
            row.reasoning_effort,
            row.omit_temperature,
            row.provider_config_id,
        ) if row else (None, None, False, None)

    async def skill_ids(self, run_id: str) -> list[str]:
        value = await self._session.scalar(
            select(AgentRunTable.skill_ids).where(AgentRunTable.run_id == run_id)
        )
        if not value:
            return []
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []

    async def has_active_model_configuration(self, model_config_ids: list[str]) -> bool:
        """Return whether an unfinished run uses one of the model configurations."""
        if not model_config_ids:
            return False
        active_statuses = [
            RunStatus.CREATED.value,
            RunStatus.RUNNING.value,
            RunStatus.WAITING_USER.value,
        ]
        run_id = await self._session.scalar(
            select(AgentRunTable.run_id)
            .join(RunTable, RunTable.id == AgentRunTable.run_id)
            .where(
                AgentRunTable.provider_config_id.in_(model_config_ids),
                RunTable.status.in_(active_statuses),
            )
            .limit(1)
        )
        return run_id is not None

    async def claim_new(self, run_id: str) -> bool:
        result = await self._session.execute(
            update(RunTable).where(RunTable.id == run_id, RunTable.status == RunStatus.CREATED.value)
            .values(status=RunStatus.RUNNING.value, updated_at=datetime.utcnow())
        )
        await self._session.commit()
        return result.rowcount == 1

    async def claim_answer(self, run_id: str, answer, tool_call_id: str) -> bool:
        result = await self._session.execute(
            update(RunTable).where(RunTable.id == run_id, RunTable.status == RunStatus.WAITING_USER.value)
            .values(status=RunStatus.RUNNING.value, updated_at=datetime.utcnow())
        )
        if result.rowcount == 1:
            saved = await self._session.execute(update(AgentRunTable).where(AgentRunTable.run_id == run_id)
                                                .values(resume_answer=json.dumps(answer, ensure_ascii=False),
                                                        resume_tool_call_id=tool_call_id))
            if saved.rowcount != 1:
                await self._session.rollback()
                return False
        await self._session.commit()
        return result.rowcount == 1

    async def saved_answer(self, run_id: str) -> tuple[str | None, object | None]:
        row = await self._session.get(AgentRunTable, run_id)
        if not row or row.resume_answer is None:
            return None, None
        return row.resume_tool_call_id, json.loads(row.resume_answer)

    async def append_events(self, run_id: str, events: list[tuple[str, dict]]) -> None:
        if not events:
            return
        # Serialize sequence allocation across independent workers and processes.
        await self._session.execute(text("BEGIN IMMEDIATE"))
        last = await self._session.scalar(select(func.max(EventTable.sequence)).where(EventTable.run_id == run_id))
        for sequence, (kind, data) in enumerate(events, start=(last or 0) + 1):
            self._session.add(EventTable(id=str(uuid.uuid4()), run_id=run_id, sequence=sequence,
                                         type=kind, data=json.dumps(data, ensure_ascii=False), created_at=datetime.utcnow()))
        await self._session.commit()

    async def events_after(self, run_id: str, sequence: int) -> list[dict]:
        rows = (await self._session.scalars(select(EventTable).where(EventTable.run_id == run_id, EventTable.sequence > sequence)
                                           .order_by(EventTable.sequence))).all()
        return [{"sequence": row.sequence, "type": row.type, "data": json.loads(row.data)} for row in rows]

    async def events_for_runs(self, run_ids: list[str]) -> dict[str, list[dict]]:
        """Return ordered execution events grouped by run ID."""
        if not run_ids:
            return {}
        rows = (
            await self._session.scalars(
                select(EventTable)
                .where(EventTable.run_id.in_(run_ids))
                .order_by(EventTable.run_id, EventTable.sequence)
            )
        ).all()
        grouped: dict[str, list[dict]] = {run_id: [] for run_id in run_ids}
        for row in rows:
            grouped[row.run_id].append(
                {
                    "sequence": row.sequence,
                    "type": row.type,
                    "data": json.loads(row.data),
                }
            )
        return grouped
