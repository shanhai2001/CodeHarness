"""Utility functions for LangGraph integration."""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from codeharness.agent.model import ModelMessage


def model_message_to_langchain(msg: ModelMessage):
    """
    Convert ModelMessage to LangChain message format.

    Args:
        msg: ModelMessage to convert

    Returns:
        LangChain message object
    """
    if msg.role == "system":
        return SystemMessage(content=msg.content or "")
    elif msg.role == "user":
        return HumanMessage(content=msg.content or "")
    elif msg.role == "assistant":
        # Assistant message with or without tool calls
        kwargs = {"content": msg.content or ""}
        if msg.tool_calls:
            kwargs["additional_kwargs"] = {"tool_calls": msg.tool_calls}
        return AIMessage(**kwargs)
    elif msg.role == "tool":
        return ToolMessage(
            content=msg.content or "",
            tool_call_id=msg.tool_call_id or "",
            name=msg.name or "",
        )
    else:
        raise ValueError(f"Unknown message role: {msg.role}")


def langchain_to_model_message(lc_msg) -> ModelMessage:
    """
    Convert LangChain message to ModelMessage.

    Args:
        lc_msg: LangChain message

    Returns:
        ModelMessage
    """
    if isinstance(lc_msg, SystemMessage):
        return ModelMessage(role="system", content=lc_msg.content)
    elif isinstance(lc_msg, HumanMessage):
        return ModelMessage(role="user", content=lc_msg.content)
    elif isinstance(lc_msg, AIMessage):
        tool_calls = lc_msg.additional_kwargs.get("tool_calls")
        return ModelMessage(
            role="assistant",
            content=lc_msg.content if lc_msg.content else None,
            tool_calls=tool_calls,
        )
    elif isinstance(lc_msg, ToolMessage):
        return ModelMessage(
            role="tool",
            content=lc_msg.content,
            tool_call_id=lc_msg.tool_call_id,
            name=lc_msg.name,
        )
    else:
        raise ValueError(f"Unknown LangChain message type: {type(lc_msg)}")
