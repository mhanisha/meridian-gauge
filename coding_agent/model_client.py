"""How the agent talks to a model.

The loop depends only on the ModelClient interface: one `chat(messages, tools)` method. The
model gateway (part 2, gateway/) provides this; see gateway/README.md. OpenAICompatibleClient is
the temporary direct client kept until the agent is switched over.

The reply types and the retry code now live in gateway/ (one copy). They are re-exported here
so existing imports keep working.
"""
from __future__ import annotations

import json
from typing import Callable, Protocol

from gateway.retry import (RETRY_ERROR_NAMES, RETRY_STATUS, call_with_retries, is_daily_quota,
                           is_retryable, wait_before_retry)
from gateway.types import EmptyReply, ModelReply, ToolCall

__all__ = ["EmptyReply", "ModelClient", "ModelReply", "OpenAICompatibleClient", "RETRY_ERROR_NAMES",
           "RETRY_STATUS", "ToolCall", "call_with_retries", "is_daily_quota", "is_retryable",
           "message_to_json", "wait_before_retry"]


class ModelClient(Protocol):
    model_name: str

    def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...


class OpenAICompatibleClient:
    """Temporary direct client. Replace with the model gateway once it is ready."""

    def __init__(self, model_name: str, base_url: str, api_key: str,
                 price_in_per_m: float = 0.0, price_out_per_m: float = 0.0,
                 temperature: float | None = None, request_timeout: float = 600,
                 max_retry_wait_seconds: float = 300,
                 on_retry: Callable[[Exception, float], None] | None = None):
        from openai import OpenAI  # imported here so tests do not need the package

        self.model_name = model_name
        self.price_in_per_m = price_in_per_m
        self.price_out_per_m = price_out_per_m
        self.temperature = temperature
        self.max_retry_wait_seconds = max_retry_wait_seconds
        self.on_retry = on_retry
        self.waited_seconds = 0.0  # total time spent waiting out rate limits; not the model's time
        # Retries are handled by call_with_retries, which waits longer than the library would.
        self._client = OpenAI(base_url=base_url, api_key=api_key, timeout=request_timeout,
                              max_retries=0)

    def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        kwargs = {"model": self.model_name, "messages": messages, "tools": tools}
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature

        def ask():
            r = self._client.chat.completions.create(**kwargs)
            if not r.choices:
                raise EmptyReply("the host sent no reply")
            return r

        def note_wait(error: Exception, wait: float) -> None:
            self.waited_seconds += wait
            if self.on_retry:
                self.on_retry(error, wait)

        resp = call_with_retries(ask, self.max_retry_wait_seconds, on_retry=note_wait)
        msg = resp.choices[0].message

        calls = [ToolCall(id=tc.id, name=tc.function.name, arguments=tc.function.arguments or "")
                 for tc in (msg.tool_calls or [])]
        message: dict = {"role": "assistant", "content": msg.content or ""}
        if calls:
            message["tool_calls"] = [
                {"id": c.id, "type": "function",
                 "function": {"name": c.name, "arguments": c.arguments}} for c in calls]

        usage = resp.usage
        tin = getattr(usage, "prompt_tokens", 0) or 0
        tout = getattr(usage, "completion_tokens", 0) or 0
        cost = (tin * self.price_in_per_m + tout * self.price_out_per_m) / 1_000_000
        return ModelReply(message=message, tool_calls=calls, tokens_in=tin, tokens_out=tout,
                          cost_usd=cost, model_served=resp.model or "")


def message_to_json(message: dict) -> str:
    return json.dumps(message, ensure_ascii=False)
