"""Agent web runs: persisted questions, stream replay and backend permissions."""
import asyncio
import sys
import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from codeharness.agent.model import ModelResponse
from codeharness.api import server
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.config import ModelChoice, ModelConfig
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.infrastructure.repositories.durable_tool_execution import DurableToolExecutionRepository
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session
from codeharness.infrastructure.repositories import RunRepository, SessionRepository


class QuestionThenWrite:
    def __init__(self):
        self.calls = 0
        self.messages = []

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
    def __init__(self):
        self.calls = 0

    async def stream_response(self, messages, tools=None, **kwargs):
        self.calls += 1
        if self.calls == 1:
            yield ModelResponse(content=None, tool_calls=[{"id": "w", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"new.txt","content":"created","expected_hash":null}'}}], usage=None, finish_reason="tool_calls")
        else:
            yield "Done"
            yield ModelResponse(content="Done", tool_calls=None, usage=None, finish_reason="stop")


class SlowProvider:
    def __init__(self):
        self.started = asyncio.Event()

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


@pytest.mark.asyncio
async def test_selected_model_and_effort_survive_question_resume(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    calls = []
    provider = SelectableProvider(calls)
    config = ModelConfig(model="model-a", api_key="test", choices=[
        ModelChoice(id="model-a"), ModelChoice(id="model-b", reasoning_efforts=["low", "high"]),
    ])
    try:
        with patch.object(server, "database", db), patch.object(server, "model_provider", provider), patch.object(server, "app_config", SimpleNamespace(model=config)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                options = (await client.get("/api/model-options")).json()
                assert options == {"default_model": "model-a", "models": [{"id": "model-a", "provider_id": "openai", "display_name": "model-a"}, {"id": "model-b", "provider_id": "openai", "display_name": "model-b", "reasoning": {"options": [{"id": "low", "label": "Low"}, {"id": "high", "label": "High"}]}}]}
                payload = {"run_id": str(uuid.uuid4()), "user_message": "go", "model_id": "model-b", "reasoning_effort": "high"}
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
                # Existing request IDs remain queryable even if the model is removed from new-run choices.
                config.choices = [ModelChoice(id="model-a")]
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
    try:
        with patch.object(server, "database", db), patch.object(server, "model_provider", provider):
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
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cancel_stops_in_flight_generation(tmp_path):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    provider = SlowProvider()
    try:
        with patch.object(server, "database", db), patch.object(server, "model_provider", provider):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                run_id = str(uuid.uuid4())
                response = await client.post("/api/workspaces/-/agent-runs", json={"run_id": run_id, "user_message": "go"})
                assert response.status_code == 200
                await asyncio.wait_for(provider.started.wait(), 2)
                base = f"/api/workspaces/-/agent-runs/{run_id}"
                assert (await client.post(base + "/cancel")).status_code == 200
                assert (await client.get(base)).json()["status"] == "CANCELLED"
                await asyncio.sleep(.05)
                assert (await client.get(base)).json()["status"] == "CANCELLED"
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("unknown_tool", [False, True])
async def test_recover_committed_answer_without_replaying_unknown_tool(tmp_path, unknown_tool):
    db = Database(tmp_path / "app.db")
    await db.initialize()
    provider = QuestionThenWrite()
    try:
        with patch.object(server, "database", db), patch.object(server, "model_provider", provider):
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
async def test_recovery_never_retries_an_unknown_model_call(tmp_path):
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
                assert "状态未知" in response.json()["detail"]
                assert provider.calls == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_automatic_mode_writes_only_in_selected_workspace_and_is_idempotent(tmp_path):
    db = Database(tmp_path / "data" / "app.db")
    await db.initialize()
    provider = WriteThenFinish()
    try:
        with patch.object(server, "database", db), patch.object(server, "model_provider", provider):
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
    from codeharness.agent.models_dev_client import ModelsDevClient
    from codeharness.infrastructure.config import ModelCapabilityOverride

    db = Database(tmp_path / "app.db")
    await db.initialize()
    ModelsDevClient(tmp_path).save_cache({"openai": {"models": {"model-a": {
        "reasoning": True,
        "reasoning_options": [{"type": "effort", "values": ["low", "high"]}],
    }}}})
    config = ModelConfig(model="model-a", choices=[ModelChoice(id="model-a")])
    try:
        with patch.object(server, "database", db), patch.object(server, "model_provider", SelectableProvider([])), patch.object(server, "app_config", SimpleNamespace(model=config, data_dir=tmp_path)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                options = (await client.get("/api/model-options")).json()["models"][0]
                assert [item["id"] for item in options["reasoning"]["options"]] == ["low", "high"]
                config.capability_overrides = [ModelCapabilityOverride(provider_id="openai", model_id="model-a", reasoning_options=None)]
                options = (await client.get("/api/model-options")).json()["models"][0]
                assert "reasoning" not in options
                response = await client.post("/api/workspaces/-/agent-runs", json={"run_id": str(uuid.uuid4()), "user_message": "go", "model_id": "model-a", "reasoning_effort": "high"})
                assert response.status_code == 400
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_alibaba_toggle_options_and_snapshot(tmp_path):
    from codeharness.agent.models_dev_client import ModelsDevClient

    class ToggleProvider(SelectableProvider):
        def supported_reasoning_controls(self):
            return {'toggle'}

    db = Database(tmp_path / 'app.db')
    await db.initialize()
    ModelsDevClient(tmp_path).save_cache({'alibaba-cn': {'models': {'model-a': {
        'reasoning': True, 'reasoning_options': [{'type': 'toggle'}, {'type': 'budget_tokens'}],
    }}}})
    config = ModelConfig(provider='alibaba-cn', model='model-a')
    provider = ToggleProvider([])
    try:
        with patch.object(server, 'database', db), patch.object(server, 'model_provider', provider), patch.object(server, 'app_config', SimpleNamespace(model=config, data_dir=tmp_path)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://test') as client:
                info = (await client.get('/api/model-options')).json()['models'][0]
                assert info['provider_id'] == 'alibaba-cn'
                assert [item['id'] for item in info['reasoning']['options']] == ['on', 'off']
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
    from codeharness.agent.models_dev_client import ModelsDevClient
    from codeharness.agent.openai_provider import OpenAIProvider

    db = Database(tmp_path / 'app.db')
    await db.initialize()
    ModelsDevClient(tmp_path).save_cache({'alibaba-cn': {'models': {'example': {
        'reasoning': True,
        'reasoning_options': [{'type': 'effort', 'values': ['none', 'low', 'medium', 'high']}],
    }}}})
    config = ModelConfig(provider='alibaba-cn', model='example')
    provider = OpenAIProvider(api_key='test', model='example', provider_id='alibaba-cn')
    try:
        with patch.object(server, 'database', db), patch.object(server, 'model_provider', provider), patch.object(server, 'app_config', SimpleNamespace(model=config, data_dir=tmp_path)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://test') as client:
                info = (await client.get('/api/model-options')).json()['models'][0]
                assert [item['id'] for item in info['reasoning']['options']] == ['none', 'low', 'medium', 'high']
                invalid = await client.post('/api/workspaces/-/agent-runs', json={'run_id': str(uuid.uuid4()), 'user_message': 'test', 'reasoning_effort': 'max'})
                assert invalid.status_code == 400
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_v2_endpoint_reports_supported_default_and_declared_options(tmp_path):
    import json
    from codeharness.agent.models_dev_client import ModelsDevClient
    from codeharness.agent.openai_provider import OpenAIProvider
    client_cache = ModelsDevClient(tmp_path)
    client_cache.save_cache({'alibaba-cn': {'models': {'model-a': {'reasoning': True, 'reasoning_options': [{'type': 'toggle'}]}}}})
    v2 = {'id': 'alibaba-cn', 'models': {'model-a': {'capabilities': {'reasoning': {'supported': True, 'effort': ['low', 'high', 'max'], 'default': {'type': 'effort', 'value': 'high'}}}}}}
    client_cache._v2_cache_file('alibaba-cn').write_text(json.dumps({'data': v2, 'checked_models': ['model-a']}))
    config = ModelConfig(provider='alibaba-cn', model='model-a')
    provider = OpenAIProvider(api_key='test', model='model-a', provider_id='alibaba-cn')
    with patch.object(server, 'model_provider', provider), patch.object(server, 'app_config', SimpleNamespace(model=config, data_dir=tmp_path)):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://test') as http:
            info = (await http.get('/api/model-options')).json()['models'][0]
            assert info['reasoning_supported'] is True
            assert [item['id'] for item in info['reasoning']['options']] == ['low', 'high', 'max']
            assert info['reasoning']['default_option'] == 'high'
