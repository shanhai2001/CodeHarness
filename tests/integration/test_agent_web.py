"""Agent web runs: persisted questions, stream replay and backend permissions."""
import asyncio
import uuid
from unittest.mock import patch

import httpx
import pytest

from codeharness.agent.model import ModelResponse
from codeharness.api import server
from codeharness.infrastructure.database import Database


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
