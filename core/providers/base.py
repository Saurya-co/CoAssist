"""Provider base types: uniform streaming interface + typed errors.

Typed errors let the scheduler react (cooldown, failover, re-auth) without
parsing error strings. Rate-limit headers are captured on every response so
the M2 quota ledger can learn real limits.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass
class Message:
    role: str  # "system" | "user" | "assistant"
    content: str


class ProviderError(Exception):
    """Any provider-side failure (network, 5xx, malformed response)."""


class AuthError(ProviderError):
    """Missing/invalid API key (401/403)."""


class RateLimitError(ProviderError):
    """429 — quota exhausted. retry_after is seconds, if the provider said."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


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
    """A free-tier LLM provider with streaming chat."""

    name: str = "base"

    @abstractmethod
    def configured(self) -> bool:
        """True if an API key is present."""

    @abstractmethod
    def list_models(self) -> list[str]:
        """Free models available through this provider."""

    @abstractmethod
    def stream_chat(
        self, messages: list[Message], model: str | None = None
    ) -> Iterator[str]:
        """Yield assistant text deltas. Raises typed ProviderError subclasses."""

    def close(self) -> None:  # pragma: no cover - optional override
        pass
