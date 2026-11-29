"""Token budgeting — keep every wire request inside the provider's input cap.

Why this exists
---------------
Free-tier providers cap *input* tokens per minute (Groq's org limit for
qwen3.8-27b is 7000 ITPM) and reject a single oversized request outright with
HTTP 413 — "Request too large ... Requested 11768, please reduce your message
size". Two things in this codebase make requests balloon:

1. The agent loop re-sends the whole conversation on every step, and each step
   can add up to `MAX_TOOL_CHARS` (4000) characters of tool output (~1000
   tokens) plus the assistant's tool-call arguments — and a tool call such as
   `doc_tool(action="generate")` carries an entire document in `content`, which
   can be 200k characters.
2. The tool schemas themselves are ~1100 tokens, and the session history is
   unbounded until now.

Estimating
----------
There is no tokenizer available offline, so size is estimated as chars/4 —
conservative for English prose and JSON, and deliberately biased *high* so we
trim before the provider rejects us rather than after.

Trimming rules
--------------
- History is grouped into atomic turns so an assistant `tool_calls` message and
  its `tool` responses are never separated: dropping half of a pair produces a
  request the API rejects as wire-invalid (OpenAI) or as an orphaned
  functionResponse (Gemini).
- The most recent group (the turn we are answering) is always kept.
- If even the retained groups exceed the budget, tool payloads are shrunk from
  the oldest tool message inward, never below `TOOL_FLOOR_CHARS`.
"""

from __future__ import annotations

import json

from .providers.base import Message, ToolCall

CHARS_PER_TOKEN = 4
TOOL_FLOOR_CHARS = 240

__all__ = [
    "CHARS_PER_TOKEN",
    "TOOL_FLOOR_CHARS",
    "estimate_tokens",
    "message_tokens",
    "group_turns",
    "trim_to_budget",
    "shrink_call",
    "keep_last_messages",
]


def estimate_tokens(text: str | None) -> int:
    """Cheap upper-bound-ish token count for a string (chars/4)."""
    if not text:
        return 0
    return max(1, (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)


def message_tokens(m: Message) -> int:
    n = estimate_tokens(m.content)
    for tc in m.tool_calls or []:
        n += estimate_tokens(tc.name)
        n += estimate_tokens(json.dumps(tc.arguments, default=str, ensure_ascii=False))
        n += estimate_tokens(tc.thought_signature)
    if m.tool_call_id:
        n += 2
    return n


def group_turns(messages: list[Message]) -> list[list[Message]]:
    """Split history into atomic groups.

    An assistant message carrying `tool_calls` forms one group together with
    the `tool` messages that answer it, so trimming can never orphan a result.
    Every other message is its own group.
    """
    groups: list[list[Message]] = []
    i = 0
    while i < len(messages):
        m = messages[i]
        if m.role == "assistant" and m.tool_calls:
            block = [m]
            j = i + 1
            while j < len(messages) and messages[j].role == "tool":
                block.append(messages[j])
                j += 1
            groups.append(block)
            i = j
        else:
            groups.append([m])
            i += 1
    return groups


def trim_to_budget(
    messages: list[Message], budget_tokens: int
) -> list[Message]:
    """Drop the oldest whole turns until the payload fits `budget_tokens`.

    The final group (the current request) is always kept, then tool payloads
    are shrunk oldest-first if the remainder still overflows. With a non-positive
    budget the input is returned unchanged (caller decided there is no cap).
    """
    if budget_tokens <= 0 or not messages:
        return messages

    # The system prompt is never droppable — trimming history must not also
    # strip the instructions that make the model behave.
    head = 0
    while head < len(messages) and messages[head].role == "system":
        head += 1
    system_msgs, rest = messages[:head], messages[head:]
    if not rest:
        return messages
    base = sum(message_tokens(m) for m in system_msgs)
    if base > budget_tokens:
        # Even the instructions don't fit: keep them, let the caller's 413
        # retry halve the budget rather than silently losing the persona.
        return system_msgs + rest[-1:]

    groups = group_turns(rest)
    selected: list[list[Message]] = [groups[-1]]
    used = base + sum(message_tokens(m) for m in selected[0])
    for g in reversed(groups[:-1]):
        gt = sum(message_tokens(m) for m in g)
        if used + gt > budget_tokens:
            break
        selected.insert(0, g)
        used += gt

    out = system_msgs + [m for g in selected for m in g]
    if used > budget_tokens:
        out = _shrink_tool_payloads(out, used - budget_tokens)
    return out


def _shrink_tool_payloads(messages: list[Message], excess_tokens: int) -> list[Message]:
    """Cut tool result content, oldest first, until `excess_tokens` are freed."""
    if excess_tokens <= 0:
        return messages
    out = list(messages)
    for idx, m in enumerate(out):
        if excess_tokens <= 0:
            break
        if m.role != "tool" or not m.content:
            continue
        keep = len(m.content) - excess_tokens * CHARS_PER_TOKEN
        if keep < TOOL_FLOOR_CHARS:
            keep = TOOL_FLOOR_CHARS
        if keep >= len(m.content):
            continue
        saved = estimate_tokens(m.content) - estimate_tokens(m.content[:keep])
        out[idx] = Message(
            role=m.role,
            content=m.content[:keep] + "\n…[older output trimmed to fit token budget]",
            tool_call_id=m.tool_call_id,
            name=m.name,
        )
        excess_tokens -= saved
    return out


def shrink_call(tc: ToolCall, max_value_chars: int = 1500) -> ToolCall:
    """Truncate oversized string arguments for the *stored* history copy.

    `doc_tool(action="generate")` and `file_tool(action="write")` carry the
    entire document inside their arguments. The tool has already written it to
    disk, so replaying those megabytes back to the model on every subsequent
    step buys nothing but 413s. The model can read the file back if it needs it.
    """
    if not tc.arguments:
        return tc
    trimmed: dict = {}
    changed = False
    for key, value in tc.arguments.items():
        if isinstance(value, str) and len(value) > max_value_chars:
            hidden = len(value) - max_value_chars
            trimmed[key] = (
                value[:max_value_chars]
                + f"\n…[truncated {hidden} chars — already saved to the workspace]"
            )
            changed = True
        else:
            trimmed[key] = value
    if not changed:
        return tc
    return ToolCall(
        id=tc.id,
        name=tc.name,
        arguments=trimmed,
        thought_signature=tc.thought_signature,
    )


def keep_last_messages(messages: list[Message], limit: int) -> list[Message]:
    """Bound history to the newest `limit` messages, then re-sanitize.

    Mirrors what a restart does (`Memory.recent(history_window)`), so the
    context a user sees live is the context that survives a reload instead of
    growing without bound for the length of the session.
    """
    if limit <= 0 or len(messages) <= limit:
        return messages
    from .memory import _sanitize

    return _sanitize(messages[-limit:])
