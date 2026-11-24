"""Groq adapter — ultra-fast free tier, OpenAI-compatible wire protocol."""

from __future__ import annotations

from .openai_compat import OpenAICompatProvider


class GroqProvider(OpenAICompatProvider):
    """Groq adapter — ultra-fast free tier, OpenAI-compatible wire protocol.

    The gpt-oss models have a built-in `code_interpreter` tool on Groq
    (per https://console.groq.com/docs/tool-use/built-in-tools/code-execution):
    without enabling it, the model's "python" tool call is rejected with
    a 400 — "Model called python tool which was not enabled for this
    request".
    """

    def _builtin_tools(self, model: str) -> list[dict]:
        if model.startswith("openai/gpt-oss"):
            return [{"type": "code_interpreter"}]
        return []
