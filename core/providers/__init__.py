"""Provider registry: build adapters from config.

Adding a provider (Mistral, Cerebras, ... post-M0) = one adapter file + one
entry here + one block in config.yaml.
"""

from __future__ import annotations

from ..config import AppConfig
from .base import (
    AuthError,
    Message,
    Provider,
    ProviderError,
    RateInfo,
    RateLimitError,
)
from .gemini import GeminiProvider
from .groq import GroqProvider
from .ollama import OllamaProvider
from .openrouter import OpenRouterProvider

_ADAPTERS: dict[str, type[Provider]] = {
    "openrouter": OpenRouterProvider,
    "groq": GroqProvider,
    "gemini": GeminiProvider,
    "ollama": OllamaProvider,
}

__all__ = [
    "AuthError",
    "Message",
    "Provider",
    "ProviderError",
    "RateInfo",
    "RateLimitError",
    "build_providers",
]


def build_providers(config: AppConfig) -> dict[str, Provider]:
    providers: dict[str, Provider] = {}
    for name, cfg in config.providers.items():
        if not cfg.enabled:
            continue
        adapter = _ADAPTERS.get(name)
        if adapter is None:
            continue  # configured but no adapter yet — skip gracefully
        providers[name] = adapter(cfg, config.request_timeout, config.allow_paid)
    return providers
