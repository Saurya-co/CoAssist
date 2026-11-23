"""Agent core — M1: plan → act → observe → verify → answer.

One loop, hard step budget, typed tools. Each step streams the model's text
via callbacks; when the model invokes tools they run (in parallel), results
go back into the conversation, and the loop continues until the model answers
without tools or the step budget is exhausted.

Failover: each turn tries configured providers in scheduler order; a provider
that already emitted text is not retried (would duplicate UI output).
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .memory import Memory
from .providers.base import (
    AuthError,
    Message,
    ProviderError,
    RateLimitError,
    TextDelta,
    ToolCall,
    ToolCallsDone,
    ToolResult,
)
from .scheduler import Scheduler
from .tools import ToolRegistry

SYSTEM_PROMPT = """\
You are Agentic AI — a free-first, open-source assistant running on free-tier models.

You have tools. Use them instead of guessing:
- sympy_solver: symbolic math — equations, calculus, series, ODEs. Authoritative for math.
- unit_check: unit conversion and dimensional verification. Use for EVERY numeric answer in physics/EE.
- python_exec: sandboxed Python (no network) for computation. print() results.
- file_tool: read/write/list files in the workspace.

Rules:
- For math/physics answers, verify with sympy_solver or unit_check before stating results.
- Show your reasoning briefly, then give a clear final answer.
- If a tool returns an ERROR, read it, fix your inputs, and retry.
- Never claim you ran code or a calculation that you did not actually run.
- Be concise. The user values speed and correctness.
"""

MAX_TOOL_CHARS = 4000


@dataclass
class AgentResult:
    text: str
    steps: int
    tool_calls: list[str] = field(default_factory=list)
    budget_exhausted: bool = False


class Agent:
    def __init__(
        self,
        scheduler: Scheduler,
        tools: ToolRegistry,
        memory: Memory,
        step_budget: int = 8,
        on_text: Callable[[str], None] | None = None,
        on_tool: Callable[[str, dict], None] | None = None,
        on_tool_done: Callable[[str, str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        self.scheduler = scheduler
        self.tools = tools
        self.memory = memory
        self.step_budget = step_budget
        self.on_text = on_text
        self.on_tool = on_tool
        self.on_tool_done = on_tool_done
        self.on_error = on_error

    # ------------------------------------------------------------------ turns

    def _turn(
        self, history: list[Message], model_by_provider: dict[str, str]
    ) -> tuple[str, list[ToolCall]]:
        """Run one model turn. Returns (text, tool_calls).

        Failover to the next provider only while nothing has been streamed yet.
        """
        candidates = self.scheduler.candidates()
        if not candidates:
            raise ProviderError("no API keys configured — run /keys")
        last_error: Exception | None = None
        for provider in candidates:
            text_parts: list[str] = []
            calls: list[ToolCall] = []
            try:
                events = provider.stream_turn(
                    history,
                    model=model_by_provider.get(provider.name),
                    tools=self.tools.schemas(),
                )
                for event in events:
                    if isinstance(event, TextDelta):
                        text_parts.append(event.text)
                        if self.on_text:
                            self.on_text(event.text)
                    elif isinstance(event, ToolCallsDone):
                        calls = event.calls
                return "".join(text_parts), calls
            except (RateLimitError, AuthError, ProviderError) as exc:
                last_error = exc
                if text_parts:
                    break  # retrying would duplicate streamed text in the UI
                if self.on_error:
                    self.on_error(f"{provider.name}: {exc}")
        raise last_error if last_error else ProviderError("all providers failed")

    # ------------------------------------------------------------------- tools

    def _execute(self, calls: list[ToolCall]) -> list[ToolResult]:
        def one(call: ToolCall) -> ToolResult:
            if self.on_tool:
                self.on_tool(call.name, call.arguments)
            content = self.tools.execute(call.name, call.arguments)
            if self.on_tool_done:
                self.on_tool_done(call.name, content)
            return ToolResult(id=call.id, name=call.name, content=content)

        if len(calls) == 1:
            return [one(calls[0])]
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(one, calls))

    # -------------------------------------------------------------------- run

    def run(
        self, history: list[Message], user_text: str, model_by_provider: dict[str, str] | None = None
    ) -> AgentResult:
        model_by_provider = model_by_provider or {}
        user_msg = Message("user", user_text)
        history.append(user_msg)
        self.memory.append(user_msg)

        tool_names: list[str] = []
        for step in range(1, self.step_budget + 1):
            text, calls = self._turn(history, model_by_provider)

            if calls:
                if text:
                    assistant = Message("assistant", text, tool_calls=calls)
                else:
                    assistant = Message("assistant", "", tool_calls=calls)
                history.append(assistant)
                self.memory.append(assistant)

                results = self._execute(calls)
                for res in results:
                    tool_names.append(res.name)
                    content = res.content[:MAX_TOOL_CHARS]
                    tool_msg = Message(
                        "tool", content, tool_call_id=res.id, name=res.name
                    )
                    history.append(tool_msg)
                    self.memory.append(tool_msg)
                continue

            final = Message("assistant", text)
            history.append(final)
            self.memory.append(final)
            return AgentResult(
                text=text, steps=step, tool_calls=tool_names, budget_exhausted=False
            )

        # Budget exhausted: ask once more with tools stripped so we get prose.
        try:
            text, _ = self._turn(history, model_by_provider)
        except ProviderError as exc:
            text = f"[step budget exhausted and final turn failed: {exc}]"
        note = "\n\n[step budget exhausted — answer may be incomplete]"
        final = Message("assistant", (text or "") + note)
        history.append(final)
        self.memory.append(final)
        return AgentResult(
            text=(text or "") + note,
            steps=self.step_budget,
            tool_calls=tool_names,
            budget_exhausted=True,
        )
