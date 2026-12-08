"""LangGraph StateGraph builder for agent execution."""
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from typing import Any

from langgraph.graph import StateGraph

from codeharness.agent.events import EventBus
from codeharness.agent.model import ModelProvider
from codeharness.agent.nodes import model_node, should_continue, tool_node
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.context.manager import ContextManager
from codeharness.context.offloading import ToolResultStore
from codeharness.hooks import HookRegistry
from codeharness.infrastructure.models import PermissionMode
from codeharness.planner.manager import PlanManager
from codeharness.skills.service import SkillService
from codeharness.workspace.tools import ToolRegistry


class AgentGraphBuilder:
    """Builder for agent StateGraph."""

    def __init__(
        self,
        model_provider: ModelProvider,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        event_bus: EventBus,
        stream_model: bool = False,
        context_window: int = 8000,
        hook_registry: HookRegistry | None = None,
        tool_result_store: ToolResultStore | None = None,
        context_manager: ContextManager | None = None,
        skill_service: SkillService | None = None,
        approval_handler: Callable[[dict, dict], Awaitable[object]] | None = None,
        workspace_path: Path | None = None,
        subagent_manager: Any | None = None,
        planner_manager: PlanManager | None = None,
    ) -> None:
        """
        Initialize graph builder.

        Args:
            model_provider: LLM provider
            tool_registry: Tool registry
            tool_executor: Tool executor
            event_bus: Event bus
        """
        self.model_provider = model_provider
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor
        self.event_bus = event_bus
        self.stream_model = stream_model
        self.context_window = context_window
        self.hook_registry = hook_registry
        self.tool_result_store = tool_result_store
        self.context_manager = context_manager
        self.skill_service = skill_service
        self.approval_handler = approval_handler
        self.workspace_path = workspace_path
        self.subagent_manager = subagent_manager
        self.planner_manager = planner_manager

    def build(self, checkpoint_path: str | None = None, checkpointer=None):
        """
        Build the agent StateGraph.

        Args:
            checkpoint_path: Path to SQLite checkpoint database

        Returns:
            Compiled graph
        """
        # Create graph
        workflow = StateGraph(AgentState)

        # Create bound node functions
        model_fn = partial(
            model_node,
            model_provider=self.model_provider,
            tool_registry=self.tool_registry,
            event_bus=self.event_bus,
            stream_model=self.stream_model,
            context_window=self.context_window,
            hook_registry=self.hook_registry,
            context_manager=self.context_manager,
            skill_service=self.skill_service,
            planner_manager=self.planner_manager,
            permission_mode=getattr(
                self.tool_executor,
                "permission_mode",
                PermissionMode.READ_ONLY,
            ),
        )

        tool_fn = partial(
            tool_node,
            tool_executor=self.tool_executor,
            event_bus=self.event_bus,
            hook_registry=self.hook_registry,
            tool_result_store=self.tool_result_store,
            approval_handler=self.approval_handler,
            workspace_path=self.workspace_path,
            subagent_manager=self.subagent_manager,
        )

        # Add nodes
        workflow.add_node("model", model_fn)
        workflow.add_node("tool", tool_fn)

        # Set entry point
        workflow.set_entry_point("model")

        # Add conditional edges
        workflow.add_conditional_edges(
            "model",
            should_continue,
            {
                "tool": "tool",
                "model": "model",
                "__end__": "__end__",
            },
        )

        workflow.add_conditional_edges(
            "tool",
            should_continue,
            {
                "tool": "tool",
                "model": "model",
                "__end__": "__end__",
            },
        )

        if checkpoint_path:
            raise ValueError("Open the SQLite checkpointer before building the graph")

        return workflow.compile(checkpointer=checkpointer)
