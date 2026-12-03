"""Agent service V2 with LangGraph StateGraph."""
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.graph import AgentGraphBuilder
from codeharness.agent.langchain_utils import (
    langchain_to_model_message,
    model_message_to_langchain,
)
from codeharness.agent.model import ModelMessage, ModelProvider
from codeharness.agent.session_manager import ContextWindowManager, SessionHistory
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.models import Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.workspace.tools import ToolRegistry


@dataclass
class RunRequest:
    """Request to start a new run."""

    workspace_path: Path
    user_message: str
    session_id: str | None = None
    workspace_id: str = "default"


@dataclass
class ExecutionResult:
    """Result of a run execution."""

    run_id: str
    status: RunStatus
    assistant_message: str | None
    error: str | None
    total_tokens: int


class AgentServiceV2:
    """
    Agent service V2 with LangGraph StateGraph.

    Supports multi-turn conversations and checkpoint/resume.
    """

    def __init__(
        self,
        model_provider: ModelProvider,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        session_repo: SessionRepository,
        run_repo: RunRepository,
        event_bus: EventBus,
        checkpoint_path: str | None = None,
    ) -> None:
        """
        Initialize agent service V2.

        Args:
            model_provider: LLM provider
            tool_registry: Tool registry
            tool_executor: Tool executor
            session_repo: Session repository
            run_repo: Run repository
            event_bus: Event bus
            checkpoint_path: Path to checkpoint database
        """
        self.model_provider = model_provider
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor
        self.session_repo = session_repo
        self.run_repo = run_repo
        self.event_bus = event_bus
        self.checkpoint_path = checkpoint_path

        # Build graph
        graph_builder = AgentGraphBuilder(
            model_provider=model_provider,
            tool_registry=tool_registry,
            tool_executor=tool_executor,
            event_bus=event_bus,
        )
        self.graph: Any = graph_builder.build(checkpoint_path=checkpoint_path)

    async def execute(
        self, request: RunRequest, max_iterations: int = 50, load_history: bool = False
    ) -> ExecutionResult:
        """
        Execute a task using StateGraph.

        Args:
            request: Run request
            max_iterations: Maximum iterations
            load_history: Whether to load session history for context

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
            # Load session history if continuing conversation
            messages = []
            if load_history and request.session_id:
                history = SessionHistory(request.session_id, self.run_repo)
                await history.load(limit=10)
                messages = history.get_messages()

                # Trim if needed
                context_manager = ContextWindowManager(max_tokens=8000)
                if context_manager.should_trim(messages):
                    messages = context_manager.trim_messages(messages)

            # Build initial state with LangChain messages
            user_message = ModelMessage(role="user", content=request.user_message)
            lc_user_message = model_message_to_langchain(user_message)

            # Combine history with new message
            all_messages = messages + [lc_user_message]

            initial_state: AgentState = {
                "messages": all_messages,
                "pending_tool_calls": [],
                "iteration": 0,
                "max_iterations": max_iterations,
                "workspace_id": request.workspace_id,
                "session_id": session.id,
                "run_id": run.id,
                "total_tokens": 0,
                "error": None,
            }

            # Execute graph
            config = {"configurable": {"thread_id": session.thread_id}}
            final_state = await self.graph.ainvoke(initial_state, config=config)

            # Extract result (convert LangChain messages back)
            assistant_message = None
            if final_state["messages"]:
                for msg in reversed(final_state["messages"]):
                    try:
                        model_msg = langchain_to_model_message(msg)
                        if model_msg.role == "assistant" and model_msg.content:
                            assistant_message = model_msg.content
                            break
                    except Exception:
                        continue

            # Update run
            await self.run_repo.update_status(run.id, RunStatus.COMPLETED)
            # Update tokens separately via direct SQL if needed
            # For now, just mark as completed

            # Publish completion
            self.event_bus.publish(
                Event(
                    type=EventType.RUN_COMPLETED,
                    timestamp=datetime.utcnow(),
                    data={"run_id": run.id, "tokens": final_state.get("total_tokens", 0)},
                )
            )

            return ExecutionResult(
                run_id=run.id,
                status=RunStatus.COMPLETED,
                assistant_message=assistant_message,
                error=None,
                total_tokens=final_state.get("total_tokens", 0),
            )

        except Exception as e:
            # Update run as failed
            await self.run_repo.update_status(run.id, RunStatus.FAILED, error=str(e))

            # Publish failure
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
                total_tokens=0,
            )

    async def resume(
        self, session_id: str, user_message: str, max_iterations: int = 50
    ) -> ExecutionResult:
        """
        Resume a session with a new message.

        Automatically loads session history for context.

        Args:
            session_id: Session to resume
            user_message: New user message
            max_iterations: Maximum iterations

        Returns:
            Execution result
        """
        # Get session
        session = await self.session_repo.get(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        # Create request with session_id to load history
        request = RunRequest(
            workspace_path=Path(session.workspace_id),  # Placeholder, not used
            user_message=user_message,
            session_id=session_id,
            workspace_id=session.workspace_id,
        )

        # Execute with history loading
        return await self.execute(request, max_iterations=max_iterations, load_history=True)

        if not session:
            raise ValueError(f"Session not found: {session_id}")

        # Create new run
        run = Run(
            id=str(uuid.uuid4()),
            session_id=session.id,
            status=RunStatus.RUNNING,
            user_message=user_message,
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
                data={"run_id": run.id, "message": user_message, "resumed": True},
            )
        )

        try:
            # Build state with new message (LangChain format)
            user_message = ModelMessage(role="user", content=user_message)
            lc_user_message = model_message_to_langchain(user_message)

            new_state: AgentState = {
                "messages": [lc_user_message],
                "pending_tool_calls": [],
                "iteration": 0,
                "max_iterations": max_iterations,
                "workspace_id": session.workspace_id,
                "session_id": session.id,
                "run_id": run.id,
                "total_tokens": 0,
                "error": None,
            }

            # Execute with same thread_id to continue conversation
            config = {"configurable": {"thread_id": session.thread_id}}
            final_state = await self.graph.ainvoke(new_state, config=config)

            # Extract result (convert LangChain messages back)
            assistant_message = None
            if final_state["messages"]:
                for msg in reversed(final_state["messages"]):
                    try:
                        model_msg = langchain_to_model_message(msg)
                        if model_msg.role == "assistant" and model_msg.content:
                            assistant_message = model_msg.content
                            break
                    except Exception:
                        continue

            # Update run
            await self.run_repo.update_status(run.id, RunStatus.COMPLETED)
            # Update tokens separately via direct SQL if needed
            # For now, just mark as completed

            # Publish completion
            self.event_bus.publish(
                Event(
                    type=EventType.RUN_COMPLETED,
                    timestamp=datetime.utcnow(),
                    data={"run_id": run.id, "tokens": final_state.get("total_tokens", 0)},
                )
            )

            return ExecutionResult(
                run_id=run.id,
                status=RunStatus.COMPLETED,
                assistant_message=assistant_message,
                error=None,
                total_tokens=final_state.get("total_tokens", 0),
            )

        except Exception as e:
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
                total_tokens=0,
            )
