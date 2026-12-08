"""Tool visibility rules derived from the workspace permission mode."""
from collections.abc import Iterable

from codeharness.infrastructure.models import PermissionMode
from codeharness.workspace.tools import ToolDefinition

# Tools the read-only mode always denies. Keeping them out of the model's tool
# list prevents the model from promising writes it can never perform.
READ_ONLY_HIDDEN_TOOLS = frozenset({"write_file", "edit_file"})


def visible_tool_definitions(
    definitions: Iterable[ToolDefinition],
    permission_mode: PermissionMode | str,
) -> list[ToolDefinition]:
    """Return the tool definitions the model may use in this mode."""
    items = list(definitions)
    if PermissionMode(permission_mode) is not PermissionMode.READ_ONLY:
        return items
    return [item for item in items if item.name not in READ_ONLY_HIDDEN_TOOLS]
