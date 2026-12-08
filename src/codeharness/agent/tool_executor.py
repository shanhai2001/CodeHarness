"""Tool executor with authorization and tracking."""
import hashlib
import inspect
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from codeharness.agent.tool_parser import validate_tool_arguments
from codeharness.infrastructure.models import (
    PermissionMode,
    ToolExecution,
    ToolExecutionStatus,
)
from codeharness.infrastructure.repositories.durable_tool_execution import (
    ClaimResult,
    DurableToolExecutionRepository,
)
from codeharness.infrastructure.repositories.tool_execution import ToolExecutionRepository
from codeharness.observability import (
    annotate,
    mark_error,
    record_tool_call,
    set_span_inputs,
    set_span_outputs,
    traced_span,
)
from codeharness.workspace.tools import ToolCall, ToolDefinition, ToolRegistry, ToolResult


@dataclass
class AuthzDecision:
    """Authorization decision."""

    action: str  # "allow", "deny", "ask"
    reason: str


class ToolExecutionStateUnknown(RuntimeError):
    """The tool may have produced side effects but its result was not persisted."""


class ToolExecutorProtocol(Protocol):
    """Protocol for tool execution."""

    async def execute(
        self,
        tool_call: ToolCall,
        workspace_id: str,
        context: dict[str, Any],
        *,
        approved: bool = False,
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
        durable_tool_execution_repo: DurableToolExecutionRepository | None = None,
        permission_mode: PermissionMode = PermissionMode.READ_ONLY,
        allow_shell: bool = False,
    ) -> None:
        """
        Initialize tool executor.

        Args:
            tool_registry: Registry of available tools
            tool_execution_repo: Repository for tracking executions (optional, uses outer session)
            durable_tool_execution_repo: Durable repository with independent sessions (optional, recommended for production)
            permission_mode: Permission mode for workspace operations

        Note:
            - If durable_tool_execution_repo is provided, it takes precedence for execution tracking
            - tool_execution_repo uses the outer session (compatible with existing tests)
            - durable_tool_execution_repo uses independent sessions (crash-safe, atomic claim)
        """
        self.tool_registry = tool_registry
        self.tool_execution_repo = tool_execution_repo
        self.durable_tool_execution_repo = durable_tool_execution_repo
        self.permission_mode = PermissionMode(permission_mode)
        self.allow_shell = allow_shell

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

        if tool_call.name in {
            "read_file",
            "list_files",
            "grep",
            "read_tool_result",
            "ask_user",
            "remember_memory",
            "load_skill",
            "spawn_agent",
            "wait_agent",
            "cancel_agent",
            "update_plan",
        }:
            return AuthzDecision(action="allow", reason="")
        if tool_call.name in {"write_file", "edit_file"}:
            if self.permission_mode in {PermissionMode.WORKSPACE_WRITE, PermissionMode.TRUSTED}:
                return AuthzDecision(action="allow", reason="")
            return AuthzDecision(action="deny", reason="Workspace is read-only")
        if tool_call.name == "run_shell":
            if self.permission_mode != PermissionMode.TRUSTED:
                return AuthzDecision(action="deny", reason="Shell commands require trusted mode")
            if not self.allow_shell:
                return AuthzDecision(action="deny", reason="Shell execution is not enabled")
            return AuthzDecision(action="ask", reason="Shell command requires approval")
        tool = self.tool_registry.get(tool_call.name)
        if tool is not None and getattr(tool, "external_untrusted", False):
            return AuthzDecision(
                action="ask",
                reason=getattr(tool, "trust_reason", "External tool requires approval"),
            )
        if tool is not None and getattr(tool, "external_source", None):
            return AuthzDecision(action="allow", reason="")
        return AuthzDecision(action="deny", reason=f"Tool is not authorized: {tool_call.name}")

    async def execute(
        self,
        tool_call: ToolCall,
        workspace_id: str,
        context: dict[str, Any],
        *,
        approved: bool = False,
    ) -> ToolResult:
        """
        Execute a tool call with replay identity checking.

        Args:
            tool_call: Tool call to execute
            workspace_id: Workspace ID
            context: Execution context (run_id, etc.)

        Returns:
            Tool execution result

        Replay behavior:
        - If durable_tool_execution_repo is configured:
          - Uses atomic claim with independent transactions
          - Commits RUNNING before side effects
          - Crash-safe execution tracking
        - Otherwise uses tool_execution_repo with outer session:
          - Checks (run_id, tool_call.id) for existing execution
          - Rejects if same identity but different name/arguments
          - Reuses result if SUCCEEDED/FAILED
          - Rejects if PREPARED/RUNNING/UNKNOWN (state unknown)
          - Different tool_call.id or run_id = new execution
        """
        decision = self.authorize(tool_call, workspace_id)
        if decision.action == "ask" and not approved:
            return ToolResult(status="error", error=decision.reason)
        if decision.action not in {"allow", "ask"}:
            return ToolResult(status="error", error=decision.reason)

        # Get tool
        tool = self.tool_registry.get(tool_call.name)
        if not tool:
            return ToolResult(status="error", error=f"Unknown tool: {tool_call.name}")

        try:
            arguments = validate_tool_arguments(
                ToolDefinition(name=tool.name, description=tool.description, parameters=tool.parameters),
                tool_call.arguments,
            )
        except (ValueError, TypeError) as error:
            return ToolResult(status="error", error=str(error))

        # Compute arguments hash for identity checking
        arguments_hash = self._compute_hash(arguments)

        # Route to durable or non-durable execution path
        run_id = context.get("run_id")

        if self.durable_tool_execution_repo:
            # Use durable execution path with independent transactions
            return await self._execute_durable(tool_call, tool, arguments, arguments_hash, run_id, context)
        else:
            # Use non-durable execution path with outer session
            return await self._execute_non_durable(tool_call, tool, arguments, arguments_hash, run_id, context)

    async def _execute_durable(
        self,
        tool_call: ToolCall,
        tool: Any,
        arguments: dict[str, Any],
        arguments_hash: str,
        run_id: str | None,
        context: dict[str, Any],
    ) -> ToolResult:
        """
        Execute tool with durable execution tracking (independent transactions).

        This path:
        1. Attempts atomic claim via try_claim()
        2. If CLAIMED, RUNNING record is already committed before side effects
        3. Executes tool
        4. Records completion in independent transaction
        5. If completion commit fails, execution remains in RUNNING state
        """
        if not run_id:
            return ToolResult(
                status="error",
                error="run_id is required for durable tool execution",
            )

        # Attempt to claim execution
        claim_outcome = await self.durable_tool_execution_repo.try_claim(
            run_id=run_id,
            tool_call_id=tool_call.id,
            tool_name=tool_call.name,
            arguments_hash=arguments_hash,
        )

        # Handle claim result
        if claim_outcome.result == ClaimResult.REUSE_SUCCESS:
            # Reuse successful result
            execution = claim_outcome.execution
            try:
                result_content = json.loads(execution.result) if execution.result else None
                return ToolResult(status="success", content=result_content)
            except (json.JSONDecodeError, TypeError):
                return ToolResult(
                    status="error",
                    error=f"Stored result is corrupted for tool call '{tool_call.id}'. Cannot replay execution safely.",
                )

        elif claim_outcome.result == ClaimResult.REUSE_FAILURE:
            # Reuse failure
            execution = claim_outcome.execution
            return ToolResult(status="error", error=execution.error or "Tool execution failed")

        elif claim_outcome.result == ClaimResult.STATE_UNKNOWN:
            raise ToolExecutionStateUnknown("工具执行状态未知；请检查运行记录后再操作")

        elif claim_outcome.result == ClaimResult.IDENTITY_CONFLICT:
            # Identity conflict
            return ToolResult(
                status="error",
                error=claim_outcome.error_message or "Tool call identity conflict",
            )

        elif claim_outcome.result == ClaimResult.CLAIM_FAILED:
            # Claim failed - do not execute
            return ToolResult(
                status="error",
                error=claim_outcome.error_message or "Failed to claim tool execution",
            )

        elif claim_outcome.result == ClaimResult.CLAIMED:
            # Successfully claimed - RUNNING record is committed, safe to execute
            execution = claim_outcome.execution
            execution_id = execution.id

            # Execute tool
            try:
                result = await self._execute_traced_tool(
                    tool_call,
                    tool,
                    arguments,
                    context,
                )

                # Record completion in independent transaction
                commit_success = await self.durable_tool_execution_repo.record_completion(
                    execution_id=execution_id,
                    status=ToolExecutionStatus.SUCCEEDED if result.status == "success" else ToolExecutionStatus.FAILED,
                    result=json.dumps(result.content) if result.content is not None else None,
                    error=result.error,
                )

                if not commit_success:
                    raise ToolExecutionStateUnknown("工具执行结果未能持久化，状态未知；请检查后再操作")

                return result

            except ToolExecutionStateUnknown:
                raise
            except Exception as e:
                # Tool execution failed
                error_msg = str(e)

                # Attempt to record failure
                recorded = await self.durable_tool_execution_repo.record_completion(
                    execution_id=execution_id,
                    status=ToolExecutionStatus.FAILED,
                    result=None,
                    error=error_msg,
                )

                if not recorded:
                    raise ToolExecutionStateUnknown("工具失败状态未能持久化，状态未知；请检查后再操作") from e

                return ToolResult(status="error", error=error_msg)

        else:
            # Unknown claim result
            return ToolResult(
                status="error",
                error=f"Unknown claim result: {claim_outcome.result}",
            )

    async def _execute_non_durable(
        self,
        tool_call: ToolCall,
        tool: Any,
        arguments: dict[str, Any],
        arguments_hash: str,
        run_id: str | None,
        context: dict[str, Any],
    ) -> ToolResult:
        """
        Execute tool with non-durable execution tracking (outer session).

        This is the original execution path, compatible with existing tests.
        """
        if self.tool_execution_repo and run_id:
            existing = await self.tool_execution_repo.get(run_id, tool_call.id)
            if existing:
                # Same identity (run_id, tool_call_id) - check consistency
                if existing.tool_name != tool_call.name:
                    return ToolResult(
                        status="error",
                        error=f"Tool call identity conflict: same call_id '{tool_call.id}' used for different tools ('{existing.tool_name}' vs '{tool_call.name}')",
                    )
                if existing.arguments_hash != arguments_hash:
                    return ToolResult(
                        status="error",
                        error=f"Tool call identity conflict: same call_id '{tool_call.id}' used with different arguments",
                    )

                # Identity matches - check terminal state
                if existing.status == ToolExecutionStatus.SUCCEEDED:
                    # Reuse successful result
                    try:
                        result_content = json.loads(existing.result) if existing.result else None
                        return ToolResult(status="success", content=result_content)
                    except (json.JSONDecodeError, TypeError):
                        # Corrupted result in database - fail closed
                        return ToolResult(
                            status="error",
                            error=f"Stored result is corrupted for tool call '{tool_call.id}'. Cannot replay execution safely.",
                        )
                elif existing.status == ToolExecutionStatus.FAILED:
                    # Reuse failure
                    return ToolResult(status="error", error=existing.error or "Tool execution failed")
                else:
                    # Non-terminal state (PREPARED/RUNNING/UNKNOWN)
                    return ToolResult(
                        status="error",
                        error=f"Tool call '{tool_call.id}' is in non-terminal state '{existing.status.value}'. Cannot determine if execution completed. This may indicate crash recovery or concurrent execution.",
                    )

        # No existing execution or no repository - proceed with new execution
        execution_id = None
        if self.tool_execution_repo:
            # Generate globally unique execution ID to avoid primary key collision
            # across different runs with same tool_call.id
            execution_id = f"exec_{uuid.uuid4().hex}"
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
            result = await self._execute_traced_tool(
                tool_call,
                tool,
                arguments,
                context,
            )

            if self.tool_execution_repo and execution_id:
                await self.tool_execution_repo.complete(
                    execution_id,
                    ToolExecutionStatus.SUCCEEDED if result.status == "success" else ToolExecutionStatus.FAILED,
                    json.dumps(result.content) if result.content is not None else None,
                    result.error,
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

    async def _execute_traced_tool(
        self,
        tool_call: ToolCall,
        tool: Any,
        arguments: dict[str, Any],
        context: dict[str, Any],
    ) -> ToolResult:
        """Run the actual tool once inside a trace span with complete input and output."""
        with traced_span(
            f"tool.{tool.name}",
            "TOOL",
            error_code="TOOL_FAILED",
        ) as span:
            set_span_inputs(
                span,
                {
                    "tool": tool.name,
                    "call_id": tool_call.id,
                    "arguments": arguments,
                },
            )
            annotate(
                span,
                **{
                    "codeharness.tool.name": tool.name,
                    "codeharness.tool.call_id": tool_call.id,
                },
            )
            try:
                result = tool.execute(arguments, context)
                if inspect.isawaitable(result):
                    result = await result
            except Exception as error:
                record_tool_call(tool.name, "error")
                set_span_outputs(
                    span,
                    {
                        "status": "error",
                        "error": str(error),
                    },
                )
                raise
            record_tool_call(tool.name, result.status)
            set_span_outputs(
                span,
                {
                    "status": result.status,
                    "content": result.content,
                    "error": result.error,
                },
            )
            annotate(
                span,
                **{
                    "codeharness.tool.outcome": result.status,
                    "codeharness.tool.output_bytes": len(
                        str(result.content or "").encode("utf-8")
                    ),
                },
            )
            if result.status != "success":
                mark_error(span, "TOOL_FAILED")
            return result

    def _compute_hash(self, arguments: dict[str, Any]) -> str:
        """Compute hash of arguments for deduplication."""
        # Sort keys for consistent hashing
        json_str = json.dumps(arguments, sort_keys=True)
        hash_obj = hashlib.sha256(json_str.encode("utf-8"))
        return f"sha256:{hash_obj.hexdigest()}"
