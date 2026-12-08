"""Product-level subagent scheduling through the Web and CLI runtimes."""
from __future__ import annotations

import asyncio
import re
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from codeharness.agent.model import ModelResponse
from codeharness.agent.service_v2 import RunRequest
from codeharness.api import server
from codeharness.cli.runtime import open_cli_runtime
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import (
    ConfiguredModel,
    ModelProvider,
    PermissionMode,
    Run,
    RunStatus,
    Session,
)
from codeharness.infrastructure.repositories import (
    ModelConfigurationRepository,
    ProviderRepository,
    RunRepository,
    SessionRepository,
    SubagentSettingsRepository,
)
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.workspace.worktree import create_worktree, inspect_worktree


class TwoExplorerProvider:
    """Drive the parent to spawn two Explorers while children answer directly."""

    model = "model-a"

    def __init__(self) -> None:
        self.child_calls = 0

    def with_options(self, model, effort, omit_temperature=False):
        return self

    async def stream_response(self, messages, tools=None, **kwargs):
        final = ModelResponse(
            content="parent integrated two explorer results",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )
        tool_messages = [message for message in messages if message.role == "tool"]
        tool_names = [message.name for message in tool_messages]
        if "wait_agent" in tool_names:
            yield final.content
            yield final
            return
        if "spawn_agent" in tool_names:
            agent_ids = []
            for message in tool_messages:
                if message.name != "spawn_agent":
                    continue
                match = re.search(r"['\"]agent_id['\"]\s*:\s*['\"]([^'\"]+)", message.content or "")
                if match:
                    agent_ids.append(match.group(1))
            assert len(agent_ids) == 2
            yield ModelResponse(
                content=None,
                tool_calls=[
                    {
                        "id": "wait-1",
                        "type": "function",
                        "function": {
                            "name": "wait_agent",
                            "arguments": (
                                '{"agent_ids":'
                                + str(agent_ids).replace("'", '"')
                                + ',"timeout_ms":5000}'
                            ),
                        },
                    }
                ],
                usage=None,
                finish_reason="tool_calls",
            )
            return
        yield ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": "spawn-1",
                    "type": "function",
                    "function": {
                        "name": "spawn_agent",
                        "arguments": '{"agent_type":"explorer","task":"inspect first area"}',
                    },
                },
                {
                    "id": "spawn-2",
                    "type": "function",
                    "function": {
                        "name": "spawn_agent",
                        "arguments": '{"agent_type":"explorer","task":"inspect second area"}',
                    },
                },
            ],
            usage=None,
            finish_reason="tool_calls",
        )

    async def generate(self, messages, tools=None, **kwargs):
        self.child_calls += 1
        return ModelResponse(
            content=f"explorer finding {self.child_calls}",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )


async def configure_model(database: Database) -> str:
    now = datetime.utcnow()
    provider_id = "provider-subagent"
    model_id = "configured-subagent"
    async with database.get_session() as session:
        await ProviderRepository(session).create(
            ModelProvider(
                id=provider_id,
                name="Subagent test provider",
                base_url="https://example.test/v1",
                api_format="openai-chat",
                auth_type="none",
                metadata_provider_id="openai",
                enabled=True,
                preset_id=None,
                created_at=now,
                updated_at=now,
            )
        )
        await ModelConfigurationRepository(session).create(
            ConfiguredModel(
                id=model_id,
                provider_id=provider_id,
                model_id="model-a",
                display_name="model-a",
                enabled=True,
                origin="manual",
                availability="available",
                is_default=True,
                reasoning_supported=None,
                reasoning_options=None,
                reasoning_default=None,
                metadata=None,
                created_at=now,
                updated_at=now,
            )
        )
        await SubagentSettingsRepository(session).set_enabled(True)
        await session.commit()
    return model_id


def git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout


def git_workspace(path: Path) -> Path:
    repository = path / "repo"
    repository.mkdir()
    git(repository, "init")
    git(repository, "config", "user.email", "test@example.com")
    git(repository, "config", "user.name", "Test")
    workspace = repository / "subdir"
    workspace.mkdir()
    (workspace / "shared.txt").write_text("base\n")
    git(repository, "add", ".")
    git(repository, "commit", "-m", "base")
    return workspace


async def wait_for_terminal(client: httpx.AsyncClient, base: str):
    state = None
    for _ in range(300):
        state = (await client.get(base)).json()
        if state["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
            return state
        await asyncio.sleep(0.01)
    raise AssertionError(f"Run did not finish: {state}")


@pytest.mark.asyncio
async def test_web_parent_schedules_two_explorers_and_returns_lifecycle(tmp_path: Path):
    database = Database(tmp_path / "app.db")
    await database.initialize()
    await configure_model(database)
    provider = TwoExplorerProvider()
    try:
        with (
            patch.object(server, "database", database),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://test",
            ) as client:
                workspace = (
                    await client.post(
                        "/api/workspaces",
                        json={"root_path": str(tmp_path)},
                    )
                ).json()
                run_id = str(uuid.uuid4())
                response = await client.post(
                    f"/api/workspaces/{workspace['id']}/agent-runs",
                    json={
                        "run_id": run_id,
                        "user_message": "delegate two independent investigations",
                    },
                )
                assert response.status_code == 200, response.text
                base = f"/api/workspaces/{workspace['id']}/agent-runs/{run_id}"
                state = await wait_for_terminal(client, base)
                assert state["status"] == "COMPLETED", state
                assert state["assistant_message"] == (
                    "parent integrated two explorer results"
                )
                assert provider.child_calls == 2

                events = (await client.get(base + "/events")).text
                assert events.count("subagent.started") == 2
                assert events.count("subagent.completed") == 2

                messages = (
                    await client.get(
                        f"/api/workspaces/{workspace['id']}/sessions/"
                        f"{response.json()['session_id']}/messages"
                    )
                ).json()
                assistant = next(
                    message for message in messages if message["role"] == "assistant"
                )
                steps = assistant["process_steps"]
                subagents = [
                    step for step in steps if step["id"].startswith("subagent-")
                ]
                assert len(subagents) == 2
                assert all(step["status"] == "completed" for step in subagents)
                assert all("任务：inspect" in (step["content"] or "") for step in subagents)
                assert all("耗时：" in (step["content"] or "") for step in subagents)
                assert all(
                    "结果：explorer finding" in (step["content"] or "")
                    for step in subagents
                )
                assert not any(
                    step["kind"] == "model"
                    and "explorer finding" in (step["content"] or "")
                    for step in steps
                )
                assert not any(
                    step["tool"] in {"read_file", "list_files", "grep"}
                    for step in steps
                )
        async with database.get_session() as session:
            children = await RunRepository(session).list_children(run_id)
        assert len(children) == 2
        assert all(child.status.value == "COMPLETED" for child in children)
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_restart_keeps_running_child_and_modified_worktree_without_resume(
    tmp_path: Path,
):
    workspace_path = git_workspace(tmp_path)
    database_path = tmp_path / "data" / "app.db"
    parent_run_id = f"parent_{uuid.uuid4().hex}"
    child_run_id = f"child_{uuid.uuid4().hex}"
    database = Database(database_path)
    await database.initialize()
    workspace_id: str | None = None
    try:
        with patch.object(server, "database", database):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://test",
            ) as client:
                workspace = (
                    await client.post(
                        "/api/workspaces",
                        json={"root_path": str(workspace_path)},
                    )
                ).json()
                workspace_id = workspace["id"]

        worktree = await create_worktree(
            workspace_path,
            parent_run_id,
            child_run_id,
            managed_root=tmp_path / "managed-worktrees",
        )
        (worktree.workspace_path / "shared.txt").write_text("child change\n")
        changed = await inspect_worktree(worktree)
        assert changed.safe_to_remove is False

        now = datetime.utcnow()
        async with database.get_session() as session:
            parent_session_id = str(uuid.uuid4())
            child_session_id = str(uuid.uuid4())
            await SessionRepository(session).create(
                Session(
                    id=parent_session_id,
                    workspace_id=workspace_id,
                    agent_id="default",
                    thread_id=str(uuid.uuid4()),
                    title="restart parent",
                    created_at=now,
                    updated_at=now,
                )
            )
            await RunRepository(session).create(
                Run(
                    id=parent_run_id,
                    session_id=parent_session_id,
                    status=RunStatus.RUNNING,
                    user_message="delegate an isolated worker",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await AgentRunRepository(session).create(
                parent_run_id,
                PermissionMode.WORKSPACE_WRITE,
            )
            await SessionRepository(session).create(
                Session(
                    id=child_session_id,
                    workspace_id=workspace_id,
                    agent_id="worker",
                    thread_id=str(uuid.uuid4()),
                    title="restart child",
                    created_at=now,
                    updated_at=now,
                    archived_at=now,
                )
            )
            await RunRepository(session).create(
                Run(
                    id=child_run_id,
                    session_id=child_session_id,
                    status=RunStatus.RUNNING,
                    user_message="modify shared.txt",
                    result=None,
                    error=None,
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                    parent_run_id=parent_run_id,
                    agent_type="worker",
                    isolation="worktree",
                )
            )
            await AgentRunRepository(session).create(
                child_run_id,
                PermissionMode.WORKSPACE_WRITE,
            )
            await RunRepository(session).update_worktree_metadata(
                child_run_id,
                isolation="worktree",
                worktree_path=str(worktree.workspace_path),
                branch=worktree.branch,
                base_commit=worktree.base_commit,
                changed_files=changed.changed_files,
                cleaned=False,
                warnings=[],
            )
            await session.commit()
    finally:
        await database.close()

    restarted = Database(database_path)
    await restarted.initialize()
    try:
        with patch.object(server, "database", restarted):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://test",
            ) as client:
                base = f"/api/workspaces/{workspace_id}/agent-runs"
                parent = (await client.get(f"{base}/{parent_run_id}")).json()
                child = (await client.get(f"{base}/{child_run_id}")).json()

        assert parent["status"] == "RUNNING"
        assert parent["execution_state"] == "unknown"
        assert child["status"] == "RUNNING"
        assert child["execution_state"] == "unknown"
        assert child["parent_run_id"] == parent_run_id
        assert child["agent_type"] == "worker"
        assert child["isolation"] == "worktree"
        assert child["worktree_path"] == str(worktree.workspace_path)
        assert child["worktree_branch"] == worktree.branch
        assert child["worktree_base_commit"] == worktree.base_commit
        assert child["worktree_changed_files"] == ["subdir/shared.txt"]
        assert child["worktree_cleaned"] is False

        assert (worktree.workspace_path / "shared.txt").read_text() == "child change\n"
        assert (workspace_path / "shared.txt").read_text() == "base\n"
        retained = await inspect_worktree(worktree)
        assert retained.safe_to_remove is False
        assert "codeharness/" in git(worktree.repository_root, "branch", "--list")
    finally:
        await restarted.close()


@pytest.mark.asyncio
async def test_cli_parent_schedules_two_explorers_and_resets_per_run(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("CODEHARNESS_OBSERVABILITY__ENABLED", "false")
    workspace_path = tmp_path / "workspace"
    workspace_path.mkdir()
    data_dir = tmp_path / "data"
    database = Database(data_dir / "app.db")
    await database.initialize()
    await configure_model(database)
    provider = TwoExplorerProvider()
    try:
        with patch(
            "codeharness.cli.runtime.create_runtime_provider",
            return_value=provider,
        ):
            async with open_cli_runtime(
                workspace_path,
                data_dir=data_dir,
            ) as runtime:
                assert runtime.subagent_manager is not None
                first = await runtime.create_run(user_message="delegate first")
                first_result = await runtime.service.execute(
                    RunRequest(
                        workspace_path=workspace_path,
                        workspace_id=runtime.workspace.id,
                        session_id=first.session_id,
                        user_message=first.user_message,
                        existing_run_id=first.id,
                        use_memory=False,
                    )
                )
                assert first_result.status.value == "COMPLETED"
                assert first_result.assistant_message == (
                    "parent integrated two explorer results"
                )
                assert runtime.subagent_manager.created_count == 2
                async with database.get_session() as session:
                    children = await RunRepository(session).list_children(first.id)
                assert len(children) == 2

                second = await runtime.create_run(user_message="delegate second")
                assert runtime.subagent_manager.parent.run_id == second.id
                assert runtime.subagent_manager.created_count == 0
                second_result = await runtime.service.execute(
                    RunRequest(
                        workspace_path=workspace_path,
                        workspace_id=runtime.workspace.id,
                        session_id=second.session_id,
                        user_message=second.user_message,
                        existing_run_id=second.id,
                        use_memory=False,
                    )
                )
                assert second_result.status.value == "COMPLETED"
                assert runtime.subagent_manager.created_count == 2
        assert provider.child_calls == 4
    finally:
        await database.close()
