"""Tool executor with authorization and tracking."""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from codeharness.infrastructure.models import (
    ToolExecution,
    ToolExecutionStatus,
)
from codeharness.infrastructure.repositories.tool_execution import ToolExecutionRepository
from codeharness.workspace.tools import ToolCall, ToolRegistry, ToolResult


@dataclass
class AuthzDecision:
    """Authorization decision."""

    action: str  # "allow", "deny", "ask"
    reason: str


class ToolExecutorProtocol(Protocol):
    """Protocol for tool execution."""

    async def execute(
        self, tool_call: ToolCall, workspace_id: str, context: dict[str, Any]
    ) -> ToolResult:
        """Execute a tool call."""
        ...

    def authorize(self, tool_call: ToolCall, workspace_id: str) -> AuthzDecision:
        """Check if tool execution is authorized."""
        ...


class ToolExecutor:
    """Execute tools with authorization and tracking."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        tool_execution_repo: ToolExecutionRepository | None = None,
    ) -> None:
        """
        Initialize tool executor.

        Args:
            tool_registry: Registry of available tools
            tool_execution_repo: Repository for tracking executions (optional for testing)
        """
        self.tool_registry = tool_registry
        self.tool_execution_repo = tool_execution_repo

    def authorize(self, tool_call: ToolCall, workspace_id: str) -> AuthzDecision:
        """
        Check authorization for tool execution.

        Args:
            tool_call: Tool call to authorize
            workspace_id: Workspace ID

        Returns:
            Authorization decision
        """
        # Check if tool exists
        if not self.tool_registry.has_tool(tool_call.name):
            return AuthzDecision(action="deny", reason=f"Unknown tool: {tool_call.name}")

        # For now, allow all registered tools
        # TODO: Implement permission-based authorization
        return AuthzDecision(action="allow", reason="")

    async def execute(
        self, tool_call: ToolCall, workspace_id: str, context: dict[str, Any]
    ) -> ToolResult:
        """
        Execute a tool call.

        Args:
            tool_call: Tool call to execute
            workspace_id: Workspace ID
            context: Execution context (run_id, etc.)

        Returns:
            Tool execution result
        """
        # Get tool
        tool = self.tool_registry.get(tool_call.name)
        if not tool:
            return ToolResult(status="error", error=f"Unknown tool: {tool_call.name}")

        # Compute arguments hash for deduplication
        arguments_hash = self._compute_hash(tool_call.arguments)

        # Record execution start (if repository available)
        execution_id = None
        if self.tool_execution_repo:
            execution_id = f"exec_{tool_call.id}"
            execution = ToolExecution(
                id=execution_id,
                run_id=context.get("run_id", "unknown"),
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                arguments_hash=arguments_hash,
                status=ToolExecutionStatus.RUNNING,
                result=None,
                error=None,
                created_at=datetime.utcnow(),
            )
            await self.tool_execution_repo.prepare(execution)
            await self.tool_execution_repo.mark_running(execution_id)

        # Execute tool
        try:
            result = tool.execute(tool_call.arguments, context)

            # Record success
            if self.tool_execution_repo and execution_id:
                await self.tool_execution_repo.complete(
                    execution_id,
                    ToolExecutionStatus.SUCCEEDED,
                    json.dumps(result.content) if result.content else None,
                    None,
                )

            return result

        except Exception as e:
            # Record failure
            error_msg = str(e)
            if self.tool_execution_repo and execution_id:
                await self.tool_execution_repo.complete(
                    execution_id,
                    ToolExecutionStatus.FAILED,
                    None,
                    error_msg,
                )

            return ToolResult(status="error", error=error_msg)

    def _compute_hash(self, arguments: dict[str, Any]) -> str:
        """Compute hash of arguments for deduplication."""
        # Sort keys for consistent hashing
        json_str = json.dumps(arguments, sort_keys=True)
        hash_obj = hashlib.sha256(json_str.encode("utf-8"))
        return f"sha256:{hash_obj.hexdigest()}"
