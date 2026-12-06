"""CLI entry point with working commands."""
import asyncio
import os
from pathlib import Path

import click

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.openai_provider import OpenAIProvider
from codeharness.agent.service import AgentService, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.config import CodeHarnessConfig
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import RunStatus
from codeharness.infrastructure.repositories import RunRepository, SessionRepository
from codeharness.workspace.builtin_tools import create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry


@click.group()
@click.version_option(version="0.2.0", prog_name="codeharness")
def cli() -> None:
    """CodeHarness - AI-powered coding agent with multi-turn conversations."""
    pass


@cli.command()
@click.argument("prompt", required=False)
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--model", "-m", default="gpt-4o", help="Model to use")
def start(prompt: str | None, workspace: str | None, model: str) -> None:
    """Start a new coding session."""
    if not prompt:
        prompt = click.prompt("What would you like me to do?")

    # Determine workspace
    if workspace:
        workspace_path = Path(workspace).resolve()
    else:
        workspace_path = Path.cwd()

    click.echo(f"🚀 CodeHarness v0.1.0-alpha")
    click.echo(f"📁 Workspace: {workspace_path}")
    click.echo(f"🤖 Model: {model}")
    click.echo(f"💬 Prompt: {prompt}")
    click.echo("")

    # Check for API key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        click.echo("❌ Error: OPENAI_API_KEY not set", err=True)
        click.echo("Please set your OpenAI API key:", err=True)
        click.echo("  export OPENAI_API_KEY=your-api-key", err=True)
        return

    # Run the agent
    try:
        asyncio.run(run_agent(workspace_path, prompt, model, api_key))
    except KeyboardInterrupt:
        click.echo("\n\n⚠️  Interrupted by user")
    except Exception as e:
        click.echo(f"\n❌ Error: {e}", err=True)


async def run_agent(workspace_path: Path, prompt: str, model: str, api_key: str) -> None:
    """Run the agent with given prompt."""
    # Setup configuration
    config = CodeHarnessConfig.from_workspace(workspace_path)
    config.ensure_directories()

    # Setup database
    db = Database(config.get_database_path())
    await db.initialize()

    try:
        # Setup repositories
        async with db.get_session() as db_session:
            session_repo = SessionRepository(db_session)
            run_repo = RunRepository(db_session)

            # Setup filesystem and tools
            fs = FileSystem(workspace_path)
            tool_registry = ToolRegistry()
            for tool in create_builtin_tools(fs):
                tool_registry.register(tool)

            # Setup model provider
            model_provider = OpenAIProvider(api_key=api_key, model=model)

            # Setup tool executor
            tool_executor = ToolExecutor(tool_registry, permission_mode=config.workspace.permission_mode)

            # Setup event bus with handlers
            event_bus = EventBus()

            def print_event(event: Event) -> None:
                """Print events to console."""
                if event.type == EventType.MODEL_STARTED:
                    click.echo("🧠 Calling model...")
                elif event.type == EventType.MODEL_COMPLETED:
                    if event.data.get("content"):
                        click.echo(f"💭 {event.data['content']}")
                    if event.data.get("tool_calls"):
                        click.echo(f"🔧 Calling {event.data['tool_calls']} tools...")
                elif event.type == EventType.TOOL_STARTED:
                    click.echo(f"   → {event.data['tool']}({event.data.get('arguments', {})})")
                elif event.type == EventType.TOOL_COMPLETED:
                    click.echo(f"   ✓ Success")
                elif event.type == EventType.TOOL_FAILED:
                    click.echo(f"   ✗ Failed: {event.data.get('error')}", err=True)
                elif event.type == EventType.RUN_COMPLETED:
                    click.echo("\n✅ Done!")
                elif event.type == EventType.RUN_FAILED:
                    click.echo(f"\n❌ Failed: {event.data.get('error')}", err=True)

            # Subscribe to all events
            for event_type in EventType:
                event_bus.subscribe(event_type, print_event)

            # Create service
            service = AgentService(
                model_provider=model_provider,
                tool_registry=tool_registry,
                tool_executor=tool_executor,
                session_repo=session_repo,
                run_repo=run_repo,
                event_bus=event_bus,
            )

            # Execute
            click.echo("")
            request = RunRequest(workspace_path=workspace_path, user_message=prompt)
            result = await service.execute(request)

            # Commit changes
            await db_session.commit()

            # Print result
            click.echo("")
            if result.status == RunStatus.COMPLETED:
                if result.assistant_message:
                    click.echo(f"📝 Response: {result.assistant_message}")
            else:
                click.echo(f"Status: {result.status.value}")

            click.echo(f"\n🆔 Run ID: {result.run_id}")

    finally:
        await db.close()


@cli.command()
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--model", "-m", default="gpt-4o-mini", help="Model to use")
def interactive(workspace: str | None, model: str) -> None:
    """
    Start interactive mode for multi-turn conversations.

    In interactive mode, you can have a continuous conversation
    with the AI without restarting the CLI.
    """
    from codeharness.cli.interactive import InteractiveSession, show_welcome
    from codeharness.agent.service_v2 import AgentServiceV2
    from codeharness.infrastructure.models import PermissionMode, Workspace
    from codeharness.infrastructure.repositories import WorkspaceRepository
    from datetime import datetime

    # Determine workspace
    if workspace:
        workspace_path = Path(workspace).resolve()
    else:
        workspace_path = Path.cwd()

    # Check for API key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        click.echo("❌ Error: OPENAI_API_KEY environment variable not set")
        click.echo("")
        click.echo("Please set your OpenAI API key:")
        click.echo("  export OPENAI_API_KEY=sk-...")
        return

    show_welcome()
    click.echo(f"📁 Workspace: {workspace_path}")
    click.echo(f"🤖 Model: {model}")
    click.echo("")

    # Setup and run
    async def run_interactive():
        # Setup database
        config = CodeHarnessConfig()
        db_path = workspace_path / ".codeharness" / "app.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db = Database(db_path)
        await db.initialize()

        try:
            async with db.get_session() as db_session:
                # Setup workspace
                workspace_repo = WorkspaceRepository(db_session)
                workspace_id = "default"

                # Try to get existing workspace
                existing = await workspace_repo.get(workspace_id)
                if not existing:
                    workspace_model = Workspace(
                        id=workspace_id,
                        name="Default Workspace",
                        root_path=str(workspace_path),
                        permission_mode=PermissionMode(config.workspace.permission_mode),
                        created_at=datetime.now(),
                    )
                    await workspace_repo.create(workspace_model)
                    await db_session.commit()
                    existing = workspace_model

                # Setup components
                session_repo = SessionRepository(db_session)
                run_repo = RunRepository(db_session)

                fs = FileSystem(workspace_path)
                tool_registry = ToolRegistry()
                for tool in create_builtin_tools(fs):
                    tool_registry.register(tool)

                model_provider = OpenAIProvider(api_key=api_key, model=model)
                tool_executor = ToolExecutor(tool_registry, permission_mode=existing.permission_mode)
                event_bus = EventBus()

                # Create service V2
                service = AgentServiceV2(
                    model_provider=model_provider,
                    tool_registry=tool_registry,
                    tool_executor=tool_executor,
                    session_repo=session_repo,
                    run_repo=run_repo,
                    event_bus=event_bus,
                )

                # Run interactive session
                session = InteractiveSession(service, workspace_path, workspace_id)
                await session.run()

        finally:
            await db.close()

    asyncio.run(run_interactive())


@cli.command()
@click.argument("run_id")
def resume(run_id: str) -> None:
    """Resume an interrupted session."""
    click.echo(f"Resume not yet implemented: {run_id}")


@cli.command()
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--limit", "-n", default=10, help="Number of sessions to show")
def sessions(workspace: str | None, limit: int) -> None:
    """
    List recent sessions.

    Shows your conversation history with session IDs
    that can be used with the resume command.
    """
    from codeharness.cli.interactive import display_session_list
    from rich.console import Console

    console = Console()

    # Determine workspace
    if workspace:
        workspace_path = Path(workspace).resolve()
    else:
        workspace_path = Path.cwd()

    async def list_sessions():
        # Setup database
        config = CodeHarnessConfig()
        db_path = workspace_path / ".codeharness" / "app.db"

        if not db_path.exists():
            console.print("[yellow]No sessions found (database doesn't exist)[/yellow]")
            return

        db = Database(db_path)
        await db.initialize()

        try:
            async with db.get_session() as db_session:
                session_repo = SessionRepository(db_session)
                sessions_list = await session_repo.list_by_workspace("default", limit=limit)
                display_session_list(sessions_list)
        finally:
            await db.close()

    asyncio.run(list_sessions())


@cli.command()
@click.argument("run_id")
def resume(run_id: str) -> None:
    """
    Resume an interrupted session.

    Continues a previous conversation using its session ID.
    Use 'codeharness sessions' to see available sessions.
    """
    click.echo("Resume command:")
    click.echo(f"  Session ID: {run_id}")
    click.echo("")
    click.echo("Note: Full resume with ServiceV2 coming soon!")
    click.echo("For now, use 'codeharness interactive' for multi-turn conversations.")


@cli.command()
def config() -> None:
    """Configure CodeHarness."""
    click.echo("Config not yet implemented")


if __name__ == "__main__":
    cli()
