"""M3 smoke tests — fully offline (no API key, no model download).

    uv run python eval/smoke_m3.py

Uses the pure-Python hashing embedder so tests never touch torch/HF. Covers:
PDF extraction + scanned detection, chunking/hyphenation/headers, section
metadata, ingestion dedup/force, FTS5 + vector + hybrid retrieval, sqlite-vec
vs brute-force, model-change guard + reindex, citations (extract/verify),
rag_search tool, system-prompt delivery, agent tool loop with citation
verification, and escalation ONCE on a bad citation.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf

from core.agent import Agent
from core.cache import exact_key
from core.config import ProviderConfig, StudyCfg, load_config
from core.memory import Memory
from core.providers.base import (
    Provider,
    TextDelta,
    ToolCall,
    ToolCallsDone,
)
from core.tools import build_default_registry
from study.citations import extract_citations, verify_citations
from study.chunking import chunk_pages, clean_text
from study.embeddings import HashingStudyEmbedder, StudyError
from study.ingest import extract_pdf, ingest_pdf
from study.rag import RAGService, make_rag_tool
from study.prompts import system_prompt_for
from study.service import StudyService
from study.store import StudyStore

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


# --------------------------------------------------------------- fixtures

PAGES = [
    """Chapter 1 Circuit Variables

1.1 Electric Charge and Current

Electric current is the rate of flow of electric charge past a point. The
ampere is one coulomb per second. Charge is conserved at every node.""",
    """1.2 Ohm's Law

Ohm's law states that the voltage across a resistor is directly proportional
to the current through it: v = iR. Resistance is measured in ohms. The power
absorbed by a resistor is p = i^2 R.""",
    """1.3 Kirchhoff's Laws

Kirchhoff's current law (KCL) states that the algebraic sum of currents at a
node is zero. Kirchhoff's voltage law (KVL) states that the algebraic sum of
voltages around a closed loop is zero.""",
    """2.1 Thevenin's Theorem

Any linear two-terminal circuit can be replaced by a voltage source Vth in
series with a resistance Rth. Thevenin resistance is found by turning off all
independent sources and looking into the terminals.""",
    """3.1 Capacitors

A capacitor stores energy in an electric field. The charge is q = Cv and the
current is i = C dv/dt. The stored energy is w = 1/2 C v^2.""",
    """3.2 Inductors

An inductor stores energy in a magnetic field. The voltage is v = L di/dt and
the stored energy is w = 1/2 L i^2.""",
]


def make_pdf(path: Path, pages: list[str], title: str = "Fundamentals of Electric Circuits") -> Path:
    doc = pymupdf.open()
    for body in pages:
        page = doc.new_page()
        page.insert_textbox(
            pymupdf.Rect(50, 50, 545, 790), body, fontsize=11, lineheight=1.4
        )
    doc.set_metadata({"title": title})
    doc.save(path)
    doc.close()
    return path


class HashEmbedder64:
    name = "hashing-64"
    dim = 64

    def __init__(self):
        from core.cache import HashingEmbedder

        self._inner = HashingEmbedder(dim=64)

    def embed(self, texts, progress=None):
        return [self._inner.embed(t) for t in texts]


class MockProvider(Provider):
    def __init__(self, name: str, script: list[list], model: str = "mock-model"):
        self.name = name
        self.script = script
        self.model = model
        self.calls = 0
        self.seen: list[list] = []
        self.cfg = ProviderConfig(
            name=name,
            enabled=True,
            base_url="http://mock",
            env_key="MOCK_KEY",
            signup_url="",
            default_model=model,
        )
        self.last_rate_info = None
        self.last_latency_ms = 1.0
        self.last_ttft_ms = 0.5
        self.last_usage = {"prompt_tokens": 1, "completion_tokens": 1}

    def configured(self) -> bool:
        return True

    def list_models(self):
        return [self.model]

    def stream_turn(self, messages, model=None, tools=None):
        self.seen.append(list(messages))
        index = min(self.calls, len(self.script) - 1)
        self.calls += 1
        yield from self.script[index]


class RecordingScheduler:
    def __init__(self, providers, escalation=None):
        self.providers = providers
        self.escalation = escalation
        self.failures = []
        self.successes = []

    def candidates(self, required_caps=None):
        return list(self.providers)

    def pick(self, required_caps=None):
        return self.providers[0] if self.providers else None

    def can_dispatch(self, provider, estimated_tokens=0, now=None):
        return True

    def report_success(self, *args, **kwargs):
        self.successes.append(args)

    def report_failure(self, provider, model, exc, now=None):
        self.failures.append(exc)

    def escalation_target(self, current_name, current_model, required_caps=None):
        return self.escalation


class FakeSvc:
    """Minimal StudyService stand-in for the rag tool tests."""

    def __init__(self, store, rag, top_k=3):
        self.store = store
        self._rag = rag
        self.cfg = StudyCfg(top_k=top_k)

    def rag(self):
        return self._rag


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m3_"))
    pdf_path = make_pdf(tmp / "circuits.pdf", PAGES)
    emb = HashingStudyEmbedder()

    try:
        # ---------------- config ----------------
        cfg = load_config().study_cfg
        check("study config loads", cfg.top_k == 4 and "MiniLM" in cfg.embedding_model)

        # ---------------- text cleanup / chunking ----------------
        check(
            "hyphenation repaired",
            clean_text("conduc-\ntor carries current") == "conductor carries current",
        )
        long_page = "\n\n".join(
            f"Paragraph {i} analyses resistor networks and node equations in detail."
            for i in range(40)
        )
        parts = chunk_pages([long_page], chunk_size=300, overlap=50)
        check("paragraph chunking splits", len(parts) >= 4, str(len(parts)))
        check("chunks respect size budget", all(len(c.text) <= 480 for c in parts))
        check("all chunks have page 1", all(c.page == 1 for c in parts))
        header_pages = [f"RUNNING HEADER\nBody text for page {i}.\n{i}" for i in range(1, 7)]
        hchunks = chunk_pages(header_pages, chunk_size=500, overlap=50)
        check(
            "repeated headers/footers removed",
            all("RUNNING HEADER" not in c.text for c in hchunks),
            str([c.text for c in hchunks][:2]),
        )

        # ---------------- PDF extraction ----------------
        pages, title, page_count = extract_pdf(pdf_path, 40)
        check("pdf pages extracted", len(pages) == len(PAGES) and page_count == len(PAGES))
        check("pdf metadata title", title == "Fundamentals of Electric Circuits")
        check("pdf text non-empty", all(len(p.strip()) > 40 for p in pages))

        scanned = tmp / "scanned.pdf"
        doc = pymupdf.open()
        doc.new_page()
        doc.save(scanned)
        doc.close()
        try:
            extract_pdf(scanned, 40)
            check("scanned pdf rejected", False)
        except StudyError as exc:
            check("scanned pdf rejected", "scanned" in str(exc).lower())

        # ---------------- ingestion ----------------
        db = tmp / "study.db"
        store = StudyStore(db)
        summary = ingest_pdf(pdf_path, store, emb, cfg)
        check("ingest added", summary["skipped"] is False and summary["chunks"] > 0)
        check("ingest title", summary["title"] == "Fundamentals of Electric Circuits")
        check("store document count", store.stats()["documents"] == 1)
        check("store chunks match", store.stats()["chunks"] == summary["chunks"])
        check("sqlite-vec enabled", store.stats()["vec"] is True)
        check("fts5 enabled", store.stats()["fts"] is True)
        first_doc_id = summary["doc_id"]

        dup = ingest_pdf(pdf_path, store, emb, cfg)
        check("duplicate skipped", dup["skipped"] is True and dup["doc_id"] == first_doc_id)

        forced = ingest_pdf(pdf_path, store, emb, cfg, force=True)
        check(
            "force re-ingest replaces row",
            forced["skipped"] is False
            and forced["doc_id"] != first_doc_id
            and store.stats()["documents"] == 1,
        )
        check("force chunk count stable", forced["chunks"] == summary["chunks"])

        rows = store._conn.execute(
            "SELECT page, section, text FROM chunks WHERE doc_id=?", (forced["doc_id"],)
        ).fetchall()
        kvl_pages = [r["page"] for r in rows if "KVL" in r["text"]]
        check("KVL page metadata", kvl_pages == [3], str(kvl_pages))
        thev = [r for r in rows if "Thevenin" in r["text"]]
        check(
            "section metadata tracks heading",
            bool(thev) and "Thevenin" in thev[0]["section"],
            thev[0]["section"] if thev else "",
        )

        # ---------------- lexical / vector / hybrid ----------------
        lex = store.lexical_search("KVL", 5)
        top_lex_row = store._conn.execute(
            "SELECT page FROM chunks WHERE id=?", (lex[0][0],)
        ).fetchone()
        check("FTS finds KVL first", top_lex_row["page"] == 3, str(lex[:2]))

        qvec = emb.embed(["Kirchhoff voltage law closed loop"])[0]
        vec = store.vector_search(qvec, 5)
        vec_page = store._conn.execute(
            "SELECT page FROM chunks WHERE id=?", (vec[0][0],)
        ).fetchone()["page"] if vec else None
        check("vector search finds KVL page", vec_page == 3, f"p.{vec_page}")

        q = "KVL Kirchhoff voltage law closed loop"
        hybrid = store.hybrid(q, emb.embed([q])[0], 3, 12)
        check("hybrid search non-empty", len(hybrid) == 3)
        check("hybrid top hit is KVL page", hybrid[0].page == 3, f"p.{hybrid[0].page}")
        check("hybrid chunks carry citations fields", all(r.doc and r.page for r in hybrid))

        rag = RAGService(store, emb, top_k=2, candidate_k=12)
        got = rag.search("Thevenin equivalent resistance", 2)
        check("rag top-k respected", len(got) <= 2 and got[0].page == 4, str([r.page for r in got]))

        # brute force fallback (same DB, vec disabled)
        store.close()
        brute = StudyStore(db, enable_vec=False)
        bvec = brute.vector_search(qvec, 5)
        check("brute-force vector fallback works", len(bvec) > 0)
        bhy = brute.hybrid(q, qvec, 2, 12)
        check("hybrid works without sqlite-vec", len(bhy) > 0)
        brute.close()

        # ---------------- model-change guard + reindex ----------------
        store = StudyStore(db)
        try:
            store.ensure_model("other-model", 384)
            check("model change rejected", False)
        except StudyError as exc:
            check("model change rejected", "reindex" in str(exc))

        small = HashEmbedder64()
        n = store.reindex(small)
        check("reindex count", n == store.chunk_count())
        check("reindex updates model meta", store.embedding_model == "hashing-64")
        check("reindex updates dim", store.embedding_dim == 64)
        rvec = store.vector_search(small.embed(["Thevenin"])[0], 3)
        check("vector search after reindex", len(rvec) > 0)
        store.close()

        # ---------------- citations ----------------
        cites = extract_citations(
            "V = IR [Fundamentals of Electric Circuits p. 2]. See also [Sedra, p. 42]."
        )
        check("citation extraction", len(cites) == 2 and cites[0].page == 2)
        check("citation comma variant", cites[1].doc == "Sedra" and cites[1].page == 42)
        cites2 = extract_citations("KVL holds [Hayt - page 7].")
        check("citation page variant", cites2 and cites2[0].page == 7)

        retrieved = [("Fundamentals of Electric Circuits", 2), ("Sedra", 42)]
        ok, reason = verify_citations(
            "Ohm's law gives V = IR [Fundamentals of Electric Circuits p.2].", retrieved
        )
        check("citations verified", ok, reason)
        ok, reason = verify_citations("No citation here.", retrieved)
        check("missing citation rejected", not ok, reason)
        ok, reason = verify_citations("Wrong page [Fundamentals of Electric Circuits p.99].", retrieved)
        check("wrong page rejected", not ok, reason)
        ok, reason = verify_citations("Unknown [Mystery Book p.2].", retrieved)
        check("unknown source rejected", not ok, reason)
        ok, reason = verify_citations("Short title [Fundamentals p.2].", retrieved)
        check("short title accepted", ok, reason)
        ok, reason = verify_citations("No sources were needed.", [])
        check("no-retrieval answer allowed", ok, reason)

        # ---------------- rag tool ----------------
        svc_db = tmp / "svc.db"
        svc = StudyService(replace(cfg, db_path=svc_db))
        svc._embedder = emb  # avoid loading sentence-transformers in tests
        svc.ingest(pdf_path)
        svc.cfg = replace(svc.cfg, top_k=2)
        rag = svc.rag()
        tool = make_rag_tool(svc, svc.retrieval_log, svc._lock)
        check("rag tool registered name", tool.name == "rag_search")

        svc.reset_retrieval()
        out = tool.handler({"query": "Thevenin equivalent", "top_k": 2})
        check("rag tool reports citations", "[Fundamentals of Electric Circuits p.4]" in out, out[:160])
        check("rag tool logs retrieval", (("Fundamentals of Electric Circuits", 4) in svc.retrieved_pairs()))
        tool.handler({"query": "Thevenin equivalent"})
        check("retrieval log deduped", len(svc.retrieved_pairs()) == len(set(svc.retrieved_pairs())))
        out = tool.handler({"query": ""})
        check("rag tool validates query", out.startswith("ERROR"))

        empty = StudyService(replace(cfg, db_path=tmp / "empty.db"))
        empty_tool = make_rag_tool(empty, empty.retrieval_log, empty._lock)
        out = empty_tool.handler({"query": "Ohm"})
        check("rag tool no-docs message", out.startswith("NO_DOCUMENTS"))
        empty.close()

        # registry integration
        registry = build_default_registry(tmp / "ws", rag_tool=svc.tool())
        check("registry has rag_search", "rag_search" in registry.names())
        reg_out = registry.execute("rag_search", {"query": "KVL"})
        check("registry runs rag_search", "Kirchhoff" in reg_out or "KVL" in reg_out)

        # ---------------- system prompt delivery ----------------
        answer = "Thevenin equivalent: Vth in series with Rth [Fundamentals of Electric Circuits p.4]."
        provider = MockProvider("mock", [[TextDelta("ok")]])
        agent = Agent(
            scheduler=RecordingScheduler([provider]),
            tools=registry,
            memory=Memory(tmp / "mem_prompt.db", session="s"),
            step_budget=3,
        )
        agent.run(
            [],
            "Explain Thevenin",
            system_prompt=system_prompt_for("solve"),
        )
        sent = provider.seen[0]
        check("system prompt sent first", sent[0].role == "system" and "SOLVE" in sent[0].content)
        check(
            "system prompt not persisted",
            all(m.role != "system" for m in agent.memory.recent(20)),
        )
        check(
            "cache key separates modes",
            exact_key("general prompt", []) != exact_key("study prompt", []),
        )

        # ---------------- agent: rag tool + verified citations ----------------
        svc.reset_retrieval()
        good_provider = MockProvider(
            "good",
            [
                [ToolCallsDone([ToolCall("c1", "rag_search", {"query": "Thevenin theorem"})])],
                [TextDelta(answer)],
            ],
        )
        agent2 = Agent(
            scheduler=RecordingScheduler([good_provider]),
            tools=registry,
            memory=Memory(tmp / "mem_good.db", session="s"),
            step_budget=4,
        )
        verifier = lambda a: verify_citations(a, svc.retrieved_pairs())  # noqa: E731
        res = agent2.run(
            [], "Explain Thevenin's theorem", system_prompt=system_prompt_for("solve"), verify=verifier
        )
        check("agent called rag tool", res.tool_calls == ["rag_search"], str(res.tool_calls))
        check("agent answer verified", res.verified is True and not res.escalated, str(res.verify_reason))
        check("verified answer cached-safe", res.text == answer)

        # ---------------- agent: bad citation escalates once ----------------
        svc.reset_retrieval()
        weak_provider = MockProvider(
            "weak",
            [
                [ToolCallsDone([ToolCall("c2", "rag_search", {"query": "Thevenin"})])],
                [TextDelta("Thevenin says [Fundamentals of Electric Circuits p.99].")],
            ],
        )
        strong_provider = MockProvider(
            "strong",
            [[TextDelta(answer)]],
            model="strong-model",
        )
        agent3 = Agent(
            scheduler=RecordingScheduler(
                [weak_provider], escalation=(strong_provider, "strong-model")
            ),
            tools=registry,
            memory=Memory(tmp / "mem_bad.db", session="s"),
            step_budget=4,
        )
        res = agent3.run(
            [], "Explain Thevenin", system_prompt=system_prompt_for("solve"), verify=verifier
        )
        check("bad citation escalated once", res.escalated is True)
        check("escalation used strong provider", weak_provider.calls == 2 and strong_provider.calls == 1)
        check("escalated answer verified", res.verified is True, str(res.verify_reason))

        # ---------------- cleanup ----------------
        svc.close()
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
