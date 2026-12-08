"""Plan validation, revisioning, persistence and event publication."""
import asyncio
import json
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, text

from codeharness.agent.events import Event, EventType
from codeharness.infrastructure.tables import RunPlanTable
from codeharness.planner.graph import snapshot_from_tasks, validate_plan
from codeharness.planner.models import PlanError, PlanSnapshot, PlanTask
from codeharness.planner.store import PlanStore, StoredPlan


def _task_models(stored: StoredPlan | None) -> list[PlanTask]:
    if stored is None:
        return []
    tasks: list[PlanTask] = []
    for item in stored.tasks:
        try:
            tasks.append(PlanTask.model_validate(item))
        except ValidationError as error:
            raise PlanError(
                "PLAN_STORAGE_INVALID",
                f"已保存的计划无法读取：{error.errors()[0].get('msg', 'invalid task')}",
            ) from error
    return tasks


def snapshot_from_stored(stored: StoredPlan) -> PlanSnapshot:
    """Convert one stored record into the API/event representation."""
    return snapshot_from_tasks(
        run_id=stored.run_id,
        revision=stored.revision,
        tasks=_task_models(stored),
        explanation=stored.explanation,
        retired_ids=stored.retired_task_ids,
        updated_at=stored.updated_at,
    )


class PlanManager:
    """Maintain the latest plan for one run; does not execute tasks or call models."""

    def __init__(
        self,
        store: PlanStore,
        *,
        event_bus: Any | None = None,
    ) -> None:
        self.store = store
        self.event_bus = event_bus
        self._lock = asyncio.Lock()

    async def get(self, run_id: str) -> PlanSnapshot | None:
        """Return the current derived snapshot without changing it."""
        stored = await self.store.load(run_id)
        return self._snapshot(stored)

    async def update(
        self,
        run_id: str,
        raw_tasks: list[dict[str, Any]],
        explanation: str | None = None,
    ) -> PlanSnapshot:
        """Validate and atomically replace the plan for one run."""
        if not run_id:
            raise PlanError("PLAN_RUN_REQUIRED", "计划更新缺少 run_id")
        try:
            tasks = [PlanTask.model_validate(item) for item in raw_tasks]
        except ValidationError as error:
            location = ".".join(str(item) for item in error.errors()[0].get("loc", ()))
            message = error.errors()[0].get("msg", "invalid plan")
            code = (
                "PLAN_INVALID_STATUS"
                if "status" in location
                else "PLAN_INVALID_TASK"
            )
            raise PlanError(code, f"计划参数无效（{location}）：{message}") from error

        async with self._lock:
            stored = await self.store.load(run_id)
            previous = _task_models(stored)
            retired = list(stored.retired_task_ids if stored is not None else [])
            validate_plan(tasks, previous=previous, retired_ids=retired)

            new_ids = {task.id for task in tasks}
            removed_pending = [
                task.id
                for task in previous
                if task.id not in new_ids and task.status.value == "pending"
            ]
            retired_ids = _unique([*retired, *removed_pending])
            saved = await self.store.save(
                run_id,
                tasks=[task.model_dump(mode="json") for task in tasks],
                retired_task_ids=retired_ids,
                explanation=explanation,
                expected_revision=stored.revision if stored is not None else 0,
            )
            snapshot = self._snapshot(saved)
            if self.event_bus is not None and snapshot is not None:
                self.event_bus.publish(
                    Event(
                        type=EventType.PLAN_UPDATED,
                        timestamp=datetime.utcnow(),
                        data={
                            "run_id": run_id,
                            "revision": snapshot.revision,
                            "explanation": explanation,
                            "plan": snapshot.as_event_payload(),
                        },
                    )
                )
            if snapshot is None:
                raise PlanError("PLAN_STORAGE_INVALID", "计划保存后无法读取")
            return snapshot

    def _snapshot(self, stored: StoredPlan | None) -> PlanSnapshot | None:
        if stored is None:
            return None
        return snapshot_from_stored(stored)


class DatabasePlanStore:
    """SQLite-backed latest-plan store using the application database."""

    def __init__(self, database: Any) -> None:
        self.database = database

    async def load(self, run_id: str) -> StoredPlan | None:
        async with self.database.get_session() as session:
            row = await session.get(RunPlanTable, run_id)
            return _stored_from_row(row)

    async def save(
        self,
        run_id: str,
        *,
        tasks: list[dict[str, Any]],
        retired_task_ids: list[str],
        explanation: str | None,
        expected_revision: int,
    ) -> StoredPlan:
        async with self.database.get_session() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            row = await session.get(RunPlanTable, run_id)
            now = datetime.utcnow()
            payload = json.dumps(tasks, ensure_ascii=False)
            retired = json.dumps(retired_task_ids, ensure_ascii=False)
            if row is None:
                if expected_revision != 0:
                    await session.rollback()
                    raise PlanError(
                        "PLAN_REVISION_CONFLICT",
                        "计划已被其他更新修改，请读取最新计划后重试",
                    )
                row = RunPlanTable(
                    run_id=run_id,
                    revision=1,
                    plan_data=payload,
                    retired_task_ids=retired,
                    explanation=explanation,
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
            else:
                if row.revision != expected_revision:
                    await session.rollback()
                    raise PlanError(
                        "PLAN_REVISION_CONFLICT",
                        "计划已被其他更新修改，请读取最新计划后重试",
                    )
                row.revision += 1
                row.plan_data = payload
                row.retired_task_ids = retired
                row.explanation = explanation
                row.updated_at = now
            await session.commit()
            return StoredPlan(
                run_id=run_id,
                revision=row.revision,
                tasks=tasks,
                retired_task_ids=retired_task_ids,
                explanation=explanation,
                updated_at=now,
            )

    async def load_many(self, run_ids: list[str]) -> dict[str, StoredPlan]:
        """Load latest plans for history rendering without one query per run."""
        if not run_ids:
            return {}
        async with self.database.get_session() as session:
            rows = (
                await session.scalars(
                    select(RunPlanTable).where(RunPlanTable.run_id.in_(run_ids))
                )
            ).all()
        result = {}
        for row in rows:
            stored = _stored_from_row(row)
            if stored is not None:
                result[stored.run_id] = stored
        return result


def _stored_from_row(row: RunPlanTable | None) -> StoredPlan | None:
    if row is None:
        return None
    try:
        tasks = json.loads(row.plan_data)
        retired = json.loads(row.retired_task_ids or "[]")
    except (TypeError, json.JSONDecodeError) as error:
        raise PlanError("PLAN_STORAGE_INVALID", "已保存的计划数据损坏") from error
    if not isinstance(tasks, list) or not isinstance(retired, list):
        raise PlanError("PLAN_STORAGE_INVALID", "已保存的计划数据格式无效")
    return StoredPlan(
        run_id=row.run_id,
        revision=row.revision,
        tasks=tasks,
        retired_task_ids=[item for item in retired if isinstance(item, str)],
        explanation=row.explanation,
        updated_at=row.updated_at,
    )


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
