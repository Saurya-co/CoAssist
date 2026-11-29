"""Shared OpenAI-compatible chat-completions SSE streaming (OpenRouter, Groq).

Both providers speak the same wire protocol, so the streaming/error logic lives
here once. Subclasses customize model guards and headers.

Tool calls arrive as incremental `delta.tool_calls[]` fragments keyed by index;
they are accumulated and yielded as one `ToolCallsDone` event at stream end.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import httpx

from ..config import ProviderConfig
from .base import (
    AuthError,
    Event,
    Message,
    Provider,
    ProviderError,
    RateInfo,
    RateLimitError,
    RequestTooLargeError,
    TextDelta,
    ToolCall,
    ToolCallsDone,
    parse_rate_headers,
)


def to_openai_messages(messages: list[Message]) -> list[dict]:
    """Map our Message objects to OpenAI chat-completions wire format."""
    out: list[dict] = []
    for m in messages:
        if m.role == "assistant":
            d: dict = {"role": "assistant", "content": m.content or None}
            if m.tool_calls:
                d["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in m.tool_calls
                ]
            out.append(d)
        elif m.role == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": m.tool_call_id,
                    "content": m.content,
                }
            )
        else:
            out.append({"role": m.role, "content": m.content})
    return out


class OpenAICompatProvider(Provider):
    def __init__(self, cfg: ProviderConfig, timeout: float, allow_paid: bool):
        self.cfg = cfg
        self.name = cfg.name
        self.allow_paid = allow_paid
        self.last_rate_info: RateInfo | None = None
        self._client = httpx.Client(base_url=cfg.base_url, timeout=timeout)

    def configured(self) -> bool:
        return self.cfg.api_key is not None

    def list_models(self) -> list[str]:
        return list(self.cfg.models)

    def _check_model(self, model: str) -> None:
        """Hook for provider-specific guards (e.g. OpenRouter :free-only)."""

    def _extra_headers(self) -> dict[str, str]:
        return {}

    def _builtin_tools(self, model: str) -> list[dict]:
        """Provider-specific built-in tools to add to every request."""
        return []

    def _raise_for_status(self, status: int, body: str, headers) -> None:
        if status == 429:
            retry = parse_rate_headers(headers).retry_after
            raise RateLimitError(
                f"{self.name}: rate limited (429). {body[:400]}", retry_after=retry
            )
        if status == 413:
            # Groq rejects a single request over the ITPM ceiling with 413
            # ("Request too large ... Requested 11768, Limit 7000").
            raise RequestTooLargeError(f"{self.name}: request too large (413). {body[:400]}")
        if status in (401, 403):
            raise AuthError(f"{self.name}: auth failed ({status}). {body[:400]}")
        raise ProviderError(f"{self.name}: HTTP {status}. {body[:400]}")

    def stream_turn(
        self,
        messages: list[Message],
        model: str | None = None,
        tools: list[dict] | None = None,
    ) -> Iterator[Event]:
        model = model or self.cfg.default_model
        self._check_model(model)
        key = self.cfg.api_key
        if not key:
            raise AuthError(
                f"{self.name}: no API key. Set {self.cfg.env_key} in .env "
                f"(signup: {self.cfg.signup_url})."
            )

        payload: dict = {
            "model": model,
            "messages": to_openai_messages(messages),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        payload_tools = list(tools or []) + self._builtin_tools(model)
        if payload_tools:
            payload["tools"] = payload_tools
            payload["tool_choice"] = "auto"
        headers = {"Authorization": f"Bearer {key}", **self._extra_headers()}

        tool_acc: dict[int, dict] = {}
        self.last_latency_ms = None
        self.last_ttft_ms = None
        self.last_usage = None
        t0 = time.monotonic()
        try:
            with self._client.stream(
                "POST", "/chat/completions", json=payload, headers=headers
            ) as resp:
                self.last_rate_info = parse_rate_headers(resp.headers)
                if resp.status_code != 200:
                    body = resp.read().decode(errors="replace")
                    self._raise_for_status(resp.status_code, body, resp.headers)
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if "error" in obj:  # some providers error mid-stream
                        err = obj["error"]
                        msg = (
                            err.get("message", str(err))
                            if isinstance(err, dict)
                            else str(err)
                        )
                        raise ProviderError(f"{self.name}: stream error: {msg}")
                    usage = obj.get("usage")
                    if usage:
                        self.last_usage = {
                            "prompt_tokens": usage.get("prompt_tokens"),
                            "completion_tokens": usage.get("completion_tokens"),
                        }
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if text:
                        if self.last_ttft_ms is None:
                            self.last_ttft_ms = (time.monotonic() - t0) * 1000
                        yield TextDelta(text)
                    for frag in delta.get("tool_calls") or []:
                        if self.last_ttft_ms is None:
                            self.last_ttft_ms = (time.monotonic() - t0) * 1000
                        idx = frag.get("index", 0)
                        acc = tool_acc.setdefault(
                            idx, {"id": None, "name": None, "arguments": ""}
                        )
                        if frag.get("id"):
                            acc["id"] = frag["id"]
                        fn = frag.get("function") or {}
                        if fn.get("name"):
                            acc["name"] = fn["name"] or acc["name"]
                        if fn.get("arguments"):
                            acc["arguments"] += fn["arguments"]
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error: {exc}") from exc
        finally:
            self.last_latency_ms = (time.monotonic() - t0) * 1000
            if self.last_ttft_ms is None:
                self.last_ttft_ms = self.last_latency_ms
            if self.last_usage is None:  # estimate when provider sends no usage
                est_prompt = sum(len(m.content) for m in messages) // 4
                self.last_usage = {
                    "prompt_tokens": est_prompt,
                    "completion_tokens": None,
                }

        calls: list[ToolCall] = []
        for idx in sorted(tool_acc):
            acc = tool_acc[idx]
            if not acc["name"]:
                continue
            raw = acc["arguments"] or "{}"
            try:
                args = json.loads(raw)
            except json.JSONDecodeError:
                args = {}
            if not isinstance(args, dict):
                args = {"_raw": raw}
            calls.append(
                ToolCall(
                    id=acc["id"] or f"call_{idx}_{acc['name']}",
                    name=acc["name"],
                    arguments=args,
                )
            )
        if calls:
            yield ToolCallsDone(calls)

    def close(self) -> None:
        self._client.close()
