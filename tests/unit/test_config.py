"""Tests for configuration management."""
from pathlib import Path

import pytest

from codeharness.infrastructure.config import (
    AgentConfig,
    CodeHarnessConfig,
    DatabaseConfig,
    LoggingConfig,
    ModelChoice,
    ModelConfig,
    SubagentConfig,
    WorkspaceConfig,
)


def test_model_choices_reject_duplicate_ids_and_efforts():
    with pytest.raises(ValueError, match="Model IDs must be unique"):
        ModelConfig(model="example", choices=[ModelChoice(id="same"), ModelChoice(id="same")])
    with pytest.raises(ValueError, match="Reasoning levels must be unique"):
        ModelChoice(id="example", reasoning_efforts=["low", "low"])


def test_model_config_defaults(monkeypatch):
    """Test ModelConfig default values."""
    for name in ("bailian_api_key", "bailian_api_url", "bailian_model"):
        monkeypatch.delenv(name, raising=False)

    config = ModelConfig()
    assert config.provider == "openai"
    assert config.base_url == "https://api.openai.com/v1"
    assert config.model == "gpt-4o"
    assert config.temperature == 0.7
    assert config.timeout == 60


def test_model_config_from_env(monkeypatch):
    """Test ModelConfig loads from environment variables."""
    monkeypatch.setenv("CODEHARNESS_MODEL__API_KEY", "test-key")
    monkeypatch.setenv("CODEHARNESS_MODEL__MODEL", "gpt-3.5-turbo")
    monkeypatch.setenv("CODEHARNESS_MODEL__TEMPERATURE", "0.5")

    config = CodeHarnessConfig()
    assert config.model.api_key == "test-key"
    assert config.model.model == "gpt-3.5-turbo"
    assert config.model.temperature == 0.5


def test_workspace_config_defaults():
    """Test WorkspaceConfig default values."""
    config = WorkspaceConfig()
    assert config.permission_mode == "read-only"
    assert config.allow_shell is False
    assert config.root_path is None


def test_workspace_config_validates_path(tmp_path: Path):
    """Test WorkspaceConfig validates workspace path."""
    # Valid path
    config = WorkspaceConfig(root_path=str(tmp_path))
    assert config.root_path == tmp_path.resolve()

    # Non-existent path should raise
    with pytest.raises(ValueError, match="does not exist"):
        WorkspaceConfig(root_path="/nonexistent/path")

    # File instead of directory should raise
    file_path = tmp_path / "file.txt"
    file_path.write_text("test")
    with pytest.raises(ValueError, match="not a directory"):
        WorkspaceConfig(root_path=str(file_path))


def test_database_config_defaults(monkeypatch):
    """Test DatabaseConfig default values."""
    # Clear PATH env var to avoid interference
    monkeypatch.delenv("PATH", raising=False)

    config = DatabaseConfig()
    assert config.path == Path(".codeharness/app.db")
    assert config.checkpoint_path == Path(".codeharness/checkpoints.db")


def test_agent_config_defaults():
    """Test AgentConfig default values."""
    config = AgentConfig()
    assert config.max_iterations == 50
    assert config.max_tool_concurrency == 1
    assert config.enable_streaming is True


def test_agent_config_validates_ranges():
    """Test AgentConfig validates value ranges."""
    # Valid values
    config = AgentConfig(max_iterations=100, max_tool_concurrency=5)
    assert config.max_iterations == 100
    assert config.max_tool_concurrency == 5

    # Invalid max_iterations
    with pytest.raises(ValueError):
        AgentConfig(max_iterations=0)

    with pytest.raises(ValueError):
        AgentConfig(max_iterations=300)


def test_subagent_config_defaults_and_validation(monkeypatch):
    config = SubagentConfig()
    assert config.enabled is False
    assert config.max_concurrent == 4
    assert config.max_total == 8
    assert config.timeout_seconds == 300
    with pytest.raises(ValueError, match="max_total"):
        SubagentConfig(max_concurrent=3, max_total=2)

    monkeypatch.setenv("CODEHARNESS_SUBAGENTS__ENABLED", "true")
    monkeypatch.setenv("CODEHARNESS_SUBAGENTS__MAX_TOTAL", "12")
    loaded = CodeHarnessConfig()
    assert loaded.subagents.enabled is True
    assert loaded.subagents.max_total == 12


def test_logging_config_defaults():
    """Test LoggingConfig default values."""
    config = LoggingConfig()
    assert config.level == "INFO"
    assert config.file is None


def test_codeharness_config_defaults():
    """Test CodeHarnessConfig default values."""
    config = CodeHarnessConfig()
    assert config.data_dir == Path.home() / ".codeharness"
    assert isinstance(config.model, ModelConfig)
    assert isinstance(config.workspace, WorkspaceConfig)
    assert isinstance(config.database, DatabaseConfig)
    assert isinstance(config.agent, AgentConfig)
    assert isinstance(config.logging, LoggingConfig)


def test_codeharness_config_from_workspace(tmp_path: Path):
    """Test loading config from workspace."""
    workspace = tmp_path / "my_project"
    workspace.mkdir()

    config = CodeHarnessConfig.from_workspace(workspace)
    assert config.workspace.root_path == workspace.resolve()


def test_ensure_directories(tmp_path: Path):
    """Test ensure_directories creates necessary paths."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    config = CodeHarnessConfig.from_workspace(workspace)
    config.ensure_directories()

    # Check data_dir created
    assert config.data_dir.exists()

    # Check workspace .codeharness directory created
    assert (workspace / ".codeharness").exists()

    # Check database directories would be created
    db_path = config.get_database_path()
    checkpoint_path = config.get_checkpoint_path()
    assert db_path.parent.exists()
    assert checkpoint_path.parent.exists()


def test_get_database_path(tmp_path: Path, monkeypatch):
    """Test get_database_path returns correct path."""
    # Clear PATH env var to avoid interference
    monkeypatch.delenv("PATH", raising=False)

    workspace = tmp_path / "workspace"
    workspace.mkdir()

    config = CodeHarnessConfig.from_workspace(workspace)
    db_path = config.get_database_path()

    assert db_path == workspace / ".codeharness" / "app.db"


def test_get_checkpoint_path(tmp_path: Path):
    """Test get_checkpoint_path returns correct path."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    config = CodeHarnessConfig.from_workspace(workspace)
    checkpoint_path = config.get_checkpoint_path()

    assert checkpoint_path == workspace / ".codeharness" / "checkpoints.db"


def test_config_respects_env_prefix(monkeypatch):
    """Test configuration respects CODEHARNESS_ prefix."""
    monkeypatch.setenv("CODEHARNESS_AGENT__MAX_ITERATIONS", "75")
    monkeypatch.setenv("CODEHARNESS_LOGGING__LEVEL", "DEBUG")

    config = CodeHarnessConfig()
    assert config.agent.max_iterations == 75
    assert config.logging.level == "DEBUG"


def test_config_ignores_extra_fields(monkeypatch):
    """Test configuration ignores unknown fields."""
    monkeypatch.setenv("CODEHARNESS_UNKNOWN_FIELD", "value")

    # Should not raise
    config = CodeHarnessConfig()
    assert not hasattr(config, "unknown_field")
