"""Compact planner instructions and plan context for model calls."""
from codeharness.planner.models import PlanSnapshot

PLANNER_CONTEXT_MARKER = "[CodeHarness plan]"


def planner_instructions() -> str:
    """Prompt rules injected only when the Planner is enabled."""
    return (
        f"{PLANNER_CONTEXT_MARKER}\n"
        "You may manage a task plan with update_plan. Use it for multi-step, "
        "cross-module, or parallel collaboration work; complete simple questions and "
        "single-point edits directly. Explore the repository before planning if useful.\n"
        "Plan rules:\n"
        "- Keep tasks concise, verifiable, and at real development granularity.\n"
        "- Declare only real prerequisite dependencies; never add edges just for ordering.\n"
        "- Update the plan when starting, completing, failing, or changing scope.\n"
        "- Never mark unverified work completed.\n"
        "- Prefer ready tasks. Check file and interface conflicts before parallel work.\n"
        "- Plans are dynamic; an outdated plan must not block solving the user's problem.\n"
        "- A successful subagent result is not a completed DAG task until its changes are "
        "integrated into the code version the dependent task will use.\n"
    )


def plan_context(snapshot: PlanSnapshot) -> str:
    """Render only the latest snapshot so repeated model calls do not accumulate plans."""
    lines = [
        planner_instructions().rstrip(),
        f"Current plan revision: {snapshot.revision}",
    ]
    for task in snapshot.tasks:
        dependencies = ", ".join(task.depends_on) if task.depends_on else "-"
        lines.append(
            f"- {task.id} [{task.status.value}; {task.derived_status}] "
            f"{task.description} (depends_on: {dependencies})"
        )
        if task.waiting_on:
            lines.append(f"  waiting_on: {', '.join(task.waiting_on)}")
        if task.blocked_by:
            lines.append(f"  blocked_by: {', '.join(task.blocked_by)}")
    lines.append(
        "ready_tasks: "
        + (", ".join(snapshot.ready_tasks) if snapshot.ready_tasks else "-")
    )
    return "\n".join(lines)
