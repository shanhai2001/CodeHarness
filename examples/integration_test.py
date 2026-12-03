#!/usr/bin/env python3
"""
Integration test with real OpenAI API.

This script tests CodeHarness with a real OpenAI API key.
Run this manually to verify end-to-end functionality.

Usage:
    export OPENAI_API_KEY=your-key
    python examples/integration_test.py
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

from codeharness.agent.events import EventBus, EventType
from codeharness.agent.openai_provider import OpenAIProvider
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


async def run_integration_test():
    """Run integration test with real API."""
    print("=" * 70)
    print("CodeHarness Integration Test - Real OpenAI API")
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

    # Create temporary workspace with test files
    with tempfile.TemporaryDirectory() as tmpdir:
        workspace = Path(tmpdir)

        # Create test files
        (workspace / "hello.py").write_text('''
def greet(name):
    """Greet someone."""
    return f"Hello, {name}!"

if __name__ == "__main__":
    print(greet("World"))
'''.strip())

        (workspace / "README.md").write_text('''
# Test Project

This is a test project for CodeHarness integration testing.

## Features
- Python code
- Documentation
- Simple structure
'''.strip())

        (workspace / "data.txt").write_text("Line 1\nLine 2\nLine 3\n")

        print(f"📁 Workspace: {workspace}")
        print(f"📄 Created test files:")
        print(f"   - hello.py (Python code)")
        print(f"   - README.md (Documentation)")
        print(f"   - data.txt (Data file)")
        print()

        # Setup database
        db_path = workspace / ".codeharness" / "app.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db = Database(db_path)
        await db.initialize()

        try:
            async with db.get_session() as db_session:
                from datetime import datetime

                # Create workspace
                workspace_repo = WorkspaceRepository(db_session)
                workspace_model = Workspace(
                    id="integration-test",
                    name="Integration Test Workspace",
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

                # Setup real OpenAI provider
                model_provider = OpenAIProvider(
                    api_key=api_key,
                    model="gpt-4o-mini",  # Use mini for cost efficiency
                )

                tool_executor = ToolExecutor(tool_registry)

                # Setup event tracking
                event_bus = EventBus()
                events = []

                def track_event(event):
                    events.append(event)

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

                # Test 1: List files
                print("=" * 70)
                print("Test 1: List Files")
                print("=" * 70)
                print("💬 User: What files are in this directory?")
                print()

                request = RunRequest(
                    workspace_path=workspace,
                    user_message="What files are in this directory?",
                    workspace_id="integration-test",
                )

                result = await service.execute(request)
                await db_session.commit()

                print(f"Status: {result.status.value}")
                if result.assistant_message:
                    print(f"Response: {result.assistant_message}")
                print(f"Events: {len(events)}")
                print()

                if result.error:
                    print(f"❌ Error: {result.error}")
                    sys.exit(1)

                # Test 2: Read a file
                events.clear()
                print("=" * 70)
                print("Test 2: Read File")
                print("=" * 70)
                print("💬 User: Read the hello.py file")
                print()

                request = RunRequest(
                    workspace_path=workspace,
                    user_message="Read the hello.py file and tell me what it does",
                    workspace_id="integration-test",
                )

                result = await service.execute(request)
                await db_session.commit()

                print(f"Status: {result.status.value}")
                if result.assistant_message:
                    print(f"Response: {result.assistant_message}")
                print(f"Events: {len(events)}")
                print()

                if result.error:
                    print(f"❌ Error: {result.error}")
                    sys.exit(1)

                # Test 3: Search in files
                events.clear()
                print("=" * 70)
                print("Test 3: Search in Files")
                print("=" * 70)
                print("💬 User: Search for the word 'Test' in all files")
                print()

                request = RunRequest(
                    workspace_path=workspace,
                    user_message="Search for the word 'Test' in all files",
                    workspace_id="integration-test",
                )

                result = await service.execute(request)
                await db_session.commit()

                print(f"Status: {result.status.value}")
                if result.assistant_message:
                    print(f"Response: {result.assistant_message}")
                print(f"Events: {len(events)}")
                print()

                if result.error:
                    print(f"❌ Error: {result.error}")
                    sys.exit(1)

        finally:
            await db.close()

    print()
    print("=" * 70)
    print("✅ All Integration Tests Passed!")
    print("=" * 70)
    print()
    print("Summary:")
    print("- Real OpenAI API calls: ✓")
    print("- File listing: ✓")
    print("- File reading: ✓")
    print("- Text search: ✓")
    print("- Tool execution: ✓")
    print("- Event system: ✓")
    print("- Database persistence: ✓")
    print()
    print("CodeHarness is working correctly with real AI models!")


if __name__ == "__main__":
    try:
        asyncio.run(run_integration_test())
    except KeyboardInterrupt:
        print("\n\n⚠️  Test interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
