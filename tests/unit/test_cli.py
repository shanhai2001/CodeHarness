"""Basic CLI smoke test."""
from click.testing import CliRunner

from codeharness.cli.main import cli


def test_cli_version():
    """Test CLI version output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_cli_start_with_prompt():
    """Test start command with prompt."""
    runner = CliRunner()
    result = runner.invoke(cli, ["start", "test prompt"])
    assert result.exit_code == 0
    assert "test prompt" in result.output


def test_cli_start_no_prompt():
    """Test start command without prompt."""
    runner = CliRunner()
    result = runner.invoke(cli, ["start"])
    assert result.exit_code == 0
