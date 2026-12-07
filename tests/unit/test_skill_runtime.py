"""Runtime integration tests for manual and automatic Skill loading."""
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from codeharness.agent.events import EventBus
from codeharness.agent.graph import AgentGraphBuilder
from codeharness.agent.model import ModelResponse
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.context.offloading import ReadToolResultTool, ToolResultStore
from codeharness.skills.models import InvocationPolicy
from codeharness.skills.service import SkillError, SkillService
from codeharness.skills.tools import LoadSkillTool
from codeharness.workspace.tools import ToolCall, ToolRegistry


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


def write_skill(directory: Path, *, body: str) -> Path:
    skill_dir = directory / "code-review"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: code-review\n"
        "description: Review code for correctness\n"
        "---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return skill_dir


def initial_state(activations=None, context=None):
    message = HumanMessage(content="Review the current change")
    return {
        "messages": [message],
        "context_messages": context if context is not None else [message],
        "activated_skills": activations or [],
        "pending_tool_calls": [],
        "iteration": 0,
        "max_iterations": 5,
        "workspace_id": "workspace",
        "session_id": "session",
        "run_id": "run",
        "total_tokens": 0,
        "error": None,
    }


def combined_messages(messages) -> str:
    return "\n".join(str(getattr(message, "content", "")) for message in messages)


def skill_service(tmp_path: Path) -> tuple[SkillService, str, str]:
    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    body = "# Manual Skill Instructions\n\nAlways inspect the diff first."
    skill_dir = write_skill(data_dir / "skills", body=body)
    references = skill_dir / "references"
    references.mkdir()
    (references / "checklist.md").write_text(
        "- Check boundary conditions",
        encoding="utf-8",
    )
    service = SkillService(
        data_dir=data_dir,
        workspace_id="workspace",
        workspace_path=workspace,
    )
    record = next(
        item for item in service.list_skills() if item.name == "code-review"
    )
    service.set_trust(record.id, True)
    return service, record.id, body


def test_read_tool_result_is_authorized_as_read_only(tmp_path: Path):
    registry = ToolRegistry()
    registry.register(ReadToolResultTool(ToolResultStore(tmp_path)))

    decision = ToolExecutor(registry).authorize(
        ToolCall(
            id="call_result",
            name="read_tool_result",
            arguments={"artifact_id": "call_1-deadbeef"},
        ),
        "workspace",
    )

    assert decision.action == "allow"


@pytest.mark.asyncio
async def test_manual_skill_is_loaded_before_first_model_call(tmp_path: Path):
    service, skill_id, body = skill_service(tmp_path)
    activation = service.activate_manual([skill_id])
    provider = AsyncMock()
    provider.generate.return_value = ModelResponse(
        content="Done",
        tool_calls=None,
        usage=None,
        finish_reason="stop",
    )
    registry = ToolRegistry()
    graph = AgentGraphBuilder(
        provider,
        registry,
        ToolExecutor(registry),
        EventBus(),
        skill_service=service,
    ).build()

    result = await graph.ainvoke(initial_state(activations=activation))

    assert provider.generate.await_count == 1
    sent = provider.generate.await_args.kwargs["messages"]
    assert body in combined_messages(sent)
    assert result["activated_skills"][0]["invocation"] == "manual"


@pytest.mark.asyncio
async def test_auto_load_skill_content_is_available_to_next_model_call(
    tmp_path: Path,
):
    service, skill_id, body = skill_service(tmp_path)
    provider = AsyncMock()
    provider.generate.side_effect = [
        ModelResponse(
            content=None,
            tool_calls=[
                {
                    "id": "load-1",
                    "type": "function",
                    "function": {
                        "name": "load_skill",
                        "arguments": json.dumps({"name": "code-review"}),
                    },
                }
            ],
            usage=None,
            finish_reason="tool_calls",
        ),
        ModelResponse(
            content="Reviewed",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        ),
    ]
    registry = ToolRegistry()
    registry.register(LoadSkillTool(service))
    graph = AgentGraphBuilder(
        provider,
        registry,
        ToolExecutor(registry),
        EventBus(),
        skill_service=service,
    ).build()

    result = await graph.ainvoke(initial_state())

    assert provider.generate.await_count == 2
    first_call = combined_messages(
        provider.generate.await_args_list[0].kwargs["messages"]
    )
    second_call = combined_messages(
        provider.generate.await_args_list[1].kwargs["messages"]
    )
    assert "Review code for correctness" in first_call
    assert body not in first_call
    assert body in second_call
    assert second_call.count(body) == 1
    tool_messages = [
        message
        for message in provider.generate.await_args_list[1].kwargs["messages"]
        if message.role == "tool"
    ]
    assert len(tool_messages) == 1
    assert tool_messages[0].name == "load_skill"
    assert body in (tool_messages[0].content or "")
    assert (
        "skill://code-review/references/checklist.md"
        in (tool_messages[0].content or "")
    )
    assert "Use read_file with these skill:// paths" in (
        tool_messages[0].content or ""
    )
    assert result["activated_skills"][0]["skill_id"] == skill_id
    assert result["activated_skills"][0]["invocation"] == "auto"


@pytest.mark.asyncio
async def test_activated_skill_is_restored_after_context_compaction(
    tmp_path: Path,
):
    service, skill_id, body = skill_service(tmp_path)
    activation = service.activate_manual([skill_id])
    provider = AsyncMock()
    provider.generate.return_value = ModelResponse(
        content="Done",
        tool_calls=None,
        usage=None,
        finish_reason="stop",
    )
    registry = ToolRegistry()
    graph = AgentGraphBuilder(
        provider,
        registry,
        ToolExecutor(registry),
        EventBus(),
        skill_service=service,
    ).build()
    compacted_context = [HumanMessage(content="Conversation summary only")]

    await graph.ainvoke(
        initial_state(activations=activation, context=compacted_context)
    )

    sent = combined_messages(provider.generate.await_args.kwargs["messages"])
    assert body in sent
    assert sent.count(body) == 1


def test_auto_load_rejects_untrusted_and_manual_only_skills(tmp_path: Path):
    service, skill_id, _body = skill_service(tmp_path)
    record = service.get(skill_id)
    service.set_trust(skill_id, False)

    with pytest.raises(SkillError, match="信任"):
        service.load_for_auto("code-review")

    service.set_trust(skill_id, True)
    service.set_policy(skill_id, InvocationPolicy.MANUAL)
    with pytest.raises(SkillError, match="仅允许手动"):
        service.load_for_auto("code-review")
    assert service.get(record.id).policy is InvocationPolicy.MANUAL

    result = LoadSkillTool(service).execute(
        {"name": "code-review"},
        {"activated_skill_ids": [], "activated_skill_ids_present": []},
    )
    assert result.status == "error"
    assert "仅允许手动" in (result.error or "")
