"""Session history management for multi-turn conversations."""
from datetime import datetime
from typing import Any

from langchain_core.messages import BaseMessage

from codeharness.agent.langchain_utils import (
    langchain_to_model_message,
    model_message_to_langchain,
)
from codeharness.agent.model import ModelMessage
from codeharness.infrastructure.models import Run
from codeharness.infrastructure.repositories import RunRepository


class SessionHistory:
    """
    Manages conversation history for a session.

    Loads past messages from database and provides them for context.
    """

    def __init__(self, session_id: str, run_repo: RunRepository) -> None:
        """
        Initialize session history.

        Args:
            session_id: Session ID
            run_repo: Run repository for loading history
        """
        self.session_id = session_id
        self.run_repo = run_repo
        self._messages: list[BaseMessage] = []
        self._loaded = False

    async def load(self, limit: int = 10) -> None:
        """
        Load conversation history from database.

        Args:
            limit: Maximum number of past runs to load
        """
        if self._loaded:
            return

        # Get past runs for this session
        runs = await self.run_repo.list_by_session(self.session_id, limit=limit)

        # Sort by created_at (oldest first)
        runs.sort(key=lambda r: r.created_at)

        # Build message history
        for run in runs:
            # Add user message
            if run.user_message:
                user_msg = ModelMessage(role="user", content=run.user_message)
                self._messages.append(model_message_to_langchain(user_msg))

            # Add assistant response (if completed)
            if run.result:
                assistant_msg = ModelMessage(role="assistant", content=run.result)
                self._messages.append(model_message_to_langchain(assistant_msg))

        self._loaded = True

    def get_messages(self) -> list[BaseMessage]:
        """
        Get conversation history as LangChain messages.

        Returns:
            List of messages
        """
        return self._messages.copy()

    def add_message(self, message: BaseMessage) -> None:
        """
        Add a message to history.

        Args:
            message: Message to add
        """
        self._messages.append(message)

    def get_context_summary(self) -> dict[str, Any]:
        """
        Get summary of conversation context.

        Returns:
            Dict with context metadata
        """
        return {
            "total_messages": len(self._messages),
            "user_messages": sum(
                1 for msg in self._messages
                if langchain_to_model_message(msg).role == "user"
            ),
            "assistant_messages": sum(
                1 for msg in self._messages
                if langchain_to_model_message(msg).role == "assistant"
            ),
            "loaded": self._loaded,
        }


class ContextWindowManager:
    """
    Manages context window for token limits.

    Trims messages to fit within model's context window.
    """

    def __init__(self, max_tokens: int = 8000) -> None:
        """
        Initialize context window manager.

        Args:
            max_tokens: Maximum context tokens (approximate)
        """
        self.max_tokens = max_tokens

    def trim_messages(
        self, messages: list[BaseMessage], system_message: BaseMessage | None = None
    ) -> list[BaseMessage]:
        """
        Trim messages to fit context window.

        Strategy:
        - Keep system message (if any)
        - Keep most recent messages
        - Estimate ~4 chars per token

        Args:
            messages: Messages to trim
            system_message: System message to always keep

        Returns:
            Trimmed message list
        """
        if not messages:
            return []

        result = []

        # Always include system message
        if system_message:
            result.append(system_message)

        # Estimate tokens (rough: 4 chars per token)
        def estimate_tokens(msg: BaseMessage) -> int:
            model_msg = langchain_to_model_message(msg)
            content_len = len(model_msg.content or "")
            # Add overhead for role, metadata, etc.
            return (content_len // 4) + 50

        # Reserve tokens for system message
        used_tokens = estimate_tokens(system_message) if system_message else 0

        # Add messages from most recent, working backwards
        for msg in reversed(messages):
            msg_tokens = estimate_tokens(msg)
            if used_tokens + msg_tokens <= self.max_tokens:
                result.insert(1 if system_message else 0, msg)
                used_tokens += msg_tokens
            else:
                # Context window full
                break

        return result

    def should_trim(self, messages: list[BaseMessage]) -> bool:
        """
        Check if messages need trimming.

        Args:
            messages: Messages to check

        Returns:
            True if trimming needed
        """
        total_tokens = sum(
            len(langchain_to_model_message(msg).content or "") // 4 + 50
            for msg in messages
        )
        return total_tokens > self.max_tokens
