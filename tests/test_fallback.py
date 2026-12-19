"""Automatic DeepSeek -> Ollama fallback tests."""

from types import SimpleNamespace

from src.llm import RoleLLM


def _fake_response():
    msg = SimpleNamespace(content='{"steps": []}', tool_calls=None, reasoning_content=None)
    choice = SimpleNamespace(message=msg)
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5)
    return SimpleNamespace(choices=[choice], usage=usage)


def _boom(counter):
    class _Boom:
        def create(self, **kwargs):
            counter["primary"] += 1
            raise RuntimeError("401 invalid api key")
    return _Boom()


def _good(counter):
    class _Good:
        def create(self, **kwargs):
            counter["fallback"] += 1
            return _fake_response()
    return _Good()


def test_fallback_on_primary_failure():
    llm = RoleLLM("planner")
    llm.api_key = "sk-test-real-looking-key"  # force the primary path
    counted = {"primary": 0, "fallback": 0}
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=_boom(counted)))
    llm._fallback_client = SimpleNamespace(chat=SimpleNamespace(completions=_good(counted)))
    resp = llm.chat([{"role": "user", "content": "hi"}])
    assert counted["primary"] == 1
    assert counted["fallback"] == 1
    assert resp.choices[0].message.content == '{"steps": []}'


def test_missing_key_goes_straight_to_fallback():
    llm = RoleLLM("planner")
    llm.api_key = ""
    counted = {"primary": 0, "fallback": 0}
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=_boom(counted)))
    llm._fallback_client = SimpleNamespace(chat=SimpleNamespace(completions=_good(counted)))
    resp = llm.chat([{"role": "user", "content": "hi"}])
    assert counted["primary"] == 0
    assert counted["fallback"] == 1
    assert resp is not None
