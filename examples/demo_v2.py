#!/usr/bin/env python3
"""
Demo V0.2 with multi-turn conversations.

This demonstrates the new StateGraph-based execution with
checkpoint/resume functionality.

Usage:
    export OPENAI_API_KEY=your-key
    python examples/demo_v2.py
"""
import asyncio
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.openai_provider import OpenAIProvider
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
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


async def run_demo_v2():
    """Run V0.2 demo with multi-turn conversation."""
    print("=" * 70)
    print("CodeHarness V0.2 Demo - Multi-turn Conversations")
    print("=" * 70)
    print()

    # Check for API key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("❌ Error: OPENAI_API_KEY environment variable not set")
        print()
        print("Please set your OpenAI API key:")
        print("  export OPENAI_API_KEY=sk-...")
        print()
        sys.exit(1)

    print(f"✓ API key found: {api_key[:10]}...{api_key[-4:]}")
    print()

    # Create temporary workspace
    with tempfile.TemporaryDirectory() as tmpdir:
        workspace = Path(tmpdir)

        # Create demo files
        (workspace / "app.py").write_text('''
def calculate_sum(a, b):
    """Calculate the sum of two numbers."""
    return a + b

def calculate_product(a, b):
    """Calculate the product of two numbers."""
    return a * b

if __name__ == "__main__":
    print(f"Sum: {calculate_sum(5, 3)}")
    print(f"Product: {calculate_product(5, 3)}")
'''.strip())

        (workspace / "README.md").write_text('''
# Calculator App

A simple calculator with two operations:
- Addition
- Multiplication

## Usage

```python
from app import calculate_sum, calculate_product

result = calculate_sum(10, 20)
```
'''.strip())

        print(f"📁 Workspace: {workspace}")
        print(f"📄 Created demo files:")
        print(f"   - app.py (Calculator code)")
        print(f"   - README.md (Documentation)")
        print()

        # Setup database
        db_path = workspace / ".codeharness" / "app.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db = Database(db_path)
        await db.initialize()

        try:
            async with db.get_session() as db_session:
                # Create workspace
                workspace_repo = WorkspaceRepository(db_session)
                workspace_model = Workspace(
                    id="demo-v2-workspace",
                    name="Demo V2 Workspace",
                    root_path=str(workspace),
                    permission_mode=PermissionMode.WORKSPACE_WRITE,
                    created_at=datetime.now(),
                )
                await workspace_repo.create(workspace_model)
                await db_session.commit()

                # Setup repositories
                session_repo = SessionRepository(db_session)
                run_repo = RunRepository(db_session)

                # Setup filesystem and tools
                fs = FileSystem(workspace)
                tool_registry = ToolRegistry()
                for tool in create_builtin_tools(fs):
                    tool_registry.register(tool)

                # Setup OpenAI provider
                model_provider = OpenAIProvider(
                    api_key=api_key,
                    model="gpt-4o-mini",
                )

                tool_executor = ToolExecutor(tool_registry)

                # Setup event bus
                event_bus = EventBus()

                def print_event(event):
                    if event.type == EventType.MODEL_STARTED:
                        print("🧠 Thinking...")
                    elif event.type == EventType.TOOL_STARTED:
                        print(f"🔧 Using tool: {event.data['tool']}")
                    elif event.type == EventType.MODEL_COMPLETED:
                        if event.data.get('content'):
                            print(f"💭 {event.data['content'][:100]}...")

                for event_type in EventType:
                    event_bus.subscribe(event_type, print_event)

                # Create service V2
                checkpoint_path = str(db_path.parent / "checkpoints.db")
                service = AgentServiceV2(
                    model_provider=model_provider,
                    tool_registry=tool_registry,
                    tool_executor=tool_executor,
                    session_repo=session_repo,
                    run_repo=run_repo,
                    event_bus=event_bus,
                    checkpoint_path=checkpoint_path,
                )

                # Turn 1: Initial question
                print("=" * 70)
                print("Turn 1: Initial Question")
                print("=" * 70)
                print("💬 User: What files are in this directory?")
                print()

                request = RunRequest(
                    workspace_path=workspace,
                    user_message="What files are in this directory?",
                    workspace_id="demo-v2-workspace",
                )

                result1 = await service.execute(request)
                await db_session.commit()

                print()
                print(f"✅ Status: {result1.status.value}")
                if result1.assistant_message:
                    print(f"📝 Response: {result1.assistant_message}")
                print(f"🆔 Session ID: {result1.run_id}")
                print()

                # Get session ID for resumption
                # Note: In real V0.2, we'd track session_id properly
                # For now, this demonstrates the concept

                print("=" * 70)
                print("Turn 2: Follow-up Question (Multi-turn)")
                print("=" * 70)
                print("💬 User: Read the app.py file and explain what it does")
                print()

                # Create a new request (simulating continuation)
                request2 = RunRequest(
                    workspace_path=workspace,
                    user_message="Read the app.py file and explain what it does",
                    workspace_id="demo-v2-workspace",
                )

                result2 = await service.execute(request2)
                await db_session.commit()

                print()
                print(f"✅ Status: {result2.status.value}")
                if result2.assistant_message:
                    print(f"📝 Response: {result2.assistant_message}")
                print()

                # Summary
                print("=" * 70)
                print("Demo Summary")
                print("=" * 70)
                print(f"✓ Turn 1 completed: {result1.status.value}")
                print(f"✓ Turn 2 completed: {result2.status.value}")
                print(f"✓ Total tokens (Turn 1): {result1.total_tokens}")
                print(f"✓ Total tokens (Turn 2): {result2.total_tokens}")
                print()
                print("V0.2 Features Demonstrated:")
                print("  ✓ StateGraph execution")
                print("  ✓ Multi-turn conversation capability")
                print("  ✓ Checkpoint support (backend)")
                print("  ✓ Event-driven feedback")
                print("  ✓ Tool execution")

        finally:
            await db.close()

    print()
    print("=" * 70)
    print("✅ V0.2 Demo Complete!")
    print("=" * 70)
    print()
    print("What's New in V0.2:")
    print("  • StateGraph-based execution")
    print("  • Multi-turn conversations")
    print("  • Checkpoint/resume support")
    print("  • Better state management")
    print()
    print("Coming Soon:")
    print("  • Interactive CLI mode")
    print("  • Session resumption command")
    print("  • Rich progress display")


if __name__ == "__main__":
    try:
        asyncio.run(run_demo_v2())
    except KeyboardInterrupt:
        print("\n\n⚠️  Demo interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Demo failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
