import base64
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI

from .config import get_settings
from .metrics import tracker


def _is_ollama_url(base_url: str) -> bool:
    host = (urlparse(base_url or "").hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "host.docker.internal", "0.0.0.0") or "11434" in (base_url or "")


class RoleLLM:
    """Provider-safe, role-aware OpenAI-compatible client.

    DeepSeek 1214 effort-tiered cascade is applied per role but only sent when
    the endpoint is *not* a local Ollama-compatible server, so local models
    never receive unsupported kwargs.
    """

    def __init__(self, role: str):
        settings = get_settings()
        role_upper = role.upper()
        role_lower = role.lower()
        model = getattr(settings, f"{role_lower}_model", None) or settings.llm_model
        base_url = getattr(settings, f"{role_lower}_base_url", None) or settings.llm_base_url
        api_key = getattr(settings, f"{role_lower}_api_key", None) or settings.llm_api_key
        self.role = role_upper
        self.model = model
        self.base_url = base_url
        self.is_ollama = _is_ollama_url(base_url)
        # Per-role effort cascade (defaults keep local providers untouched).
        self.effort = getattr(settings, f"{role_lower}_effort", None) or settings.llm_reasoning_effort
        if self.is_ollama:
            self.effort = None
        # openai>=3 raises at construction when api_key is empty; use a harmless
        # placeholder so a missing key degrades to a 401 at call time, not a crash.
        self.client = OpenAI(base_url=base_url, api_key=api_key or "sk-placeholder")
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def supports_vision_detail(self) -> bool:
        return not self.is_ollama

    def image_part(self, path: str | Path, detail: str | None = None) -> dict:
        data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
        image_url: dict[str, Any] = {"url": f"data:image/png;base64,{data}"}
        if self.supports_vision_detail() and detail:
            image_url["detail"] = detail
        return {"type": "image_url", "image_url": image_url}

    def build_payload(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        tool_choice: str | dict | None = None,
        reasoning_effort: str | None = None,
        reasoning_content: str | None = None,
        follow_up: bool = False,
    ) -> dict[str, Any]:
        """Assemble the request payload without making the network call.

        Kept separate so the hygiene rules (effort cascade, reasoning_content
        preservation, max_tokens omission) are unit-testable in isolation.
        """
        settings = get_settings()
        ordered: list[dict] = [dict(m) for m in messages]

        # Preserve reasoning_content verbatim within the same turn's tool
        # follow-up by injecting it into the assistant message that produced the
        # tool_calls. It is dropped across turns (the caller simply omits it).
        if follow_up and reasoning_content:
            # Find the last assistant message carrying tool_calls to attach to.
            for msg in reversed(ordered):
                if msg.get("role") == "assistant" and msg.get("tool_calls"):
                    if not msg.get("reasoning_content"):
                        msg["reasoning_content"] = reasoning_content
                    break
            else:
                ordered.append({
                    "role": "assistant",
                    "reasoning_content": reasoning_content,
                    "content": None,
                    "tool_calls": [],
                })

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": ordered,
        }
        # max_tokens is left unset by default (let the provider decide).
        if settings.llm_max_tokens is not None:
            payload["max_tokens"] = settings.llm_max_tokens
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if reasoning_effort or (reasoning_effort is None and self.effort):
            payload["reasoning_effort"] = reasoning_effort or self.effort
        if settings.llm_num_ctx and self.is_ollama:
            payload["extra_body"] = {"options": {"num_ctx": settings.llm_num_ctx}}
        return payload

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        tool_choice: str | dict | None = None,
        reasoning_effort: str | None = None,
        reasoning_content: str | None = None,
        follow_up: bool = False,
    ) -> Any:
        payload = self.build_payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            reasoning_effort=reasoning_effort,
            reasoning_content=reasoning_content,
            follow_up=follow_up,
        )
        start = time.monotonic()
        response = self.client.chat.completions.create(**payload)
        latency_ms = (time.monotonic() - start) * 1000.0

        usage = getattr(response, "usage", None)
        prompt = 0
        completion = 0
        cached = 0
        reasoning = 0
        if usage:
            prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion = int(getattr(usage, "completion_tokens", 0) or 0)
            self.prompt_tokens += prompt
            self.completion_tokens += completion
            ptd = getattr(usage, "prompt_tokens_details", None)
            if ptd:
                cached = int(getattr(ptd, "cached_tokens", 0) or 0)
            if not cached:
                # DeepSeek reports prefix-cache hits via prompt_cache_hit_tokens.
                cached = int(getattr(usage, "prompt_cache_hit_tokens", 0) or 0)
            ctd = getattr(usage, "completion_tokens_details", None)
            if ctd:
                reasoning = int(getattr(ctd, "reasoning_tokens", 0) or 0)

        try:
            tracker.record_call(
                role=self.role,
                model=self.model,
                prompt_tokens=prompt,
                cached_tokens=cached,
                completion_tokens=completion,
                reasoning_tokens=reasoning,
                latency_ms=latency_ms,
                is_local=self.is_ollama,
            )
        except Exception:
            pass  # telemetry must never break a call
        return response


def get_client_for_role(role: str) -> RoleLLM:
    return RoleLLM(role)
