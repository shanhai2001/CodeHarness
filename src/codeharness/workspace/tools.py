"""Tool definitions and registry."""
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class ToolDefinition:
    """Tool definition for LLM."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema


@dataclass
class ToolCall:
    """Tool call from LLM."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """Result of tool execution."""

    status: str  # "success" or "error"
    content: Any = None
    error: str | None = None


class Tool(Protocol):
    """Protocol for tool implementations."""

    @property
    def name(self) -> str:
        """Tool name."""
        ...

    @property
    def description(self) -> str:
        """Tool description."""
        ...

    @property
    def parameters(self) -> dict[str, Any]:
        """Tool parameters schema."""
        ...

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        """Execute tool with given arguments."""
        ...


class ToolRegistry:
    """Registry for tool management."""

    def __init__(self) -> None:
        """Initialize empty registry."""
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """
        Register a tool.

        Args:
            tool: Tool to register

        Raises:
            ValueError: If tool name already registered
        """
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        """
        Get tool by name.

        Args:
            name: Tool name

        Returns:
            Tool instance or None if not found
        """
        return self._tools.get(name)

    def list_tools(self) -> list[ToolDefinition]:
        """
        Get all tool definitions.

        Returns:
            List of tool definitions for LLM
        """
        return [
            ToolDefinition(
                name=tool.name, description=tool.description, parameters=tool.parameters
            )
            for tool in self._tools.values()
        ]

    def has_tool(self, name: str) -> bool:
        """Check if tool is registered."""
        return name in self._tools

    def unregister(self, name: str) -> Tool | None:
        """Remove and return a registered tool, if present."""
        return self._tools.pop(name, None)

    def tool_names(self) -> list[str]:
        """Get list of registered tool names."""
        return list(self._tools.keys())
