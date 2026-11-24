# DECISIONS — Architecture Decision Records

New decisions append here; superseding an old one marks it, never deletes it.

---

## 001 — Project location: `C:\project\agentic_ai` (2026-11-23)

**Context:** The original OneDrive-synced folder silently blocked directory
creation from the shell.
**Decision:** Build in `C:\project\agentic_ai` (non-OneDrive). Confirmed working:
directories, venvs, and git all function here.
**Status:** accepted.

## 002 — Python: system 3.14, not uv-managed 3.12 (2026-11-23, supersedes plan's 3.12 pin)

**Context:** Plan targeted Python 3.12 (torch/sentence-transformers wheel safety).
This machine has **Smart App Control enabled** (`VerifiedAndReputablePolicyState=1`),
which blocks uv-downloaded interpreters and freshly generated launcher exes
(`os error 4551`). The signed system interpreter at `C:\Python314` runs fine, and
venvs created from it inherit that trust.
**Decision:**
- `.python-version` = 3.14; `[tool.uv] python-preference = "only-system"`.
- venv built from `C:\Python314\python.exe`.
- Launch via `uv run python -m cli.main` — the generated `agentic.exe` console
  script is SAC-blocked on this machine (entry point kept for normal machines).
**Consequences:** M0–M2 deps are pure Python (httpx/rich/pyyaml/dotenv/sympy/pint)
and 3.14-safe.
**Update (M3, 2026-11-23):** torch 2.15.0 ships a **cp314 win_amd64 wheel**
(127 MB), and sentence-transformers 6.3 / PyMuPDF 2.1 / sqlite-vec 0.1.9 all
install and run on this interpreter. No downgrade needed. See DECISIONS #009.
**Status:** accepted (environment-forced).

## 003 — Thin httpx adapters, not litellm (2026-11-23)

**Context:** Stack listed `httpx`/`litellm`. The quota scheduler needs raw access
to rate-limit headers, 429 bodies, and provider quirks — litellm abstracts away
exactly those signals.
**Decision:** Own the request layer: shared OpenAI-compatible SSE client
(`openai_compat.py`) + one small adapter per provider. Typed errors
(`RateLimitError`, `AuthError`, `ProviderError`) drive scheduler behavior.
**Consequences:** ~100 lines per new provider; fewer deps; $0 guard enforced
before any network call.
**Status:** accepted.

## 004 — OpenRouter as first/primary key (2026-11-23)

**Context:** User has an OpenRouter key; no Groq/Gemini keys yet.
**Decision:** OpenRouter leads `scheduler.order`; default model
`nvidia/nemotron-3-ultra-550b-a55b:free` (chosen from the *live* free list,
1M context). Groq/Gemini adapters ship complete but degrade gracefully to
"no key configured". `/model` fetches the live `:free` list so defaults never
go stale silently.
**Status:** accepted.

## 005 — One agent, many tools (plan §2, locked)

No multi-agent swarms. Specialization = modes (`general/tutor/solve/quiz/plan`)
+ typed tools. Keeps token spend, latency, and debugging bounded.
**Status:** accepted (from spec).

## 006 — Verify, don't re-prompt (plan §2, locked)

EE correctness comes from SymPy/pint/optional SPICE verification, not from
asking the model again. Escalation to a stronger free model happens at most
once per task, only on verification failure.
**Status:** accepted (from spec).

## 007 — Config-driven limits + hard $0 guard (plan §2, locked)

All quotas/models live in `config.yaml`. `app.allow_paid: false` blocks paid
models at the adapter layer (OpenRouter: non-`:free` ids rejected pre-request).
Keys only via `.env` → environment; never committed, never logged.
**Status:** accepted (from spec).

## 008 — UTF-8 stdio in CLI (2026-11-23)

**Context:** Legacy Windows console (cp1252) crashed rich on Unicode output.
**Decision:** `cli/main.py` reconfigures stdout/stderr to UTF-8 with
`errors="replace"` at startup; avoid emoji in CLI strings.
**Status:** accepted.

## 009 — Embeddings: sentence-transformers MiniLM on CPU, hashing fallback (2026-11-23)

**Context:** M3 needs local embeddings for RAG. The M0 plan was uncertain about
torch on Python 3.14 (DECISIONS #002).
**Verification:** `torch 2.15.0` cp314 win_amd64 wheel = 127 MB (not multi-GB);
`sentence-transformers 6.3`, `transformers 5.24`, `pymupdf 2.1`, `sqlite-vec 0.1.9`
all resolve and run. `all-MiniLM-L6-v2` (384-d) downloads ~90 MB once and embeds
on CPU; paraphrase similarity 0.868 vs unrelated 0.059 in a smoke check.
**Decision:** default `study.embedding_model = all-MiniLM-L6-v2` on CPU, lazy-loaded
on first ingest/search so CLI startup stays fast. If torch/sentence-transformers
cannot import, fall back to the pure-Python 384-d hashing embedder so ingestion and
lexical retrieval still work; embeddings are only compared within a matching model
identity (`study.db` meta), and `/reindex` rebuilds after a model change.
**Status:** accepted.

## 010 — Study RAG: hybrid retrieval + provenance citation checks (2026-11-23)

**Context:** Textbook questions need precise definitions/formulas, and citations
must be trustworthy. Dense retrieval alone misses exact technical terms ("KVL",
part numbers); lexical alone misses paraphrases. Model-generated citations can be
hallucinated.
**Decision:**
- Ingest page-exact chunks (never crossing pages) with section metadata; hybrid
  search = sqlite-vec cosine KNN + FTS5 BM25 fused by weighted RRF (lexical 1.15,
  vector 1.0), top-k context injected (default 4 chunks, ~3.2k chars).
- `rag_search` returns exact `[Book p.N]` labels; the citation verifier accepts
  only pages/documents that were actually retrieved (fuzzy titles allowed), and
  fails answers with no citations when retrieval happened.
- Verification failure triggers the existing ONE escalation; a failed escalated
  answer is surfaced explicitly, never silently accepted.
**Consequences:** Provenance is enforced; semantic correctness of the *choice*
among retrieved pages still depends on the model (and on retrieval quality).
**Status:** accepted (scope: M3).

## 011 — Circuit simulation: self-contained RK4, not ngspice/PySpice (2026-11-24)

**Context:** M4 planned `circuit_sim` as an "optional" numerical cross-check via
PySpice/ngspice. ngspice is a native binary that must be installed separately and
is not available (or installable) on every machine; PySpice adds a dependency
chain for what is, at UG level, a small number of linear first-order/second-order
ODEs. The project also has hard constraints: $0, all-OSS, one-command setup, and
Python 3.14 compatibility (DECISIONS #002).

**Decision:** implement the transient simulator directly in `ee/sim.py` as a
fixed-step **RK4 integrator** over the state-space ODEs for series RC, series RL
and series RLC step responses, plus the RC steady-state transfer function
`H(jω) = 1/(1+jωRC)`. No native binaries, no extra dependencies.

**Consequences:**
- The simulator reports `closed_form` and `max_abs_error` for every run, so it
  acts as a *numerical cross-check* of the analytic path rather than a second
  source of truth (DECISIONS #006 stays intact).
- Only linear RLC series circuits are covered. Non-linear devices, AC sweep and
  `.cir` netlists are out of scope; if they are ever needed, an ngspice adapter
  can be added behind the same `ToolSpec` interface without changing the agent.
- `sympy` is already a dependency and is used for the exact nodal solver, so the
  numeric and symbolic paths share one toolchain.
**Status:** accepted.

## 012 — Quiz scheduling: classic SM-2 + EMA mastery in one SQLite file (2026-11-24)

**Context:** M4 needs spaced repetition and weak-topic targeting. Common
alternatives: FSRS (better models but a large parameter fit and more state),
Leitner boxes (simple but fixed intervals), or full Anki compatibility (import
format lock-in).

**Decision:** implement **classic SM-2** directly in `study/profile.py`:
- The new interval is computed from the **previous** ease factor, then the ease
  factor is updated and floored at **1.3** — matching the published algorithm
  rather than the common off-by-one variant.
- Topic mastery is an exponential moving average: `0.7·old + 0.3·correctness`,
  which reacts to recent attempts without discarding history.
- All state (topics, mastery, quiz items, attempts, SM-2 scheduling, plan) lives in
  `data/study.db`, next to the study index, in one local file.

**Consequences:**
- Grading is deterministic and offline-testable; no model call is needed to
  schedule the next review.
- The profile is portable and inspectable with any SQLite client.
- FSRS remains a possible future upgrade behind the same `StudentProfile` API.
**Status:** accepted.

## 013 - Desktop UI: NiceGUI native window on a shared service layer (2026-11-24)

**Context:** the CLI is the only front end. A desktop app was requested with full
feature parity, responsive layout, streaming chat, and no packaging risk. Options
weighed: pywebview + own FastAPI/React (two languages, more surface), Tauri
(Rust toolchain), Electron (large, Node), Flet (Flutter runtime, weaker Markdown
and table widgets), Textual (terminal only, not a window), NiceGUI (Python-only,
Quasar/Tailwind widgets, same code runs as native window or browser tab).

**Decision:**
- **NiceGUI 4** inside a **pywebview** window: one Python codebase, ui.run(native=True),
  and AGENTIC_WEB_BROWSER=1 to fall back to a browser tab.
- All application logic moves to a new UI-agnostic package **pp/** (pp/session.py).
  Rules: no printing, no UI imports. cli/main.py is now a thin
ich renderer and
  web/ is the second renderer over the same Session.
- Threading: Session is single-threaded (SQLite connections plus the blocking agent
  loop). web/bridge.py owns **one** worker thread, creates the session there, and
  serializes every backend call onto it; streaming callbacks hop back to asyncio via
  loop.call_soon_threadsafe. The UI thread never blocks and turns cannot interleave.

**Consequences:**
- Feature parity is structural, not maintained by hand: both front ends call the same
  methods, so a change lands in both.
- The GUI is run from source (uv run python -m web.main). Smart App Control blocks
  unsigned/uv-downloaded binaries, so there is **no packaged .exe**; that is accepted,
  not a regression.
- Local-only invariant preserved: the server binds 127.0.0.1, no remote access, no
  auth surface, all state in data/.
- Charts are served from workspace/plots/ through pp.add_media_files; nothing is
  copied into the package.
**Status:** accepted.
