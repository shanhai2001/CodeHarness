"""Agent service V2 with LangGraph StateGraph."""
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
import aiosqlite
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.graph import AgentGraphBuilder
from codeharness.agent.langchain_utils import (
    langchain_to_model_message,
    model_message_to_langchain,
)
from codeharness.agent.model import ModelMessage, ModelProvider
from codeharness.agent.session_manager import ContextWindowManager, SessionHistory
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutor, ToolExecutionStateUnknown
from codeharness.infrastructure.models import Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.workspace.tools import ToolRegistry
from codeharness.workspace.builtin_tools import AskUserTool


@dataclass
class RunRequest:
    """Request to start a new run."""

    workspace_path: Path
    user_message: str
    session_id: str | None = None
    workspace_id: str | None = "default"
    existing_run_id: str | None = None


@dataclass
class ExecutionResult:
    """Result of a run execution."""

    run_id: str
    status: RunStatus
    assistant_message: str | None
    error: str | None
    total_tokens: int
    question: dict | None = None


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
        stream_model: bool = False,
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
        self.graph_builder = AgentGraphBuilder(
            model_provider=model_provider,
            tool_registry=tool_registry,
            tool_executor=tool_executor,
            event_bus=event_bus,
            stream_model=stream_model,
        )
        self.graph: Any = self.graph_builder.build()

    @asynccontextmanager
    async def _open_graph(self):
        if self.checkpoint_path is None:
            yield self.graph
        else:
            async with aiosqlite.connect(self.checkpoint_path) as conn:
                serde = JsonPlusSerializer(allowed_msgpack_modules=[("codeharness.workspace.tools", "ToolCall")])
                yield self.graph_builder.build(checkpointer=AsyncSqliteSaver(conn, serde=serde))

    async def _save_graph_result(self, run_id: str, final_state: dict) -> ExecutionResult:
        interrupts = final_state.get("__interrupt__", ())
        if interrupts:
            question = interrupts[0].value
            await self.run_repo.update_status(run_id, RunStatus.WAITING_USER)
            self.event_bus.publish(Event(type=EventType.INTERACTION_REQUESTED, timestamp=datetime.utcnow(), data={"run_id": run_id, **question}))
            return ExecutionResult(run_id, RunStatus.WAITING_USER, None, None, final_state.get("total_tokens", 0), question)

        assistant_message = None
        for msg in reversed(final_state.get("messages", [])):
            try:
                model_msg = langchain_to_model_message(msg)
                if model_msg.role == "assistant" and model_msg.content:
                    assistant_message = model_msg.content
                    break
            except Exception:
                continue
        total_tokens = final_state.get("total_tokens", 0)
        await self.run_repo.update_result(run_id, status=RunStatus.COMPLETED, result=assistant_message, total_tokens=total_tokens)
        self.event_bus.publish(Event(type=EventType.RUN_COMPLETED, timestamp=datetime.utcnow(), data={"run_id": run_id, "tokens": total_tokens}))
        return ExecutionResult(run_id, RunStatus.COMPLETED, assistant_message, None, total_tokens)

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

        Raises:
            ValueError: If session not found or workspace mismatch
        """
        # Create or get session
        if request.session_id:
            session = await self.session_repo.get(request.session_id)
            if not session:
                raise ValueError(f"Session not found: {request.session_id}")
            # Verify workspace match to prevent cross-workspace access
            if session.workspace_id != request.workspace_id:
                raise ValueError(
                    f"Session {request.session_id} belongs to workspace "
                    f"{session.workspace_id}, not {request.workspace_id}"
                )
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

        if request.existing_run_id:
            run = await self.run_repo.get(request.existing_run_id)
            if not run or run.session_id != session.id or run.status != RunStatus.RUNNING:
                raise ValueError("Run is not available for execution")
            if run.user_message != request.user_message:
                raise ValueError("Run message does not match persisted request")
        else:
            run = Run(
                id=str(uuid.uuid4()), session_id=session.id, status=RunStatus.RUNNING,
                user_message=request.user_message, result=None, error=None,
                usage_total_tokens=None, created_at=datetime.utcnow(), updated_at=datetime.utcnow(),
            )
            await self.run_repo.create(run)
            # Durable tool claims use independent transactions and require a committed run.
            await self.run_repo.commit()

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
                # Load past runs excluding current one to prevent duplication
                past_runs = await self.run_repo.list_by_session(
                    session.id, limit=None, exclude_run_id=run.id
                )

                # Sort by created_at (oldest first) to build chronological history
                past_runs.sort(key=lambda r: r.created_at)

                # Build message history
                for past_run in past_runs:
                    # Add user message
                    if past_run.user_message:
                        user_msg = ModelMessage(role="user", content=past_run.user_message)
                        messages.append(model_message_to_langchain(user_msg))

                    # Add assistant response (if completed)
                    if past_run.result:
                        assistant_msg = ModelMessage(role="assistant", content=past_run.result)
                        messages.append(model_message_to_langchain(assistant_msg))

            # Build initial state with LangChain messages
            user_message = ModelMessage(role="user", content=request.user_message)
            lc_user_message = model_message_to_langchain(user_message)

            # Combine history with new message
            all_messages = messages + [lc_user_message]
            if ContextWindowManager(max_tokens=8000).should_trim(all_messages):
                raise ValueError("Estimated context exceeds the token budget; no messages were discarded")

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

            # Each run has its own checkpoint thread so later turns cannot overwrite it.
            config = {"configurable": {"thread_id": run.id}}
            async with self._open_graph() as graph:
                final_state = await graph.ainvoke(initial_state, config=config)
            result = await self._save_graph_result(run.id, final_state)
            await self.run_repo.commit()
            return result

        except Exception as e:
            # Update run as failed with error
            if isinstance(e, ToolExecutionStateUnknown):
                error_message = str(e)
            elif isinstance(e, ValueError) and str(e) == "Estimated context exceeds the token budget; no messages were discarded":
                error_message = str(e)
            else:
                error_message = "执行中断，状态未知；请检查运行记录后再操作。"
            await self.run_repo.update_result(
                run.id, status=RunStatus.FAILED, error=error_message
            )
            await self.run_repo.commit()

            # Publish failure
            self.event_bus.publish(
                Event(
                    type=EventType.RUN_FAILED,
                    timestamp=datetime.utcnow(),
                    data={"run_id": run.id, "error": error_message},
                )
            )

            return ExecutionResult(
                run_id=run.id,
                status=RunStatus.FAILED,
                assistant_message=None,
                error=error_message,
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

    async def resume_interrupted(self, run_id: str, answer: Any) -> ExecutionResult:
        """Resume one waiting run; concurrent claims are rejected before graph execution.

        A crash after the claim leaves RUNNING (unknown), which must not be retried blindly.
        """
        if self.checkpoint_path is None:
            raise ValueError("A persistent checkpointer is required for interrupted runs")
        run = await self.run_repo.get(run_id)
        if not run or run.status != RunStatus.WAITING_USER:
            raise ValueError("Run is not waiting for an answer")
        config = {"configurable": {"thread_id": run_id}}
        async with self._open_graph() as graph:
            snapshot = await graph.aget_state(config)
            interruptions = [item for task in snapshot.tasks for item in task.interrupts]
            if len(interruptions) != 1:
                raise ValueError("Waiting checkpoint is missing or ambiguous")
            question = interruptions[0].value
            result = AskUserTool().execute(question, {"user_answer": answer})
            if result.status != "success":
                raise ValueError(result.error)
            if not await self.run_repo.claim_waiting(run_id):
                raise ValueError("Run was already resumed or cancelled")
            final_state = await graph.ainvoke(Command(resume=answer), config=config)
        result = await self._save_graph_result(run_id, final_state)
        await self.run_repo.commit()
        return result

    async def pending_question(self, run_id: str) -> dict:
        """Read the persisted interrupt without advancing the graph."""
        if self.checkpoint_path is None:
            raise ValueError("A persistent checkpointer is required")
        run = await self.run_repo.get(run_id)
        if not run or run.status != RunStatus.WAITING_USER:
            raise ValueError("Run is not waiting for an answer")
        question = await self.checkpoint_question(run_id)
        if question is None:
            raise ValueError("Waiting checkpoint is missing or ambiguous")
        return question

    async def checkpoint_question(self, run_id: str) -> dict | None:
        """Inspect a checkpoint without changing or replaying execution."""
        async with self._open_graph() as graph:
            snapshot = await graph.aget_state({"configurable": {"thread_id": run_id}})
        interruptions = [item for task in snapshot.tasks for item in task.interrupts]
        if len(interruptions) != 1 or snapshot.values.get("run_id") != run_id:
            return None
        return interruptions[0].value

    async def resume_claimed(self, run_id: str, answer: Any) -> ExecutionResult:
        """Continue a run already claimed by the caller in a committed transaction."""
        run = await self.run_repo.get(run_id)
        if not run or run.status != RunStatus.RUNNING:
            raise ValueError("Run has not been claimed for resumption")
        config = {"configurable": {"thread_id": run_id}}
        async with self._open_graph() as graph:
            snapshot = await graph.aget_state(config)
            interruptions = [item for task in snapshot.tasks for item in task.interrupts]
            if len(interruptions) != 1:
                raise ValueError("Waiting checkpoint is missing or ambiguous")
            result = AskUserTool().execute(interruptions[0].value, {"user_answer": answer})
            if result.status != "success":
                raise ValueError(result.error)
            final_state = await graph.ainvoke(Command(resume=answer), config=config)
        result = await self._save_graph_result(run_id, final_state)
        await self.run_repo.commit()
        return result
