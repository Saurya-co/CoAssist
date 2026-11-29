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
  with automatic fallback to a browser tab when the native stack cannot start, and
  AGENTIC_WEB_BROWSER=1 to force the browser tab.
- All application logic moves to a new UI-agnostic package **app/** (app/session.py).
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
- Charts are served from workspace/plots/ through app.add_media_files; nothing is
  copied into the package.
**Status:** accepted.

## 014 — Input-token budgeting + signature fidelity (2026-11-29)

Free-tier providers cap *input* per request and per minute, and Gemini 3.x
requires a turn's thought signature to be resent. Both were being lost.

**Problem:**
- Groq returned `413 Request too large (Requested 11768, Limit 7000)`: the agent
  replayed the whole unbounded session history plus ~1100 tokens of tool
  schemas, and `doc_tool`/`file_tool` call arguments (a whole document, up to
  200k chars) were stored verbatim in history and re-sent on every later step.
- Groq returned `429 ITPM 7000`: the ledger counted RPM and daily requests but
  never input tokens, even though `x-ratelimit-remaining-tokens` was parsed.
- Gemini returned `400 Function call is missing a thought_signature`: signatures
  were dropped by the SQLite memory layer, so any turn lost its signature across
  a restart or windowed reload.

**Decision:**
- `core/budget.py` estimates size as chars/4 and trims the *oldest whole turn*
  (assistant `tool_calls` + its `tool` responses stay atomic) until the request
  fits `ProviderConfig.max_input_tokens`; the system prompt is never droppable.
  On a live 413 the agent halves the budget and retries the SAME provider
  instead of failing over — a 413 is our fault, so it never cools the provider.
- Oversized tool-call arguments are executed in full but stored truncated
  (`shrink_call`): the file is already on disk and the model can read it back.
- `QuotaLedger` gains a rolling input-token minute window plus the header-derived
  `remaining_tokens`; `Scheduler.can_dispatch` refuses a request that would not
  fit before it is ever sent.
- Gemini signatures are captured from *every* part (they may sit on a
  `thought: true` sibling part), backfilled onto unsigned calls, persisted in
  `messages.thought_signature` / `call_signatures`, and mirrored on reload. If a
  signature is still missing, the adapter rebuilds the request once without the
  unsigned calls rather than surfacing the 400.
- The UI ceiling is `app.ui_timeout` (600s), not the per-request 120s: a
  failover can spend one timeout per provider. A timed-out turn keeps running on
  the worker thread, so `SessionHost` refuses to queue a second one behind it.

**Consequences:**
- Groq conversations drop older context sooner than other providers; that is
  the price of staying under a 7000-token ceiling and is reported to the user as
  a status note.
- Estimation is deliberately conservative (chars/4), so we trim slightly early
  rather than rediscover the limit through a 413.
- Interim provider trouble is a `status` note, not an `error`: only an
  all-providers-failed turn is raised to the UI as a failure.
**Status:** accepted.

## 015 — M6b dev workflow: workspace git sandbox + GitHub REST + MCP reference servers (2026-11-29)

**Context:** M6b adds dev-tool integrations on top of M6a's MCP client skeleton.
**Decision:**
- `git_tool` (core/tools/git_tool.py): local `git` subprocess in the workspace
  sandbox — fixed subcommand allow-list (status/diff/log/branch/add/commit/init,
  no push/pull/fetch/remote), path containment via `files_tool._safe_path`,
  whitelist environment with `GIT_TERMINAL_PROMPT=0`, hard timeout, output
  truncation; local author fallback (`Agentic AI / agentic@localhost`) when the
  repo has no user.name/user.email.
- `github_tool` (core/tools/github_tool.py): read-only GitHub REST API
  (repo/code/issue search, issues, PRs, file contents) behind `GITHUB_TOKEN`
  from `.env` only; unauthenticated public reads degrade to 60 req/hr; rate-limit
  headers surfaced in every result; limits in `config.yaml → github:`.
- MCP client full: `mcp.servers:` entries for the git, github and fetch
  reference servers reuse M6a's stdio/HTTP client; broken servers degrade to
  ERROR strings and never block the agent loop.
- PROVIDERS.md: GitHub Models retired 2026-07-30, removed from planned adapters;
  Mistral / Cerebras / SambaNova blocks retained.
**Status:** accepted.

## 016 — Web access: keyless-first backend chain + SQLite cache (2026-11-29)

**Context:** The agent had no web access at all (M1–M5 tools are offline-only), yet
a general assistant needs current information and the study companion needs sources
beyond ingested PDFs.
**Decision:**
- `core/web.py`: `web_search` + `web_fetch` tools with a keyless-first backend chain
  (`ddgs` → SearXNG → Brave → Tavily), tried in `config.yaml → web.backends` order.
  Keyed backends activate automatically when their env key is present; keyless
  backends (ddgs, SearXNG) always run. Unavailable/429/5xx backends cool down for
  60 s and the chain falls through, so a flaky backend never hard-fails a turn.
- `core/web.py` `WebStore`: SQLite (`data/web.db`) TTL cache for search results and
  fetched pages, plus per-backend call/error/down counters surfaced in `/status`.
- `web_fetch` extraction: ddgs `extract()` → `r.jina.ai` reader → direct HTTP with
  stdlib HTML→text stripping; size-capped, http(s) only.
- All backends are behind the same patterns as the rest of the code: `ToolSpec`
  registry, config-driven limits, keys via `.env` only, nothing logged.
**Status:** accepted.

## 017 — Literature search: no-key scholarly APIs (2026-11-29)

**Context:** Study answers should be grounded not only in ingested PDFs but in
published literature, without spending API quota or requiring signups.
**Decision:**
- `core/literature.py`: `literature_search` tool over Wikipedia (MediaWiki API),
  arXiv, OpenAlex, Semantic Scholar and Crossref — all free without an API key,
  with `contact_email` (`web.contact_email`) for the polite pools. `source=auto`
  queries OpenAlex → arXiv → Wikipedia and merges/deduplicates by DOI or title.
- URL builders and parse functions are pure over parsed JSON/XML so every source
  is unit-testable offline; HTTP uses an injectable `httpx` transport (`MockTransport`
  in smoke tests); results cached in `web.db` kind `lit`.
**Status:** accepted.

## 018 — Local AI: Ollama as the tier-3 `local` fallback, optional OCR/transcribe tools (2026-11-29)

**Context:** M6c is the offline anchor: a local LLM that works with no API key,
plus tools that turn media into study-usable text. Both heavy deps
(faster-whisper, pix2tex) need network installs and model downloads, which
conflicts with the "one-command setup, $0, local-first" invariants unless they
degrade cleanly.
**Decision:**
- **Ollama adapter** (`core/providers/ollama.py`): OpenAI-compatible at
  `127.0.0.1:11434/v1`, no API key. `configured()` probes `/api/tags` with a 2s
  timeout, so an absent server is simply not a candidate (no hang). The
  `:free`-model guard does not apply — local inference is free by definition.
- **`local` tier = tier 3** in `config.yaml → providers.ollama.tier`. Tier is
  the scheduler's last ranking key, so local is tried only after the remote
  free providers: it is the fallback when no key works, never the preference.
  `scheduler.order` stays remote-first; Ollama is appended automatically.
- **`transcribe` tool** (`core/tools/transcribe_tool.py`): faster-whisper on CPU
  (int8) over a workspace-scoped media file, ffmpeg-converted to 16 kHz mono
  WAV; the full transcript is written to `workspace/transcripts/<name>.txt` so
  it can feed the study RAG pipeline, and the tool returns a summary plus the
  head of the text (the registry's 4000-char cap applies to the reply only).
- **`latex_ocr` tool** (`core/tools/latex_ocr.py`): pix2tex image → LaTeX with
  a best-effort SymPy parse of the result.
- **Scanned PDFs** (`study/ingest.py`): pages below `min_chars_per_page` are
  rendered at 150 dpi and OCR'd via `latex_ocr`; OCR text is appended with a
  `[OCR page N]` marker. If OCR is unavailable or yields nothing, the document
  is still rejected with the usual "scanned PDF" error — `extract_pdf` keeps its
  3-tuple return so existing callers are unaffected.
- **Optional deps, never fatal**: faster-whisper, ffmpeg, PIL and pix2tex are
  NOT hard dependencies of `pyproject.toml`. The tools import them lazily and
  return actionable ERROR strings when they are missing; smoke tests stub them
  so the suite stays offline and deterministic.
- **`study/ingest` dispatch**: `study.ingest` accepts PDFs, `.txt`/`.md` text,
  audio/video (transcribed via `transcribe`) and images (OCR'd via
  `latex_ocr`); the resulting text is chunked and embedded exactly like a
  document page, so multimedia genuinely feeds the study RAG pipeline.
**Consequences:**
- The agent keeps working with zero API keys as long as Ollama runs — the
  `$0`-forever story is now literal, not aspirational.
- OCR of scanned PDFs is formula-focused (pix2tex), so text pages OCR only
  partially; that is stated in the tool description and the ingest error hint.
**Status:** accepted.

## 019 — EE depth: optional-tool depth tools for the study companion (2026-11-29)

**Context:** M6d adds EE-specialist tooling: schematics, control, DSP, logic,
power flow, SPICE, and quiz export. These are *optional* third-party stacks
(schemdraw, python-control, scipy, pandapower, PySpice/ngspice, genanki) that
break the "one-command setup" invariant if hard dependencies — matching the
project's existing handling of faster-whisper/pix2tex in M6c.
**Decision:**
- `ee/tools.py` gains `SCHEMATIC_SPEC`, `CONTROL_SPEC`, `SIGNALS_SPEC`,
  `LOGIC_SPEC`, `POWERFLOW_SPEC`, `SPICE_SPEC`; `ee/__init__.py` re-exports them
  and `app/session.py` registers them as extra tools alongside M4's phasor/
  circuit/sim/plotter specs.
- Each optional-stack tool imports its heavy dependency lazily and returns a
  readable ERROR (never a crash) when it is missing — `configured`-equivalent
  graceful degradation.
- `spice_tool` (PySpice/ngspice AC sweep) stays availability-gated per DECISIONS
  #011: it checks for the `ngspice` binary on PATH and reports an error when
  absent; `.cir` netlists are supported through PySpice's Python API.
- `/quiz export` (`study/quiz.export_apkg`) writes SM-2 quiz items from
  `study.db` to an Anki `.apkg` via genanki (optional dep).
- All depth-tool numeric results are computed (never estimated), consistent
  with DECISIONS #006 (verify, don't re-prompt).
**Consequences:**
- M6d tooling is additive: the system is fully runnable without installing any
  of the optional stacks; each tool's error message tells the user exactly what
  to `pip install`.
- New third-party stacks remain opt-in and never enter `pyproject.toml`
  dependencies unless they are truly universal (sympy/scipy already are).
**Status:** accepted.
