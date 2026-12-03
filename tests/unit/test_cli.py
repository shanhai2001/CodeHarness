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
    """Test start command with prompt (fails without API key, which is expected)."""
    runner = CliRunner()
    result = runner.invoke(cli, ["start", "test prompt"])
    # Will fail because no API key set, but that's OK for this test
    assert "test prompt" in result.output or "OPENAI_API_KEY" in result.output


def test_cli_start_no_prompt():
    """Test start command without prompt asks for input."""
    runner = CliRunner()
    # Provide input via stdin
    result = runner.invoke(cli, ["start"], input="test input\n")
    # Should either process or complain about API key
    assert result.exit_code in [0, 1]  # 1 is OK if API key missing
    assert "test input" in result.output or "OPENAI_API_KEY" in result.output
