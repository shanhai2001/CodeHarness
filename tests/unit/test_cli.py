"""CLI smoke tests."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from click.testing import CliRunner

from codeharness import __version__
from codeharness.agent.events import Event, EventBus, EventType
from codeharness.cli.main import _render_events, cli


def test_cli_version():
    """Test CLI version output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_cli_start_with_prompt_reports_missing_database_model(tmp_path: Path):
    """The CLI reports missing database configuration instead of legacy env settings."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["start", "test prompt", "--data-dir", str(tmp_path)],
    )
    assert result.exit_code == 1
    assert "No enabled model is configured" in result.output


def test_cli_start_no_prompt_asks_for_input(tmp_path: Path):
    """The start command prompts when no prompt argument is provided."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["start", "--data-dir", str(tmp_path)],
        input="test input\n",
    )
    assert result.exit_code == 1
    assert "No enabled model is configured" in result.output


def test_cli_rejects_shell_without_trusted_mode(tmp_path: Path):
    """Shell exposure cannot be enabled in a non-trusted workspace."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "start",
            "test prompt",
            "--allow-shell",
            "--permission-mode",
            "workspace-write",
            "--data-dir",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 1
    assert "--allow-shell requires --permission-mode trusted" in result.output


def test_cli_subagent_lifecycle_shows_task_duration_and_result(monkeypatch):
    output = []
    monkeypatch.setattr(
        "codeharness.cli.main.console.print",
        lambda message, **kwargs: output.append(str(message)),
    )
    bus = EventBus()
    _render_events(SimpleNamespace(event_bus=bus))
    bus.publish(
        Event(
            type=EventType.SUBAGENT_STARTED,
            timestamp=datetime.utcnow(),
            data={
                "agent_id": "child-1",
                "agent_type": "explorer",
                "isolation": "shared",
                "task": "inspect API",
            },
        )
    )
    bus.publish(
        Event(
            type=EventType.SUBAGENT_COMPLETED,
            timestamp=datetime.utcnow(),
            data={
                "agent_id": "child-1",
                "status": "COMPLETED",
                "duration_ms": 2500,
                "changed_files": [],
                "result": "found the handler",
            },
        )
    )

    text = "\n".join(output)
    assert "task: inspect API" in text
    assert "2.5s" in text
    assert "found the handler" in text
