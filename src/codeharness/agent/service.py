"""Agent service for managing runs and execution."""
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.model import ModelMessage, ModelProvider
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.agent.tool_parser import (
    parse_tool_calls,
    tool_definition_to_openai,
    validate_tool_arguments,
)
from codeharness.agent.tool_policy import visible_tool_definitions
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.workspace.tools import ToolRegistry


@dataclass
class RunRequest:
    """Request to start a new run."""

    workspace_path: Path
    user_message: str
    session_id: str | None = None
    workspace_id: str = "default"  # Workspace ID for database


@dataclass
class ExecutionResult:
    """Result of a run execution."""

    run_id: str
    status: RunStatus
    assistant_message: str | None
    error: str | None


class AgentService:
    """
    Agent service for executing tasks.

    This is a simplified implementation without full LangGraph integration.
    It executes a single agent loop iteration.
    """

    def __init__(
        self,
        model_provider: ModelProvider,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        session_repo: SessionRepository,
        run_repo: RunRepository,
        event_bus: EventBus,
    ) -> None:
        """
        Initialize agent service.

        Args:
            model_provider: LLM provider
            tool_registry: Registry of available tools
            tool_executor: Tool executor
            session_repo: Session repository
            run_repo: Run repository
            event_bus: Event bus for notifications
        """
        self.model_provider = model_provider
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor
        self.session_repo = session_repo
        self.run_repo = run_repo
        self.event_bus = event_bus

    async def execute(self, request: RunRequest) -> ExecutionResult:
        """
        Execute a simple agent task.

        Args:
            request: Run request

        Returns:
            Execution result
        """
        # Create or get session
        if request.session_id:
            session = await self.session_repo.get(request.session_id)
            if not session:
                raise ValueError(f"Session not found: {request.session_id}")
        else:
            session = Session(
                id=str(uuid.uuid4()),
                workspace_id=request.workspace_id,
                agent_id="default",
                thread_id=str(uuid.uuid4()),
                title=request.user_message[:50],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            await self.session_repo.create(session)

        # Create run
        run = Run(
            id=str(uuid.uuid4()),
            session_id=session.id,
            status=RunStatus.RUNNING,
            user_message=request.user_message,
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await self.run_repo.create(run)

        # Publish start event
        self.event_bus.publish(
            Event(
                type=EventType.RUN_STARTED,
                timestamp=datetime.utcnow(),
                data={"run_id": run.id, "message": request.user_message},
            )
        )

        try:
            # Build messages
            messages = [ModelMessage(role="user", content=request.user_message)]

            # Get tool definitions
            tool_definitions = visible_tool_definitions(
                self.tool_registry.list_tools(),
                getattr(self.tool_executor, "permission_mode", PermissionMode.READ_ONLY),
            )
            openai_tools = [tool_definition_to_openai(td) for td in tool_definitions]

            # Call model
            self.event_bus.publish(
                Event(
                    type=EventType.MODEL_STARTED,
                    timestamp=datetime.utcnow(),
                    data={"run_id": run.id},
                )
            )

            response = await self.model_provider.generate(
                messages=messages,
                tools=openai_tools if openai_tools else None,
            )

            self.event_bus.publish(
                Event(
                    type=EventType.MODEL_COMPLETED,
                    timestamp=datetime.utcnow(),
                    data={
                        "run_id": run.id,
                        "content": response.content,
                        "tool_calls": len(response.tool_calls) if response.tool_calls else 0,
                    },
                )
            )

            # Execute tool calls if any
            if response.tool_calls:
                tool_calls = parse_tool_calls(response.tool_calls)

                for tool_call in tool_calls:
                    # Validate arguments
                    tool_def = next(
                        (td for td in tool_definitions if td.name == tool_call.name), None
                    )
                    if tool_def:
                        tool_call.arguments = validate_tool_arguments(
                            tool_def, tool_call.arguments
                        )

                    # Execute
                    self.event_bus.publish(
                        Event(
                            type=EventType.TOOL_STARTED,
                            timestamp=datetime.utcnow(),
                            data={
                                "run_id": run.id,
                                "tool": tool_call.name,
                                "arguments": tool_call.arguments,
                            },
                        )
                    )

                    result = await self.tool_executor.execute(
                        tool_call,
                        workspace_id="default",
                        context={"run_id": run.id},
                    )

                    if result.status == "success":
                        self.event_bus.publish(
                            Event(
                                type=EventType.TOOL_COMPLETED,
                                timestamp=datetime.utcnow(),
                                data={
                                    "run_id": run.id,
                                    "tool": tool_call.name,
                                    "result": result.content,
                                },
                            )
                        )
                    else:
                        self.event_bus.publish(
                            Event(
                                type=EventType.TOOL_FAILED,
                                timestamp=datetime.utcnow(),
                                data={
                                    "run_id": run.id,
                                    "tool": tool_call.name,
                                    "error": result.error,
                                },
                            )
                        )

            # Update run status
            await self.run_repo.update_status(run.id, RunStatus.COMPLETED)

            self.event_bus.publish(
                Event(
                    type=EventType.RUN_COMPLETED,
                    timestamp=datetime.utcnow(),
                    data={"run_id": run.id},
                )
            )

            return ExecutionResult(
                run_id=run.id,
                status=RunStatus.COMPLETED,
                assistant_message=response.content,
                error=None,
            )

        except Exception as e:
            # Update run as failed
            await self.run_repo.update_status(run.id, RunStatus.FAILED, error=str(e))

            self.event_bus.publish(
                Event(
                    type=EventType.RUN_FAILED,
                    timestamp=datetime.utcnow(),
                    data={"run_id": run.id, "error": str(e)},
                )
            )

            return ExecutionResult(
                run_id=run.id,
                status=RunStatus.FAILED,
                assistant_message=None,
                error=str(e),
            )
