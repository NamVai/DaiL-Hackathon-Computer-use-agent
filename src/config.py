from functools import lru_cache
from urllib.parse import urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Provider base settings (DeepSeek is the default live provider).
    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    llm_max_tokens: int | None = None
    llm_reasoning_effort: str | None = None
    llm_num_ctx: int | None = None

    # DeepSeek 1214 effort-tiered cascade (kept separate from the optional
    # global llm_reasoning_effort so a provider-global value never leaks into
    # Ollama or LM Studio requests).
    llm_vision_detail: str = "original"  # "low" | "original"
    parallel_n: int = 1  # bBoN wide-scaling (1 = off)
    click_settle_seconds: float = 1.2  # settle wait before zoomed click crop

    # --- Estimated cost tracking (USD per 1M tokens). ---------------------
    # These are ESTIMATES for deepseek-flash. Update here or via .env whenever
    # pricing changes. Local providers (Ollama/LM Studio) always cost $0.00.
    input_cost_per_1m: float = 0.07    # cache-miss input tokens
    cached_cost_per_1m: float = 0.014  # prefix-cache-hit input tokens
    output_cost_per_1m: float = 0.28   # output tokens
    usd_to_inr_rate: float = 84.0      # editable FX rate for INR display

    # --- Automatic fallback to a local model (Ollama) ---------------------
    # If the primary provider has no key / errors out (e.g. 401), RoleLLM
    # transparently retries against the local Ollama endpoint below.
    fallback_enabled: bool = True
    fallback_base_url: str = "http://host.docker.internal:11434/v1"
    fallback_api_key: str = "ollama"
    fallback_model: str = "qwen3.5:9b"

    planner_model: str | None = None
    planner_base_url: str | None = None
    planner_api_key: str | None = None
    executor_model: str | None = None
    executor_base_url: str | None = None
    executor_api_key: str | None = None
    verifier_model: str | None = None
    verifier_base_url: str | None = None
    verifier_api_key: str | None = None
    replanner_model: str | None = None
    replanner_base_url: str | None = None
    replanner_api_key: str | None = None

    # Per-role reasoning effort. "low" routine Executor, "high" Planner/Verifier/
    # Final Audit, "max" Replanner/Judge. Sent strictly to providers that accept
    # it (never to Ollama). A role-level empty string means "provider default".
    planner_effort: str | None = "high"
    executor_effort: str | None = "low"
    verifier_effort: str | None = "high"
    replanner_effort: str | None = "max"
    judge_effort: str | None = "max"

    @field_validator(
        "llm_max_tokens",
        "llm_num_ctx",
        "llm_reasoning_effort",
        "planner_effort",
        "executor_effort",
        "verifier_effort",
        "replanner_effort",
        "judge_effort",
        mode="before",
    )
    @classmethod
    def empty_optional_strings(cls, value):
        if value == "":
            return None
        return value

    @property
    def is_ollama(self) -> bool:
        """True when the base URL points at a local Ollama-compatible endpoint."""
        url = self.llm_base_url or ""
        host = (urlparse(url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "host.docker.internal", "0.0.0.0") or "11434" in url

    @property
    def provider_url_host(self) -> str:
        host = (urlparse(self.llm_base_url or "").hostname or "")
        return host or "unknown"


@lru_cache
def get_settings() -> Settings:
    return Settings()
