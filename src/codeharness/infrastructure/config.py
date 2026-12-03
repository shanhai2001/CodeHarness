"""Configuration management for CodeHarness."""
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelConfig(BaseSettings):
    """LLM model configuration."""

    provider: str = Field(default="openai", description="Model provider (openai, anthropic, etc.)")
    api_key: str = Field(default="", description="API key for the model provider")
    base_url: str = Field(
        default="https://api.openai.com/v1", description="Base URL for API endpoint"
    )
    model: str = Field(default="gpt-4o", description="Model name to use")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Sampling temperature")
    max_tokens: int | None = Field(default=None, description="Maximum tokens in response")
    timeout: int = Field(default=60, description="Request timeout in seconds")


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


class DatabaseConfig(BaseSettings):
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


class LoggingConfig(BaseSettings):
    """Logging configuration."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO", description="Logging level"
    )
    file: Path | None = Field(default=None, description="Log file path (None for console only)")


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
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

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
