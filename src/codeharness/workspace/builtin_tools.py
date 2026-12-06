"""Built-in tools for file and workspace operations."""
from typing import Any

from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolResult


class AskUserTool:
    """Validate and return a user's answer to an agent question."""

    name = "ask_user"
    description = "Ask the user a question and wait for an answer"
    parameters = {
        "type": "object",
        "properties": {
            "question": {"type": "string", "minLength": 1, "maxLength": 2000},
            "kind": {"type": "string", "enum": ["text", "single_choice", "multi_choice"], "default": "text"},
            "options": {"type": "array", "items": {"type": "string", "minLength": 1}, "maxItems": 20, "default": []},
        },
        "required": ["question"],
        "additionalProperties": False,
    }

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        answer = context.get("user_answer")
        kind = arguments["kind"]
        options = arguments["options"]
        if kind == "text":
            valid = isinstance(answer, str) and bool(answer.strip())
        elif kind == "single_choice":
            valid = isinstance(answer, str) and answer in options
        else:
            valid = isinstance(answer, list) and bool(answer) and all(isinstance(x, str) and x in options for x in answer) and len(set(answer)) == len(answer)
        if not valid:
            return ToolResult(status="error", error="Invalid user answer")
        return ToolResult(status="success", content=answer)


class ReadFileTool:
    """Tool for reading file contents."""

    name = "read_file"
    description = "Read file content with line numbers"
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File path relative to workspace root",
            },
            "offset": {
                "type": "integer",
                "default": 0,
                "description": "Starting line number (0-indexed)",
            },
            "limit": {
                "type": "integer",
                "default": 200,
                "description": "Maximum lines to read",
            },
        },
        "required": ["path"],
    }

    def __init__(self, filesystem: FileSystem) -> None:
        """Initialize with file system."""
        self.filesystem = filesystem

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        """Execute read_file."""
        path = arguments["path"]
        offset = arguments.get("offset", 0)
        limit = arguments.get("limit", 200)

        result = self.filesystem.read_file(path, offset, limit)

        if result["status"] == "error":
            return ToolResult(status="error", error=result["error"])

        return ToolResult(status="success", content=result)


class WriteFileTool:
    """Tool for writing files."""

    name = "write_file"
    description = "Create or overwrite a file with version checking"
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path relative to workspace root"},
            "content": {"type": "string", "description": "File content to write"},
            "expected_hash": {
                "type": ["string", "null"],
                "description": "Expected current hash (null for new file)",
            },
        },
        "required": ["path", "content"],
    }

    def __init__(self, filesystem: FileSystem) -> None:
        """Initialize with file system."""
        self.filesystem = filesystem

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        """Execute write_file."""
        path = arguments["path"]
        content = arguments["content"]
        expected_hash = arguments.get("expected_hash")

        result = self.filesystem.write_file(path, content, expected_hash)

        if result["status"] == "error":
            return ToolResult(status="error", error=result["error"])

        return ToolResult(status="success", content=result)


class EditFileTool:
    """Tool for editing files via text replacement."""

    name = "edit_file"
    description = "Edit file by replacing old_text with new_text (must match exactly once)"
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path relative to workspace root"},
            "old_text": {
                "type": "string",
                "description": "Text to replace (must match exactly once)",
            },
            "new_text": {"type": "string", "description": "Replacement text"},
            "expected_hash": {
                "type": "string",
                "description": "Expected current file hash",
            },
        },
        "required": ["path", "old_text", "new_text", "expected_hash"],
    }

    def __init__(self, filesystem: FileSystem) -> None:
        """Initialize with file system."""
        self.filesystem = filesystem

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        """Execute edit_file."""
        path = arguments["path"]
        old_text = arguments["old_text"]
        new_text = arguments["new_text"]
        expected_hash = arguments["expected_hash"]

        result = self.filesystem.edit_file(path, old_text, new_text, expected_hash)

        if result["status"] == "error":
            return ToolResult(status="error", error=result["error"])

        return ToolResult(status="success", content=result)


class ListFilesTool:
    """Tool for listing directory contents."""

    name = "list_files"
    description = "List files and directories"
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "default": ".",
                "description": "Directory path relative to workspace root",
            },
            "limit": {
                "type": "integer",
                "default": 200,
                "description": "Maximum entries to return",
            },
        },
    }

    def __init__(self, filesystem: FileSystem) -> None:
        """Initialize with file system."""
        self.filesystem = filesystem

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        """Execute list_files."""
        path = arguments.get("path", ".")
        limit = arguments.get("limit", 200)

        result = self.filesystem.list_files(path, limit)

        if result["status"] == "error":
            return ToolResult(status="error", error=result["error"])

        return ToolResult(status="success", content=result)


class GrepTool:
    """Tool for searching text in files."""

    name = "grep"
    description = "Search for text in files (literal string match)"
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Text to search for"},
            "path": {
                "type": "string",
                "default": ".",
                "description": "File or directory path to search",
            },
            "limit": {
                "type": "integer",
                "default": 100,
                "description": "Maximum matches to return",
            },
        },
        "required": ["query"],
    }

    def __init__(self, filesystem: FileSystem) -> None:
        """Initialize with file system."""
        self.filesystem = filesystem

    def execute(self, arguments: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        """Execute grep."""
        query = arguments["query"]
        path = arguments.get("path", ".")
        limit = arguments.get("limit", 100)

        result = self.filesystem.grep(query, path, limit)

        if result["status"] == "error":
            return ToolResult(status="error", error=result["error"])

        return ToolResult(status="success", content=result)


def create_builtin_tools(filesystem: FileSystem) -> list:
    """
    Create all built-in tools for a workspace.

    Args:
        filesystem: FileSystem instance for the workspace

    Returns:
        List of tool instances
    """
    return [
        ReadFileTool(filesystem),
        WriteFileTool(filesystem),
        EditFileTool(filesystem),
        ListFilesTool(filesystem),
        GrepTool(filesystem),
    ]
