"""M1 smoke tests — fully offline (no API key needed).

    uv run python eval/smoke_m1.py

Covers: sympy_solver, unit_check, python_exec sandbox (no net / no secrets /
timeout), file_tool (+ traversal guard), memory persistence + sanitize,
and the agent loop end-to-end with a scripted mock provider.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.agent import Agent
from core.config import ProviderConfig
from core.memory import Memory, _sanitize
from core.providers.base import Message, Provider, TextDelta, ToolCall, ToolCallsDone
from core.tools import build_default_registry

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


def expect(name: str, result: str, needle: str, detail: str = "") -> None:
    ok = needle in result
    if not ok:
        print(f"FAIL  {name}  expected {needle!r} in {result!r}  {detail}")
        raise SystemExit(1)
    check(name, True, detail or needle)


# --------------------------------------------------------------- mock provider

class MockProvider(Provider):
    """Scripted provider: first turn requests a sympy solve, second answers."""

    name = "mock"

    def __init__(self, script: list[list]):
        self.script = script
        self.turns = 0
        self.seen_tools: list[list[dict]] = []
        self.cfg = ProviderConfig(
            name="mock",
            enabled=True,
            base_url="http://mock",
            env_key="MOCK_KEY",
            signup_url="",
            default_model="mock-model",
        )
        self.last_rate_info = None
        self.last_latency_ms = 5.0
        self.last_ttft_ms = 2.0
        self.last_usage = {"prompt_tokens": 1, "completion_tokens": 1}

    def configured(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return ["mock-model"]

    def stream_turn(self, messages, model=None, tools=None):
        self.seen_tools.append(tools or [])
        events = self.script[min(self.turns, len(self.script) - 1)]
        self.turns += 1
        yield from events


class MockScheduler:
    def __init__(self, provider):
        self._p = provider
        self.dispatched: list[int] = []

    def candidates(self, required_caps=None):
        return [self._p]

    def pick(self, required_caps=None):
        return self._p

    def can_dispatch(self, provider, estimated_tokens=0, now=None):
        self.dispatched.append(estimated_tokens)
        return True

    def report_success(self, *args, **kwargs):
        pass

    def report_failure(self, *args, **kwargs):
        pass

    def escalation_target(self, *args, **kwargs):
        return None


# ---------------------------------------------------------------------- tests

def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m1_"))
    registry = build_default_registry(tmp)

    # --- sympy_solver -------------------------------------------------------
    out = registry.execute("sympy_solver", {"action": "solve", "equations": ["2*x + 5 = 13"]})
    expect("sympy solve", out, "4")
    out = registry.execute("sympy_solver", {"action": "diff", "expr": "x^3", "var": "x"})
    expect("sympy diff (x^3)", out, "3*x**2")
    out = registry.execute("sympy_solver", {"action": "integrate", "expr": "x^2", "var": "x"})
    expect("sympy integrate", out, "x**3")
    out = registry.execute("sympy_solver", {"action": "solve", "equations": ["x*y = 6", "x + y = 5"]})
    expect("sympy system solve", out, "2")
    out = registry.execute("sympy_solver", {"action": "nonsense"})
    expect("sympy bad action", out, "ERROR: unknown action")

    # --- unit_check ---------------------------------------------------------
    out = registry.execute("unit_check", {"action": "convert", "value": 120, "unit": "V", "to_unit": "mV"})
    expect("unit convert V->mV", out, "120000")
    out = registry.execute("unit_check", {"action": "convert", "value": "120", "unit": "A*ohm", "to_unit": "V"})
    expect("unit convert str+unit", out, "120 volt")
    out = registry.execute("unit_check", {"action": "check", "expression": "10 ohm * 2 A"})
    expect("unit check Ohm*A", out, "voltage")
    out = registry.execute("unit_check", {"action": "verify", "expression": "10 ohm * 2 A", "expected_dimensions": "V"})
    expect("unit verify match", out, "OK")
    out = registry.execute("unit_check", {"action": "verify", "expression": "10 ohm * 2 A", "expected_dimensions": "A"})
    expect("unit verify mismatch", out, "MISMATCH")
    out = registry.execute("unit_check", {"action": "verify", "expression": "2 m/s^2 * 3 s", "expected_dimensions": "[length] / [time]"})
    expect("unit verify dim-style", out, "OK")
    out = registry.execute("unit_check", {"action": "check", "expression": "2 V + 3 A"})
    expect("unit dimension error", out, "UNIT ERROR")

    # --- file_tool ----------------------------------------------------------
    out = registry.execute("file_tool", {"action": "write", "path": "notes/sol.txt", "content": "V = I*R"})
    expect("file write", out, "wrote")
    out = registry.execute("file_tool", {"action": "read", "path": "notes/sol.txt"})
    expect("file read", out, "V = I*R")
    out = registry.execute("file_tool", {"action": "list", "path": "."})
    expect("file list", out, "notes")
    out = registry.execute("file_tool", {"action": "read", "path": "../../secrets.txt"})
    expect("file traversal blocked", out, "escapes the workspace")
    out = registry.execute("file_tool", {"action": "read", "path": "nope.txt"})
    expect("file missing", out, "ERROR: not found")

    # --- python_exec sandbox ------------------------------------------------
    out = registry.execute("python_exec", {"code": "print(6*7)"})
    expect("exec basic", out, "42")
    out = registry.execute(
        "python_exec",
        {"code": "import socket\ntry:\n    socket.socket()\n    print('NET-OPEN')\nexcept OSError as e:\n    print('NET-BLOCKED')"},
    )
    expect("exec network blocked", out, "NET-BLOCKED")
    out = registry.execute(
        "python_exec",
        {"code": "import os\nprint('SECRET' if os.environ.get('OPENROUTER_API_KEY') else 'NO-KEY')"},
    )
    expect("exec no secrets", out, "NO-KEY")
    out = registry.execute(
        "python_exec",
        {"code": "import time\ntime.sleep(30)", "timeout": 2},
    )
    expect("exec timeout", out, "TIMEOUT")
    out = registry.execute("python_exec", {"code": "raise ValueError('boom')"})
    expect("exec traceback", out, "ValueError")

    # --- memory -------------------------------------------------------------
    db = tmp / "mem.db"
    mem = Memory(db, session="t")
    mem.append(Message("user", "hello"))
    mem.append(Message("assistant", "hi"))
    recent = mem.recent(16)
    check("memory roundtrip", [m.content for m in recent] == ["hello", "hi"])

    # partial tool turn sanitization
    msgs = [
        Message("user", "q"),
        Message("assistant", "", tool_calls=[ToolCall("c1", "sympy_solver", {})]),
        Message("tool", "result", tool_call_id="c1", name="sympy_solver"),
        Message("assistant", "", tool_calls=[ToolCall("c2", "python_exec", {})]),  # unanswered
    ]
    cleaned = _sanitize(list(msgs))
    check("sanitize drops unanswered tail", cleaned[-1].role == "tool")
    # orphan leading tool
    cleaned = _sanitize([Message("tool", "orphan", tool_call_id="x", name="t"), Message("user", "q")])
    check("sanitize drops orphan head", cleaned[0].role == "user")
    # incomplete results (parent asked 2, only 1 arrived)
    msgs = [
        Message("user", "q"),
        Message("assistant", "", tool_calls=[ToolCall("c1", "a", {}), ToolCall("c2", "b", {})]),
        Message("tool", "r1", tool_call_id="c1", name="a"),
    ]
    cleaned = _sanitize(list(msgs))
    check("sanitize drops incomplete tool group", cleaned[-1].role == "user")
    mem.clear()
    check("memory clear", mem.recent(16) == [])
    mem.close()

    # --- agent loop (mock provider) ----------------------------------------
    script = [
        [ToolCallsDone([ToolCall("c1", "sympy_solver", {"action": "solve", "equations": ["2*x+5=13"]})])],
        [TextDelta("The answer is x = 4.")],
    ]
    mock = MockProvider(script)
    agent = Agent(
        scheduler=MockScheduler(mock),
        tools=registry,
        memory=Memory(tmp / "agent.db", session="a"),
        step_budget=8,
    )
    history: list[Message] = []
    result = agent.run(history, "solve 2x+5=13")
    check("agent final text", result.text == "The answer is x = 4.")
    check("agent used tools", result.tool_calls == ["sympy_solver"])
    check("agent steps", result.steps == 2, f"steps={result.steps}")
    roles = [m.role for m in history]
    check(
        "agent history wire-valid",
        roles == ["user", "assistant", "tool", "assistant"],
        str(roles),
    )
    check(
        "agent passed tool schemas to model",
        len(mock.seen_tools[0]) == len(registry.names()),
        f"{len(mock.seen_tools[0])} schemas",
    )

    # budget exhaustion path
    mock2 = MockProvider([[ToolCallsDone([ToolCall("c1", "sympy_solver", {"action": "simplify", "expr": "x"})])]])
    agent2 = Agent(
        scheduler=MockScheduler(mock2),
        tools=registry,
        memory=Memory(tmp / "agent2.db", session="b"),
        step_budget=2,
    )
    result2 = agent2.run([], "loop forever")
    check("budget exhausted flagged", result2.budget_exhausted is True)
    check("budget exhausted note", "step budget exhausted" in result2.text)

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nALL {PASS} CHECKS PASSED")


if __name__ == "__main__":
    main()
