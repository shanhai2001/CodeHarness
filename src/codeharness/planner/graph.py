"""DAG validation and deterministic derived-state calculation."""
import graphlib
from collections.abc import Iterable
from typing import Any

from codeharness.planner.models import (
    PlanError,
    PlanProgress,
    PlanSnapshot,
    PlanTask,
    TaskStatus,
    TaskView,
)


def topological_order(tasks: Iterable[PlanTask]) -> list[PlanTask]:
    """Return tasks in dependency order or raise a typed cycle error."""
    items = list(tasks)
    by_id = {task.id: task for task in items}
    sorter: graphlib.TopologicalSorter[str] = graphlib.TopologicalSorter()
    for task in items:
        sorter.add(task.id, *task.depends_on)
    try:
        return [by_id[task_id] for task_id in sorter.static_order()]
    except graphlib.CycleError as error:
        cycle = list(error.args[1]) if len(error.args) > 1 else []
        rendered = " -> ".join(str(item) for item in cycle)
        raise PlanError(
            "PLAN_CYCLE",
            f"任务存在循环依赖：{rendered}" if rendered else "任务存在循环依赖",
        ) from error


def validate_plan(
    tasks: list[PlanTask],
    *,
    previous: list[PlanTask] | None = None,
    retired_ids: Iterable[str] = (),
) -> None:
    """Validate one complete candidate plan before replacing the current one."""
    by_id: dict[str, PlanTask] = {}
    for task in tasks:
        if task.id in by_id:
            raise PlanError("PLAN_DUPLICATE_ID", f"任务 ID 重复：{task.id}")
        by_id[task.id] = task

    retired = set(retired_ids)
    for task in tasks:
        if task.id in retired:
            raise PlanError(
                "PLAN_ID_REUSED",
                f"任务 ID {task.id} 已在重规划中删除，不能复用",
            )
        if len(set(task.depends_on)) != len(task.depends_on):
            raise PlanError(
                "PLAN_DUPLICATE_DEPENDENCY",
                f"任务 {task.id} 包含重复依赖",
            )
        for dependency in task.depends_on:
            if dependency == task.id:
                raise PlanError(
                    "PLAN_SELF_DEPENDENCY",
                    f"任务 {task.id} 不能依赖自身",
                )
            if dependency not in by_id:
                raise PlanError(
                    "PLAN_UNKNOWN_DEPENDENCY",
                    f"任务 {task.id} 依赖不存在的任务 {dependency}",
                )

    topological_order(tasks)

    if previous is not None:
        for old_task in previous:
            new_task = by_id.get(old_task.id)
            if new_task is None:
                if old_task.status is not TaskStatus.PENDING:
                    raise PlanError(
                        "PLAN_TASK_DELETE_CONFLICT",
                        f"任务 {old_task.id} 为 {old_task.status.value}，不能直接删除",
                    )
                continue
            if (
                old_task.status is TaskStatus.IN_PROGRESS
                and new_task.depends_on != old_task.depends_on
            ):
                raise PlanError(
                    "PLAN_TASK_IN_PROGRESS_CONFLICT",
                    f"任务 {old_task.id} 正在执行，必须先停止或协调执行方再修改依赖",
                )

    for task in tasks:
        if task.status not in {TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED}:
            continue
        incomplete = [
            dependency
            for dependency in task.depends_on
            if by_id[dependency].status is not TaskStatus.COMPLETED
        ]
        if incomplete:
            raise PlanError(
                "PLAN_INVALID_STATUS",
                f"任务 {task.id} 为 {task.status.value}，但依赖未完成："
                + ", ".join(incomplete),
            )

def evaluate_plan(tasks: list[PlanTask]) -> tuple[list[TaskView], list[str], list[str], list[str], PlanProgress]:
    """Compute ready/waiting/blocked tasks and their direct reasons."""
    ordered = topological_order(tasks)
    by_id = {task.id: task for task in tasks}
    derived: dict[str, str] = {}
    blocking: dict[str, list[str]] = {}
    waiting: dict[str, list[str]] = {}

    for task in ordered:
        if task.status is not TaskStatus.PENDING:
            derived[task.id] = task.status.value
            continue
        failed_dependencies = [
            dependency
            for dependency in task.depends_on
            if by_id[dependency].status in {TaskStatus.FAILED, TaskStatus.CANCELLED}
        ]
        blocked_dependencies = [
            dependency
            for dependency in task.depends_on
            if derived.get(dependency) == "blocked"
        ]
        if failed_dependencies or blocked_dependencies:
            derived[task.id] = "blocked"
            reasons: list[str] = []
            for dependency in task.depends_on:
                if by_id[dependency].status in {TaskStatus.FAILED, TaskStatus.CANCELLED}:
                    reasons.append(dependency)
                reasons.extend(blocking.get(dependency, []))
            blocking[task.id] = _unique(reasons)
            continue
        incomplete = [
            dependency
            for dependency in task.depends_on
            if by_id[dependency].status is not TaskStatus.COMPLETED
        ]
        waiting[task.id] = incomplete
        derived[task.id] = "ready" if not incomplete else "waiting"

    views = [
        TaskView(
            id=task.id,
            description=task.description,
            status=task.status,
            depends_on=list(task.depends_on),
            derived_status=derived.get(task.id, task.status.value),
            waiting_on=waiting.get(task.id, []),
            blocked_by=blocking.get(task.id, []),
        )
        for task in tasks
    ]
    ready = [task.id for task in tasks if derived.get(task.id) == "ready"]
    waiting_tasks = [task.id for task in tasks if derived.get(task.id) == "waiting"]
    blocked = [task.id for task in tasks if derived.get(task.id) == "blocked"]
    progress = PlanProgress(
        completed=sum(task.status is TaskStatus.COMPLETED for task in tasks),
        total=len(tasks),
        failed=sum(task.status is TaskStatus.FAILED for task in tasks),
        cancelled=sum(task.status is TaskStatus.CANCELLED for task in tasks),
    )
    return views, ready, waiting_tasks, blocked, progress


def snapshot_from_tasks(
    *,
    run_id: str,
    revision: int,
    tasks: list[PlanTask],
    explanation: str | None,
    retired_ids: list[str],
    updated_at: Any = None,
) -> PlanSnapshot:
    """Build the API/event representation for one persisted plan."""
    views, ready, waiting, blocked, progress = evaluate_plan(tasks)
    return PlanSnapshot(
        run_id=run_id,
        revision=revision,
        tasks=views,
        ready_tasks=ready,
        waiting_tasks=waiting,
        blocked_tasks=blocked,
        progress=progress,
        explanation=explanation,
        retired_task_ids=list(retired_ids),
        updated_at=updated_at,
    )


def _unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
