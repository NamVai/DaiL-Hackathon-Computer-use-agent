from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_base_url: str = "http://host.docker.internal:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3.5:9b"
    llm_max_tokens: int | None = None
    llm_reasoning_effort: str | None = None
    llm_num_ctx: int | None = None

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

    @field_validator("llm_max_tokens", "llm_num_ctx", "llm_reasoning_effort", mode="before")
    @classmethod
    def empty_optional_strings(cls, value):
        if value == "":
            return None
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
