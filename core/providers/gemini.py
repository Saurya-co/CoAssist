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
    RequestTooLargeError,
    TextDelta,
    ToolCall,
    ToolCallsDone,
    parse_rate_headers,
)


# Gemini's Schema.type is a single enum value; union types such as
# ["string", "number"] from our OpenAI-shaped tool schemas are rejected
# with a 400, so we collapse them to one type per property.
_GEMINI_TYPES = frozenset({"string", "number", "integer", "boolean", "array", "object"})


class ThoughtSignatureError(ProviderError):
    """HTTP 400 — a replayed functionCall part lost its thoughtSignature.

    Gemini 3.x requires every functionCall in a turn to carry the signature
    that turn produced. We recover by rebuilding the request without any
    functionCall we cannot sign, instead of surfacing the 400 to the user.
    """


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


def _signature_for(m: Message, tc: ToolCall) -> str | None:
    """Best signature available for replaying `tc` inside message `m`."""
    if tc.thought_signature:
        return tc.thought_signature
    return m.thought_signature


def to_gemini_payload(
    messages: list[Message],
    tools: list[dict] | None,
    *,
    drop_unsigned: bool = False,
) -> dict:
    """Build the Gemini `streamGenerateContent` body.

    `drop_unsigned` omits functionCall parts we have no signature for (and
    their functionResponses). Used only when Gemini has just rejected the
    request for a missing signature — replaying an unsigned call is guaranteed
    to 400 again, while an incomplete tool exchange degrades gracefully.
    """
    system_texts = [m.content for m in messages if m.role == "system"]

    unsigned_ids: set[str] = set()
    if drop_unsigned:
        for m in messages:
            if m.role == "assistant" and m.tool_calls:
                for tc in m.tool_calls:
                    if not _signature_for(m, tc):
                        unsigned_ids.add(tc.id)

    contents: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            if m.tool_call_id and m.tool_call_id in unsigned_ids:
                continue  # orphaned functionResponse is a 400 as well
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
                if tc.id in unsigned_ids:
                    continue
                # Gemini's FunctionCall field is `args`, not `arguments`.
                call_part = {"functionCall": {"name": tc.name, "args": tc.arguments}}
                # Gemini 3.x rejects functionCall parts without the
                # thoughtSignature the turn produced; the signature can sit on
                # a sibling text/thought part, so fall back to the message.
                signature = _signature_for(m, tc)
                if signature:
                    call_part["thoughtSignature"] = signature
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
        retrying = False
        cm = None
        resp = None
        try:
            # A signature-less replayed functionCall is rejected before any
            # bytes stream, so the first attempt can be rebuilt and re-sent
            # without ever having yielded an event.
            while resp is None:
                cm = self._client.stream(
                    "POST",
                    f"/models/{model}:streamGenerateContent",
                    params={"alt": "sse", "key": key},
                    json=payload,
                )
                candidate = cm.__enter__()
                self.last_rate_info = parse_rate_headers(candidate.headers)
                if candidate.status_code == 200:
                    resp = candidate
                    break
                body = candidate.read().decode(errors="replace")
                exc = self._error_for(candidate.status_code, body, self.last_rate_info)
                cm.__exit__(type(exc), exc, exc.__traceback__)
                cm = None
                if not retrying and isinstance(exc, ThoughtSignatureError):
                    retrying = True
                    payload = to_gemini_payload(
                        messages, tools, drop_unsigned=True
                    )
                    continue
                raise exc
            if resp is None or cm is None:  # pragma: no cover - loop invariant
                raise ProviderError(f"{self.name}: empty response")
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    obj = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                if "error" in obj:
                    err = obj["error"]
                    msg = (
                        err.get("message", str(err))
                        if isinstance(err, dict)
                        else str(err)
                    )
                    if "thought_signature" in str(msg):
                        raise ThoughtSignatureError(f"{self.name}: {msg}")
                    raise ProviderError(f"{self.name}: stream error: {msg}")
                meta = obj.get("usageMetadata")
                if meta:
                    self.last_usage = {
                        "prompt_tokens": meta.get("promptTokenCount"),
                        "completion_tokens": meta.get("candidatesTokenCount"),
                    }
                for cand in obj.get("candidates", []):
                    parts = (cand.get("content") or {}).get("parts", [])
                    # Signatures may sit on a sibling text or `thought: true`
                    # part rather than on the functionCall itself. Capture the
                    # turn's first signature and backfill it onto every call
                    # that arrived unsigned — otherwise the next replay of this
                    # turn is rejected with a missing-signature 400.
                    turn_signature: str | None = None
                    for p in parts:
                        found = p.get("thoughtSignature") or (
                            (p.get("functionCall") or {}).get("thoughtSignature")
                        )
                        if found and not turn_signature:
                            turn_signature = found
                    for part in parts:
                        if part.get("thought"):
                            continue  # internal reasoning — never shown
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
                                    thought_signature=(
                                        part.get("thoughtSignature")
                                        or fc.get("thoughtSignature")
                                        or turn_signature
                                    ),
                                )
                            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error: {exc}") from exc
        finally:
            if cm is not None and resp is not None:
                cm.__exit__(None, None, None)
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

    @staticmethod
    def _error_for(status: int, body: str, rate: RateInfo | None) -> ProviderError:
        if status == 429:
            return RateLimitError(
                f"gemini: rate limited (429). {body[:400]}",
                retry_after=rate.retry_after if rate else None,
            )
        if status == 413:
            return RequestTooLargeError(f"gemini: request too large (413). {body[:400]}")
        if status in (401, 403):
            return AuthError(f"gemini: auth failed ({status}). {body[:400]}")
        if status == 400 and "thought_signature" in body:
            return ThoughtSignatureError(f"gemini: {body[:400]}")
        return ProviderError(f"gemini: HTTP {status}. {body[:400]}")

    def close(self) -> None:
        self._client.close()
