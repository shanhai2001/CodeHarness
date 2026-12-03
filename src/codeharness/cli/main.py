"""Basic CLI entry point."""
import click


@click.group()
@click.version_option(version="0.1.0", prog_name="codeharness")
def cli() -> None:
    """CodeHarness - AI-powered coding agent."""
    pass


@cli.command()
@click.argument("prompt", required=False)
def start(prompt: str | None) -> None:
    """Start a new coding session."""
    click.echo("CodeHarness v0.1.0 - Infrastructure setup in progress")
    if prompt:
        click.echo(f"Prompt: {prompt}")
    else:
        click.echo("Interactive mode not yet implemented")


@cli.command()
@click.argument("run_id")
def resume(run_id: str) -> None:
    """Resume an interrupted session."""
    click.echo(f"Resume not yet implemented: {run_id}")


@cli.command()
def list() -> None:
    """List recent sessions."""
    click.echo("List not yet implemented")


@cli.command()
def config() -> None:
    """Configure CodeHarness."""
    click.echo("Config not yet implemented")


if __name__ == "__main__":
    cli()
