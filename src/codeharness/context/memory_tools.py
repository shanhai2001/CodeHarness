"""Agent tools for explicitly requested long-term memory writes."""
from typing import Any

from codeharness.context.mem0_adapter import MemoryBackendError
from codeharness.context.memory import (
    MemoryBackendUnavailable,
    MemoryService,
    SensitiveMemoryError,
)
from codeharness.infrastructure.models import MemoryScope
from codeharness.workspace.tools import ToolResult


class RememberMemoryTool:
    """Persist one user-approved project or user memory."""

    name = "remember_memory"
    description = (
        "Persist one long-term memory only when the user explicitly asks CodeHarness "
        "to remember it. Project memory applies only to the current workspace; user "
        "memory contains durable preferences and can apply across the user's projects."
    )
    parameters = {
        "type": "object",
        "properties": {
            "content": {
                "type": "string",
                "minLength": 1,
                "maxLength": 20000,
            },
            "scope": {
                "type": "string",
                "enum": ["project", "user"],
                "default": "project",
            },
            "applicable_conditions": {
                "type": "string",
                "maxLength": 4000,
            },
        },
        "required": ["content"],
        "additionalProperties": False,
    }

    def __init__(self, service: MemoryService) -> None:
        self.service = service

    async def execute(
        self,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        workspace_id = context.get("workspace_id")
        if not isinstance(workspace_id, str) or not workspace_id:
            return ToolResult(
                status="error",
                error="A workspace is required before a memory can be stored",
            )
        scope_value = arguments.get("scope", "project")
        try:
            scope = MemoryScope(scope_value)
            memory = await self.service.remember(
                workspace_id=workspace_id,
                content=arguments["content"],
                scope=scope,
                source="agent_explicit",
                source_run_id=context.get("run_id"),
                session_id=context.get("session_id"),
                applicable_conditions=arguments.get("applicable_conditions"),
            )
        except (
            KeyError,
            MemoryBackendError,
            MemoryBackendUnavailable,
            SensitiveMemoryError,
            ValueError,
        ) as error:
            return ToolResult(status="error", error=str(error))
        return ToolResult(
            status="success",
            content={
                "id": memory.id,
                "scope": memory.scope.value,
                "status": memory.status.value,
            },
        )
