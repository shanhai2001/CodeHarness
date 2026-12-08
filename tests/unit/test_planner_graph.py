"""DAG validation and derived-state tests for the Planner."""
import pytest

from codeharness.planner.graph import evaluate_plan, topological_order, validate_plan
from codeharness.planner.models import PlanError, PlanTask, TaskStatus


def task(
    task_id: str,
    status: str = "pending",
    depends_on: list[str] | None = None,
) -> PlanTask:
    return PlanTask(
        id=task_id,
        description=f"task {task_id}",
        status=status,
        depends_on=depends_on or [],
    )


def test_empty_plan_is_valid():
    validate_plan([])
    views, ready, waiting, blocked, progress = evaluate_plan([])
    assert views == []
    assert ready == waiting == blocked == []
    assert progress.total == 0


def test_chain_and_diamond_derived_state():
    chain = [task("T1"), task("T2", depends_on=["T1"]), task("T3", depends_on=["T2"])]
    validate_plan(chain)
    _, ready, waiting, blocked, _ = evaluate_plan(chain)
    assert ready == ["T1"]
    assert waiting == ["T2", "T3"]
    assert blocked == []

    diamond = [
        task("T1"),
        task("T2", depends_on=["T1"]),
        task("T3", depends_on=["T1"]),
        task("T4", depends_on=["T2", "T3"]),
    ]
    validate_plan(diamond)
    activated = [diamond[0].model_copy(update={"status": TaskStatus.COMPLETED}), *diamond[1:]]
    _, ready, waiting, blocked, _ = evaluate_plan(activated)
    assert ready == ["T2", "T3"]
    assert waiting == ["T4"]
    assert blocked == []


def test_partial_dependencies_keep_successor_waiting():
    tasks = [
        task("T1", "completed"),
        task("T2"),
        task("T3", depends_on=["T1", "T2"]),
    ]
    _, ready, waiting, blocked, _ = evaluate_plan(tasks)
    assert ready == ["T2"]
    assert waiting == ["T3"]
    assert blocked == []


def test_failed_and_cancelled_predecessors_block_transitively():
    tasks = [
        task("T1", "failed"),
        task("T2", depends_on=["T1"]),
        task("T3", depends_on=["T2"]),
        task("C1", "cancelled"),
        task("C2", depends_on=["C1"]),
    ]
    validate_plan(tasks)
    views, _, _, blocked, progress = evaluate_plan(tasks)
    assert blocked == ["T2", "T3", "C2"]
    by_id = {view.id: view for view in views}
    assert by_id["T2"].blocked_by == ["T1"]
    assert by_id["T3"].blocked_by == ["T1"]
    assert progress.failed == 1
    assert progress.cancelled == 1


def test_retry_and_completion_unlock_successors():
    tasks = [
        task("T1", "failed"),
        task("T2", depends_on=["T1"]),
    ]
    assert evaluate_plan(tasks)[3] == ["T2"]

    retried = [
        task("T1", "completed"),
        task("T2", depends_on=["T1"]),
    ]
    _, ready, waiting, blocked, _ = evaluate_plan(retried)
    assert ready == ["T2"]
    assert waiting == []
    assert blocked == []


@pytest.mark.parametrize(
    ("tasks", "code"),
    [
        ([task("T1", depends_on=["T1"])], "PLAN_SELF_DEPENDENCY"),
        ([task("T1"), task("T1")], "PLAN_DUPLICATE_ID"),
        ([task("T1", depends_on=["missing"])], "PLAN_UNKNOWN_DEPENDENCY"),
        (
            [task("T1"), task("T2", depends_on=["T1", "T1"])],
            "PLAN_DUPLICATE_DEPENDENCY",
        ),
        (
            [task("T1", depends_on=["T2"]), task("T2", depends_on=["T1"])],
            "PLAN_CYCLE",
        ),
    ],
)
def test_invalid_graphs_are_rejected(tasks, code):
    with pytest.raises(PlanError) as error:
        validate_plan(tasks)
    assert error.value.code == code


def test_cycle_error_names_involved_tasks():
    with pytest.raises(PlanError, match="T1.*T2"):
        validate_plan([task("T1", depends_on=["T2"]), task("T2", depends_on=["T1"])])


def test_completed_or_running_task_requires_completed_dependencies():
    with pytest.raises(PlanError) as error:
        validate_plan([task("T1"), task("T2", "completed", ["T1"])])
    assert error.value.code == "PLAN_INVALID_STATUS"

    with pytest.raises(PlanError) as error:
        validate_plan([task("T1", "failed"), task("T2", "in_progress", ["T1"])])
    assert error.value.code == "PLAN_INVALID_STATUS"


def test_topological_order_is_stable_for_dependencies():
    tasks = [task("T3", depends_on=["T1", "T2"]), task("T1"), task("T2")]
    ordered = [item.id for item in topological_order(tasks)]
    assert ordered.index("T1") < ordered.index("T3")
    assert ordered.index("T2") < ordered.index("T3")


def test_removing_pending_task_is_allowed_and_retires_id():
    previous = [task("T1"), task("T2")]
    validate_plan([task("T1")], previous=previous, retired_ids=[])
    with pytest.raises(PlanError) as error:
        validate_plan(
            [task("T1"), task("T2")],
            previous=[task("T1")],
            retired_ids=["T2"],
        )
    assert error.value.code == "PLAN_ID_REUSED"


def test_non_pending_task_cannot_be_deleted():
    for status in ("in_progress", "completed", "failed", "cancelled"):
        with pytest.raises(PlanError) as error:
            validate_plan([], previous=[task("T1", status)])
        assert error.value.code == "PLAN_TASK_DELETE_CONFLICT"


def test_pending_task_with_new_dependent_cannot_be_deleted():
    with pytest.raises(PlanError) as error:
        validate_plan(
            [task("T2", depends_on=["T1"])],
            previous=[task("T1"), task("T2")],
            retired_ids=[],
        )
    assert error.value.code == "PLAN_UNKNOWN_DEPENDENCY"


def test_running_task_dependencies_are_immutable_until_coordinated():
    with pytest.raises(PlanError) as error:
        validate_plan(
            [task("T1"), task("T2", "in_progress", ["T1", "T3"]), task("T3", "completed")],
            previous=[
                task("T1"),
                task("T2", "in_progress", ["T1"]),
                task("T3", "completed"),
            ],
        )
    assert error.value.code == "PLAN_TASK_IN_PROGRESS_CONFLICT"

    validate_plan(
        [task("T1"), task("T2", "pending", ["T1"])],
        previous=[task("T1"), task("T2", "in_progress", ["T1"])],
    )


def test_completed_task_can_be_reopened_only_when_consistent():
    previous = [task("T1", "completed")]
    validate_plan([task("T1", "pending")], previous=previous)
    with pytest.raises(PlanError) as error:
        validate_plan(
            [task("T1", "completed", ["T2"]), task("T2")],
            previous=[task("T1", "completed"), task("T2")],
        )
    assert error.value.code == "PLAN_INVALID_STATUS"
