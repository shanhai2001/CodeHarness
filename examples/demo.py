#!/usr/bin/env python3
"""
Demo script showing CodeHarness in action without requiring API key.

This demonstrates the full flow with a mocked model provider.
"""
import asyncio
import tempfile
from datetime import datetime
from pathlib import Path

from codeharness.agent.events import Event, EventBus, EventType
from codeharness.agent.model import ModelMessage, ModelResponse, ModelUsage
from codeharness.agent.service import AgentService, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Workspace
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.workspace.builtin_tools import create_builtin_tools
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry


class MockModelProvider:
    """Mock model provider for demo."""

    async def generate(self, messages, tools=None, **kwargs):
        """Return a mock response with a tool call."""
        # Simulate model deciding to read a file
        return ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": "call_demo",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": '{"path": "demo.txt"}',
                    },
                }
            ],
            usage=ModelUsage(prompt_tokens=50, completion_tokens=30, total_tokens=80),
            finish_reason="tool_calls",
        )


async def run_demo():
    """Run a demo session."""
    print("=" * 60)
    print("CodeHarness Demo - File Reading")
    print("=" * 60)
    print()

    # Create temporary workspace
    with tempfile.TemporaryDirectory() as tmpdir:
        workspace = Path(tmpdir)

        # Create a demo file
        demo_file = workspace / "demo.txt"
        demo_file.write_text("Hello from CodeHarness!\nThis is a demo file.\nLine 3 here.")

        print(f"📁 Workspace: {workspace}")
        print(f"📄 Created: demo.txt")
        print()

        # Setup database
        db_path = workspace / ".codeharness" / "app.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db = Database(db_path)
        await db.initialize()

        try:
            async with db.get_session() as db_session:
                # Create workspace first (required by foreign key)
                workspace_repo = WorkspaceRepository(db_session)
                workspace_model = Workspace(
                    id="demo-workspace",
                    name="Demo Workspace",
                    root_path=str(workspace),
                    permission_mode=PermissionMode.WORKSPACE_WRITE,
                    created_at=datetime.now(),
                )
                await workspace_repo.create(workspace_model)
                await db_session.commit()

                # Setup components
                session_repo = SessionRepository(db_session)
                run_repo = RunRepository(db_session)

                fs = FileSystem(workspace)
                tool_registry = ToolRegistry()
                for tool in create_builtin_tools(fs):
                    tool_registry.register(tool)

                model_provider = MockModelProvider()
                tool_executor = ToolExecutor(tool_registry)

                # Setup event tracking
                event_bus = EventBus()
                events = []

                def track_event(event: Event):
                    events.append(event)
                    # Print events
                    if event.type == EventType.RUN_STARTED:
                        print("🚀 Starting run...")
                    elif event.type == EventType.MODEL_STARTED:
                        print("🧠 Calling model...")
                    elif event.type == EventType.MODEL_COMPLETED:
                        print(f"✓ Model returned (tool_calls: {event.data.get('tool_calls', 0)})")
                    elif event.type == EventType.TOOL_STARTED:
                        print(f"🔧 Executing: {event.data['tool']}({event.data['arguments']})")
                    elif event.type == EventType.TOOL_COMPLETED:
                        print("✓ Tool execution successful")
                        result = event.data.get('result', {})
                        if isinstance(result, dict) and 'content' in result:
                            print("\n📄 File content:")
                            print("-" * 60)
                            print(result['content'][:200])  # First 200 chars
                            print("-" * 60)
                    elif event.type == EventType.RUN_COMPLETED:
                        print("\n✅ Run completed successfully!")

                for event_type in EventType:
                    event_bus.subscribe(event_type, track_event)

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
                print("💬 User: Please read the demo.txt file")
                print()

                request = RunRequest(
                    workspace_path=workspace,
                    user_message="Please read the demo.txt file",
                    workspace_id="demo-workspace",
                )

                result = await service.execute(request)

                await db_session.commit()

                # Summary
                print()
                print("=" * 60)
                print("Summary")
                print("=" * 60)
                print(f"Status: {result.status.value}")
                print(f"Run ID: {result.run_id}")
                print(f"Events fired: {len(events)}")
                print()

                # Show event flow
                print("Event flow:")
                for i, event in enumerate(events, 1):
                    print(f"  {i}. {event.type.value}")

        finally:
            await db.close()

    print()
    print("=" * 60)
    print("Demo completed!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(run_demo())
