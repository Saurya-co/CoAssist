"""Ollama provider — local, free, offline LLM.

Speaks OpenAI-compatible chat-completions at `http://127.0.0.1:11434/v1`
(Ollama >= 0.1.27 exposes `/v1/chat/completions`). Needs no API key: it is
reachable-or-not, which makes it the natural `local` scheduler tier (tier 3,
tried after all remote free providers) for the offline fallback when no API
keys work.

`configured()` probes `/api/tags` with a short timeout so an absent Ollama
server degrades gracefully instead of hanging the agent loop.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import httpx

from ..config import ProviderConfig
from .base import (
    Message,
    ProviderError,
    TextDelta,
    ToolCall,
    ToolCallsDone,
    parse_rate_headers,
)
from .openai_compat import OpenAICompatProvider, to_openai_messages


class OllamaProvider(OpenAICompatProvider):
    def __init__(self, cfg: ProviderConfig, timeout: float, allow_paid: bool, transport=None):
        super().__init__(cfg, timeout, allow_paid)
        if transport is not None:  # test seam
            self._client = httpx.Client(base_url=cfg.base_url, timeout=timeout, transport=transport)
        base = str(cfg.base_url).rstrip("/")
        if base.endswith("/v1"):
            base = base[:-3]
        self._tags_url = base + "/api/tags"
        self._transport = transport

    def configured(self) -> bool:
        """True when a local Ollama server answers /api/tags."""
        try:
            with httpx.Client(timeout=2.0, transport=self._transport) as client:
                resp = client.get(self._tags_url)
        except httpx.HTTPError:
            return False
        return resp.status_code < 500

    def _check_model(self, model: str) -> None:
        """No-op: everything local is free, no :free-model guard needed."""

    def stream_turn(
        self,
        messages: list[Message],
        model: str | None = None,
        tools: list[dict] | None = None,
    ) -> Iterator[Event]:
        """Same SSE contract as OpenAICompatProvider, minus the key requirement."""
        model = model or self.cfg.default_model
        self._check_model(model)
        key = self.cfg.api_key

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
        headers = dict(self._extra_headers())
        if key:
            headers["Authorization"] = f"Bearer {key}"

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
                    if "error" in obj:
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
            if self.last_usage is None:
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
