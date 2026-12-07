"""CLI smoke tests."""
from pathlib import Path

from click.testing import CliRunner

from codeharness.cli.main import cli


def test_cli_version():
    """Test CLI version output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "0.7.0" in result.output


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
