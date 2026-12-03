"""LangGraph StateGraph builder for agent execution."""
from functools import partial

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import StateGraph

from codeharness.agent.events import EventBus
from codeharness.agent.model import ModelProvider
from codeharness.agent.nodes import model_node, should_continue, tool_node
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.workspace.tools import ToolRegistry


class AgentGraphBuilder:
    """Builder for agent StateGraph."""

    def __init__(
        self,
        model_provider: ModelProvider,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        event_bus: EventBus,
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

    def build(self, checkpoint_path: str | None = None):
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
        )

        tool_fn = partial(
            tool_node,
            tool_executor=self.tool_executor,
            event_bus=self.event_bus,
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

        # Compile with checkpointer
        checkpointer = None
        if checkpoint_path:
            checkpointer = AsyncSqliteSaver.from_conn_string(checkpoint_path)

        return workflow.compile(checkpointer=checkpointer)
