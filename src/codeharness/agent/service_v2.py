"""Agent service V2 with LangGraph StateGraph."""
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.graph import AgentGraphBuilder
from codeharness.agent.langchain_utils import (
    langchain_to_model_message,
    model_message_to_langchain,
)
from codeharness.agent.model import (
    ModelMessage,
    ModelProvider,
    model_request_payload,
    model_response_payload,
)
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutionStateUnknown, ToolExecutor
from codeharness.agent.tool_policy import visible_tool_definitions
from codeharness.context.compaction import (
    ContextCompactor,
    deserialize_messages,
)
from codeharness.context.manager import ContextManager
from codeharness.context.memory import MemoryService
from codeharness.context.memory_tools import RememberMemoryTool
from codeharness.context.offloading import ToolResultStore
from codeharness.context.token_counter import (
    BudgetPlanner,
    ContextBudgetExceeded,
    TokenCounter,
)
from codeharness.hooks import HookEvent, HookRegistry
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import (
    ContextSnapshotRepository,
    MemoryJobRepository,
    RunRepository,
    SessionRepository,
)
from codeharness.mcp import McpManager
from codeharness.observability import (
    annotate,
    mark_error,
    run_trace_metrics,
    set_span_inputs,
    set_span_outputs,
    trace_identity,
    traced_span,
    update_trace_summary,
)
from codeharness.planner.manager import PlanManager
from codeharness.planner.tools import UpdatePlanTool
from codeharness.skills.service import SkillService
from codeharness.skills.tools import LoadSkillTool
from codeharness.workspace.builtin_tools import AskUserTool
from codeharness.workspace.tools import ToolDefinition, ToolRegistry


@dataclass
class RunRequest:
    """Request to start a new run."""

    workspace_path: Path
    user_message: str
    session_id: str | None = None
    workspace_id: str | None = "default"
    existing_run_id: str | None = None
    skill_ids: list[str] | None = None
    use_memory: bool = True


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
        context_window: int = 8000,
        snapshot_repo: ContextSnapshotRepository | None = None,
        memory_service: MemoryService | None = None,
        compaction_threshold: float = 0.7,
        keep_recent_turns: int = 10,
        hook_registry: HookRegistry | None = None,
        mcp_manager: McpManager | None = None,
        mcp_manager_owned: bool = True,
        tool_result_store: ToolResultStore | None = None,
        memory_job_repo: MemoryJobRepository | None = None,
        skill_service: SkillService | None = None,
        approval_handler: Callable[[dict, dict], Awaitable[object]] | None = None,
        workspace_path: Path | None = None,
        subagent_manager: Any | None = None,
        planner_manager: PlanManager | None = None,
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
        self.context_window = context_window
        self.snapshot_repo = snapshot_repo
        self.memory_service = memory_service
        if (
            memory_service is not None
            and memory_service.enabled
            and not tool_registry.has_tool(RememberMemoryTool.name)
        ):
            tool_registry.register(RememberMemoryTool(memory_service))
        self.token_counter = TokenCounter(getattr(model_provider, "model", "gpt-4o"))
        self.budget_planner = BudgetPlanner(context_window=context_window)
        self.compactor = ContextCompactor(
            threshold=compaction_threshold,
            keep_recent_turns=keep_recent_turns,
            summary_generator=self._summarize,
        )
        self.hook_registry = hook_registry
        self.mcp_manager = mcp_manager
        self.mcp_manager_owned = mcp_manager_owned
        self.tool_result_store = tool_result_store
        self.memory_job_repo = memory_job_repo
        self.skill_service = skill_service
        self.approval_handler = approval_handler
        self.workspace_path = workspace_path
        self.subagent_manager = subagent_manager
        self.planner_manager = planner_manager
        if (
            planner_manager is not None
            and not tool_registry.has_tool(UpdatePlanTool.name)
        ):
            tool_registry.register(UpdatePlanTool(planner_manager))
        if (
            skill_service is not None
            and not tool_registry.has_tool(LoadSkillTool.name)
        ):
            try:
                if skill_service.auto_skills():
                    tool_registry.register(LoadSkillTool(skill_service))
            except Exception:
                # Skill discovery failures must not make the primary Agent
                # runtime unavailable.
                pass
        self.context_manager = ContextManager(
            snapshot_repo=snapshot_repo,
            token_counter=self.token_counter,
            budget_planner=self.budget_planner,
            compactor=self.compactor,
            model_id=getattr(model_provider, "model", None),
        )

        # Build graph
        self.graph_builder = AgentGraphBuilder(
            model_provider=model_provider,
            tool_registry=tool_registry,
            tool_executor=tool_executor,
            event_bus=event_bus,
            stream_model=stream_model,
            context_window=context_window,
            hook_registry=hook_registry,
            tool_result_store=tool_result_store,
            context_manager=self.context_manager,
            skill_service=skill_service,
            approval_handler=approval_handler,
            workspace_path=workspace_path or Path("."),
            subagent_manager=subagent_manager,
            planner_manager=planner_manager,
        )
        self.graph: Any = self.graph_builder.build()

    async def close(self) -> None:
        """Release extension connections owned by this runtime."""
        if self.mcp_manager is not None and self.mcp_manager_owned:
            await self.mcp_manager.disconnect_all()

    async def _summarize(self, content: str) -> str:
        """Generate a compact summary through the configured model."""
        chunks = [content[index : index + 12000] for index in range(0, len(content), 12000)]
        summaries = []
        for chunk in chunks:
            with traced_span(
                "llm.call",
                "CHAT_MODEL",
                error_code="MODEL_FAILED",
            ) as span:
                messages = [
                    ModelMessage(
                        role="system",
                        content=(
                            "Summarize the earlier coding conversation for future context. "
                            "Preserve decisions, user preferences, changed files, test results, "
                            "unresolved work, and safety constraints. Do not include secrets."
                        ),
                    ),
                    ModelMessage(role="user", content=chunk),
                ]
                set_span_inputs(
                    span,
                    model_request_payload(
                        self.model_provider,
                        messages,
                        None,
                        stream=False,
                    ),
                )
                annotate(
                    span,
                    **{
                        "codeharness.provider.id": getattr(
                            self.model_provider, "provider_id", None
                        ),
                        "codeharness.model.id": getattr(
                            self.model_provider, "model", None
                        ),
                        "codeharness.model.operation": "summarize",
                    },
                )
                try:
                    response = await self.model_provider.generate(
                        messages,
                        temperature=0,
                    )
                except Exception as error:
                    set_span_outputs(
                        span,
                        {
                            "status": "error",
                            "error": str(error),
                        },
                    )
                    raise
                if response.usage is not None:
                    annotate(
                        span,
                        **{
                            "mlflow.chat.tokenUsage": {
                                "input_tokens": response.usage.prompt_tokens,
                                "output_tokens": response.usage.completion_tokens,
                                "total_tokens": response.usage.total_tokens,
                            }
                        },
                    )
                set_span_outputs(span, model_response_payload(response))
            if not response.content:
                raise ValueError("Compaction summary was empty")
            summaries.append(response.content)
        return "\n\n".join(summaries)

    async def _fit_context(
        self,
        messages: list,
        tools: list,
        *,
        session_id: str,
        run_id: str,
    ) -> list:
        prepared = await self.context_manager.prepare(
            messages,
            tools,
            session_id=session_id,
            run_id=run_id,
        )
        return prepared.messages

    async def compact_session(self, session_id: str) -> Any:
        """Force a durable compaction checkpoint for an existing session."""
        if self.snapshot_repo is None:
            raise ValueError("Compaction requires a durable context snapshot repository")
        session = await self.session_repo.get(session_id)
        if session is None:
            raise ValueError(f"Session not found: {session_id}")
        runs = [
            run
            for run in await self.run_repo.list_by_session(
                session_id,
                limit=None,
            )
            if run.status is RunStatus.COMPLETED
        ]
        if not runs:
            raise ValueError("Session has no completed conversation to compact")
        runs.sort(key=lambda run: run.created_at)
        latest_run = runs[-1]
        messages = []
        snapshot = await self.snapshot_repo.latest(session_id)
        if snapshot is not None:
            messages = deserialize_messages(snapshot.snapshot_data)
            cutoff_run = await self.run_repo.get(snapshot.run_id)
            cutoff = cutoff_run.created_at if cutoff_run else None
        else:
            cutoff = None
        for run in runs:
            if cutoff is not None and run.created_at <= cutoff:
                continue
            if run.user_message:
                messages.append(
                    model_message_to_langchain(
                        ModelMessage(role="user", content=run.user_message)
                    )
                )
            if run.result:
                messages.append(
                    model_message_to_langchain(
                        ModelMessage(role="assistant", content=run.result)
                    )
                )
        return await self.context_manager.prepare(
            messages,
            self._tool_definitions(),
            session_id=session_id,
            run_id=latest_run.id,
            force=True,
        )

    def _tool_definitions(self) -> list[ToolDefinition]:
        """Read tool definitions defensively for mocked and real registries."""
        try:
            definitions = self.tool_registry.list_tools()
        except (AttributeError, TypeError):
            return []
        if not isinstance(definitions, list):
            return []
        return visible_tool_definitions(
            (
                definition
                for definition in definitions
                if isinstance(definition, ToolDefinition)
            ),
            getattr(self.tool_executor, "permission_mode", PermissionMode.READ_ONLY),
        )

    async def _save_context_snapshot(self, run_id: str, final_state: dict) -> None:
        if self.snapshot_repo is None:
            return
        run = await self.run_repo.get(run_id)
        if run is None:
            return
        messages = list(
            final_state.get("context_messages", final_state.get("messages", []))
        )
        tools = self._tool_definitions()
        try:
            await self.context_manager.save_view(
                messages,
                tools,
                session_id=run.session_id,
                run_id=run_id,
            )
        except ContextBudgetExceeded:
            # The run itself completed; retain the checkpoint rather than replacing it
            # with a snapshot that cannot be safely loaded next time.
            return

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
        if (
            self.memory_service is not None
            and self.memory_service.enabled
            and self.memory_job_repo is not None
        ):
            run = await self.run_repo.get(run_id)
            if run is not None:
                session = await self.session_repo.get(run.session_id)
                if session is not None and session.workspace_id is not None:
                    await self.memory_job_repo.enqueue_best_effort(
                        workspace_id=session.workspace_id,
                        session_id=session.id,
                        run_id=run_id,
                    )
        await self._save_context_snapshot(run_id, final_state)
        if self.hook_registry is not None:
            await self.hook_registry.trigger(
                HookEvent.AFTER_RUN,
                {
                    "run_id": run_id,
                    "status": RunStatus.COMPLETED,
                    "result": assistant_message,
                    "total_tokens": total_tokens,
                },
            )
        self.event_bus.publish(Event(type=EventType.RUN_COMPLETED, timestamp=datetime.utcnow(), data={"run_id": run_id, "tokens": total_tokens}))
        return ExecutionResult(run_id, RunStatus.COMPLETED, assistant_message, None, total_tokens)

    async def execute(
        self, request: RunRequest, max_iterations: int = 50, load_history: bool = False
    ) -> ExecutionResult:
        """Execute one run inside a root trace without changing business outcomes."""
        with traced_span("agent.run", "AGENT", error_code="AGENT_FAILED") as span:
            set_span_inputs(
                span,
                {
                    "workspace_id": request.workspace_id,
                    "workspace_path": str(request.workspace_path),
                    "session_id": request.session_id,
                    "existing_run_id": request.existing_run_id,
                    "user_message": request.user_message,
                    "max_iterations": max_iterations,
                    "load_history": load_history,
                },
            )
            with run_trace_metrics() as metrics:
                try:
                    result = await self._execute_impl(
                        request,
                        max_iterations=max_iterations,
                        load_history=load_history,
                    )
                except Exception as error:
                    set_span_outputs(
                        span,
                        {
                            "status": "failed",
                            "error": str(error),
                        },
                    )
                    raise
                annotate(
                    span,
                    **{
                        "codeharness.outcome": result.status.value,
                        "codeharness.tokens.total": result.total_tokens,
                    },
                )
                error_code = None
                if result.status == RunStatus.FAILED:
                    error_code = "AGENT_FAILED"
                    mark_error(span, error_code)
                elif result.status == RunStatus.CANCELLED:
                    error_code = "CANCELLED"
                    mark_error(span, error_code)
                update_trace_summary(
                    metrics,
                    outcome=result.status.value,
                    model=getattr(self.model_provider, "model", None),
                    error_code=error_code,
                )
                set_span_outputs(
                    span,
                    {
                        "run_id": result.run_id,
                        "status": result.status.value,
                        "assistant_message": result.assistant_message,
                        "error": result.error,
                        "total_tokens": result.total_tokens,
                        "question": result.question,
                    },
                )
                return result

    async def _execute_impl(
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

        trace_identity(run.id, session.id, request.workspace_id, "initial")

        # Publish start event
        self.event_bus.publish(
            Event(
                type=EventType.RUN_STARTED,
                timestamp=datetime.utcnow(),
                data={"run_id": run.id, "message": request.user_message},
            )
        )
        if self.hook_registry is not None:
            await self.hook_registry.trigger(
                HookEvent.BEFORE_RUN,
                {
                    "run_id": run.id,
                    "session_id": session.id,
                    "workspace_id": request.workspace_id,
                    "user_message": request.user_message,
                },
            )

        try:
            if self.skill_service is not None:
                manual_skills = self.skill_service.activate_manual(request.skill_ids)
            elif request.skill_ids:
                raise ValueError("Skills are unavailable for this runtime")
            else:
                manual_skills = []

            # Load session history if continuing conversation
            messages = []
            if load_history and request.session_id:
                snapshot_cutoff = None
                if self.snapshot_repo is not None:
                    snapshot = await self.snapshot_repo.latest(session.id)
                    if snapshot is not None:
                        try:
                            messages = deserialize_messages(snapshot.snapshot_data)
                            cutoff_run = await self.run_repo.get(snapshot.run_id)
                            snapshot_cutoff = cutoff_run.created_at if cutoff_run else None
                        except (ValueError, TypeError, KeyError):
                            messages = []
                            snapshot_cutoff = None
                # Load past runs excluding current one to prevent duplication
                past_runs = await self.run_repo.list_by_session(
                    session.id, limit=None, exclude_run_id=run.id
                )

                # Sort by created_at (oldest first) to build chronological history
                past_runs.sort(key=lambda r: r.created_at)

                # Build message history
                for past_run in past_runs:
                    if snapshot_cutoff is not None and past_run.created_at <= snapshot_cutoff:
                        continue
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
            if (
                request.use_memory
                and self.memory_service is not None
                and request.workspace_id is not None
            ):
                block = await self.memory_service.context_block(
                    query=request.user_message,
                    workspace_id=request.workspace_id,
                    session_id=session.id,
                )
                if block:
                    all_messages.insert(
                        0,
                        HumanMessage(
                            content=block,
                            name="codeharness_long_term_memory",
                        ),
                    )
            all_messages = await self._fit_context(
                all_messages,
                self._tool_definitions(),
                session_id=session.id,
                run_id=run.id,
            )

            initial_state: AgentState = {
                "messages": all_messages,
                "context_messages": all_messages,
                "activated_skills": manual_skills,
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
            elif isinstance(e, ContextBudgetExceeded):
                error_message = str(e)
            else:
                error_message = "执行中断，状态未知；请检查运行记录后再操作。"
            await self.run_repo.update_result(
                run.id, status=RunStatus.FAILED, error=error_message
            )
            await self.run_repo.commit()

            # Publish failure
            if self.hook_registry is not None:
                await self.hook_registry.trigger(
                    HookEvent.RUN_FAILED,
                    {
                        "run_id": run.id,
                        "error": error_message,
                        "exception": type(e).__name__,
                    },
                )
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
        session = await self.session_repo.get(run.session_id)
        with traced_span("agent.run", "AGENT", error_code="AGENT_FAILED") as span:
            set_span_inputs(
                span,
                {
                    "run_id": run_id,
                    "session_id": run.session_id,
                    "workspace_id": session.workspace_id if session is not None else None,
                    "user_answer": answer,
                    "attempt": "resume",
                },
            )
            with run_trace_metrics() as metrics:
                trace_identity(
                    run_id,
                    run.session_id,
                    session.workspace_id if session is not None else None,
                    "resume",
                )
                annotate(span, **{"codeharness.agent.attempt": "resume"})
                config = {"configurable": {"thread_id": run_id}}
                async with self._open_graph() as graph:
                    snapshot = await graph.aget_state(config)
                    interruptions = [item for task in snapshot.tasks for item in task.interrupts]
                    if len(interruptions) != 1:
                        raise ValueError("Waiting checkpoint is missing or ambiguous")
                    question = interruptions[0].value
                    set_span_inputs(
                        span,
                        {
                            "run_id": run_id,
                            "session_id": run.session_id,
                            "workspace_id": session.workspace_id if session is not None else None,
                            "question": question,
                            "user_answer": answer,
                            "attempt": "resume",
                        },
                    )
                    answer_result = AskUserTool().execute(question, {"user_answer": answer})
                    if answer_result.status != "success":
                        raise ValueError(answer_result.error)
                    if not await self.run_repo.claim_waiting(run_id):
                        raise ValueError("Run was already resumed or cancelled")
                    final_state = await graph.ainvoke(Command(resume=answer), config=config)
                result = await self._save_graph_result(run_id, final_state)
                await self.run_repo.commit()
                annotate(
                    span,
                    **{
                        "codeharness.outcome": result.status.value,
                        "codeharness.tokens.total": result.total_tokens,
                    },
                )
                error_code = None
                if result.status == RunStatus.FAILED:
                    error_code = "AGENT_FAILED"
                    mark_error(span, error_code)
                elif result.status == RunStatus.CANCELLED:
                    error_code = "CANCELLED"
                    mark_error(span, error_code)
                update_trace_summary(
                    metrics,
                    outcome=result.status.value,
                    model=getattr(self.model_provider, "model", None),
                    error_code=error_code,
                )
                set_span_outputs(
                    span,
                    {
                        "run_id": result.run_id,
                        "status": result.status.value,
                        "assistant_message": result.assistant_message,
                        "error": result.error,
                        "total_tokens": result.total_tokens,
                        "question": result.question,
                    },
                )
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
        session = await self.session_repo.get(run.session_id)
        with traced_span("agent.run", "AGENT", error_code="AGENT_FAILED") as span:
            set_span_inputs(
                span,
                {
                    "run_id": run_id,
                    "session_id": run.session_id,
                    "workspace_id": session.workspace_id if session is not None else None,
                    "user_answer": answer,
                    "attempt": "resume",
                },
            )
            with run_trace_metrics() as metrics:
                trace_identity(
                    run_id,
                    run.session_id,
                    session.workspace_id if session is not None else None,
                    "resume",
                )
                annotate(span, **{"codeharness.agent.attempt": "resume"})
                config = {"configurable": {"thread_id": run_id}}
                async with self._open_graph() as graph:
                    snapshot = await graph.aget_state(config)
                    interruptions = [item for task in snapshot.tasks for item in task.interrupts]
                    if len(interruptions) != 1:
                        raise ValueError("Waiting checkpoint is missing or ambiguous")
                    question = interruptions[0].value
                    set_span_inputs(
                        span,
                        {
                            "run_id": run_id,
                            "session_id": run.session_id,
                            "workspace_id": session.workspace_id if session is not None else None,
                            "question": question,
                            "user_answer": answer,
                            "attempt": "resume",
                        },
                    )
                    answer_result = AskUserTool().execute(
                        question,
                        {"user_answer": answer},
                    )
                    if answer_result.status != "success":
                        raise ValueError(answer_result.error)
                    final_state = await graph.ainvoke(Command(resume=answer), config=config)
                result = await self._save_graph_result(run_id, final_state)
                await self.run_repo.commit()
                annotate(
                    span,
                    **{
                        "codeharness.outcome": result.status.value,
                        "codeharness.tokens.total": result.total_tokens,
                    },
                )
                error_code = None
                if result.status == RunStatus.FAILED:
                    error_code = "AGENT_FAILED"
                    mark_error(span, error_code)
                elif result.status == RunStatus.CANCELLED:
                    error_code = "CANCELLED"
                    mark_error(span, error_code)
                update_trace_summary(
                    metrics,
                    outcome=result.status.value,
                    model=getattr(self.model_provider, "model", None),
                    error_code=error_code,
                )
                set_span_outputs(
                    span,
                    {
                        "run_id": result.run_id,
                        "status": result.status.value,
                        "assistant_message": result.assistant_message,
                        "error": result.error,
                        "total_tokens": result.total_tokens,
                        "question": result.question,
                    },
                )
                return result
