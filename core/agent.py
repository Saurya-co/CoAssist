"""Agent core — M2: quota-aware turns, caching, verify-once escalation.

Loop: plan → act → observe → verify → answer, hard step budget.

Per turn:
- candidate providers come from the quota scheduler (ranked, cooldowns applied)
- outcome is reported back to the ledger (latency, tokens, rate headers, errors)
- on error: instant failover to the next candidate (unless text already streamed)

Caching (if a Cache is wired):
- exact hit on the full input state → replay with zero API calls
- semantic hit on a similar single-turn question → replay
- only verified, non-budget-exhausted answers are stored; semantic storage is
  limited to single-turn answers that used no tools (safe to replay)

Verification (study modes, M3+): pass `verify`; on failure escalate ONCE to a
stronger free model, verify again, and never loop further.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .cache import Cache, exact_key
from .memory import Memory
from .providers.base import (
    AuthError,
    Message,
    Provider,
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
- doc_tool: write documents (HTML) and export them as Word (.docx) or PDF.

Rules:
- For math/physics answers, verify with sympy_solver or unit_check before stating results.
- Write LaTeX for equations ($...$ inline, $$...$$ on its own line) and Markdown for lists.
- If the user asks for a document, report, or paper, use doc_tool to generate it and export it to Word and PDF.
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
    cached: bool = False
    escalated: bool = False
    verified: bool | None = None
    verify_reason: str | None = None
    provider: str | None = None
    model: str | None = None


class Agent:
    def __init__(
        self,
        scheduler: Scheduler,
        tools: ToolRegistry,
        memory: Memory,
        step_budget: int = 8,
        cache: Cache | None = None,
        system_prompt: str | None = None,
        on_text: Callable[[str], None] | None = None,
        on_tool: Callable[[str, dict], None] | None = None,
        on_tool_done: Callable[[str, str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        self.scheduler = scheduler
        self.tools = tools
        self.memory = memory
        self.step_budget = step_budget
        self.cache = cache
        self.system_prompt = system_prompt or SYSTEM_PROMPT
        self.on_text = on_text
        self.on_tool = on_tool
        self.on_tool_done = on_tool_done
        self.on_error = on_error

    # ------------------------------------------------------------------ turns

    def _turn(
        self,
        history: list[Message],
        model_by_provider: dict[str, str],
        system_prompt: str,
        force: tuple[Provider, str | None] | None = None,
        with_tools: bool = True,
    ) -> tuple[str, list[ToolCall], Provider, str]:
        """Run one model turn. Returns (text, tool_calls, provider, model)."""
        if force is not None:
            forced_provider, forced_model = force
            candidates = [forced_provider] if forced_provider.configured() else []
        else:
            candidates = self.scheduler.candidates({"tools"} if with_tools else None)
        if not candidates:
            raise ProviderError(
                "no provider available (no keys, all cooling down, or quota exhausted)"
            )

        # An explicit model selection (Session.set_model) pins the turn to the
        # selected provider(s): they are tried first, the rest stay as failover.
        selected = [p for p in candidates if p.name in model_by_provider]
        if selected:
            candidates = selected + [
                p for p in candidates if p.name not in model_by_provider
            ]

        tools = self.tools.schemas() if with_tools else None
        wire = [Message("system", system_prompt), *history]
        last_error: Exception | None = None
        for provider in candidates:
            if force is not None and provider is force[0] and force[1]:
                model = force[1]
            else:
                model = model_by_provider.get(provider.name)
            effective_model = model or provider.cfg.default_model  # type: ignore[attr-defined]
            text_parts: list[str] = []
            calls: list[ToolCall] = []
            try:
                for event in provider.stream_turn(wire, model=model, tools=tools):
                    if isinstance(event, TextDelta):
                        text_parts.append(event.text)
                        if self.on_text:
                            self.on_text(event.text)
                    elif isinstance(event, ToolCallsDone):
                        calls = event.calls
                self.scheduler.report_success(
                    provider,
                    effective_model,
                    provider.last_latency_ms,  # type: ignore[attr-defined]
                    provider.last_ttft_ms,  # type: ignore[attr-defined]
                    provider.last_rate_info,  # type: ignore[attr-defined]
                    provider.last_usage,  # type: ignore[attr-defined]
                )
                return "".join(text_parts), calls, provider, effective_model
            except (RateLimitError, AuthError, ProviderError) as exc:
                self.scheduler.report_failure(provider, effective_model, exc)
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

    # ------------------------------------------------------------- step loop

    def _execute_loop(
        self,
        history: list[Message],
        model_by_provider: dict[str, str],
        system_prompt: str,
        force: tuple[Provider, str | None] | None = None,
    ) -> AgentResult:
        tool_names: list[str] = []
        for step in range(1, self.step_budget + 1):
            text, calls, provider, model = self._turn(
                history, model_by_provider, system_prompt, force=force
            )

            if calls:
                assistant = Message("assistant", text, tool_calls=calls)
                history.append(assistant)
                self.memory.append(assistant)
                for res in self._execute(calls):
                    tool_names.append(res.name)
                    tool_msg = Message(
                        "tool",
                        res.content[:MAX_TOOL_CHARS],
                        tool_call_id=res.id,
                        name=res.name,
                    )
                    history.append(tool_msg)
                    self.memory.append(tool_msg)
                continue

            final = Message("assistant", text)
            history.append(final)
            self.memory.append(final)
            return AgentResult(
                text=text,
                steps=step,
                tool_calls=tool_names,
                provider=provider.name,
                model=model,
            )

        # Budget exhausted: one final turn without tools so we get prose.
        try:
            text, _, provider, model = self._turn(
                history, model_by_provider, system_prompt, force=force, with_tools=False
            )
            note = "\n\n[step budget exhausted — answer may be incomplete]"
            final = Message("assistant", (text or "") + note)
            history.append(final)
            self.memory.append(final)
            return AgentResult(
                text=(text or "") + note,
                steps=self.step_budget,
                tool_calls=tool_names,
                budget_exhausted=True,
                provider=provider.name,
                model=model,
            )
        except ProviderError as exc:
            note = f"\n\n[step budget exhausted; final turn failed: {exc}]"
            final = Message("assistant", note)
            history.append(final)
            self.memory.append(final)
            return AgentResult(
                text=note,
                steps=self.step_budget,
                tool_calls=tool_names,
                budget_exhausted=True,
            )

    # -------------------------------------------------------------------- run

    def run(
        self,
        history: list[Message],
        user_text: str,
        model_by_provider: dict[str, str] | None = None,
        verify: Callable[[str], tuple[bool, str]] | None = None,
        system_prompt: str | None = None,
        use_cache: bool = True,
    ) -> AgentResult:
        model_by_provider = model_by_provider or {}
        effective_prompt = system_prompt or self.system_prompt
        user_msg = Message("user", user_text)
        history.append(user_msg)
        self.memory.append(user_msg)

        is_fresh = sum(1 for m in history if m.role == "user") == 1
        cache_key = exact_key(effective_prompt, history) if self.cache else None

        # 1) cache lookup — a hit costs zero API calls
        if use_cache and self.cache is not None and cache_key is not None:
            hit = self.cache.exact_get(cache_key)
            if hit is None and is_fresh:
                hit = self.cache.semantic_get(user_text)
            if hit is not None:
                assistant = Message("assistant", hit)
                history.append(assistant)
                self.memory.append(assistant)
                return AgentResult(text=hit, steps=0, cached=True)

        # 2) the loop
        result = self._execute_loop(history, model_by_provider, effective_prompt)

        # 3) verification + ONE escalation on failure
        verified: bool | None = None
        reason: str | None = None
        if verify is not None:
            ok, reason = verify(result.text)
            verified = ok
            if not ok:
                esc = self.scheduler.escalation_target(
                    result.provider, result.model, {"tools"}
                )
                if esc is not None:
                    if self.on_error:
                        self.on_error(
                            f"verification failed ({reason}) — escalating once to "
                            f"{esc[0].name}{' · ' + esc[1] if esc[1] else ''}"
                        )
                    esc_provider, esc_model = esc
                    if history and history[-1].role == "assistant":
                        history.pop()
                        self.memory.pop_last()
                    result = self._execute_loop(
                        history,
                        model_by_provider,
                        effective_prompt,
                        force=(esc_provider, esc_model),
                    )
                    result.escalated = True
                    ok2, reason2 = verify(result.text)
                    verified = ok2
                    reason = None if ok2 else reason2
        result.verified = verified
        result.verify_reason = reason

        # 4) cache only trustworthy answers
        if (
            use_cache
            and self.cache is not None
            and cache_key is not None
            and not result.budget_exhausted
            and verified is not False
        ):
            self.cache.exact_put(cache_key, result.text)
            if is_fresh and not result.tool_calls:
                self.cache.semantic_put(user_text, result.text)
        return result
