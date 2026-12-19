from src.config import Settings
from src.llm import RoleLLM


def test_role_fallback(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "base-model")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("PLANNER_MODEL", "")
    settings = Settings()
    assert settings.llm_model == "base-model"
    assert settings.planner_model in ("", None)


def test_empty_optional_values():
    settings = Settings(llm_max_tokens="", llm_num_ctx="", llm_reasoning_effort="")
    assert settings.llm_max_tokens is None
    assert settings.llm_num_ctx is None
    assert settings.llm_reasoning_effort is None
