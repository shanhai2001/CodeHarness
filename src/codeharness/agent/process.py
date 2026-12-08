"""Build a compact execution timeline from persisted agent events."""
from typing import Any

ProcessStep = dict[str, Any]


def build_partial_answer(events: list[dict[str, Any]]) -> str:
    """Return visible text from the model round interrupted by cancellation."""
    text = ""
    for event in events:
        event_type = event.get("type")
        data = event.get("data") or {}
        if data.get("agent_id") and not str(event_type).startswith("subagent."):
            continue
        if event_type == "model.started":
            text = ""
        elif event_type == "model.stream.chunk":
            text += data.get("text") or ""
        elif event_type == "model.completed":
            if (data.get("tool_calls") or 0) > 0:
                text = ""
        elif event_type == "tool.started":
            text = ""
    return text


def build_process_steps(
    events: list[dict[str, Any]],
    final_content: str | None,
    *,
    cancelled: bool = False,
) -> list[ProcessStep]:
    """Return model notes and tool activity that preceded the final answer."""
    steps: list[ProcessStep] = []
    active_model: int | None = None
    active_tool: int | None = None
    subagent_steps: dict[str, int] = {}

    for event in events:
        event_type = event.get("type")
        data = event.get("data") or {}
        sequence = event.get("sequence", len(steps))
        if data.get("agent_id") and not str(event_type).startswith("subagent."):
            continue

        if event_type == "model.started":
            if active_model is not None:
                steps[active_model]["status"] = "completed"
            active_model = None
            active_tool = None
            continue

        if event_type == "model.stream.chunk":
            text = data.get("text") or ""
            if not text:
                continue
            if active_model is None:
                steps.append(
                    {
                        "id": f"model-{sequence}",
                        "kind": "model",
                        "content": "",
                        "tool": None,
                        "status": "completed",
                    }
                )
                active_model = len(steps) - 1
            steps[active_model]["content"] += text
            continue

        if event_type == "model.completed":
            if active_model is not None:
                steps[active_model]["status"] = "completed"
            active_model = None
            continue

        if event_type == "tool.started":
            if active_model is not None:
                steps[active_model]["status"] = "completed"
            active_model = None
            tool_name = data.get("tool") or "工具"
            if (
                active_tool is not None
                and steps[active_tool]["status"] == "running"
                and steps[active_tool]["tool"] == tool_name
            ):
                continue
            steps.append(
                {
                    "id": f"tool-{sequence}",
                    "kind": "tool",
                    "content": None,
                    "tool": tool_name,
                    "status": "running",
                }
            )
            active_tool = len(steps) - 1
            continue

        if event_type in {"tool.completed", "tool.failed"}:
            if active_tool is not None:
                steps[active_tool]["status"] = (
                    "completed" if event_type == "tool.completed" else "failed"
                )
            active_tool = None
            continue

        if event_type == "subagent.started":
            agent_id = data.get("agent_id")
            if not agent_id or agent_id in subagent_steps:
                continue
            task = data.get("task")
            steps.append(
                {
                    "id": f"subagent-{agent_id}",
                    "kind": "tool",
                    "content": f"任务：{_preview(task, 300)}" if task else None,
                    "tool": f"子 Agent · {data.get('agent_type') or 'worker'}",
                    "status": "running",
                }
            )
            subagent_steps[agent_id] = len(steps) - 1
            continue

        if event_type in {"subagent.completed", "subagent.failed"}:
            agent_id = data.get("agent_id")
            index = subagent_steps.get(agent_id)
            if index is None:
                continue
            cancelled = data.get("status") == "CANCELLED"
            failed = event_type == "subagent.failed" and not cancelled
            changed = len(data.get("changed_files") or [])
            steps[index]["status"] = (
                "cancelled" if cancelled else "failed" if failed else "completed"
            )
            details = [data.get("status") or ""]
            if data.get("task"):
                details.append(f"任务：{_preview(data['task'], 300)}")
            duration = data.get("duration_ms")
            if isinstance(duration, int) and duration >= 0:
                details.append(f"耗时：{duration / 1000:.1f} 秒")
            if data.get("result"):
                details.append(f"结果：{_preview(data['result'], 500)}")
            if data.get("error"):
                details.append(f"错误：{_preview(data['error'], 500)}")
            if data.get("isolation"):
                details.append(f"隔离：{data['isolation']}")
            if changed:
                changed_files = data.get("changed_files") or []
                preview = ", ".join(changed_files[:5])
                if changed > 5:
                    preview += f" 等 {changed} 个"
                details.append(f"变更文件：{preview}")
            if data.get("worktree_path") and not data.get("worktree_cleaned"):
                details.append(f"保留目录：{data['worktree_path']}")
            if data.get("branch"):
                details.append(f"分支：{data['branch']}")
            if data.get("warnings"):
                details.append("警告：" + "；".join(data["warnings"]))
            steps[index]["content"] = "\n".join(
                detail for detail in details if detail
            )

    if cancelled:
        for step in steps:
            if step["status"] == "running":
                step["status"] = "cancelled"

    if final_content is not None:
        if not (cancelled and not final_content):
            last_tool = next(
                (
                    index
                    for index in range(len(steps) - 1, -1, -1)
                    if steps[index]["kind"] == "tool"
                ),
                None,
            )
            steps = steps[: last_tool + 1] if last_tool is not None else []

    return [
        step
        for step in steps
        if step["kind"] == "tool" or bool(step["content"])
    ]


def _preview(value: object, limit: int) -> str:
    text = str(value)
    if len(text) <= limit:
        return text
    return text[:limit] + "…"
