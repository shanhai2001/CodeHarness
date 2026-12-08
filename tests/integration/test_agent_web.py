"""Agent web runs: persisted questions, stream replay and backend permissions."""
import asyncio
import json
import sys
import uuid
from datetime import datetime
from unittest.mock import patch

import httpx
import pytest

from codeharness.agent.model import ModelResponse
from codeharness.api import server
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
)
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.infrastructure.repositories.durable_tool_execution import (
    DurableToolExecutionRepository,
)
from codeharness.infrastructure.tables import EventTable


async def configure_models(
    db: Database,
    models: list[dict],
    *,
    metadata_provider_id: str = "openai",
) -> list[str]:
    """Persist one provider and enabled models for web runtime tests."""
    now = datetime.utcnow()
    provider_id = "provider-test"
    async with db.get_session() as session:
        await ProviderRepository(session).create(
            ModelProvider(
                id=provider_id,
                name="测试供应商",
                base_url="https://example.test/v1",
                api_format="openai-chat",
                auth_type="none",
                metadata_provider_id=metadata_provider_id,
                enabled=True,
                preset_id=None,
                created_at=now,
                updated_at=now,
            )
        )
        configuration_ids = []
        for index, values in enumerate(models):
            configuration_id = f"configured-{index}-{uuid.uuid4()}"
            await ModelConfigurationRepository(session).create(
                ConfiguredModel(
                    id=configuration_id,
                    provider_id=provider_id,
                    model_id=values["model_id"],
                    display_name=values.get("display_name", values["model_id"]),
                    enabled=True,
                    origin="manual",
                    availability="available",
                    is_default=values.get("is_default", index == 0),
                    reasoning_supported=values.get("reasoning_supported"),
                    reasoning_options=values.get("reasoning_options"),
                    reasoning_default=values.get("reasoning_default"),
                    metadata=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            configuration_ids.append(configuration_id)
        await session.commit()
    return configuration_ids


class QuestionThenWrite:
    model = "model-a"

    def __init__(self):
        self.calls = 0
        self.messages = []

    def with_options(self, model, effort, omit_temperature=False):
        return self

    async def stream_response(self, messages, tools=None, **kwargs):
        self.calls += 1
        self.messages.append(messages)
        if self.calls == 1:
            yield ModelResponse(content=None, tool_calls=[{"id": "q", "type": "function", "function": {"name": "ask_user", "arguments": '{"question":"Choose","kind":"single_choice","options":["A","B"]}'}}], usage=None, finish_reason="tool_calls")
        elif self.calls == 2:
            yield ModelResponse(content=None, tool_calls=[{"id": "w", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"new.txt","content":"bad","expected_hash":null}'}}], usage=None, finish_reason="tool_calls")
        else:
            yield "Done"
            yield ModelResponse(content="Done", tool_calls=None, usage=None, finish_reason="stop")


class WriteThenFinish:
    model = "model-a"

    def __init__(self):
        self.calls = 0

    def with_options(self, model, effort, omit_temperature=False):
        return self

    async def stream_response(self, messages, tools=None, **kwargs):
        self.calls += 1
        if self.calls == 1:
            yield ModelResponse(content=None, tool_calls=[{"id": "w", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"new.txt","content":"created","expected_hash":null}'}}], usage=None, finish_reason="tool_calls")
        else:
            yield "Done"
            yield ModelResponse(content="Done", tool_calls=None, usage=None, finish_reason="stop")


class SlowProvider:
    model = "model-a"

    def __init__(self):
        self.started = asyncio.Event()

    def with_options(self, model, effort, omit_temperature=False):
        return self

    async def stream_response(self, messages, tools=None, **kwargs):
        self.started.set()
        yield "部分回复"
        await asyncio.Event().wait()


class SelectableProvider:
    def __init__(self, calls, model="model-a", effort=None, omit_temperature=False):
        self.calls, self.model, self.effort, self.omit_temperature = calls, model, effort, omit_temperature

    def supported_reasoning_controls(self):
        return {"effort"}

    def with_options(self, model, effort, omit_temperature=False):
        return SelectableProvider(self.calls, model, effort, omit_temperature)

    async def stream_response(self, messages, tools=None, **kwargs):
        self.calls.append((self.model, self.effort, self.omit_temperature))
        if not any(message.role == "tool" for message in messages):
            yield ModelResponse(content=None, tool_calls=[{"id": "q", "type": "function", "function": {"name": "ask_user", "arguments": '{"question":"Choose"}'}}], usage=None, finish_reason="tool_calls")
        else:
            yield "Done"
            yield ModelResponse(content="Done", tool_calls=None, usage=None, finish_reason="stop")


class SyncProvider:
    model = "model-a"

    async def generate(self, messages, tools=None, **kwargs):
        return ModelResponse(
            content="database response",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )


class PlanThenFinish:
    model = "model-a"

    def __init__(self):
        self.calls = 0

    def with_options(self, model, effort, omit_temperature=False):
        return self

    def _plan_call(self, call_id, tasks, explanation):
        return ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": "update_plan",
                        "arguments": json.dumps(
                            {"plan": tasks, "explanation": explanation},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
            usage=None,
            finish_reason="tool_calls",
        )

    async def stream_response(self, messages, tools=None, **kwargs):
        self.calls += 1
        if self.calls == 1:
            yield self._plan_call(
                "plan-1",
                [
                    {"id": "T1", "description": "分析", "status": "in_progress"},
                    {"id": "T2", "description": "实现", "depends_on": ["T1"]},
                ],
                "开始",
            )
        elif self.calls == 2:
            yield self._plan_call(
                "plan-2",
                [
                    {"id": "T1", "description": "分析", "status": "completed"},
                    {
                        "id": "T2",
                        "description": "实现",
                        "depends_on": ["T1"],
                        "status": "in_progress",
                    },
                ],
                "分析完成",
            )
        else:
            yield "完成"
            yield ModelResponse(
                content="完成",
                tool_calls=None,
                usage=None,
                finish_reason="stop",
            )


@pytest.mark.asyncio
async def test_legacy_sync_run_uses_database_model_binding(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    (configuration_id,) = await configure_models(db, [{"model_id": "model-a"}])
    try:
        with (
            patch.object(server, "database", db),
            patch.object(server, "model_provider", None),
            patch.object(server, "create_runtime_provider", return_value=SyncProvider()),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://test",
            ) as client:
                response = await client.post(
                    "/api/workspaces/-/runs",
                    json={"user_message": "hello"},
                )
                assert response.status_code == 200, response.text
                assert response.json()["assistant_message"] == "database response"
                run_id = response.json()["run_id"]
        async with db.get_session() as session:
            settings = await AgentRunRepository(session).model_settings(run_id)
            assert settings[0] == "model-a"
            assert settings[3] == configuration_id
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_selected_model_and_effort_survive_question_resume(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    calls = []
    provider = SelectableProvider(calls)
    model_a, model_b = await configure_models(
        db,
        [
            {"model_id": "model-a"},
            {
                "model_id": "model-b",
                "reasoning_supported": True,
                "reasoning_options": [
                    {"id": "low", "label": "Low"},
                    {"id": "high", "label": "High"},
                ],
            },
        ],
    )
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                options = (await client.get("/api/model-options")).json()
                assert options["default_model"] == model_a
                assert [
                    (item["id"], item["model_id"])
                    for item in options["models"]
                ] == [(model_a, "model-a"), (model_b, "model-b")]
                payload = {
                    "run_id": str(uuid.uuid4()),
                    "user_message": "go",
                    "model_id": model_b,
                    "reasoning_effort": "high",
                }
                assert (await client.post("/api/workspaces/-/agent-runs", json={**payload, "model_id": "unknown"})).status_code == 400
                assert (await client.post("/api/workspaces/-/agent-runs", json={**payload, "reasoning_effort": "medium"})).status_code == 400
                response = await client.post("/api/workspaces/-/agent-runs", json=payload)
                assert response.status_code == 200, response.text
                base = f"/api/workspaces/-/agent-runs/{payload['run_id']}"
                for _ in range(200):
                    state = (await client.get(base)).json()
                    if state["status"] == "WAITING_USER": break
                    await asyncio.sleep(.01)
                assert state["status"] == "WAITING_USER"
                assert (state["model_id"], state["reasoning_effort"]) == ("model-b", "high")
                # Existing request IDs remain idempotent even if the model is no longer selectable.
                async with db.get_session() as session:
                    assert await ModelConfigurationRepository(session).update(
                        model_b, {"enabled": False}
                    )
                    await session.commit()
                duplicate = await client.post("/api/workspaces/-/agent-runs", json=payload)
                assert duplicate.status_code == 200
                assert duplicate.json()["run_id"] == payload["run_id"]
                assert (await client.post(base + "/answer", json={"answer": "A"})).status_code == 200
                for _ in range(200):
                    state = (await client.get(base)).json()
                    if state["status"] == "COMPLETED": break
                    await asyncio.sleep(.01)
                assert state["status"] == "COMPLETED", state
                assert calls == [("model-b", "high", True), ("model-b", "high", True)]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_web_question_resume_stream_and_read_only(tmp_path):
    db = Database(tmp_path / "data" / "app.db")
    await db.initialize()
    provider = QuestionThenWrite()
    await configure_models(db, [{"model_id": "model-a"}])
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                workspace = (await client.post("/api/workspaces", json={"root_path": str(tmp_path)})).json()
                wid = workspace["id"]
                run_id = str(uuid.uuid4())
                base = f"/api/workspaces/{wid}/agent-runs/{run_id}"
                response = await client.post(f"/api/workspaces/{wid}/agent-runs", json={"run_id": run_id, "user_message": "go", "permission_mode": "read-only"})
                assert response.status_code == 200, response.text

                async def wait_for(status):
                    for _ in range(200):
                        current = await client.get(base)
                        assert current.status_code == 200, current.text
                        if current.json()["status"] == status:
                            return current.json()
                        await asyncio.sleep(.01)
                    raise AssertionError(current.text)

                waiting = await wait_for("WAITING_USER")
                assert waiting["question"]["question"] == "Choose"
                assert (await client.post(base + "/answer", json={"answer": "C"})).status_code == 422
                answers = await asyncio.gather(
                    client.post(base + "/answer", json={"answer": "A"}),
                    client.post(base + "/answer", json={"answer": "B"}),
                )
                assert sorted(r.status_code for r in answers) == [200, 409]
                done = await wait_for("COMPLETED")
                assert done["assistant_message"] == "Done"
                assert not (tmp_path / "new.txt").exists()
                assert any(m.role == "tool" and "read-only" in m.content for m in provider.messages[-1])
                event_response = await client.get(base + "/events")
                assert event_response.status_code == 200
                assert 'model.stream.chunk' in event_response.text
                assert 'Done' in event_response.text
                assert (await client.get(f"/api/workspaces/-/agent-runs/{run_id}")).status_code == 404
                active = await client.get(f"/api/workspaces/{wid}/sessions/{done['session_id']}/active-agent-run")
                assert active.json()["run_id"] is None
                latest = await client.get(f"/api/workspaces/{wid}/sessions/{done['session_id']}/active-agent-run?include_latest=true")
                assert latest.json()["run_id"] == run_id
                history = (
                    await client.get(
                        f"/api/workspaces/{wid}/sessions/{done['session_id']}/messages"
                    )
                ).json()
                assistant = next(
                    item for item in history
                    if item["role"] == "assistant" and item["content"] == "Done"
                )
                tool_steps = [
                    step for step in assistant["process_steps"]
                    if step["kind"] == "tool"
                ]
                assert [step["tool"] for step in tool_steps] == [
                    "ask_user",
                    "write_file",
                ]
                assert [step["status"] for step in tool_steps] == [
                    "completed",
                    "failed",
                ]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cancel_stops_in_flight_generation(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    provider = SlowProvider()
    await configure_models(db, [{"model_id": "model-a"}])
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                run_id = str(uuid.uuid4())
                response = await client.post("/api/workspaces/-/agent-runs", json={"run_id": run_id, "user_message": "go"})
                assert response.status_code == 200
                await asyncio.wait_for(provider.started.wait(), 2)
                base = f"/api/workspaces/-/agent-runs/{run_id}"
                for _ in range(200):
                    async with db.get_session() as session:
                        events = await AgentRunRepository(session).events_after(run_id, 0)
                    if any(
                        event["type"] == "model.stream.chunk"
                        and event["data"].get("text") == "部分回复"
                        for event in events
                    ):
                        break
                    await asyncio.sleep(.01)
                assert (await client.post(base + "/cancel")).status_code == 200
                state = (await client.get(base)).json()
                assert state["status"] == "CANCELLED"
                await asyncio.sleep(.05)
                assert (await client.get(base)).json()["status"] == "CANCELLED"
                messages = (
                    await client.get(
                        f"/api/workspaces/-/sessions/{state['session_id']}/messages"
                    )
                ).json()
                assistant = next(
                    item for item in messages if item["role"] == "assistant"
                )
                assert assistant["content"] == "部分回复"
                assert assistant["cancelled"] is True
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("unknown_tool", [False, True])
async def test_recover_committed_answer_without_replaying_unknown_tool(tmp_path, unknown_tool):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    provider = QuestionThenWrite()
    await configure_models(db, [{"model_id": "model-a"}])
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                run_id = str(uuid.uuid4())
                base = f"/api/workspaces/-/agent-runs/{run_id}"
                assert (await client.post("/api/workspaces/-/agent-runs", json={"run_id": run_id, "user_message": "go"})).status_code == 200
                for _ in range(200):
                    state = (await client.get(base)).json()
                    if state["status"] == "WAITING_USER":
                        break
                    await asyncio.sleep(.01)
                assert state["status"] == "WAITING_USER"
                # Wait for the old worker to flush events and release its process lock.
                await asyncio.sleep(.1)
                # Commit the answer in a separate process, then terminate it before dispatch.
                script = '''import asyncio, os, sys
from pathlib import Path
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
async def main():
    db = Database(Path(sys.argv[1]))
    await db.initialize()
    async with db.get_session() as session:
        assert await AgentRunRepository(session).claim_answer(sys.argv[2], "A", "q")
    os._exit(73)
asyncio.run(main())'''
                process = await asyncio.create_subprocess_exec(sys.executable, "-c", script, str(tmp_path / "app.db"), run_id)
                assert await process.wait() == 73
                if unknown_tool:
                    await DurableToolExecutionRepository(db).try_claim(run_id, "q", "ask_user", "unknown-hash")
                response = await client.post(base + "/recover")
                if unknown_tool:
                    assert response.status_code == 409
                    assert "状态未知" in response.json()["detail"]
                    assert provider.calls == 1
                    assert (await client.get(base)).json()["status"] == "RUNNING"
                else:
                    assert response.status_code == 200, response.text
                    for _ in range(200):
                        state = (await client.get(base)).json()
                        if state["status"] == "COMPLETED":
                            break
                        await asyncio.sleep(.01)
                    assert state["status"] == "COMPLETED", state
                    assert provider.calls == 3
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_recovery_and_cancel_refuse_a_run_locked_by_another_worker(tmp_path):
    pytest.importorskip("fcntl")
    db = Database(tmp_path / "app.db")
    await db.initialize()
    run_id = str(uuid.uuid4())
    now = datetime.now()
    try:
        async with db.get_session() as session:
            await SessionRepository(session).create(Session(id="s", workspace_id=None, agent_id="default", thread_id="t", title="test", created_at=now, updated_at=now))
            await RunRepository(session).create(Run(id=run_id, session_id="s", status=RunStatus.RUNNING, user_message="go", result=None, error=None, usage_total_tokens=None, created_at=now, updated_at=now))
            await AgentRunRepository(session).create(run_id, PermissionMode.READ_ONLY)
            await session.commit()
        lock_dir = tmp_path / "run-locks"
        lock_dir.mkdir()
        script = '''import fcntl, os, sys
fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
print("locked", flush=True)
sys.stdin.buffer.read(1)
os.close(fd)'''
        process = await asyncio.create_subprocess_exec(sys.executable, "-c", script, str(lock_dir / f"{run_id}.lock"),
                                                       stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        try:
            assert await asyncio.wait_for(process.stdout.readline(), 2) == b"locked\n"
            with patch.object(server, "database", db), patch.object(server, "model_provider", SlowProvider()):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                    base = f"/api/workspaces/-/agent-runs/{run_id}"
                    assert (await client.post(base + "/recover")).status_code == 409
                    assert (await client.post(base + "/cancel")).status_code == 409
                    assert (await client.get(base)).json()["status"] == "RUNNING"
        finally:
            process.stdin.write(b"x")
            await process.stdin.drain()
            await process.wait()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_recovery_refuses_legacy_run_without_database_model_binding(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    provider = QuestionThenWrite()
    now = datetime.now()
    run_id = str(uuid.uuid4())
    try:
        async with db.get_session() as session:
            await SessionRepository(session).create(Session(id="s", workspace_id=None, agent_id="default", thread_id="t", title="test", created_at=now, updated_at=now))
            await RunRepository(session).create(Run(id=run_id, session_id="s", status=RunStatus.RUNNING, user_message="go", result=None, error=None, usage_total_tokens=None, created_at=now, updated_at=now))
            await AgentRunRepository(session).create(run_id, PermissionMode.READ_ONLY)
            await session.commit()
        with patch.object(server, "database", db), patch.object(server, "model_provider", provider):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                base = f"/api/workspaces/-/agent-runs/{run_id}"
                assert (await client.get(base)).json()["execution_state"] == "unknown"
                response = await client.post(base + "/recover")
                assert response.status_code == 409
                assert "未绑定数据库模型配置" in response.json()["detail"]
                assert provider.calls == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_automatic_mode_writes_only_in_selected_workspace_and_is_idempotent(tmp_path):
    db = Database(tmp_path / "data" / "app.db")
    await db.initialize()
    provider = WriteThenFinish()
    await configure_models(db, [{"model_id": "model-a"}])
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                workspace = (await client.post("/api/workspaces", json={"root_path": str(tmp_path)})).json()
                wid = workspace["id"]
                run_id = str(uuid.uuid4())
                payload = {"run_id": run_id, "user_message": "go", "permission_mode": "workspace-write"}
                assert (await client.post("/api/workspaces/-/agent-runs", json=payload)).status_code == 400
                response = await client.post(f"/api/workspaces/{wid}/agent-runs", json=payload)
                assert response.status_code == 200, response.text
                duplicate = await client.post(f"/api/workspaces/{wid}/agent-runs", json=payload)
                assert duplicate.status_code == 200
                assert duplicate.json()["session_id"] == response.json()["session_id"]
                conflict = await client.post(f"/api/workspaces/{wid}/agent-runs", json={**payload, "permission_mode": "read-only"})
                assert conflict.status_code == 409
                base = f"/api/workspaces/{wid}/agent-runs/{run_id}"
                for _ in range(200):
                    result = await client.get(base)
                    if result.json()["status"] == "COMPLETED":
                        break
                    await asyncio.sleep(.01)
                assert result.json()["status"] == "COMPLETED", result.text
                assert (tmp_path / "new.txt").read_text() == "created"
                assert provider.calls == 2
                event_response = await client.get(base + "/events")
                assert "model.stream.chunk" in event_response.text
    finally:
        await db.close()

@pytest.mark.asyncio
async def test_catalog_options_and_override_match_run_validation(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    (configuration_id,) = await configure_models(
        db,
        [
            {
                "model_id": "model-a",
                "reasoning_supported": True,
                "reasoning_options": [
                    {"id": "low", "label": "Low"},
                    {"id": "high", "label": "High"},
                ],
            }
        ],
    )
    provider = SelectableProvider([])
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                options = (await client.get("/api/model-options")).json()["models"][0]
                assert [item["id"] for item in options["reasoning"]["options"]] == ["low", "high"]
                async with db.get_session() as session:
                    assert await ModelConfigurationRepository(session).update(
                        configuration_id,
                        {"reasoning_supported": True, "reasoning_options": None},
                    )
                    await session.commit()
                options = (await client.get("/api/model-options")).json()["models"][0]
                assert "reasoning" not in options
                response = await client.post(
                    "/api/workspaces/-/agent-runs",
                    json={
                        "run_id": str(uuid.uuid4()),
                        "user_message": "go",
                        "model_id": configuration_id,
                        "reasoning_effort": "high",
                    },
                )
                assert response.status_code == 400
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_alibaba_toggle_options_and_snapshot(tmp_path):
    class ToggleProvider(SelectableProvider):
        def supported_reasoning_controls(self):
            return {'toggle'}

    db = Database(tmp_path / 'app.db')
    await db.initialize()
    await configure_models(
        db,
        [
            {
                "model_id": "model-a",
                "reasoning_supported": True,
                "reasoning_options": [
                    {"id": "off", "label": "关闭"},
                    {"id": "on", "label": "开启"},
                ],
            }
        ],
        metadata_provider_id="alibaba-cn",
    )
    provider = ToggleProvider([])
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=provider,
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://test') as client:
                info = (await client.get('/api/model-options')).json()['models'][0]
                assert info['provider_id'] == 'alibaba-cn'
                assert [item['id'] for item in info['reasoning']['options']] == ['off', 'on']
                payload = {'run_id': str(uuid.uuid4()), 'user_message': 'test', 'reasoning_effort': 'on'}
                response = await client.post('/api/workspaces/-/agent-runs', json=payload)
                assert response.status_code == 200, response.text
                base = f"/api/workspaces/-/agent-runs/{payload['run_id']}"
                for _ in range(200):
                    state = (await client.get(base)).json()
                    if state['status'] == 'WAITING_USER':
                        break
                    await asyncio.sleep(.01)
                assert state['status'] == 'WAITING_USER'
                assert state['reasoning_effort'] == 'on'
                assert provider.calls[0] == ('model-a', 'on', False)
                assert (await client.post(base + '/answer', json={'answer': 'yes'})).status_code == 200
                for _ in range(200):
                    state = (await client.get(base)).json()
                    if state['status'] == 'COMPLETED':
                        break
                    await asyncio.sleep(.01)
                assert state['status'] == 'COMPLETED'
                assert provider.calls[-1] == ('model-a', 'on', False)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_alibaba_declared_effort_options_are_exposed_and_validated(tmp_path):
    db = Database(tmp_path / 'app.db')
    await db.initialize()
    await configure_models(
        db,
        [
            {
                "model_id": "example",
                "reasoning_supported": True,
                "reasoning_options": [
                    {"id": "none", "label": "无"},
                    {"id": "low", "label": "轻度"},
                    {"id": "medium", "label": "中度"},
                    {"id": "high", "label": "高度"},
                ],
            }
        ],
        metadata_provider_id="alibaba-cn",
    )
    try:
        with (
            patch.object(server, "database", db),
            patch(
                "codeharness.api.agent_runs.create_runtime_provider",
                return_value=SelectableProvider([]),
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://test') as client:
                info = (await client.get('/api/model-options')).json()['models'][0]
                assert [item['id'] for item in info['reasoning']['options']] == ['none', 'low', 'medium', 'high']
                invalid = await client.post('/api/workspaces/-/agent-runs', json={'run_id': str(uuid.uuid4()), 'user_message': 'test', 'reasoning_effort': 'max'})
                assert invalid.status_code == 400
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_model_options_report_database_default_and_declared_options(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    (configuration_id,) = await configure_models(
        db,
        [
            {
                "model_id": "model-a",
                "reasoning_supported": True,
                "reasoning_options": [
                    {"id": "low", "label": "Low"},
                    {"id": "high", "label": "High"},
                    {"id": "max", "label": "Max"},
                ],
                "reasoning_default": "high",
            }
        ],
        metadata_provider_id="alibaba-cn",
    )
    try:
        with patch.object(server, "database", db):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://test",
            ) as client:
                options = (await client.get("/api/model-options")).json()
                assert options["default_model"] == configuration_id
                info = options["models"][0]
                assert info["reasoning_supported"] is True
                assert [item["id"] for item in info["reasoning"]["options"]] == [
                    "low",
                    "high",
                    "max",
                ]
                assert info["reasoning"]["default_option"] == "high"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_legacy_model_environment_does_not_populate_web_model_options(
    tmp_path,
    monkeypatch,
):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    monkeypatch.setenv("bailian_api_key", "legacy-secret")
    monkeypatch.setenv("bailian_api_url", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    monkeypatch.setenv("bailian_model", "qwen-plus")
    monkeypatch.setenv("CODEHARNESS_MODEL__MODEL", "legacy-model")
    try:
        with patch.object(server, "database", db):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://test",
            ) as client:
                options = (await client.get("/api/model-options")).json()
                assert options == {"default_model": None, "models": []}
                started = await client.post(
                    "/api/workspaces/-/agent-runs",
                    json={
                        "run_id": str(uuid.uuid4()),
                        "user_message": "hello",
                    },
                )
                assert started.status_code == 503
                assert "设置中添加" in started.json()["detail"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_web_run_persists_plan_status_history_and_event(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    provider = PlanThenFinish()
    await configure_models(db, [{"model_id": "model-a"}])
    try:
        with (
            patch.object(server, "database", db),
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
                workspace_id = workspace["id"]
                run_id = str(uuid.uuid4())
                base = f"/api/workspaces/{workspace_id}/agent-runs/{run_id}"
                started = await client.post(
                    f"/api/workspaces/{workspace_id}/agent-runs",
                    json={
                        "run_id": run_id,
                        "user_message": "实现功能",
                        "permission_mode": "read-only",
                    },
                )
                assert started.status_code == 200, started.text

                state = None
                for _ in range(300):
                    state = (await client.get(base)).json()
                    if state["status"] == "COMPLETED":
                        break
                    if state["status"] == "FAILED":
                        raise AssertionError(state)
                    await asyncio.sleep(0.01)
                assert state["status"] == "COMPLETED", state
                assert state["plan"]["revision"] == 2
                assert state["plan"]["progress"]["completed"] == 1
                assert state["plan"]["ready_tasks"] == []

                latest = await client.get(base + "/plan")
                assert latest.status_code == 200
                assert latest.json()["tasks"][0]["derived_status"] == "completed"

                messages = (
                    await client.get(
                        f"/api/workspaces/{workspace_id}/sessions/"
                        f"{state['session_id']}/messages"
                    )
                ).json()
                assistant = next(item for item in messages if item["role"] == "assistant")
                assert assistant["plan"]["revision"] == 2

                events = (
                    await client.get(base + "/events")
                ).text
                assert '"type": "plan.updated"' in events

        async with db.get_session() as session:
            rows = (
                await session.execute(
                    EventTable.__table__.select().where(EventTable.run_id == run_id)
                )
            ).all()
        assert any(row.type == "plan.updated" for row in rows)
    finally:
        await db.close()
