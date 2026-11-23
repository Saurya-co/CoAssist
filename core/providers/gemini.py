"""Google AI Studio (Gemini) adapter — native REST streaming.

Gemini is not OpenAI-compatible: it uses `contents` with role `model` for the
assistant, a separate `systemInstruction`, and SSE via `?alt=sse`.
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

    def stream_chat(
        self, messages: list[Message], model: str | None = None
    ) -> Iterator[str]:
        model = model or self.cfg.default_model
        key = self.cfg.api_key
        if not key:
            raise AuthError(
                f"{self.name}: no API key. Set {self.cfg.env_key} in .env "
                f"(signup: {self.cfg.signup_url})."
            )

        system_texts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]
        payload: dict = {"contents": contents}
        if system_texts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_texts)}]}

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
                        raise AuthError(f"{self.name}: auth failed ({resp.status_code}). {body[:200]}")
                    raise ProviderError(f"{self.name}: HTTP {resp.status_code}. {body[:300]}")
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        obj = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if "error" in obj:
                        raise ProviderError(f"{self.name}: stream error: {obj['error']}")
                    for cand in obj.get("candidates", []):
                        for part in (cand.get("content") or {}).get("parts", []):
                            text = part.get("text")
                            if text:
                                yield text
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error: {exc}") from exc

    def close(self) -> None:
        self._client.close()
