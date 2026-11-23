"""Typed tool registry: one place to declare, validate, and execute tools.

Tools are plain functions `(args: dict) -> str` wrapped in `ToolSpec` with a
JSON Schema for the model. The registry emits OpenAI-compatible schemas and
normalizes execution errors into readable strings (the model sees them and
can correct course).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

MAX_RESULT_CHARS = 4000


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON Schema, type: "object"
    handler: Callable[[dict], str]


@dataclass
class ToolRegistry:
    _tools: dict[str, ToolSpec] = field(default_factory=dict)
    context: dict = field(default_factory=dict)  # merged into every call's args

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict]:
        """OpenAI-compatible tool schemas for the request payload."""
        return [
            {
                "type": "function",
                "function": {
                    "name": s.name,
                    "description": s.description,
                    "parameters": s.parameters,
                },
            }
            for s in self._tools.values()
        ]

    def execute(self, name: str, args: dict | None) -> str:
        spec = self._tools.get(name)
        if spec is None:
            return f"ERROR: unknown tool '{name}'. Available: {', '.join(self.names())}"
        merged = {**(args or {}), **self.context}
        try:
            result = spec.handler(merged)
        except KeyError as exc:
            return f"ERROR: missing required argument {exc}"
        except Exception as exc:  # tools must never crash the agent loop
            return f"ERROR in {name}: {type(exc).__name__}: {exc}"
        if len(result) > MAX_RESULT_CHARS:
            result = result[:MAX_RESULT_CHARS] + f"\n...[truncated, {len(result)} chars total]"
        return result
