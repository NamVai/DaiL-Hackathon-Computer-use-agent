"""Native app chat: the user should only see the task outcome, not agent internals."""


def _chat_line_for():
    from desktop_app.phantom_app import chat_line_for
    return chat_line_for


def test_chat_shows_task_outcome_only():
    chat_line_for = _chat_line_for()
    assert chat_line_for({"tag": "STATUS", "data": {"status": "SUCCESS"}}) == "✔ Task complete"
    failed = chat_line_for({"tag": "STATUS", "data": {"status": "FAILURE"}})
    assert failed and "failed" in failed.lower()
    stopped = chat_line_for({"tag": "STATUS", "data": {"status": "STOPPED"}})
    assert stopped and "stopped" in stopped.lower()
    safety = chat_line_for({"tag": "SAFETY", "data": {}})
    assert safety and "approval" in safety.lower()


def test_chat_hides_internal_agent_events():
    chat_line_for = _chat_line_for()
    for tag in ("PLANNER", "PLAN", "EXECUTOR", "TOOL", "VERIFIER", "REPLANNER", "SENSOR", "GUARDIAN"):
        assert chat_line_for({"tag": tag, "role": tag, "message": "internal detail"}) is None
