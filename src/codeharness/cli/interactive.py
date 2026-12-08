"""Enhanced CLI with Rich rendering and interactive mode."""
from collections.abc import Awaitable, Callable
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Confirm, Prompt
from rich.table import Table

from codeharness.agent.events import Event, EventType
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.infrastructure.models import RunStatus

console = Console()


class InteractiveSession:
    """Interactive REPL-style session."""

    def __init__(self, service: AgentServiceV2, workspace_path: Path, workspace_id: str):
        """
        Initialize interactive session.

        Args:
            service: Agent service V2
            workspace_path: Workspace path
            workspace_id: Workspace ID
        """
        self.service = service
        self.workspace_path = workspace_path
        self.workspace_id = workspace_id
        self.session_id: str | None = None
        self.turn_count = 0

    async def run(
        self,
        create_run: Callable[[str, str | None], Awaitable[object]] | None = None,
    ) -> None:
        """Run interactive REPL."""
        console.print(
            Panel.fit(
                "[bold cyan]CodeHarness Interactive Mode[/bold cyan]\n"
                "Type your questions or commands. Type 'exit' or 'quit' to leave.",
                border_style="cyan",
            )
        )
        console.print()

        while True:
            # Get user input
            try:
                user_input = Prompt.ask("[bold green]You[/bold green]")
            except (EOFError, KeyboardInterrupt):
                console.print("\n[yellow]Goodbye![/yellow]")
                break

            # Check for exit
            if user_input.lower() in ["exit", "quit", "q"]:
                if Confirm.ask("Are you sure you want to exit?"):
                    console.print("[yellow]Goodbye![/yellow]")
                    break
                else:
                    continue

            # Skip empty input
            if not user_input.strip():
                continue

            # Process request
            self.turn_count += 1
            await self._process_turn(user_input, create_run)

    async def _process_turn(
        self,
        user_message: str,
        create_run: Callable[[str, str | None], Awaitable[object]] | None = None,
    ) -> None:
        """
        Process one turn of conversation.

        Args:
            user_message: User's message
        """
        # Show thinking indicator
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task(description="Thinking...", total=None)

            if create_run is None:
                raise RuntimeError("Interactive runs require a durable run factory")
            run = await create_run(user_message, self.session_id)
            request = RunRequest(
                workspace_path=self.workspace_path,
                user_message=user_message,
                session_id=run.session_id,
                workspace_id=self.workspace_id,
                existing_run_id=run.id,
            )

            # Execute (with history if continuing session)
            try:
                result = await self.service.execute(
                    request,
                    load_history=self.session_id is not None
                )
                while result.status == RunStatus.WAITING_USER and result.question:
                    answer = self._ask_question(result.question)
                    result = await self.service.resume_interrupted(result.run_id, answer)
                self.session_id = run.session_id
            except Exception as e:
                console.print(f"[bold red]Error:[/bold red] {e}")
                return

        # Display result
        if result.status == RunStatus.COMPLETED:
            if result.assistant_message:
                console.print(
                    Panel(
                        result.assistant_message,
                        title="[bold blue]Assistant[/bold blue]",
                        border_style="blue",
                    )
                )
            else:
                console.print("[yellow]No response from assistant[/yellow]")

            # Show token usage
            if result.total_tokens > 0:
                console.print(
                    f"[dim]Tokens used: {result.total_tokens}[/dim]"
                )
        elif result.status == RunStatus.WAITING_USER:
            console.print(
                "[yellow]Run is waiting for input. Use "
                f"`codeharness resume {result.run_id}` to continue later.[/yellow]"
            )
        else:
            console.print(
                f"[bold red]Error:[/bold red] {result.error or 'Unknown error'}"
            )

        console.print()

    @staticmethod
    def _ask_question(question: dict):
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
            indexes = {
                int(value.strip())
                for value in raw.split(",")
                if value.strip().isdigit()
            }
            return [
                option
                for index, option in enumerate(options, start=1)
                if index in indexes
            ]
        return Prompt.ask(text)


def format_event(event: Event) -> str:
    """
    Format event for display.

    Args:
        event: Event to format

    Returns:
        Formatted string
    """
    if event.type == EventType.MODEL_STARTED:
        return "🧠 Model thinking..."
    elif event.type == EventType.MODEL_COMPLETED:
        tokens = event.data.get("tokens", 0)
        return f"✓ Model completed ({tokens} tokens)"
    elif event.type == EventType.TOOL_STARTED:
        tool = event.data.get("tool", "unknown")
        return f"🔧 Using tool: {tool}"
    elif event.type == EventType.TOOL_COMPLETED:
        tool = event.data.get("tool", "unknown")
        return f"✓ Tool completed: {tool}"
    elif event.type == EventType.TOOL_FAILED:
        tool = event.data.get("tool", "unknown")
        error = event.data.get("error", "unknown")
        return f"✗ Tool failed: {tool} ({error})"
    elif event.type == EventType.PLAN_UPDATED:
        plan = event.data.get("plan") or {}
        progress = plan.get("progress") or {}
        return (
            f"Plan updated (revision {plan.get('revision')}, "
            f"{progress.get('completed', 0)}/{progress.get('total', 0)} completed)"
        )
    else:
        return f"Event: {event.type.value}"


def display_run_result(result, verbose: bool = False) -> None:
    """
    Display run result with Rich formatting.

    Args:
        result: Execution result
        verbose: Show detailed information
    """
    if result.status == RunStatus.COMPLETED:
        # Success
        if result.assistant_message:
            console.print(
                Panel(
                    result.assistant_message,
                    title="[bold green]✓ Response[/bold green]",
                    border_style="green",
                )
            )

        if verbose:
            console.print(f"\n[dim]Run ID: {result.run_id}[/dim]")
            console.print(f"[dim]Tokens: {result.total_tokens}[/dim]")

    elif result.status == RunStatus.FAILED:
        # Failure
        console.print(
            Panel(
                result.error or "Unknown error",
                title="[bold red]✗ Error[/bold red]",
                border_style="red",
            )
        )

        if verbose:
            console.print(f"\n[dim]Run ID: {result.run_id}[/dim]")


def display_session_list(sessions: list) -> None:
    """
    Display list of sessions in a table.

    Args:
        sessions: List of session objects
    """
    if not sessions:
        console.print("[yellow]No sessions found[/yellow]")
        return

    table = Table(title="Sessions")
    table.add_column("ID", style="cyan")
    table.add_column("Title", style="white")
    table.add_column("Created", style="dim")
    table.add_column("Workspace", style="blue")

    for session in sessions:
        table.add_row(
            session.id[:8] + "...",
            session.title or "(untitled)",
            str(session.created_at),
            session.workspace_id,
        )

    console.print(table)


def show_welcome() -> None:
    """Display welcome message."""
    console.print(
        Panel.fit(
            "[bold cyan]CodeHarness V0.2[/bold cyan]\n"
            "AI-powered coding assistant with multi-turn conversations",
            border_style="cyan",
        )
    )
    console.print()
