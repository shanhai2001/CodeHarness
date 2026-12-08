"""Built-in tools for file and workspace operations."""
import asyncio
import os
import signal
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
            "kind": {
                "type": "string",
                "enum": ["text", "single_choice", "multi_choice", "approval"],
                "default": "text",
            },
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
        elif kind == "multi_choice":
            valid = isinstance(answer, list) and bool(answer) and all(isinstance(x, str) and x in options for x in answer) and len(set(answer)) == len(answer)
        else:
            valid = (
                isinstance(answer, bool)
                or (
                    isinstance(answer, str)
                    and answer.strip().lower()
                    in {"approve", "approved", "allow", "批准", "允许", "拒绝", "reject", "deny"}
                )
            )
        if not valid:
            return ToolResult(status="error", error="Invalid user answer")
        return ToolResult(status="success", content=answer)


class ReadFileTool:
    """Tool for reading file contents."""

    name = "read_file"
    description = (
        "Read file content with line numbers. Skill resources use "
        "skill://<skill-name>/<relative-path>."
    )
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


class RunShellTool:
    """Execute a shell command after explicit authorization."""

    name = "run_shell"
    description = "Run a shell command in the workspace after explicit user approval"
    parameters = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "minLength": 1, "maxLength": 10000},
            "cwd": {"type": "string", "default": "."},
            "timeout": {"type": "integer", "minimum": 1, "maximum": 120, "default": 120},
        },
        "required": ["command"],
        "additionalProperties": False,
    }

    _SENSITIVE_MARKERS = (
        "KEY",
        "TOKEN",
        "SECRET",
        "PASSWORD",
        "CREDENTIAL",
        "AUTH",
        "COOKIE",
    )

    def __init__(self, filesystem: FileSystem) -> None:
        self.filesystem = filesystem

    def _safe_environment(self) -> dict[str, str]:
        allowed_exact = {"PATH", "HOME", "LANG", "TERM", "TMPDIR", "USER", "SHELL"}
        environment = {}
        for key, value in os.environ.items():
            if key in allowed_exact or key.startswith("LC_"):
                environment[key] = value
            elif key.startswith("CODEHARNESS_") and not any(
                marker in key.upper() for marker in self._SENSITIVE_MARKERS
            ):
                environment[key] = value
        return environment

    async def execute(
        self,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        command = arguments["command"]
        cwd = self.filesystem.validate_path(arguments.get("cwd", "."))
        timeout = arguments.get("timeout", 120)
        if not cwd.is_dir():
            return ToolResult(status="error", error=f"Command cwd is not a directory: {cwd}")

        process = None
        try:
            process = await asyncio.create_subprocess_shell(
                command,
                cwd=cwd,
                env=self._safe_environment(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout,
            )
        except TimeoutError:
            await _terminate_process(process)
            return ToolResult(
                status="error",
                error=f"Command timed out after {timeout} seconds",
            )
        except asyncio.CancelledError:
            await _terminate_process(process)
            raise
        except OSError as error:
            await _terminate_process(process)
            return ToolResult(status="error", error=f"Failed to start command: {error}")

        output_limit = 1024 * 1024
        stdout = stdout_bytes.decode("utf-8", errors="replace")[:output_limit]
        stderr = stderr_bytes.decode("utf-8", errors="replace")[:output_limit]
        content = {
            "status": "success" if process.returncode == 0 else "error",
            "exit_code": process.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "truncated": (
                len(stdout_bytes) > output_limit or len(stderr_bytes) > output_limit
            ),
        }
        if process.returncode == 0:
            return ToolResult(status="success", content=content)
        error = (
            stderr.strip()
            or stdout.strip()
            or f"Command exited with code {process.returncode}"
        )
        return ToolResult(status="error", error=error, content=content)


async def _terminate_process(process: asyncio.subprocess.Process | None) -> None:
    if process is None:
        return
    try:
        if hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except ProcessLookupError:
        pass
    try:
        await asyncio.wait_for(process.wait(), timeout=3)
    except TimeoutError:
        pass
    try:
        if hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass
    if process.returncode is None:
        await process.wait()


def create_builtin_tools(filesystem: FileSystem, *, allow_shell: bool = False) -> list:
    """
    Create all built-in tools for a workspace.

    Args:
        filesystem: FileSystem instance for the workspace

    Returns:
        List of tool instances
    """
    tools = [
        ReadFileTool(filesystem),
        WriteFileTool(filesystem),
        EditFileTool(filesystem),
        ListFilesTool(filesystem),
        GrepTool(filesystem),
    ]
    if allow_shell:
        tools.append(RunShellTool(filesystem))
    return tools
