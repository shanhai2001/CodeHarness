"""LangGraph nodes for agent execution."""
from datetime import datetime
from contextlib import aclosing
from langgraph.types import interrupt

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.langchain_utils import (
    langchain_to_model_message,
    model_message_to_langchain,
)
from codeharness.agent.model import ModelMessage, ModelProvider, ModelResponse
from codeharness.agent.session_manager import ContextWindowManager
from codeharness.agent.state import AgentState
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.agent.tool_parser import parse_tool_calls, tool_definition_to_openai, validate_tool_arguments
from codeharness.workspace.tools import ToolDefinition
from codeharness.workspace.tools import ToolRegistry


async def model_node(
    state: AgentState,
    model_provider: ModelProvider,
    tool_registry: ToolRegistry,
    event_bus: EventBus,
    stream_model: bool = False,
) -> dict:
    """
    Call the LLM model with current state.

    Args:
        state: Current agent state
        model_provider: LLM provider
        tool_registry: Available tools
        event_bus: Event bus for notifications

    Returns:
        State updates (messages, pending_tool_calls, etc.)
    """
    if ContextWindowManager(max_tokens=8000).should_trim(state["messages"]):
        raise ValueError("Estimated context exceeds the token budget; no messages were discarded")

    # Publish event
    event_bus.publish(
        Event(
            type=EventType.MODEL_STARTED,
            timestamp=datetime.utcnow(),
            data={"run_id": state["run_id"], "iteration": state["iteration"]},
        )
    )

    # Convert LangChain messages to ModelMessage for our provider
    model_messages = [langchain_to_model_message(msg) for msg in state["messages"]]

    # Get tool definitions
    tool_definitions = tool_registry.list_tools()
    openai_tools = [tool_definition_to_openai(td) for td in tool_definitions]

    # Call model
    if stream_model:
        response = None
        async with aclosing(model_provider.stream_response(messages=model_messages, tools=openai_tools or None)) as stream:
            async for item in stream:
                if isinstance(item, str):
                    event_bus.publish(Event(type=EventType.MODEL_STREAM_CHUNK, timestamp=datetime.utcnow(), data={"run_id": state["run_id"], "text": item}))
                elif isinstance(item, ModelResponse):
                    response = item
        if response is None:
            raise ValueError("Model stream ended without a complete response")
    else:
        response = await model_provider.generate(messages=model_messages, tools=openai_tools or None)

    # Create assistant message
    assistant_message = ModelMessage(
        role="assistant",
        content=response.content,
        tool_calls=response.tool_calls,
    )

    # Convert to LangChain format for state
    lc_assistant_message = model_message_to_langchain(assistant_message)

    # Parse tool calls
    tool_calls = []
    if response.tool_calls:
        tool_calls = parse_tool_calls(response.tool_calls)

    # Update token usage
    total_tokens = state.get("total_tokens", 0)
    if response.usage:
        total_tokens += response.usage.total_tokens

    # Publish completion event
    event_bus.publish(
        Event(
            type=EventType.MODEL_COMPLETED,
            timestamp=datetime.utcnow(),
            data={
                "run_id": state["run_id"],
                "content": response.content,
                "tool_calls": len(tool_calls),
                "tokens": response.usage.total_tokens if response.usage else 0,
            },
        )
    )

    return {
        "messages": [lc_assistant_message],
        "pending_tool_calls": tool_calls,
        "total_tokens": total_tokens,
        "iteration": state["iteration"] + 1,
    }


async def tool_node(
    state: AgentState,
    tool_executor: ToolExecutor,
    event_bus: EventBus,
) -> dict:
    """
    Execute pending tool calls.

    Args:
        state: Current agent state
        tool_executor: Tool executor
        event_bus: Event bus for notifications

    Returns:
        State updates (messages, pending_tool_calls cleared)
    """
    tool_messages = []

    # Allow a checkpoint between tools before an interrupt can occur.
    for tool_call in state["pending_tool_calls"][:1]:
        # Publish start event
        event_bus.publish(
            Event(
                type=EventType.TOOL_STARTED,
                timestamp=datetime.utcnow(),
                data={
                    "run_id": state["run_id"],
                    "tool": tool_call.name,
                    "arguments": tool_call.arguments,
                },
            )
        )

        context = {"run_id": state["run_id"], "session_id": state["session_id"]}
        if tool_call.name == "ask_user" and tool_executor.authorize(tool_call, state["workspace_id"]).action == "allow":
            tool = tool_executor.tool_registry.get("ask_user")
            try:
                question = validate_tool_arguments(ToolDefinition(tool.name, tool.description, tool.parameters), tool_call.arguments)
                if question["kind"] != "text" and not question["options"]:
                    raise ValueError("Choice questions require options")
            except (ValueError, TypeError):
                question = None
            if question is not None:
                context["user_answer"] = interrupt({"tool_call_id": tool_call.id, **question})

        # Execute tool
        result = await tool_executor.execute(
            tool_call,
            workspace_id=state["workspace_id"],
            context=context,
        )

        # Create tool result message
        if result.status == "success":
            content = str(result.content)
            event_bus.publish(
                Event(
                    type=EventType.TOOL_COMPLETED,
                    timestamp=datetime.utcnow(),
                    data={
                        "run_id": state["run_id"],
                        "tool": tool_call.name,
                        "result": result.content,
                    },
                )
            )
        else:
            content = f"Error: {result.error}"
            event_bus.publish(
                Event(
                    type=EventType.TOOL_FAILED,
                    timestamp=datetime.utcnow(),
                    data={
                        "run_id": state["run_id"],
                        "tool": tool_call.name,
                        "error": result.error,
                    },
                )
            )

        tool_message = ModelMessage(
            role="tool",
            content=content,
            tool_call_id=tool_call.id,
            name=tool_call.name,
        )

        # Convert to LangChain format
        lc_tool_message = model_message_to_langchain(tool_message)
        tool_messages.append(lc_tool_message)

    return {
        "messages": tool_messages,
        "pending_tool_calls": state["pending_tool_calls"][1:],
    }


def should_continue(state: AgentState) -> str:
    """
    Routing function to determine next step.

    Args:
        state: Current agent state

    Returns:
        Next node name: "tool", "model", or "__end__"
    """
    # Check iteration limit
    if state["iteration"] >= state["max_iterations"]:
        return "__end__"

    # Check for pending tool calls
    if state["pending_tool_calls"]:
        return "tool"

    # Check last message
    if state["messages"]:
        last_message = state["messages"][-1]

        # Convert to ModelMessage to check
        try:
            model_msg = langchain_to_model_message(last_message)

            # If assistant with tool calls, go to tool
            if model_msg.role == "assistant" and model_msg.tool_calls:
                return "tool"

            # If tool result, go back to model
            if model_msg.role == "tool":
                return "model"

            # If assistant without tool calls, we're done
            if model_msg.role == "assistant" and not model_msg.tool_calls:
                return "__end__"
        except Exception:
            # If conversion fails, end
            return "__end__"

    # Default: continue to model
    return "model"
