"""Agent tool for loading a Skill's complete instructions."""
from typing import Any

from codeharness.skills.service import SkillService
from codeharness.workspace.tools import ToolResult


class LoadSkillTool:
    """Load one auto-callable Skill; never accepts a filesystem path."""

    name = "load_skill"
    description = (
        "Load the complete instructions for an available Skill when the current "
        "task matches its description. The name must be one of the available "
        "Skills. This does not grant shell, write or network permissions."
    )
    parameters = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": 64,
                "description": "Skill name from the available Skills list",
            }
        },
        "required": ["name"],
        "additionalProperties": False,
    }

    def __init__(self, service: SkillService) -> None:
        self.service = service

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        name = arguments["name"]
        active_ids = set(context.get("activated_skill_ids") or [])
        active_present = set(context.get("activated_skill_ids_present") or [])
        try:
            loaded = self.service.load_for_auto(name)
        except Exception as error:
            return ToolResult(status="error", error=str(error))
        if loaded.skill_id in active_ids and loaded.skill_id in active_present:
            return ToolResult(
                status="success",
                content={
                    "skill_name": loaded.name,
                    "already_active": True,
                },
            )
        marker = f"[CodeHarness Skill: {loaded.skill_id}]"
        return ToolResult(
            status="success",
            content={
                "skill_id": loaded.skill_id,
                "skill_name": loaded.name,
                "base_directory": str(loaded.base_directory),
                "content": loaded.content,
                "resources": list(loaded.resources),
                "context_marker": marker,
                "skill_activation": {
                    "skill_id": loaded.skill_id,
                    "name": loaded.name,
                    "content_hash": loaded.content_hash,
                    "content_snapshot": loaded.content,
                    "base_directory": str(loaded.base_directory),
                    "invocation": "auto",
                },
            },
        )
