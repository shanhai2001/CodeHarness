"""Build a compact execution timeline from persisted agent events."""
from typing import Any

ProcessStep = dict[str, Any]


def build_partial_answer(events: list[dict[str, Any]]) -> str:
    """Return visible text from the model round interrupted by cancellation."""
    text = ""
    for event in events:
        event_type = event.get("type")
        data = event.get("data") or {}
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

    for event in events:
        event_type = event.get("type")
        data = event.get("data") or {}
        sequence = event.get("sequence", len(steps))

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
