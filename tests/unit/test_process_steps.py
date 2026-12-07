from codeharness.agent.process import build_partial_answer, build_process_steps


def test_process_steps_separate_intermediate_notes_and_tools_from_final_answer():
    events = [
        {"sequence": 1, "type": "model.started", "data": {}},
        {"sequence": 2, "type": "model.stream.chunk", "data": {"text": "I will inspect "}},
        {"sequence": 3, "type": "model.stream.chunk", "data": {"text": "the file."}},
        {"sequence": 4, "type": "model.completed", "data": {"tool_calls": 1}},
        {"sequence": 5, "type": "tool.started", "data": {"tool": "read_file"}},
        {"sequence": 6, "type": "tool.completed", "data": {"tool": "read_file"}},
        {"sequence": 7, "type": "model.started", "data": {}},
        {"sequence": 8, "type": "model.stream.chunk", "data": {"text": "Final answer"}},
        {"sequence": 9, "type": "model.completed", "data": {"tool_calls": 0}},
    ]

    steps = build_process_steps(events, "Final answer")

    assert steps == [
        {
            "id": "model-2",
            "kind": "model",
            "content": "I will inspect the file.",
            "tool": None,
            "status": "completed",
        },
        {
            "id": "tool-5",
            "kind": "tool",
            "content": None,
            "tool": "read_file",
            "status": "completed",
        },
    ]


def test_process_steps_are_empty_for_a_direct_answer():
    events = [
        {"sequence": 1, "type": "model.started", "data": {}},
        {"sequence": 2, "type": "model.stream.chunk", "data": {"text": "Direct answer"}},
        {"sequence": 3, "type": "model.completed", "data": {"tool_calls": 0}},
    ]

    assert build_process_steps(events, "Direct answer") == []


def test_process_steps_keep_partial_model_output_without_a_final_answer():
    events = [
        {"sequence": 1, "type": "model.started", "data": {}},
        {"sequence": 2, "type": "model.stream.chunk", "data": {"text": "Still working"}},
    ]

    steps = build_process_steps(events, None)

    assert [(step["kind"], step["content"], step["status"]) for step in steps] == [
        ("model", "Still working", "completed")
    ]


def test_process_steps_report_failed_tool_and_skip_empty_model_turns():
    events = [
        {"sequence": 1, "type": "model.started", "data": {}},
        {"sequence": 2, "type": "model.completed", "data": {"tool_calls": 1}},
        {"sequence": 3, "type": "tool.started", "data": {"tool": "grep"}},
        {"sequence": 4, "type": "tool.failed", "data": {"tool": "grep"}},
        {"sequence": 5, "type": "model.started", "data": {}},
        {"sequence": 6, "type": "model.stream.chunk", "data": {"text": "Recovered"}},
    ]

    steps = build_process_steps(events, None)

    assert [(step["kind"], step["tool"], step["status"]) for step in steps] == [
        ("tool", "grep", "failed"),
        ("model", None, "completed"),
    ]


def test_process_steps_merge_replayed_tool_start_before_completion():
    events = [
        {"sequence": 1, "type": "tool.started", "data": {"tool": "ask_user"}},
        {"sequence": 2, "type": "tool.started", "data": {"tool": "ask_user"}},
        {"sequence": 3, "type": "tool.completed", "data": {"tool": "ask_user"}},
    ]

    steps = build_process_steps(events, "Done")

    assert [(step["tool"], step["status"]) for step in steps] == [
        ("ask_user", "completed")
    ]


def test_partial_answer_keeps_only_the_interrupted_model_round():
    events = [
        {"sequence": 1, "type": "model.started", "data": {}},
        {"sequence": 2, "type": "model.stream.chunk", "data": {"text": "Inspect first."}},
        {"sequence": 3, "type": "model.completed", "data": {"tool_calls": 1}},
        {"sequence": 4, "type": "tool.started", "data": {"tool": "read_file"}},
        {"sequence": 5, "type": "tool.completed", "data": {"tool": "read_file"}},
        {"sequence": 6, "type": "model.started", "data": {}},
        {"sequence": 7, "type": "model.stream.chunk", "data": {"text": "Partial "}},
        {"sequence": 8, "type": "model.stream.chunk", "data": {"text": "answer"}},
    ]

    assert build_partial_answer(events) == "Partial answer"


def test_cancelled_process_keeps_running_tool_as_cancelled():
    events = [
        {"sequence": 1, "type": "model.started", "data": {}},
        {"sequence": 2, "type": "model.stream.chunk", "data": {"text": "Checking files."}},
        {"sequence": 3, "type": "model.completed", "data": {"tool_calls": 1}},
        {"sequence": 4, "type": "tool.started", "data": {"tool": "list_files"}},
    ]

    steps = build_process_steps(events, "", cancelled=True)

    assert [(step["kind"], step["tool"], step["status"]) for step in steps] == [
        ("model", None, "completed"),
        ("tool", "list_files", "cancelled"),
    ]
