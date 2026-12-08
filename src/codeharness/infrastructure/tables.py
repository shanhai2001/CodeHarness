"""SQLAlchemy table definitions."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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
    parent_run_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("runs.id"),
        nullable=True,
    )
    agent_type: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="main",
        server_default="main",
    )
    isolation: Mapped[str | None] = mapped_column(String, nullable=True)
    worktree_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    worktree_branch: Mapped[str | None] = mapped_column(String, nullable=True)
    worktree_base_commit: Mapped[str | None] = mapped_column(String, nullable=True)
    worktree_changed_files: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="[]",
        server_default="[]",
    )
    worktree_cleaned: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )
    worktree_warnings: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="[]",
        server_default="[]",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('CREATED', 'RUNNING', 'WAITING_USER', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="check_status",
        ),
        Index("idx_runs_session", "session_id", "created_at"),
        Index("idx_runs_parent", "parent_run_id", "created_at"),
        Index(
            "idx_runs_status",
            "status",
            sqlite_where=text("status IN ('RUNNING', 'WAITING_USER')"),
        ),
    )


class RunPlanTable(Base):
    """Latest DAG plan snapshot for one run; no historical versions are kept."""

    __tablename__ = "run_plans"

    run_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    plan_data: Mapped[str] = mapped_column(Text, nullable=False)
    retired_task_ids: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="[]",
        server_default="[]",
    )
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AgentRunTable(Base):
    """Immutable authorization selected for an agent run."""

    __tablename__ = "agent_runs"
    run_id: Mapped[str] = mapped_column(String, ForeignKey("runs.id"), primary_key=True)
    permission_mode: Mapped[str] = mapped_column(String, nullable=False)
    model_id: Mapped[str | None] = mapped_column(String, nullable=True)
    provider_config_id: Mapped[str | None] = mapped_column(String, nullable=True)
    reasoning_effort: Mapped[str | None] = mapped_column(String, nullable=True)
    omit_temperature: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    skill_ids: Mapped[str | None] = mapped_column(Text, nullable=True)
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


class MemoryTable(Base):
    """Long-term memory metadata and candidate approval state."""

    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True
    )
    scope: Mapped[str] = mapped_column(String, nullable=False, default="project")
    scope_id: Mapped[str] = mapped_column(String, nullable=False)
    type: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_run_id: Mapped[str | None] = mapped_column(String, nullable=True)
    evidence_refs: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    status: Mapped[str] = mapped_column(String, nullable=False)
    backend_id: Mapped[str | None] = mapped_column(String, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    applicable_conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_fingerprint: Mapped[str | None] = mapped_column(String, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    embedding: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "scope IN ('project', 'user')",
            name="check_memory_scope",
        ),
        CheckConstraint(
            "status IN ('candidate', 'verified', 'deprecated')",
            name="check_memory_status",
        ),
        UniqueConstraint("source_run_id", "content", name="uq_memory_source_content"),
        Index("idx_memories_workspace_status", "workspace_id", "status", "updated_at"),
        Index("idx_memories_scope_status", "workspace_id", "scope", "status"),
        Index("idx_memories_user_scope_status", "scope_id", "status", "updated_at"),
    )


class ContextSnapshotTable(Base):
    """Persisted compacted conversation context."""

    __tablename__ = "context_snapshots"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot_data: Mapped[str] = mapped_column(Text, nullable=False)
    source_message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_kept_message_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    previous_snapshot_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tokens_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_id: Mapped[str | None] = mapped_column(String, nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_context_snapshots_session", "session_id", "created_at"),
    )


class MemorySettingsTable(Base):
    """Single-row long-term memory configuration."""

    __tablename__ = "memory_settings"

    id: Mapped[str] = mapped_column(String, primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    embedding_model_config_id: Mapped[str | None] = mapped_column(String, nullable=True)
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extraction_model_config_id: Mapped[str | None] = mapped_column(String, nullable=True)
    user_scope_id: Mapped[str] = mapped_column(String, nullable=False, default="local")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class SubagentSettingsTable(Base):
    """Single-row subagent scheduling feature setting."""

    __tablename__ = "subagent_settings"

    id: Mapped[str] = mapped_column(String, primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MemoryJobTable(Base):
    """Durable, idempotent completed-run extraction queue."""

    __tablename__ = "memory_jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="check_memory_job_status",
        ),
        Index("idx_memory_jobs_status", "status", "created_at"),
    )


class SkillTable(Base):
    """Installed skill definition."""

    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    version: Mapped[str] = mapped_column(String, nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    installed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class McpServerTable(Base):
    """Persisted MCP server configuration."""

    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    config: Mapped[str] = mapped_column(Text, nullable=False)
    trusted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_mcp_servers_enabled", "enabled", "created_at"),
    )
