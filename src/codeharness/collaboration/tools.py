"""Tool contracts exposed to the primary Agent run."""
from typing import Any

from codeharness.collaboration.manager import (
    IsolationMode,
    SubagentError,
    SubagentManager,
    SubagentType,
)
from codeharness.workspace.tools import ToolRegistry, ToolResult


class SpawnAgentTool:
    """Start one child Agent without waiting for completion."""

    name = "spawn_agent"
    description = (
        "Start an independent child Agent for a self-contained task. Returns immediately "
        "with an agent_id. Use explorer for read-only investigation and worker for code "
        "changes. Parallel workers should use worktree isolation and avoid overlapping edits."
    )
    parameters = {
        "type": "object",
        "properties": {
            "agent_type": {
                "type": "string",
                "enum": ["explorer", "worker"],
                "description": "Explorer is read-only; worker inherits the parent's write permissions.",
            },
            "task": {
                "type": "string",
                "minLength": 1,
                "maxLength": 20_000,
                "description": (
                    "Self-contained task with goal, relevant context, file scope, "
                    "dependencies, and acceptance criteria."
                ),
            },
            "isolation": {
                "type": "string",
                "enum": ["shared", "worktree"],
                "description": (
                    "Working-directory isolation. Defaults to shared for explorer and "
                    "worktree for worker."
                ),
            },
        },
        "required": ["agent_type", "task"],
        "additionalProperties": False,
    }

    def __init__(self, manager: SubagentManager) -> None:
        self.manager = manager

    async def execute(
        self,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        try:
            record = await self.manager.spawn(
                SubagentType(arguments["agent_type"]),
                arguments["task"],
                IsolationMode(arguments["isolation"])
                if "isolation" in arguments
                else None,
            )
        except SubagentError as error:
            return ToolResult(status="error", error=f"{error.code}: {error}")
        except (TypeError, ValueError) as error:
            return ToolResult(status="error", error=str(error))
        return ToolResult(
            status="success",
            content={
                "agent_id": record.spec.agent_id,
                "agent_type": record.spec.agent_type.value,
                "status": record.status.value,
                "isolation": record.spec.isolation.value,
            },
        )


class WaitAgentTool:
    """Wait for one or more owned child Agents."""

    name = "wait_agent"
    description = (
        "Wait for all specified child Agents to finish or until the timeout. A timeout does "
        "not cancel the children; call again to keep waiting. Inspect changed files and test "
        "results before claiming work was integrated."
    )
    parameters = {
        "type": "object",
        "properties": {
            "agent_ids": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "minItems": 1,
                "maxItems": 8,
                "uniqueItems": True,
            },
            "timeout_ms": {
                "type": "integer",
                "minimum": 1,
                "maximum": 300_000,
                "default": 60_000,
            },
        },
        "required": ["agent_ids"],
        "additionalProperties": False,
    }

    def __init__(self, manager: SubagentManager) -> None:
        self.manager = manager

    async def execute(
        self,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        try:
            result = await self.manager.wait(
                arguments["agent_ids"],
                arguments.get("timeout_ms", 60_000),
            )
        except SubagentError as error:
            return ToolResult(status="error", error=f"{error.code}: {error}")
        except (TypeError, ValueError) as error:
            return ToolResult(status="error", error=str(error))
        return ToolResult(status="success", content=result)


class CancelAgentTool:
    """Cancel one owned child Agent and wait for it to stop."""

    name = "cancel_agent"
    description = (
        "Request cancellation of one child Agent and wait until execution stops. "
        "Cancelling an already-finished child returns its current status."
    )
    parameters = {
        "type": "object",
        "properties": {
            "agent_id": {"type": "string", "minLength": 1},
        },
        "required": ["agent_id"],
        "additionalProperties": False,
    }

    def __init__(self, manager: SubagentManager) -> None:
        self.manager = manager

    async def execute(
        self,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        try:
            record = await self.manager.cancel(arguments["agent_id"])
        except SubagentError as error:
            return ToolResult(status="error", error=f"{error.code}: {error}")
        except (TypeError, ValueError) as error:
            return ToolResult(status="error", error=str(error))
        return ToolResult(status="success", content=self.manager.serialize(record))


def register_subagent_tools(
    registry: ToolRegistry,
    manager: SubagentManager,
) -> None:
    """Register the scheduling tools on the primary Agent registry only."""
    registry.register(SpawnAgentTool(manager))
    registry.register(WaitAgentTool(manager))
    registry.register(CancelAgentTool(manager))

