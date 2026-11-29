"""Provider base types: uniform streaming interface + typed errors.

Typed errors let the scheduler react (cooldown, failover, re-auth) without
parsing error strings. Rate-limit headers are captured on every response so
the M2 quota ledger can learn real limits.

Tool-calling contract (M1):
- `Message` carries optional `tool_calls` (assistant turn) and
  `tool_call_id`/`name` (tool-result turn).
- `stream_turn()` yields a sequence of events: `TextDelta` while the model
  writes, then at most one `ToolCallsDone` if the model invoked tools.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    thought_signature: str | None = None  # Gemini 3.x: signature to echo back


@dataclass
class ToolResult:
    id: str  # tool_call_id, echoes the request
    name: str
    content: str


@dataclass
class Message:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str = ""
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None  # tool name, for tool-role messages
    # Gemini 3.x thought signature for this model turn. May sit on a text part
    # while the functionCall part itself carries none; Gemini still requires it
    # to be echoed when the turn is replayed, so we keep it message-level too.
    thought_signature: str | None = None


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCallsDone:
    calls: list[ToolCall]


Event = TextDelta | ToolCallsDone


class ProviderError(Exception):
    """Any provider-side failure (network, 5xx, malformed response)."""


class AuthError(ProviderError):
    """Missing/invalid API key (401/403)."""


class RateLimitError(ProviderError):
    """429 — quota exhausted. retry_after is seconds, if the provider said."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class RequestTooLargeError(ProviderError):
    """413 — the request itself exceeds the provider's per-request input cap.

    Client-side problem, not the provider's fault: cooling the provider down
    would wrongly take it out of rotation for everyone. The agent reacts by
    retrying the same provider with a smaller budget instead of failing over.
    """

    def __init__(self, message: str, prompt_tokens: int | None = None):
        super().__init__(message)
        self.prompt_tokens = prompt_tokens


@dataclass
class RateInfo:
    """Rate-limit signals captured from response headers (best effort)."""

    limit_requests: int | None = None
    remaining_requests: int | None = None
    limit_tokens: int | None = None
    remaining_tokens: int | None = None
    retry_after: float | None = None


def _to_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _to_float(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def parse_rate_headers(headers) -> RateInfo:
    """Extract common rate-limit headers (OpenRouter/Groq/OpenAI style)."""
    h = {k.lower(): v for k, v in headers.items()}
    return RateInfo(
        limit_requests=_to_int(h.get("x-ratelimit-limit-requests")),
        remaining_requests=_to_int(h.get("x-ratelimit-remaining-requests")),
        limit_tokens=_to_int(h.get("x-ratelimit-limit-tokens")),
        remaining_tokens=_to_int(h.get("x-ratelimit-remaining-tokens")),
        retry_after=_to_float(h.get("retry-after")),
    )


class Provider(ABC):
    """A free-tier LLM provider with streaming chat + tool calls."""

    name: str = "base"

    # Populated by stream_turn on every call (read by the scheduler/ledger).
    last_latency_ms: float | None = None  # total stream duration
    last_ttft_ms: float | None = None  # time to first text/token
    last_usage: dict | None = None  # {"prompt_tokens", "completion_tokens"}

    @abstractmethod
    def configured(self) -> bool:
        """True if an API key is present."""

    @abstractmethod
    def list_models(self) -> list[str]:
        """Free models available through this provider."""

    @abstractmethod
    def stream_turn(
        self,
        messages: list[Message],
        model: str | None = None,
        tools: list[dict] | None = None,
    ) -> Iterator[Event]:
        """Yield TextDelta events, optionally ending with ToolCallsDone.

        Raises typed ProviderError subclasses.
        """

    def close(self) -> None:  # pragma: no cover - optional override
        pass
