"""CodeHarness command line interface."""
import asyncio
import os
from pathlib import Path

import click
from rich.console import Console
from rich.prompt import Confirm, Prompt

from codeharness import __version__
from codeharness.agent.events import Event, EventType
from codeharness.agent.service_v2 import ExecutionResult, RunRequest
from codeharness.cli.interactive import display_run_result, display_session_list
from codeharness.cli.runtime import CliRuntimeError, open_cli_runtime
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, RunStatus
from codeharness.infrastructure.repositories import (
    ModelConfigurationRepository,
    ProviderRepository,
    SessionRepository,
)
from codeharness.infrastructure.run_lock import RunLock

console = Console()


@click.group()
@click.version_option(version=__version__, prog_name="codeharness")
def cli() -> None:
    """CodeHarness - an AI-powered coding agent."""


def _data_dir(value: str | None) -> Path:
    configured = value or os.getenv("CODEHARNESS_DATA_DIR")
    return Path(configured).expanduser() if configured else Path.home() / ".codeharness"


def _workspace_path(value: str | None) -> Path:
    return Path(value).expanduser().resolve() if value else Path.cwd()


def _permission_mode(value: str | None) -> PermissionMode | None:
    return PermissionMode(value) if value else None


def _render_events(runtime) -> None:
    def render(event: Event) -> None:
        if event.type == EventType.MODEL_STREAM_CHUNK:
            text = event.data.get("text", "")
            if text:
                console.print(text, end="", markup=False)
        elif event.type == EventType.MODEL_STARTED:
            console.print("[dim]Thinking...[/dim]")
        elif event.type == EventType.MODEL_COMPLETED:
            console.print()
        elif event.type == EventType.TOOL_STARTED:
            tool = event.data.get("tool", "unknown")
            console.print(f"[cyan]Tool:[/cyan] {tool}")
        elif event.type == EventType.TOOL_COMPLETED:
            tool = event.data.get("tool", "unknown")
            console.print(f"[green]Completed:[/green] {tool}")
        elif event.type == EventType.TOOL_FAILED:
            tool = event.data.get("tool", "unknown")
            error = event.data.get("error", "unknown error")
            console.print(f"[red]Tool failed:[/red] {tool}: {error}")
        elif event.type == EventType.RUN_FAILED:
            console.print(f"[red]Run failed:[/red] {event.data.get('error', 'unknown error')}")
        elif event.type == EventType.SUBAGENT_STARTED:
            task = event.data.get("task") or ""
            console.print(
                f"[magenta]Subagent:[/magenta] {event.data.get('agent_type', 'agent')} "
                f"{event.data.get('agent_id', '')} started "
                f"({event.data.get('isolation', 'shared')})"
                + (f" task: {task[:160]}" if task else "")
            )
        elif event.type in {
            EventType.SUBAGENT_COMPLETED,
            EventType.SUBAGENT_FAILED,
        }:
            status = event.data.get("status", event.type.value)
            changed = event.data.get("changed_files") or []
            duration = event.data.get("duration_ms")
            duration_text = (
                f"; {duration / 1000:.1f}s" if isinstance(duration, int) else ""
            )
            result = event.data.get("result") or event.data.get("error")
            result_text = f"; {str(result)[:240]}" if result else ""
            console.print(
                f"[magenta]Subagent:[/magenta] {event.data.get('agent_id', '')} "
                f"{status}{duration_text}; changed files: {len(changed)}{result_text}"
            )
        elif event.type == EventType.SUBAGENT_APPROVAL_REQUESTED:
            console.print(
                f"[yellow]Subagent approval:[/yellow] {event.data.get('agent_id', '')}"
            )
        elif event.type == EventType.PLAN_UPDATED:
            plan = event.data.get("plan") or {}
            tasks = plan.get("tasks") or []
            progress = plan.get("progress") or {}
            console.print(
                f"[cyan]Plan:[/cyan] revision {plan.get('revision')} · "
                f"{progress.get('completed', 0)}/{progress.get('total', len(tasks))} completed"
            )
            for task in tasks:
                console.print(
                    f"  {task.get('id')} [{task.get('derived_status')}] "
                    f"{task.get('description')}"
                )
            if plan.get("ready_tasks"):
                console.print(
                    "  [green]ready:[/green] " + ", ".join(plan["ready_tasks"])
                )

    for event_type in EventType:
        runtime.event_bus.subscribe(event_type, render)


def _collect_answer(question: dict) -> str | list[str] | bool:
    kind = question.get("kind", "text")
    text = question.get("question", "Input required")
    options = question.get("options") or []
    if kind == "approval":
        return Confirm.ask(text, default=False)
    if kind == "single_choice":
        return Prompt.ask(text, choices=list(options))
    if kind == "multi_choice":
        console.print(text)
        for index, option in enumerate(options, start=1):
            console.print(f"  {index}. {option}")
        raw = Prompt.ask("Select one or more numbers, separated by commas")
        indexes = {int(value.strip()) for value in raw.split(",") if value.strip().isdigit()}
        return [option for index, option in enumerate(options, start=1) if index in indexes]
    return Prompt.ask(text)


async def _finish_result(service, result: ExecutionResult) -> ExecutionResult:
    while result.status == RunStatus.WAITING_USER:
        if not result.question:
            raise RuntimeError("Waiting run has no recoverable question")
        answer = _collect_answer(result.question)
        result = await service.resume_interrupted(result.run_id, answer)
    return result


async def _start_run(
    *,
    workspace_path: Path,
    data_dir: Path,
    user_message: str,
    model: str | None,
    permission_mode: PermissionMode | None,
    allow_shell: bool,
) -> None:
    async with open_cli_runtime(
        workspace_path,
        data_dir=data_dir,
        model_ref=model,
        permission_mode=permission_mode,
        allow_shell=allow_shell,
    ) as runtime:
        _render_events(runtime)
        run = await runtime.create_run(user_message=user_message)
        result = await runtime.service.execute(
            RunRequest(
                workspace_path=workspace_path,
                user_message=user_message,
                session_id=run.session_id,
                workspace_id=runtime.workspace.id,
                existing_run_id=run.id,
            )
        )
        result = await _finish_result(runtime.service, result)
        display_run_result(result, verbose=True)
        console.print(f"[dim]Session ID: {run.session_id}[/dim]")


@cli.command()
@click.argument("prompt", required=False)
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--model", "-m", help="Configured model ID or provider model name")
@click.option(
    "--permission-mode",
    type=click.Choice([mode.value for mode in PermissionMode]),
    help="Persist the workspace permission mode",
)
@click.option(
    "--allow-shell",
    is_flag=True,
    help="Expose run_shell; every command still requires approval",
)
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def start(
    prompt: str | None,
    workspace: str | None,
    model: str | None,
    permission_mode: str | None,
    allow_shell: bool,
    data_dir: str | None,
) -> None:
    """Start a new coding session."""
    user_message = prompt or click.prompt("What would you like me to do?")
    if allow_shell and permission_mode not in {None, PermissionMode.TRUSTED.value}:
        raise click.ClickException("--allow-shell requires --permission-mode trusted")
    try:
        asyncio.run(
            _start_run(
                workspace_path=_workspace_path(workspace),
                data_dir=_data_dir(data_dir),
                user_message=user_message,
                model=model,
                permission_mode=_permission_mode(permission_mode),
                allow_shell=allow_shell,
            )
        )
    except (CliRuntimeError, RuntimeError) as error:
        raise click.ClickException(str(error)) from error
    except KeyboardInterrupt:
        console.print(
            "\n[yellow]Interrupted. Any waiting checkpoint can be resumed by run ID.[/yellow]"
        )


async def _resume_run(run_id: str, data_dir: Path, allow_shell: bool) -> None:
    async with open_cli_runtime(
        Path.cwd(),
        data_dir=data_dir,
        run_id=run_id,
        allow_shell=allow_shell,
    ) as runtime:
        _render_events(runtime)
        run = await runtime.run_repo.get(run_id)
        if run is None:
            raise CliRuntimeError(f"Run not found: {run_id}")
        if run.status != RunStatus.WAITING_USER:
            if run.status in {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}:
                console.print(f"Run {run_id} is already {run.status.value}.")
                if run.result:
                    console.print(run.result)
                elif run.error:
                    console.print(f"[red]{run.error}[/red]")
                return
            raise CliRuntimeError(
                f"Run {run_id} is {run.status.value}; it cannot be advanced safely"
            )

        question = await runtime.service.pending_question(run_id)
        answer = _collect_answer(question)
        result = await runtime.service.resume_interrupted(run_id, answer)
        result = await _finish_result(runtime.service, result)
        display_run_result(result, verbose=True)


async def _compact_session(
    session_id: str,
    *,
    data_dir: Path,
    model: str | None,
) -> None:
    async with open_cli_runtime(
        Path.cwd(),
        data_dir=data_dir,
        model_ref=model,
    ) as runtime:
        prepared = await runtime.service.compact_session(session_id)
    if prepared.compaction is None or not prepared.compaction.compacted:
        console.print(
            "[yellow]No safe, beneficial compaction point was found.[/yellow]"
        )
        return
    console.print(
        f"[green]Compacted session {session_id}.[/green] "
        f"Messages: {prepared.compaction.source_message_count} -> "
        f"{len(prepared.messages)}; tokens: "
        f"{prepared.plan_before.total_input} -> {prepared.plan_after.total_input}"
    )


@cli.command("compact")
@click.argument("session_id")
@click.option("--model", "-m", help="Configured model ID or provider model name")
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def compact_session(session_id: str, model: str | None, data_dir: str | None) -> None:
    """Create a durable compaction checkpoint for a session."""
    try:
        asyncio.run(
            _compact_session(
                session_id,
                data_dir=_data_dir(data_dir),
                model=model,
            )
        )
    except (CliRuntimeError, RuntimeError, ValueError) as error:
        raise click.ClickException(str(error)) from error


@cli.command()
@click.argument("run_id")
@click.option("--allow-shell", is_flag=True, help="Re-expose run_shell with approval")
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def resume(run_id: str, allow_shell: bool, data_dir: str | None) -> None:
    """Resume a waiting run after a process restart."""
    configured_data_dir = _data_dir(data_dir)
    lock = RunLock(configured_data_dir / "run-locks", run_id)
    try:
        with lock:
            asyncio.run(_resume_run(run_id, configured_data_dir, allow_shell))
    except RuntimeError as error:
        raise click.ClickException(str(error)) from error
    except CliRuntimeError as error:
        raise click.ClickException(str(error)) from error


async def _list_sessions(workspace: str | None, limit: int, data_dir: str | None) -> None:
    database_path = _data_dir(data_dir) / "app.db"
    if not database_path.exists():
        console.print("[yellow]No sessions found[/yellow]")
        return

    database = Database(database_path)
    await database.initialize()
    try:
        async with database.get_session() as session:
            repo = SessionRepository(session)
            if workspace:
                from codeharness.infrastructure.repositories import WorkspaceRepository

                root = str(_workspace_path(workspace))
                workspace_record = await WorkspaceRepository(session).get_by_root_path(root)
                items = (
                    await repo.list(workspace_record.id, limit=limit)
                    if workspace_record
                    else []
                )
            else:
                items = await repo.list_recent(limit=limit)
            display_session_list(items)
    finally:
        await database.close()


@cli.command()
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--limit", "-n", default=10, type=click.IntRange(min=1, max=500))
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def sessions(workspace: str | None, limit: int, data_dir: str | None) -> None:
    """List recent sessions."""
    asyncio.run(_list_sessions(workspace, limit, data_dir))


@cli.command("list")
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--limit", "-n", default=10, type=click.IntRange(min=1, max=500))
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def list_sessions(workspace: str | None, limit: int, data_dir: str | None) -> None:
    """List recent sessions (alias for sessions)."""
    asyncio.run(_list_sessions(workspace, limit, data_dir))


@cli.command()
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--model", "-m", help="Configured model ID or provider model name")
@click.option(
    "--permission-mode",
    type=click.Choice([mode.value for mode in PermissionMode]),
    help="Persist the workspace permission mode",
)
@click.option("--allow-shell", is_flag=True, help="Expose run_shell with per-command approval")
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def interactive(
    workspace: str | None,
    model: str | None,
    permission_mode: str | None,
    allow_shell: bool,
    data_dir: str | None,
) -> None:
    """Start an interactive multi-turn session."""
    if allow_shell and permission_mode not in {None, PermissionMode.TRUSTED.value}:
        raise click.ClickException("--allow-shell requires --permission-mode trusted")

    async def run_interactive() -> None:
        from codeharness.cli.interactive import InteractiveSession, show_welcome

        async with open_cli_runtime(
            _workspace_path(workspace),
            data_dir=_data_dir(data_dir),
            model_ref=model,
            permission_mode=_permission_mode(permission_mode),
            allow_shell=allow_shell,
        ) as runtime:
            _render_events(runtime)
            show_welcome()
            console.print(f"Workspace: {runtime.workspace.root_path}")
            console.print(f"Model: {runtime.selected_model.model.display_name}")
            state = InteractiveSession(
                runtime.service,
                Path(runtime.workspace.root_path),
                runtime.workspace.id,
            )

            async def create_run(user_message: str, session_id: str | None):
                return await runtime.create_run(
                    user_message=user_message,
                    session_id=session_id,
                )

            await state.run(create_run=create_run)

    try:
        asyncio.run(run_interactive())
    except (CliRuntimeError, RuntimeError) as error:
        raise click.ClickException(str(error)) from error


@cli.command()
@click.option("--data-dir", type=click.Path(), help="CodeHarness data directory")
def config(data_dir: str | None) -> None:
    """Show non-secret database configuration."""
    configured_data_dir = _data_dir(data_dir)
    database_path = configured_data_dir / "app.db"
    console.print(f"Data directory: {configured_data_dir}")
    console.print(f"Database: {database_path}")
    if not database_path.exists():
        console.print("[yellow]Database has not been created[/yellow]")
        return

    async def show_config() -> None:
        database = Database(database_path)
        await database.initialize()
        try:
            async with database.get_session() as session:
                providers = await ProviderRepository(session).list()
                models = await ModelConfigurationRepository(session).list(enabled_only=True)
                default_model = await ModelConfigurationRepository(session).get_default()
        finally:
            await database.close()
        console.print(f"Enabled providers: {sum(provider.enabled for provider in providers)}")
        console.print(f"Enabled models: {len(models)}")
        console.print(f"Default model: {default_model.model_id if default_model else '(none)'}")

    asyncio.run(show_config())


if __name__ == "__main__":
    cli()
