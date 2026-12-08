"""Model-facing update_plan tool."""
from typing import Any

from codeharness.planner.manager import PlanManager
from codeharness.planner.models import PlanError
from codeharness.workspace.tools import ToolResult


class UpdatePlanTool:
    """Create, update, or replan the current run's DAG."""

    name = "update_plan"
    description = (
        "Create or replace the task plan for the current run. Use it for multi-step "
        "or cross-module work when dependencies matter. Send the complete plan snapshot. "
        "Do not mark unverified work completed, and do not invent dependency edges only "
        "to force an ordering. For simple tasks, continue directly without a plan."
    )
    parameters = {
        "type": "object",
        "properties": {
            "explanation": {
                "type": "string",
                "maxLength": 2000,
                "description": "Optional short note explaining this plan change.",
            },
            "plan": {
                "type": "array",
                "maxItems": 100,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 64,
                        },
                        "description": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 2000,
                        },
                        "status": {
                            "type": "string",
                            "enum": [
                                "pending",
                                "in_progress",
                                "completed",
                                "failed",
                                "cancelled",
                            ],
                            "default": "pending",
                        },
                        "depends_on": {
                            "type": "array",
                            "maxItems": 50,
                            "items": {"type": "string", "minLength": 1, "maxLength": 64},
                            "default": [],
                        },
                    },
                    "required": ["id", "description"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["plan"],
        "additionalProperties": False,
    }

    def __init__(self, manager: PlanManager) -> None:
        self.manager = manager

    async def execute(
        self,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        run_id = context.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            return ToolResult(
                status="error",
                error="PLAN_RUN_REQUIRED: 计划更新缺少当前运行标识",
            )
        try:
            snapshot = await self.manager.update(
                run_id,
                arguments.get("plan", []),
                arguments.get("explanation"),
            )
        except PlanError as error:
            return ToolResult(status="error", error=f"{error.code}: {error.message}")
        except Exception as error:
            return ToolResult(
                status="error",
                error=f"PLAN_STORAGE_FAILED: {error}",
            )
        return ToolResult(
            status="success",
            content={
                "success": True,
                "revision": snapshot.revision,
                "ready_tasks": snapshot.ready_tasks,
                "waiting_tasks": snapshot.waiting_tasks,
                "blocked_tasks": snapshot.blocked_tasks,
                "progress": snapshot.progress.model_dump(),
            },
        )
