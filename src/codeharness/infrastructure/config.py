"""Configuration management for CodeHarness."""
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelCapabilityOverride(BaseModel):
    """User-configured override for model capabilities."""

    provider_id: str = Field(min_length=1, max_length=100, description="Provider identifier (e.g., 'openai')")
    model_id: str = Field(min_length=1, max_length=200, description="Model identifier (e.g., 'gpt-4o')")
    reasoning_options: list[str] | None = Field(
        default=None,
        description="Override reasoning options. None=disable control, []=show but empty, ['low','high']=specific levels"
    )
    default_reasoning: str | None = Field(default=None, description="Default reasoning level for this model")

    @model_validator(mode="after")
    def validate_default(self):
        if self.default_reasoning is not None and self.default_reasoning not in (self.reasoning_options or []):
            raise ValueError("Default reasoning must be one of the configured options")
        return self

    @field_validator("reasoning_options")
    @classmethod
    def unique_options(cls, value):
        if value is not None and any(option not in {"low", "medium", "high", "xhigh"} for option in value):
            raise ValueError("Unsupported reasoning option")
        if value is not None and len(value) != len(set(value)):
            raise ValueError("Reasoning options must be unique")
        return value


class ModelChoice(BaseModel):
    """A configured model and the reasoning levels supported by its provider."""

    id: str = Field(min_length=1, max_length=200)
    reasoning_efforts: list[Literal["low", "medium", "high", "xhigh"]] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def valid_id(cls, value):
        if value != value.strip() or not value.strip():
            raise ValueError("Model ID must not contain surrounding whitespace")
        return value

    @field_validator("reasoning_efforts")
    @classmethod
    def unique_efforts(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Reasoning levels must be unique")
        return value


class ModelConfig(BaseSettings):
    """LLM model configuration."""

    provider: str = Field(default="openai", description="Model provider (openai, anthropic, etc.)")
    api_key: str = Field(default="", description="API key for the model provider")
    base_url: str = Field(
        default="https://api.openai.com/v1", description="Base URL for API endpoint"
    )
    model: str = Field(default="gpt-4o", description="Model name to use")
    choices: list[ModelChoice] = Field(default_factory=list, description="Selectable models and supported reasoning levels")
    capability_overrides: list[ModelCapabilityOverride] = Field(
        default_factory=list,
        description="User overrides for model capabilities from Models.dev"
    )
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Sampling temperature")
    max_tokens: int | None = Field(default=None, description="Maximum tokens in response")
    timeout: int = Field(default=60, description="Request timeout in seconds")

    @field_validator("choices")
    @classmethod
    def unique_choices(cls, value):
        if len(value) != len({item.id for item in value}):
            raise ValueError("Model IDs must be unique")
        return value

    @field_validator("capability_overrides")
    @classmethod
    def unique_overrides(cls, value):
        keys = [f"{item.provider_id}:{item.model_id}" for item in value]
        if len(keys) != len(set(keys)):
            raise ValueError("Capability overrides must have unique provider:model combinations")
        return value

    @model_validator(mode='after')
    def apply_bailian_fallback(self) -> 'ModelConfig':
        """
        Apply bailian_* environment variables as fallback when CODEHARNESS_MODEL__* not set.

        Uses model_fields_set to determine if a field was explicitly provided.
        If explicit CODEHARNESS_MODEL__* variables are set (even to default values),
        they take precedence. Otherwise, falls back to bailian_api_key, bailian_api_url,
        bailian_model. If neither is set, uses default values.

        This correctly handles:
        - Explicit default values (not overridden)
        - Explicit empty strings (not overridden)
        - Unset fields (use bailian fallback)
        """
        # Apply bailian_api_key fallback only if api_key was not explicitly set
        if 'api_key' not in self.model_fields_set:
            bailian_api_key = os.environ.get("bailian_api_key")
            if bailian_api_key:
                self.api_key = bailian_api_key

        # Apply bailian_api_url fallback only if base_url was not explicitly set
        if 'base_url' not in self.model_fields_set:
            bailian_api_url = os.environ.get("bailian_api_url")
            if bailian_api_url:
                self.base_url = bailian_api_url

        # Apply bailian_model fallback only if model was not explicitly set
        if 'model' not in self.model_fields_set:
            bailian_model = os.environ.get("bailian_model")
            if bailian_model:
                self.model = bailian_model

        if 'provider' not in self.model_fields_set:
            host = (urlparse(self.base_url).hostname or '').lower()
            if host == 'dashscope.aliyuncs.com' or host.endswith('.dashscope.aliyuncs.com') or host.endswith('.maas.aliyuncs.com'):
                self.provider = 'alibaba-cn'
        return self


class WorkspaceConfig(BaseSettings):
    """Workspace configuration."""

    permission_mode: Literal["read-only", "workspace-write", "trusted"] = Field(
        default="read-only", description="Permission mode for file and command operations"
    )
    allow_shell: bool = Field(
        default=False, description="Allow shell command execution (requires trusted mode)"
    )
    root_path: Path | None = Field(default=None, description="Workspace root path")

    @field_validator("root_path", mode="before")
    @classmethod
    def resolve_path(cls, v: str | Path | None) -> Path | None:
        """Resolve and validate workspace path."""
        if v is None:
            return None
        path = Path(v).resolve()
        if not path.exists():
            raise ValueError(f"Workspace path does not exist: {path}")
        if not path.is_dir():
            raise ValueError(f"Workspace path is not a directory: {path}")
        return path


class DatabaseConfig(BaseModel):
    """Database configuration."""

    path: Path = Field(
        default=Path(".codeharness/app.db"), description="Path to application database"
    )
    checkpoint_path: Path = Field(
        default=Path(".codeharness/checkpoints.db"), description="Path to checkpoint database"
    )


class AgentConfig(BaseSettings):
    """Agent runtime configuration."""

    max_iterations: int = Field(
        default=50, ge=1, le=200, description="Maximum agent loop iterations"
    )
    max_tool_concurrency: int = Field(
        default=1, ge=1, le=10, description="Maximum concurrent tool executions"
    )
    enable_streaming: bool = Field(default=True, description="Enable streaming model responses")


class SubagentConfig(BaseModel):
    """Subagent scheduling limits and feature gate."""

    enabled: bool = Field(default=False, description="Expose subagent scheduling tools")
    max_concurrent: int = Field(default=4, ge=1, le=32)
    max_total: int = Field(default=8, ge=1, le=100)
    timeout_seconds: int = Field(default=300, ge=1, le=3600)
    result_limit: int = Field(default=20_000, ge=1000, le=200_000)
    managed_worktree_root: Path | None = Field(
        default=None,
        description="Optional root for generated worktrees",
    )

    @model_validator(mode="after")
    def total_not_below_concurrency(self):
        if self.max_total < self.max_concurrent:
            raise ValueError("max_total must be at least max_concurrent")
        return self


class PlannerConfig(BaseModel):
    """Optional DAG planner feature gate."""

    enabled: bool = Field(
        default=True,
        description="Expose update_plan and inject Planner guidance",
    )


class LoggingConfig(BaseSettings):
    """Logging configuration."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO", description="Logging level"
    )
    file: Path | None = Field(default=None, description="Log file path (None for console only)")


class ObservabilityConfig(BaseModel):
    """MLflow tracing configuration.

    The monitoring stack is optional. When disabled or misconfigured, CodeHarness
    continues without tracing and without attempting to connect to an unknown
    local service.
    """

    enabled: bool = Field(default=False, description="Enable MLflow tracing")
    mode: Literal["embedded", "managed", "off"] = Field(
        default="embedded",
        description="embedded: same app, managed: owned subprocess, off: disabled",
    )
    host: str = Field(default="127.0.0.1", description="Loopback host for managed MLflow")
    port: int = Field(default=5000, ge=1, le=65535)
    experiment_name: str = Field(default="CodeHarness", min_length=1, max_length=200)
    capture_content: bool = Field(
        default=True,
        description="Capture complete LLM and tool inputs/outputs without redaction",
    )
    retention_days: int = Field(default=30, ge=1, le=3650)
    startup_timeout_seconds: int = Field(default=15, ge=1, le=120)

    @field_validator("host")
    @classmethod
    def require_loopback(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("MLflow host must be a loopback address")
        return normalized

    @field_validator("experiment_name")
    @classmethod
    def valid_experiment_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or "\n" in normalized or "\r" in normalized:
            raise ValueError("MLflow experiment name must be a single non-empty line")
        return normalized

class CodeHarnessConfig(BaseSettings):
    """Main CodeHarness configuration."""

    model_config = SettingsConfigDict(
        env_prefix="CODEHARNESS_",
        env_nested_delimiter="__",
        case_sensitive=False,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Sub-configurations
    model: ModelConfig = Field(default_factory=ModelConfig)
    workspace: WorkspaceConfig = Field(default_factory=WorkspaceConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)
    subagents: SubagentConfig = Field(default_factory=SubagentConfig)
    planner: PlannerConfig = Field(default_factory=PlannerConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)

    # Global settings
    data_dir: Path = Field(
        default=Path.home() / ".codeharness",
        description="Directory for CodeHarness data and configuration",
    )

    @classmethod
    def from_workspace(cls, workspace_path: Path) -> "CodeHarnessConfig":
        """
        Load configuration for a specific workspace.

        Loads configuration from (in order of precedence):
        1. Environment variables (CODEHARNESS_*)
        2. Workspace config file (.codeharness/config.yaml)
        3. User config file (~/.codeharness/config.yaml)
        4. Default values

        Args:
            workspace_path: Path to workspace root

        Returns:
            Loaded configuration
        """
        # For now, just create default config with workspace path
        # TODO: Load from YAML files in next iteration
        config = cls()
        config.workspace.root_path = workspace_path.resolve()
        return config

    def ensure_directories(self) -> None:
        """Create necessary directories if they don't exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)

        # Create workspace .codeharness directory if workspace is set
        if self.workspace.root_path:
            workspace_data_dir = self.workspace.root_path / ".codeharness"
            workspace_data_dir.mkdir(exist_ok=True)

            # Create database directories
            db_path = self.workspace.root_path / self.database.path
            db_path.parent.mkdir(parents=True, exist_ok=True)

            checkpoint_path = self.workspace.root_path / self.database.checkpoint_path
            checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    def get_database_path(self) -> Path:
        """Get absolute path to application database."""
        if self.workspace.root_path:
            return self.workspace.root_path / self.database.path
        return self.data_dir / self.database.path

    def get_checkpoint_path(self) -> Path:
        """Get absolute path to checkpoint database."""
        if self.workspace.root_path:
            return self.workspace.root_path / self.database.checkpoint_path
        return self.data_dir / self.database.checkpoint_path
