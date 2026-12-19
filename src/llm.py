import base64
from pathlib import Path
from typing import Any

from openai import OpenAI

from .config import get_settings


class RoleLLM:
    def __init__(self, role: str):
        settings = get_settings()
        role_upper = role.upper()
        model = getattr(settings, f"{role.lower()}_model", None) or settings.llm_model
        base_url = getattr(settings, f"{role.lower()}_base_url", None) or settings.llm_base_url
        api_key = getattr(settings, f"{role.lower()}_api_key", None) or settings.llm_api_key
        self.role = role_upper
        self.model = model
        self.base_url = base_url
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def image_part(self, path: str | Path) -> dict:
        data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
        return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        tool_choice: str | dict | None = None,
        reasoning_content: str | None = None,
        follow_up: bool = False,
    ) -> Any:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        settings = get_settings()
        if settings.llm_max_tokens is not None:
            payload["max_tokens"] = settings.llm_max_tokens
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if settings.llm_reasoning_effort:
            payload["reasoning_effort"] = settings.llm_reasoning_effort
        if settings.llm_num_ctx and "ollama" in self.base_url:
            payload["extra_body"] = {"options": {"num_ctx": settings.llm_num_ctx}}

        if follow_up and reasoning_content:
            payload["messages"] = [
                dict(m) for m in messages
            ]
            payload["messages"].append({
                "role": "assistant",
                "reasoning_content": reasoning_content,
                "content": None,
                "tool_calls": [],
            })

        response = self.client.chat.completions.create(**payload)
        usage = getattr(response, "usage", None)
        if usage:
            self.prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
            self.completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)
        return response


def get_client_for_role(role: str) -> RoleLLM:
    return RoleLLM(role)
