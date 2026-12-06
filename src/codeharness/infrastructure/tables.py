"""SQLAlchemy table definitions."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all ORM models."""

    pass


class WorkspaceTable(Base):
    """Workspace table."""

    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    root_path: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    permission_mode: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "permission_mode IN ('read-only', 'workspace-write', 'trusted')",
            name="check_permission_mode",
        ),
    )


class SessionTable(Base):
    """Session table."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("workspaces.id"), nullable=True
    )
    agent_id: Mapped[str] = mapped_column(String, nullable=False)
    thread_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_sessions_workspace", "workspace_id", "updated_at"),
    )


class RunTable(Base):
    """Run table."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String, ForeignKey("sessions.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String, nullable=False)
    user_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage_total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('CREATED', 'RUNNING', 'WAITING_USER', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="check_status",
        ),
        Index("idx_runs_session", "session_id", "created_at"),
        Index(
            "idx_runs_status",
            "status",
            sqlite_where=text("status IN ('RUNNING', 'WAITING_USER')"),
        ),
    )


class AgentRunTable(Base):
    """Immutable authorization selected for an agent run."""

    __tablename__ = "agent_runs"
    run_id: Mapped[str] = mapped_column(String, ForeignKey("runs.id"), primary_key=True)
    permission_mode: Mapped[str] = mapped_column(String, nullable=False)
    model_id: Mapped[str | None] = mapped_column(String, nullable=True)
    provider_config_id: Mapped[str | None] = mapped_column(String, nullable=True)
    reasoning_effort: Mapped[str | None] = mapped_column(String, nullable=True)
    omit_temperature: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resume_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_tool_call_id: Mapped[str | None] = mapped_column(String, nullable=True)
    __table_args__ = (CheckConstraint("permission_mode IN ('read-only', 'workspace-write')", name="check_agent_run_mode"),)


class ModelProviderTable(Base):
    """Provider connection without any secret material."""

    __tablename__ = "model_providers"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    base_url: Mapped[str] = mapped_column(String, nullable=False)
    api_format: Mapped[str] = mapped_column(String, nullable=False)
    auth_type: Mapped[str] = mapped_column(String, nullable=False)
    metadata_provider_id: Mapped[str | None] = mapped_column(String, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    preset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        CheckConstraint("api_format IN ('openai-chat')", name="check_provider_api_format"),
        CheckConstraint("auth_type IN ('bearer', 'none')", name="check_provider_auth_type"),
    )


class ConfiguredModelTable(Base):
    """Persisted model metadata for a provider connection."""

    __tablename__ = "configured_models"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    provider_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("model_providers.id", ondelete="CASCADE"),
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    origin: Mapped[str] = mapped_column(String, nullable=False)
    availability: Mapped[str] = mapped_column(String, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reasoning_supported: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reasoning_options: Mapped[str | None] = mapped_column(Text, nullable=True)
    reasoning_default: Mapped[str | None] = mapped_column(String, nullable=True)
    model_metadata: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint("provider_id", "model_id", name="uq_configured_model_provider_model"),
        Index("idx_configured_models_provider", "provider_id", "display_name"),
        CheckConstraint("origin IN ('discovered', 'manual')", name="check_model_origin"),
        CheckConstraint(
            "availability IN ('available', 'not_found', 'unknown')",
            name="check_model_availability",
        ),
    )


class MessageTable(Base):
    """Message table."""

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, ForeignKey("runs.id"), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint("run_id", "ordinal", name="uq_message_run_ordinal"),
        Index("idx_messages_run", "run_id", "ordinal"),
        CheckConstraint(
            "role IN ('user', 'assistant', 'tool')",
            name="check_role",
        ),
    )


class ToolExecutionTable(Base):
    """Tool execution table."""

    __tablename__ = "tool_executions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, ForeignKey("runs.id"), nullable=False)
    tool_call_id: Mapped[str] = mapped_column(String, nullable=False)
    tool_name: Mapped[str] = mapped_column(String, nullable=False)
    arguments_hash: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("run_id", "tool_call_id", name="uq_tool_run_call_id"),
        Index("idx_tool_executions_run", "run_id", "created_at"),
        Index(
            "idx_tool_executions_status",
            "status",
            sqlite_where=text("status IN ('RUNNING', 'UNKNOWN')"),
        ),
        CheckConstraint(
            "status IN ('PREPARED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'UNKNOWN')",
            name="check_status",
        ),
    )


class InteractionTable(Base):
    """Interaction table."""

    __tablename__ = "interactions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, ForeignKey("runs.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index(
            "idx_interactions_run_pending",
            "run_id",
            sqlite_where=text("status = 'PENDING'"),
        ),
        CheckConstraint(
            "kind IN ('single_choice', 'multi_choice', 'text', 'approval')",
            name="check_kind",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'ANSWERED')",
            name="check_status",
        ),
    )


class EventTable(Base):
    """Event table."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, ForeignKey("runs.id"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String, nullable=False)
    data: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint("run_id", "sequence", name="uq_event_run_sequence"),
        Index("idx_events_run", "run_id", "sequence"),
    )
