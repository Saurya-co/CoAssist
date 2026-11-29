"""M2 smoke tests — fully offline (no API key needed).

    uv run python eval/smoke_m2.py

Covers: quota ledger counters/windows/cooldowns/rate-state, scheduler ranking
(latency -> quota health -> tier) + capability/quota filters, hashing embedder
stability + calibration, exact/semantic cache, agent cache integration (zero
API calls on hit), failover with cooldown, escalation-once, budget exhaustion.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.agent import Agent
from core.cache import Cache, HashingEmbedder, cosine
from core.config import CacheCfg, ProviderConfig, SchedulerCfg
from core.memory import Memory
from core.providers.base import (
    AuthError,
    Provider,
    RateInfo,
    RateLimitError,
    TextDelta,
    ToolCall,
    ToolCallsDone,
)
from core.quota import QuotaLedger
from core.scheduler import Scheduler
from core.tools import build_default_registry

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


def approx(a: float, b: float, eps: float = 1e-6) -> bool:
    return abs(a - b) <= eps


# ------------------------------------------------------------------ fakes

class FakeProvider(Provider):
    def __init__(
        self,
        name: str,
        text: str = "ok",
        model: str = "model-a",
        exc: Exception | None = None,
        tier: int = 1,
        caps: tuple[str, ...] = ("tools",),
        escalation_model: str | None = None,
        rpm: int = 60,
        daily: int = 1000,
        tool_calls: list[ToolCall] | None = None,
    ):
        self.name = name
        self.text = text
        self.exc = exc
        self.call_count = 0
        self.models_called: list[str | None] = []
        self.tool_calls = tool_calls or []
        self.cfg = ProviderConfig(
            name=name,
            enabled=True,
            base_url="http://fake",
            env_key=f"{name.upper()}_KEY",
            signup_url="",
            default_model=model,
            models=[model],
            quota={"requests_per_minute": rpm, "requests_per_day": daily},
            tier=tier,
            capabilities=list(caps),
            escalation_model=escalation_model,
        )
        self.last_rate_info = RateInfo(limit_requests=60, remaining_requests=55)

    def configured(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.cfg.default_model]

    def stream_turn(self, messages, model=None, tools=None):
        self.call_count += 1
        self.models_called.append(model)
        if self.exc:
            raise self.exc
        self.last_latency_ms = 10.0
        self.last_ttft_ms = 5.0
        self.last_usage = {"prompt_tokens": 12, "completion_tokens": 3}
        yield TextDelta(self.text)
        if self.tool_calls:
            yield ToolCallsDone(list(self.tool_calls))


class RecordingScheduler:
    """Minimal scheduler double that records reporting calls."""

    def __init__(self, providers: list[FakeProvider], escalation=None):
        self.providers = providers
        self.escalation = escalation
        self.successes: list[dict] = []
        self.failures: list[dict] = []

    def candidates(self, required_caps=None):
        return list(self.providers)

    def pick(self, required_caps=None):
        return self.providers[0] if self.providers else None

    def can_dispatch(self, provider, estimated_tokens=0, now=None):
        return True

    def report_success(self, provider, model, latency_ms, ttft_ms, rate_info, usage=None, now=None):
        self.successes.append(
            {"provider": provider.name, "model": model, "ttft": ttft_ms, "usage": usage}
        )

    def report_failure(self, provider, model, exc, now=None):
        self.failures.append({"provider": provider.name, "error": type(exc).__name__})

    def escalation_target(self, current_name, current_model, required_caps=None):
        return self.escalation


# ------------------------------------------------------------------- main

def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m2_"))
    now0 = time.time()

    # ---------------- quota ledger: counters ----------------
    ledger = QuotaLedger(tmp / "ledger.db")
    t = 1_000_000.0
    ledger.record("a", "m", "ok", ttft_ms=50, latency_ms=100, now=t)
    ledger.record("a", "m", "ok", ttft_ms=150, latency_ms=300, now=t + 10)
    check("rpm counts window", ledger.rpm("a", now=t + 20) == 2)
    check("rpm expires", ledger.rpm("a", now=t + 65) == 1)
    check("daily counts", ledger.daily("a", now=t + 100) == 2)
    check("daily expires", ledger.daily("a", now=t + 86420) == 0)
    check("avg ttft", approx(ledger.avg_ttft("a", 20, now=t + 20), 100.0))

    # ---------------- rate state (self-correction from headers) ----------------
    ledger.update_rate_state("a", RateInfo(limit_requests=100, remaining_requests=40), now=t)
    check("header remaining", ledger.rate_remaining("a", now=t) == 40)
    check("header fraction", approx(ledger.rate_fraction("a", now=t), 0.4))
    ledger.update_rate_state(
        "a", RateInfo(limit_requests=100, remaining_requests=0, retry_after=30), now=t
    )
    check("zero remaining blocks", ledger.has_quota("a", 20, 50, now=t + 5) is False)
    check("zero remaining expires", ledger.has_quota("a", 20, 50, now=t + 31) is True)

    # ---------------- cooldowns ----------------
    ledger.set_cooldown("a", 30, "test", now=t)
    check("cooling", ledger.is_cooling("a", now=t + 10))
    check("cooldown remaining", approx(ledger.cooldown_remaining("a", now=t + 10), 20))
    check("cooldown expires", not ledger.is_cooling("a", now=t + 31))

    cfg = SchedulerCfg()
    ledger2 = QuotaLedger(tmp / "ledger2.db")
    ledger2.report_failure("p", RateLimitError("x", retry_after=7), cfg, now=t)
    check("429 cooldown from retry-after", approx(ledger2.cooldown_remaining("p", now=t), 7))
    ledger2.report_failure("p", AuthError("bad key"), cfg, now=t)
    check("auth cooldown", approx(ledger2.cooldown_remaining("p", now=t), cfg.cooldown_auth))

    # ---------------- embedder ----------------
    e1, e2 = HashingEmbedder(), HashingEmbedder()
    check("embedder stable across instances", e1.embed("What is Ohm's law?") == e2.embed("What is Ohm's law?"))
    sim_paraphrase = cosine(e1.embed("What is Ohm's law?"), e1.embed("State Ohm's law."))
    sim_other = cosine(e1.embed("What is Ohm's law?"), e1.embed("What is Kirchhoff's voltage law?"))
    sim_unrelated = cosine(e1.embed("What is Ohm's law?"), e1.embed("How do I bake sourdough bread?"))
    check("paraphrase above threshold", sim_paraphrase >= 0.75, f"{sim_paraphrase:.3f}")
    check("adjacent topic below threshold", sim_other < 0.75, f"{sim_other:.3f}")
    check("unrelated near zero", sim_unrelated < 0.3, f"{sim_unrelated:.3f}")
    sim_cap_ind = cosine(
        e1.embed("What is the impedance of a capacitor at 50 Hz?"),
        e1.embed("What is the impedance of an inductor at 50 Hz?"),
    )
    check("capacitor vs inductor blocked", sim_cap_ind < 0.75, f"{sim_cap_ind:.3f}")

    # ---------------- exact cache ----------------
    cache = Cache(tmp / "cache.db", CacheCfg())
    cache.exact_put("k1", "answer one")
    check("exact hit", cache.exact_get("k1") == "answer one")
    check("exact miss", cache.exact_get("k2") is None)
    check("exact hits counted", cache.session_hits == 1)

    # ---------------- semantic cache ----------------
    cache.semantic_put("What is Ohm's law?", "V = IR")
    check("semantic hit (paraphrase)", cache.semantic_get("State Ohm's law") == "V = IR")
    check("semantic miss (other topic)", cache.semantic_get("Design a low-pass filter") is None)

    # embedder change invalidates vectors
    class OtherEmbedder:
        name = "other-v1"
        dim = 4

        def embed(self, text):
            return [1.0, 0.0, 0.0, 0.0]

    cache.close()
    cache2 = Cache(tmp / "cache.db", CacheCfg(), embedder=OtherEmbedder())
    check("embedder change clears semantic", cache2.stats()["semantic_entries"] == 0)
    cache2.close()

    # ---------------- scheduler ranking ----------------
    fast = FakeProvider("fast", tier=1)
    slow = FakeProvider("slow", tier=2)
    nocap = FakeProvider("nocap", caps=("text",))
    ledger3 = QuotaLedger(tmp / "ledger3.db")
    now = time.time()
    for _ in range(3):
        ledger3.record("fast", "m", "ok", ttft_ms=100, now=now)
        ledger3.record("slow", "m", "ok", ttft_ms=500, now=now)
    sched = Scheduler(
        {"fast": fast, "slow": slow, "nocap": nocap},
        ["slow", "fast", "nocap"],
        ledger3,
        SchedulerCfg(),
        provider_cfgs={"fast": fast.cfg, "slow": slow.cfg, "nocap": nocap.cfg},
    )
    order = [p.name for p in sched.candidates({"tools"})]
    check("ranked by latency over config order", order == ["fast", "slow"], str(order))
    check("capability filter", "nocap" not in order)
    check("pick returns best", sched.pick({"tools"}).name == "fast")

    disabled = FakeProvider("disabled")
    disabled.cfg.enabled = False
    sched_dis = Scheduler(
        {"disabled": disabled},
        ["disabled"],
        QuotaLedger(tmp / "ledger_dis.db"),
        SchedulerCfg(),
        {"disabled": disabled.cfg},
    )
    check("disabled provider excluded", sched_dis.candidates() == [])

    ledger3.set_cooldown("fast", 60)
    check(
        "cooldown excludes provider",
        [p.name for p in sched.candidates()] == ["slow", "nocap"],
    )

    tiny = FakeProvider("tiny", rpm=1)
    ledger4 = QuotaLedger(tmp / "ledger4.db")
    now = time.time()
    ledger4.record("tiny", "m", "ok", ttft_ms=100, now=now)
    sched2 = Scheduler({"tiny": tiny}, ["tiny"], ledger4, SchedulerCfg(), {"tiny": tiny.cfg})
    check("rpm margin blocks provider", sched2.candidates() == [])

    # ---------------- escalation target rules ----------------
    esc_prov = FakeProvider("esc", tier=2)
    a = FakeProvider("a", tier=1, escalation_model="strong-model")
    sched3 = Scheduler(
        {"a": a, "esc": esc_prov},
        ["a", "esc"],
        QuotaLedger(tmp / "ledger5.db"),
        SchedulerCfg(),
        {"a": a.cfg, "esc": esc_prov.cfg},
    )
    target = sched3.escalation_target("a", "model-a")
    check(
        "escalation uses same-provider strong model",
        target is not None and target[0].name == "a" and target[1] == "strong-model",
    )
    no_esc = FakeProvider("noesc", tier=1)
    sched4 = Scheduler(
        {"noesc": no_esc, "esc": esc_prov},
        ["noesc", "esc"],
        QuotaLedger(tmp / "ledger6.db"),
        SchedulerCfg(),
        {"noesc": no_esc.cfg, "esc": esc_prov.cfg},
    )
    target = sched4.escalation_target("noesc", "model-a")
    check(
        "escalation falls back to higher-tier provider",
        target is not None and target[0].name == "esc" and target[1] is None,
    )

    # ---------------- agent: reporting ----------------
    registry = build_default_registry(tmp)
    good = FakeProvider("good", text="The answer is 4")
    rec = RecordingScheduler([good])
    agent = Agent(
        scheduler=rec,
        tools=registry,
        memory=Memory(tmp / "agent1.db", session="s"),
        step_budget=4,
    )
    result = agent.run([], "what is 2+2")
    check("agent reports success", len(rec.successes) == 1)
    check("agent reports ttft", rec.successes[0]["ttft"] == 5.0)
    check("agent reports usage", rec.successes[0]["usage"]["prompt_tokens"] == 12)
    check("agent result provider", result.provider == "good")

    # ---------------- agent: failover with cooldown (real scheduler) ----------------
    bad = FakeProvider("bad", exc=RateLimitError("429", retry_after=60))
    good2 = FakeProvider("good2", text="failover answer")
    ledger7 = QuotaLedger(tmp / "ledger7.db")
    sched7 = Scheduler(
        {"bad": bad, "good2": good2},
        ["bad", "good2"],
        ledger7,
        SchedulerCfg(),
        {"bad": bad.cfg, "good2": good2.cfg},
    )
    agent2 = Agent(
        scheduler=sched7,
        tools=registry,
        memory=Memory(tmp / "agent2.db", session="s"),
        step_budget=4,
    )
    result = agent2.run([], "hello")
    check("failover answer", result.text == "failover answer")
    check("failed provider cooled down", sched7.ledger.cooldown_remaining("bad") > 0)
    check("next candidates exclude cooled", [p.name for p in sched7.candidates()] == ["good2"])
    check("header state recorded on success", ledger7.rate_remaining("good2") == 55)

    # ---------------- agent: cache integration (0 API calls on hit) ----------------
    cache3 = Cache(tmp / "cache3.db", CacheCfg())
    answerer = FakeProvider("answerer", text="Ohm's law: V = I * R")
    rec2 = RecordingScheduler([answerer])
    agent3 = Agent(
        scheduler=rec2,
        tools=registry,
        memory=Memory(tmp / "agent3.db", session="s"),
        step_budget=4,
        cache=cache3,
    )
    r1 = agent3.run([], "What is Ohm's law?")
    check("first run hits provider", r1.cached is False and answerer.call_count == 1)
    r2 = agent3.run([], "What is Ohm's law?")
    check("exact cache: zero calls", r2.cached is True and answerer.call_count == 1)
    check("cached text matches", r2.text == r1.text)
    r3 = agent3.run([], "State Ohm's law")
    check("semantic cache: zero calls", r3.cached is True and answerer.call_count == 1)

    # multi-turn never uses semantic cache
    h4 = []
    agent3.run(h4, "What is Ohm's law?")
    calls_before = answerer.call_count
    agent3.run(h4, "State Ohm's law")  # second user message -> fresh=False
    check("multi-turn bypasses semantic cache", answerer.call_count == calls_before + 1)

    # ---------------- agent: escalation exactly once ----------------
    weak = FakeProvider("weak", text="wrong answer")
    strong = FakeProvider("strong", text="correct answer")
    rec3 = RecordingScheduler([weak], escalation=(strong, "strong-model"))
    agent4 = Agent(
        scheduler=rec3,
        tools=registry,
        memory=Memory(tmp / "agent4.db", session="s"),
        step_budget=4,
    )
    verify_calls = []

    def verifier(text):
        verify_calls.append(text)
        return (False, "still wrong")

    h5 = []
    res = agent4.run(h5, "solve it", verify=verifier)
    check("escalation ran once", weak.call_count == 1 and strong.call_count == 1)
    check("escalation used strong model", strong.models_called == ["strong-model"])
    check("escalation flag", res.escalated is True)
    check("verified false after escalation", res.verified is False)
    check("verify called twice (initial + escalated)", len(verify_calls) == 2)
    check("weak answer removed from history", [m.content for m in h5] == ["solve it", "correct answer"])

    # ---------------- agent: budget exhaustion is not cached ----------------
    cache4 = Cache(tmp / "cache4.db", CacheCfg())
    looper = FakeProvider(
        "looper",
        text="",
        tool_calls=[ToolCall("c1", "sympy_solver", {"action": "simplify", "expr": "x"})],
    )
    rec4 = RecordingScheduler([looper])
    agent5 = Agent(
        scheduler=rec4,
        tools=registry,
        memory=Memory(tmp / "agent5.db", session="s"),
        step_budget=2,
        cache=cache4,
    )
    res = agent5.run([], "loop")
    check("budget exhausted", res.budget_exhausted is True)
    check("exhausted answer not cached", cache4.stats()["exact_entries"] == 0)

    # ---------------- session stats ----------------
    stats = ledger7.session_stats(0)
    check("session stats record ok", stats["good2"]["ok"] == 1)
    check("session stats record failure", stats["bad"]["failed"] == 1)

    for obj in (ledger, ledger2, ledger3, ledger4, ledger7, cache, cache3, cache4):
        obj.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nALL {PASS} CHECKS PASSED")


if __name__ == "__main__":
    main()
