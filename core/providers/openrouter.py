"""OpenRouter adapter — one key, many `:free` models.

$0 guard: unless app.allow_paid is explicitly true, only models whose id ends
in `:free` are accepted. The guard fires BEFORE any network call.
"""

from __future__ import annotations

import httpx

from .base import ProviderError
from .openai_compat import OpenAICompatProvider


class OpenRouterProvider(OpenAICompatProvider):
    def _check_model(self, model: str) -> None:
        if not self.allow_paid and not model.endswith(":free"):
            raise ProviderError(
                f"$0 guard: '{model}' is not a :free model. "
                "Pick one via /model, or explicitly set app.allow_paid: true "
                "in config.yaml (not recommended)."
            )

    def _extra_headers(self) -> dict[str, str]:
        return {"X-Title": "agentic-ai"}

    def list_models(self) -> list[str]:
        """Fetch the LIVE :free list (public endpoint, no key needed).

        Falls back to the config list when offline.
        """
        try:
            resp = self._client.get("/models", timeout=15)
            resp.raise_for_status()
            data = resp.json().get("data", [])
            free = sorted(m["id"] for m in data if m.get("id", "").endswith(":free"))
            if free:
                return free
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        return list(self.cfg.models)
