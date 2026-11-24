"""Google AI Studio (Gemini) adapter — native REST streaming.

Gemini is not OpenAI-compatible:
- `contents` with role `model` for the assistant, `systemInstruction` separate
- tool declarations go in `tools[].functionDeclarations`
- tool results come back as `parts[].functionCall` (parsed dict, not a string)
- tool results are sent as role `user` with `parts[].functionResponse`
- SSE via `?alt=sse`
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
    TextDelta,
    ToolCall,
    ToolCallsDone,
    parse_rate_headers,
)


# Gemini's Schema.type is a single enum value; union types such as
# ["string", "number"] from our OpenAI-shaped tool schemas are rejected
# with a 400, so we collapse them to one type per property.
_GEMINI_TYPES = frozenset({"string", "number", "integer", "boolean", "array", "object"})


def _gemini_type(types: list) -> str | None:
    for t in types:
        if isinstance(t, str) and t != "null" and t in _GEMINI_TYPES:
            return t
    return None


def _gemini_schema(schema):
    """Normalize an OpenAI-shaped JSON Schema into Gemini's Schema shape."""
    if isinstance(schema, list):
        return [_gemini_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: _gemini_schema(v) for k, v in schema.items() if k != "type"}
    types = schema.get("type")
    if isinstance(types, list):
        primary = _gemini_type(types) or next(
            (t for t in types if isinstance(t, str) and t != "null"), "string"
        )
        out["type"] = primary
        others = [str(t) for t in types if t != primary and t != "null"]
        if others:
            note = f"Accepts: {', '.join(others)}."
            desc = out.get("description")
            out["description"] = f"{desc} {note}".strip() if desc else note
    elif types is not None:
        out["type"] = types
    return out


def to_gemini_payload(messages: list[Message], tools: list[dict] | None) -> dict:
    system_texts = [m.content for m in messages if m.role == "system"]
    contents: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": m.name or "tool",
                                "response": {"result": m.content},
                            }
                        }
                    ],
                }
            )
            continue
        parts: list[dict] = []
        if m.content:
            parts.append({"text": m.content})
        if m.role == "assistant" and m.tool_calls:
            for tc in m.tool_calls:
                # Gemini's FunctionCall field is `args`, not `arguments`.
                call_part = {"functionCall": {"name": tc.name, "args": tc.arguments}}
                if tc.thought_signature:
                    # Gemini 3.x rejects functionCall parts without the
                    # thoughtSignature that the model emitted.
                    call_part["thoughtSignature"] = tc.thought_signature
                parts.append(call_part)
        if parts:
            contents.append(
                {"role": "model" if m.role == "assistant" else "user", "parts": parts}
            )

    payload: dict = {"contents": contents}
    if system_texts:
        payload["systemInstruction"] = {
            "parts": [{"text": "\n\n".join(system_texts)}]
        }
    if tools:
        # Our schemas are OpenAI-shaped: {type:"function", function:{...}}
        decls = [
            t["function"] if t.get("type") == "function" else t for t in tools
        ]
        payload["tools"] = [
            {"functionDeclarations": [_gemini_schema(d) for d in decls]}
        ]
    return payload


class GeminiProvider(Provider):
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

    def stream_turn(
        self,
        messages: list[Message],
        model: str | None = None,
        tools: list[dict] | None = None,
    ) -> Iterator[Event]:
        model = model or self.cfg.default_model
        key = self.cfg.api_key
        if not key:
            raise AuthError(
                f"{self.name}: no API key. Set {self.cfg.env_key} in .env "
                f"(signup: {self.cfg.signup_url})."
            )

        payload = to_gemini_payload(messages, tools)
        calls: list[ToolCall] = []
        self.last_latency_ms = None
        self.last_ttft_ms = None
        self.last_usage = None
        t0 = time.monotonic()
        try:
            with self._client.stream(
                "POST",
                f"/models/{model}:streamGenerateContent",
                params={"alt": "sse", "key": key},
                json=payload,
            ) as resp:
                self.last_rate_info = parse_rate_headers(resp.headers)
                if resp.status_code != 200:
                    body = resp.read().decode(errors="replace")
                    if resp.status_code == 429:
                        raise RateLimitError(
                            f"{self.name}: rate limited (429). {body[:200]}",
                            retry_after=self.last_rate_info.retry_after,
                        )
                    if resp.status_code in (401, 403):
                        raise AuthError(
                            f"{self.name}: auth failed ({resp.status_code}). {body[:200]}"
                        )
                    raise ProviderError(
                        f"{self.name}: HTTP {resp.status_code}. {body[:300]}"
                    )
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        obj = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if "error" in obj:
                        raise ProviderError(
                            f"{self.name}: stream error: {obj['error']}"
                        )
                    meta = obj.get("usageMetadata")
                    if meta:
                        self.last_usage = {
                            "prompt_tokens": meta.get("promptTokenCount"),
                            "completion_tokens": meta.get("candidatesTokenCount"),
                        }
                    for cand in obj.get("candidates", []):
                        for part in (cand.get("content") or {}).get("parts", []):
                            text = part.get("text")
                            if text:
                                if self.last_ttft_ms is None:
                                    self.last_ttft_ms = (time.monotonic() - t0) * 1000
                                yield TextDelta(text)
                            fc = part.get("functionCall")
                            if fc:
                                if self.last_ttft_ms is None:
                                    self.last_ttft_ms = (time.monotonic() - t0) * 1000
                                args = fc.get("args") or fc.get("arguments") or {}
                                if not isinstance(args, dict):
                                    try:
                                        args = json.loads(args)
                                    except (json.JSONDecodeError, TypeError):
                                        args = {"_raw": str(args)}
                                calls.append(
                                    ToolCall(
                                        id=f"call_{len(calls)}_{fc.get('name', 'tool')}",
                                        name=fc.get("name", "tool"),
                                        arguments=args,
                                        thought_signature=part.get("thoughtSignature")
                                        or fc.get("thoughtSignature"),
                                    )
                                )
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error: {exc}") from exc
        finally:
            self.last_latency_ms = (time.monotonic() - t0) * 1000
            if self.last_ttft_ms is None:
                self.last_ttft_ms = self.last_latency_ms
            if self.last_usage is None:
                self.last_usage = {
                    "prompt_tokens": sum(len(m.content) for m in messages) // 4,
                    "completion_tokens": None,
                }

        if calls:
            yield ToolCallsDone(calls)

    def close(self) -> None:
        self._client.close()
