"""PlanManager revision, validation and event tests."""
import pytest

from codeharness.agent.events import EventBus, EventType
from codeharness.infrastructure.config import CodeHarnessConfig
from codeharness.planner.manager import PlanManager
from codeharness.planner.models import PlanError
from codeharness.planner.store import StoredPlan


class FakeStore:
    def __init__(self):
        self.records: dict[str, StoredPlan] = {}

    async def load(self, run_id):
        return self.records.get(run_id)

    async def save(
        self,
        run_id,
        *,
        tasks,
        retired_task_ids,
        explanation,
        expected_revision,
    ):
        current = self.records.get(run_id)
        actual = current.revision if current else 0
        if actual != expected_revision:
            raise PlanError("PLAN_REVISION_CONFLICT", "stale revision")
        from datetime import datetime

        record = StoredPlan(
            run_id=run_id,
            revision=actual + 1,
            tasks=tasks,
            retired_task_ids=retired_task_ids,
            explanation=explanation,
            updated_at=datetime.utcnow(),
        )
        self.records[run_id] = record
        return record


def test_planner_feature_gate_reads_environment(monkeypatch):
    monkeypatch.setenv("CODEHARNESS_PLANNER__ENABLED", "false")
    assert CodeHarnessConfig().planner.enabled is False
    monkeypatch.setenv("CODEHARNESS_PLANNER__ENABLED", "true")
    assert CodeHarnessConfig().planner.enabled is True


@pytest.mark.asyncio
async def test_manager_creates_and_replans_with_events():
    store = FakeStore()
    bus = EventBus()
    events = []
    bus.subscribe(EventType.PLAN_UPDATED, events.append)
    manager = PlanManager(store, event_bus=bus)

    first = await manager.update(
        "run-1",
        [
            {"id": "T1", "description": "analyze", "status": "in_progress"},
            {"id": "T2", "description": "implement", "depends_on": ["T1"]},
        ],
        "start",
    )
    assert first.revision == 1
    assert first.ready_tasks == []
    assert first.waiting_tasks == ["T2"]
    assert events[-1].data["plan"]["revision"] == 1

    second = await manager.update(
        "run-1",
        [
            {"id": "T1", "description": "analyze", "status": "completed"},
            {"id": "T2", "description": "implement", "status": "in_progress", "depends_on": ["T1"]},
            {"id": "T3", "description": "test", "depends_on": ["T2"]},
        ],
        "implementing",
    )
    assert second.revision == 2
    assert second.progress.completed == 1
    assert second.tasks[1].derived_status == "in_progress"
    assert events[-1].data["revision"] == 2


@pytest.mark.asyncio
async def test_invalid_update_does_not_replace_current_plan():
    store = FakeStore()
    manager = PlanManager(store)
    await manager.update(
        "run-1",
        [
            {"id": "T1", "description": "one"},
            {"id": "T2", "description": "two", "depends_on": ["T1"]},
        ],
    )
    with pytest.raises(PlanError) as error:
        await manager.update(
            "run-1",
            [
                {"id": "T1", "description": "one", "depends_on": ["T2"]},
                {"id": "T2", "description": "two", "depends_on": ["T1"]},
            ],
        )
    assert error.value.code == "PLAN_CYCLE"
    current = await manager.get("run-1")
    assert current.revision == 1
    assert [task.id for task in current.tasks] == ["T1", "T2"]


@pytest.mark.asyncio
async def test_manager_retires_deleted_pending_ids():
    store = FakeStore()
    manager = PlanManager(store)
    await manager.update(
        "run-1",
        [{"id": "T1", "description": "one"}, {"id": "T2", "description": "two"}],
    )
    updated = await manager.update(
        "run-1",
        [{"id": "T1", "description": "one", "status": "completed"}],
    )
    assert updated.retired_task_ids == ["T2"]
    with pytest.raises(PlanError) as error:
        await manager.update(
            "run-1",
            [
                {"id": "T1", "description": "one", "status": "completed"},
                {"id": "T2", "description": "reused"},
            ],
        )
    assert error.value.code == "PLAN_ID_REUSED"


@pytest.mark.asyncio
async def test_manager_rejects_invalid_status_with_typed_error():
    manager = PlanManager(FakeStore())
    with pytest.raises(PlanError) as error:
        await manager.update(
            "run-1",
            [{"id": "T1", "description": "one", "status": "done"}],
        )
    assert error.value.code == "PLAN_INVALID_STATUS"


@pytest.mark.asyncio
async def test_revision_conflict_is_reported_not_overwritten():
    store = FakeStore()
    store.records["run-1"] = StoredPlan(
        run_id="run-1",
        revision=3,
        tasks=[{"id": "T1", "description": "one", "status": "pending", "depends_on": []}],
    )
    async def stale_save():
        return await store.save(
            "run-1",
            tasks=[],
            retired_task_ids=[],
            explanation=None,
            expected_revision=2,
        )

    with pytest.raises(PlanError) as error:
        await stale_save()
    assert error.value.code == "PLAN_REVISION_CONFLICT"
