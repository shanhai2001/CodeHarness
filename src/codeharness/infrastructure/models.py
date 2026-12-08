"""Domain models for CodeHarness."""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class PermissionMode(str, Enum):
    """Workspace permission modes."""

    READ_ONLY = "read-only"
    WORKSPACE_WRITE = "workspace-write"
    TRUSTED = "trusted"


class RunStatus(str, Enum):
    """Run execution status."""

    CREATED = "CREATED"
    RUNNING = "RUNNING"
    WAITING_USER = "WAITING_USER"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ToolExecutionStatus(str, Enum):
    """Tool execution status."""

    PREPARED = "PREPARED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


class InteractionKind(str, Enum):
    """User interaction types."""

    SINGLE_CHOICE = "single_choice"
    MULTI_CHOICE = "multi_choice"
    TEXT = "text"
    APPROVAL = "approval"


class InteractionStatus(str, Enum):
    """Interaction status."""

    PENDING = "PENDING"
    ANSWERED = "ANSWERED"


@dataclass
class Workspace:
    """Workspace entity."""

    id: str
    name: str
    root_path: str
    permission_mode: PermissionMode
    created_at: datetime
    archived_at: datetime | None = None


@dataclass
class Session:
    """Session entity."""

    id: str
    workspace_id: str | None
    agent_id: str
    thread_id: str
    title: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


@dataclass
class Run:
    """Run entity."""

    id: str
    session_id: str
    status: RunStatus
    user_message: str | None
    result: str | None
    error: str | None
    usage_total_tokens: int | None
    created_at: datetime
    updated_at: datetime
    parent_run_id: str | None = None
    agent_type: str = "main"
    isolation: str | None = None
    worktree_path: str | None = None
    worktree_branch: str | None = None
    worktree_base_commit: str | None = None
    worktree_changed_files: list[str] = field(default_factory=list)
    worktree_cleaned: bool = False
    worktree_warnings: list[str] = field(default_factory=list)


@dataclass
class Message:
    """Message entity."""

    id: str
    run_id: str
    ordinal: int
    role: str  # user, assistant, tool
    content: str  # JSON serialized
    created_at: datetime


@dataclass
class ToolExecution:
    """Tool execution record."""

    id: str
    run_id: str
    tool_call_id: str
    tool_name: str
    arguments_hash: str
    status: ToolExecutionStatus
    result: str | None  # JSON serialized
    error: str | None
    created_at: datetime
    completed_at: datetime | None = None


@dataclass
class Interaction:
    """User interaction record."""

    id: str
    run_id: str
    kind: InteractionKind
    question: str
    options: str | None  # JSON serialized array
    answer: str | None
    status: InteractionStatus
    created_at: datetime
    answered_at: datetime | None = None


@dataclass
class Event:
    """Event record."""

    id: str
    run_id: str
    sequence: int
    type: str
    data: str  # JSON serialized
    created_at: datetime


@dataclass
class ModelProvider:
    """A user-configured model provider connection."""

    id: str
    name: str
    base_url: str
    api_format: str
    auth_type: str
    metadata_provider_id: str | None
    enabled: bool
    preset_id: str | None
    created_at: datetime
    updated_at: datetime


@dataclass
class ConfiguredModel:
    """A model available through a user-configured provider."""

    id: str
    provider_id: str
    model_id: str
    display_name: str
    enabled: bool
    origin: str
    availability: str
    is_default: bool
    reasoning_supported: bool | None
    reasoning_options: list[dict[str, str]] | None
    reasoning_default: str | None
    metadata: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class MemoryStatus(str, Enum):
    """Lifecycle of a workspace memory."""

    CANDIDATE = "candidate"
    VERIFIED = "verified"
    DEPRECATED = "deprecated"


class MemoryScope(str, Enum):
    """Authorization scope for a long-term memory."""

    PROJECT = "project"
    USER = "user"


@dataclass
class Memory:
    """Long-term memory metadata stored in the application database."""

    id: str
    workspace_id: str
    session_id: str | None
    scope: MemoryScope
    scope_id: str
    type: str
    content: str
    source: str | None
    source_run_id: str | None
    evidence_refs: list[str]
    status: MemoryStatus
    backend_id: str | None
    confidence: float | None
    applicable_conditions: str | None
    embedding_fingerprint: str | None
    version: int
    last_accessed_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MemoryJobStatus(str, Enum):
    """Durable lifecycle for a completed-run memory extraction job."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class MemoryJob:
    """Idempotent extraction queue entry."""

    id: str
    workspace_id: str
    session_id: str
    run_id: str
    status: MemoryJobStatus
    attempts: int
    max_attempts: int
    error: str | None
    locked_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass
class MemorySettings:
    """Database-backed long-term memory configuration."""

    id: str
    enabled: bool
    embedding_model_config_id: str | None
    embedding_dimensions: int | None
    extraction_model_config_id: str | None
    user_scope_id: str
    created_at: datetime
    updated_at: datetime


@dataclass
class ContextSnapshot:
    """Persisted compacted conversation state."""

    id: str
    session_id: str
    run_id: str
    summary: str | None
    snapshot_data: str
    source_message_count: int
    first_kept_message_index: int | None
    previous_snapshot_id: str | None
    tokens_before: int | None
    tokens_after: int | None
    model_id: str | None
    schema_version: int
    created_at: datetime


@dataclass
class StoredSkill:
    """Installed immutable skill definition."""

    id: str
    name: str
    version: str
    definition: dict[str, Any]
    installed_at: datetime


@dataclass
class StoredMcpServer:
    """Persisted MCP server connection."""

    id: str
    name: str
    config: dict[str, Any]
    trusted: bool
    enabled: bool
    created_at: datetime
