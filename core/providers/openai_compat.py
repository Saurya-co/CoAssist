"""Shared OpenAI-compatible chat-completions SSE streaming (OpenRouter, Groq).

Both providers speak the same wire protocol, so the streaming/error logic lives
here once. Subclasses customize model guards and headers.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx

from ..config import ProviderConfig
from .base import (
    AuthError,
    Message,
    Provider,
    ProviderError,
    RateInfo,
    RateLimitError,
    parse_rate_headers,
)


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

    def _raise_for_status(self, status: int, body: str, headers) -> None:
        if status == 429:
            retry = parse_rate_headers(headers).retry_after
            raise RateLimitError(
                f"{self.name}: rate limited (429). {body[:200]}", retry_after=retry
            )
        if status in (401, 403):
            raise AuthError(f"{self.name}: auth failed ({status}). {body[:200]}")
        raise ProviderError(f"{self.name}: HTTP {status}. {body[:300]}")

    def stream_chat(
        self, messages: list[Message], model: str | None = None
    ) -> Iterator[str]:
        model = model or self.cfg.default_model
        self._check_model(model)
        key = self.cfg.api_key
        if not key:
            raise AuthError(
                f"{self.name}: no API key. Set {self.cfg.env_key} in .env "
                f"(signup: {self.cfg.signup_url})."
            )

        payload = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
        }
        headers = {"Authorization": f"Bearer {key}", **self._extra_headers()}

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
                        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                        raise ProviderError(f"{self.name}: stream error: {msg}")
                    choices = obj.get("choices") or []
                    if choices:
                        text = (choices[0].get("delta") or {}).get("content")
                        if text:
                            yield text
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error: {exc}") from exc

    def close(self) -> None:
        self._client.close()
