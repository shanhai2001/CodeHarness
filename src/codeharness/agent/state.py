"""LangGraph state definition for agent execution."""
from typing import Annotated, TypedDict

from langgraph.graph import add_messages

from codeharness.agent.model import ModelMessage
from codeharness.workspace.tools import ToolCall


class AgentState(TypedDict):
    """
    State for the agent execution graph.

    This state is passed through the StateGraph nodes and updated
    at each step of the execution.
    """

    # Messages with automatic append behavior
    messages: Annotated[list[ModelMessage], add_messages]

    # Skills loaded for this run. Each item is a JSON-safe activation snapshot.
    activated_skills: list[dict[str, str]]

    # Budgeted view supplied to the model. Unlike messages, this value is
    # replaced when compaction occurs while the original history is retained.
    context_messages: list

    # Tool calls pending execution
    pending_tool_calls: list[ToolCall]

    # Iteration tracking
    iteration: int
    max_iterations: int

    # Session context
    workspace_id: str | None
    session_id: str
    run_id: str

    # Execution metadata
    total_tokens: int
    error: str | None
