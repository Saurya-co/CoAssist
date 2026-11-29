# ARCHITECTURE

## System overview

```
┌─────────────────────────────────────────────────────────────┐
│                     CLI (rich terminal)                     │
│   chat · study modes · /status · /keys · /cost · /model     │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                      AGENT CORE                             │
│   plan → act (parallel tools) → observe → verify → answer   │
│   step budget · streaming · session memory (SQLite)         │
└───────┬──────────────────────────────┬──────────────────────┘
        │                              │
┌───────▼────────────┐   ┌─────────────▼─────────────────────┐
│  QUOTA SCHEDULER   │   │         TOOL REGISTRY             │
│  capability match  │   │  sympy_solver · unit_check (pint) │
│  quota ledger      │   │  python_exec (sandboxed) · files  │
│  cooldowns/failover│   │  phasor_tool · circuit_tool       │
│  latency history   │   │  circuit_sim · plotter · rag_search│
└───────┬────────────┘   └───────────────────────────────────┘
        │
┌───────▼─────────────────────────────────────────────────────┐
│              PROVIDER POOL (free tiers, OSS clients)        │
│  Google AI Studio · Groq · OpenRouter :free · Mistral free  │
│  Cerebras/SambaNova free · GitHub Models · (optional local) │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│  STUDY SUBSYSTEM                                            │
│  ingest (PDF→chunks→local embeddings→sqlite-vec)            │
│  tutor (Socratic) · solve (verified worked solutions)       │
│  quiz (grounded MCQ + SM-2) · plan (syllabus→schedule)      │
│  profile (mastery, weak topics, progress)                   │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│  EE TOOLCHAIN                                               │
│  phasor_tool (AC) · circuit_tool (DC, SymPy nodal)          │
│  circuit_sim (RK4 + closed-form error) · plotter (PNG)      │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│  EFFICIENCY LAYER: exact + semantic cache · context pruning │
│  EVAL SUITE: accuracy / tokens / latency benchmarks         │
└─────────────────────────────────────────────────────────────┘
```

## Scheduler logic (implemented in M2)

```
request → classify (capability needed, difficulty, size)
        → candidates = capable ∧ quota remaining ∧ not cooling down
        → rank by: latency history → quota health → quality tier
        → 429/5xx? mark cooldown, failover instantly
        → verifier failed? escalate to stronger free model ONCE
```

- **Quota ledger** (SQLite): per-provider RPM/TPM/daily counters, persisted across sessions.
- **`/status`**: live view of quota remaining, cooldowns, latency stats.
- **Hard $0 guard**: paid models config-locked off; cost report always visible.

## Study RAG pipeline (implemented in M3)

```
PDF → PyMuPDF page text → header/footer removal → page-exact chunks
    → MiniLM CPU embeddings (lazy; hashing fallback) → SQLite
        embeddings (blobs) + sqlite-vec KNN + FTS5 BM25
    → hybrid RRF (lexical weight 1.15) → top-k (default 4) passages
    → rag_search tool returns [Book p.N] citations
    → answer streamed → citation verifier (provenance) → fail ⇒ escalate ONCE
```

- **Citations are mandatory** in solve/tutor mode when sources were retrieved:
  every `[Book p.N]` must match a passage returned by `rag_search`; fabricated
  pages and unknown documents fail verification.
- **Top-k only**: the tool result is capped at ~3.2k chars, never whole PDFs.
- **Embedding identity** is stored in `study.db`; changing models requires
  `/reindex`, so mixed vector spaces can never be compared silently.
- **Modes** are system prompts (`study/prompts.py`) and are part of the exact-cache
  key, so general and study answers never collide.

## EE toolchain (implemented in M4)

```
question → phasor_tool / circuit_tool  (exact, closed-form, SymPy-backed)
         → circuit_sim                  (RK4 ODE integration, error vs closed form)
         → plotter                      (PNG: waveform / Bode / phasor)
         → agent states the numbers it was given — it never computes them itself
```

- **`phasor_tool`** — AC steady state: phasor conversion, series/parallel RLC
  impedance, complex power, PF correction, resonance (f0, Q, bandwidth), dB,
  balanced three-phase.
- **`circuit_tool`** — DC: dividers, Thevenin/Norton (including the equivalent of a
  full network), RC step/charge time, exact nodal solve (SymPy; voltage sources
  become branch-current unknowns, 1 nS leakage per node keeps the matrix
  non-singular), superposition.
- **`circuit_sim`** — transient integration with RK4 (RC, RL, series RLC) and RC
  steady-state gain/phase. Each result carries `closed_form` and `max_abs_error`
  so the numeric path can be checked against the analytic one (DECISIONS #011).
- **`plotter`** — matplotlib on the Agg backend (no display needed): waveforms,
  Bode, phasor diagrams written to `workspace/plots/`. Returns the path plus
  numeric highlights (cut-off frequency, peak magnitude, …).

All four are ordinary `ToolSpec`s registered into the same typed registry as the
M1 tools, so they are schema-validated, sandboxed to the workspace, and subject
to the same 4000-char result truncation. Handlers format results as compact
indented text; long sample arrays are downsampled so summary metrics survive
truncation.

## Study loop (implemented in M4)

```
/quiz <topic> → rag_search (grounding passages)
              → model emits MCQ JSON
              → parse_quiz_json (robust: fenced blocks, stray prose, answer text)
              → ground_item: each item must carry a citation to a retrieved page
              → items stored in study.db
              → student answers → grade → SM-2 interval/ease update
                                 → topic mastery EMA (0.7·old + 0.3·correctness)

/plan <syllabus> → parse_syllabus → ordered topics with weeks
                 → build_schedule: learn session + reviews at +2/+7/+21 days
                 → weak topics (from the profile) get +1/+3/+10 remediation
                 → /plan adapt re-plans from the current profile
```

- **SM-2** is the classic algorithm: the new interval uses the *previous* ease
  factor, ease is updated afterwards, and ease is floored at 1.3.
- **Grounding is enforced**: an item whose citation does not match a retrieved
  passage is rejected instead of being shown to the student.
- **Profile and plan live in `data/study.db`** next to the study index, so one
  local file holds library + progress.

## What exists today (M4)

| Component | File(s) | State |
|---|---|---|
| Config loader | `core/config.py` | ✅ Loads `config.yaml` + `.env`, typed dataclasses |
| Provider base | `core/providers/base.py` | ✅ `Message`/`ToolCall`/`Event`, streaming + tool-call interface, typed errors, rate-header capture |
| OpenAI-compatible layer | `core/providers/openai_compat.py` | ✅ Shared SSE streaming + `delta.tool_calls` accumulation (OpenRouter, Groq) |
| OpenRouter adapter | `core/providers/openrouter.py` | ✅ `:free`-only guard, live free-model listing |
| Groq adapter | `core/providers/groq.py` | ✅ via shared layer |
| Gemini adapter | `core/providers/gemini.py` | ✅ native REST SSE, `functionDeclarations`/`functionCall`/`functionResponse` mapping |
| Scheduler | `core/scheduler.py` | ✅ M2: capability filter, latency/quota/tier ranking, cooldowns, failover reporting, escalation target |
| Quota ledger | `core/quota.py` | ✅ SQLite: RPM/24h counters, TTFT history, token usage, cooldowns, header rate state |
| Cache | `core/cache.py` | ✅ Exact (input-state hash) + semantic (pluggable embedder, pure-Python default) |
| Tool registry | `core/tools/registry.py` | ✅ Typed `ToolSpec`, JSON schemas, error-normalizing `execute()`, shared context injection, 4000-char result cap |
| Tools | `core/tools/{sympy,unit,exec,files,doc}_tool.py` | ✅ 5 tools, 15 actions — see ROADMAP M1 |
| Document tool | `core/tools/doc_tool.py` | ✅ HTML documents → Word (`.docx`, minimal OOXML) and PDF (matplotlib Agg) exports |
| Web search/fetch | `core/web.py` | ✅ M6a: `web_search`/`web_fetch`, keyless-first chain (ddgs → SearXNG → Brave/Tavily), SQLite TTL cache at data/web.db |
| Literature search | `core/literature.py` | ✅ M6a: Wikipedia / arXiv / OpenAlex / Semantic Scholar / Crossref, all no-key |
| MCP client | `core/mcp_client.py` | ✅ M6a: config-driven stdio/HTTP MCP servers → `ToolSpec`s, graceful degradation |
| Ollama adapter | `core/providers/ollama.py` | ✅ M6c: OpenAI-compat at `127.0.0.1:11434/v1`, keyless, **tier 3 = local** fallback (probe `/api/tags`, absent server → not a candidate) |
| Git / GitHub tools | `core/tools/{git,github}_tool.py` | ✅ M6b: sandboxed local git (no network verbs) + read-only GitHub REST (search/issues/PRs/files) |
| Transcribe tool | `core/tools/transcribe_tool.py` | ✅ M6c: faster-whisper CPU int8 + ffmpeg → `workspace/transcripts/*.txt`, feeds the study RAG pipeline |
| LaTeX OCR tool | `core/tools/latex_ocr.py` | ✅ M6c: pix2tex image → LaTeX + best-effort SymPy parse; used for scanned-PDF OCR in `study/ingest.py` |
| Agent loop | `core/agent.py` | ✅ Step budget, parallel tools, failover reporting, cache integration, verify-once escalation |
| Memory | `core/memory.py` | ✅ SQLite persistence, windowed load, `_sanitize` for API-valid history |
| CLI | `cli/main.py` | ✅ streaming chat, `/ingest` `/docs` `/reindex` `/mode` `/quiz` `/plan` `/profile` `/cost` `/tools` `/keys` `/model` `/mcp` `/status` `/clear` `/help` |
| PDF ingestion | `study/ingest.py`, `study/chunking.py` | ✅ PyMuPDF extraction, scanned-PDF detection + OCR (M6c), header/footer removal, de-hyphenation, section metadata, sha256 dedup/force; `.txt`/`.md` transcripts, audio/video (transcribed) and images (OCR'd) ingest via `study/ingest` too |
| Embeddings | `study/embeddings.py` | ✅ MiniLM CPU (384-d, lazy), pure-Python hashing fallback |
| Study store | `study/store.py` | ✅ SQLite: documents/chunks, cosine KNN (sqlite-vec or brute force), FTS5 BM25, hybrid RRF, model-change guard + reindex |
| RAG + citations | `study/rag.py`, `study/citations.py` | ✅ `rag_search` tool with page/section citations; provenance verifier |
| Study modes | `study/prompts.py`, `study/service.py` | ✅ solve (worked + verified), tutor (Socratic hints), quiz, plan system prompts; lazy study service |
| EE math | `ee/phasor.py`, `ee/circuits.py` | ✅ M4: AC steady state + DC circuit analysis (SymPy nodal, Thevenin/Norton, superposition) |
| Circuit schematics | `ee/schematic.py` | ✅ M6d: schemdraw netlist → SVG/PNG |
| Control systems | `ee/control.py` | ✅ M6d: python-control tf/ss, Bode/Nyquist/root-locus, margins, LQR |
| Signals | `ee/signals.py` | ✅ M6d: scipy FFT, FIR/IIR design, filtering, Nyquist check |
| Logic | `ee/logic.py` | ✅ M6d: sympy truth tables, SOP/POS minimization |
| Power flow | `ee/powerflow.py` | ✅ M6d: pandapower load flow (optional dep) |
| SPICE | `ee/spice.py` | ✅ M6d: PySpice/ngspice AC sweep (availability-gated, DECISIONS #011) |
| Quiz export | `study/quiz.py` | ✅ M6d: genanki SM-2 items → Anki `.apkg` (`/quiz export`) |
| EE simulator | `ee/sim.py` | ✅ M4: RK4 transient simulator with closed-form cross-check (DECISIONS #011) |
| Plotter | `ee/plotter.py` | ✅ M4: matplotlib Agg — waveform, Bode, phasor PNGs in `workspace/plots/` |
| EE tool specs | `ee/tools.py` | ✅ M4: `phasor_tool`, `circuit_tool`, `circuit_sim`, `plotter` (22 actions total) |
| Student profile | `study/profile.py` | ✅ M4: SQLite topics/mastery, SM-2 scheduling, quiz items/attempts, plan storage |
| Quiz + plan | `study/quiz.py`, `study/planner.py` | ✅ M4: grounded MCQ generation/grading, syllabus parsing, spaced schedule + adaptation |
| Web workspace | `web/` | ✅ NiceGUI desktop app: chat/library/quiz/plan/progress/system panels over the same `Session` |
| Reply renderer | `web/formatting.py` | ✅ Markdown → HTML, bullet/LaTeX repair, inline vs. display equation extraction, sanitiser rules |
| Math typesetting | `web/static/katex/`, `web/static/math.js` | ✅ Vendored KaTeX 0.16.11 (offline), MutationObserver re-render during streaming |
| Eval suite | `eval/` | ✅ M5 complete: smoke tests `eval/smoke_m0.py` … `eval/smoke_m5.py`, `eval/smoke_web.py` (7/34/56/60/109/20/39 checks) + `eval/tune_scheduler.py` (ledger-driven scheduler proposals, never auto-applied); M6a: `eval/smoke_m6.py` (46 offline checks) + m6 category in `eval/bench_m5.py` (6 tasks) |

## Key interfaces

```python
# core/providers/base.py
@dataclass
class Message:
    role: str      # "system" | "user" | "assistant"
    content: str

class Provider(ABC):
    name: str
    def configured(self) -> bool: ...          # key present?
    def list_models(self) -> list[str]: ...    # free models only
    def stream_turn(self, messages: list[Message],
                    model: str | None = None,
                    tools: list[dict] | None = None) -> Iterator[Event]:
        ...                                    # TextDelta · ToolCallsDone
    last_rate_info: RateInfo | None            # captured from response headers
    last_latency_ms / last_ttft_ms / last_usage  # fed to the quota ledger
```

All adapters raise typed errors (`RateLimitError` with `retry_after`, `AuthError`,
`ProviderError`) so the scheduler can react without parsing strings.

## Data flow invariants

1. **Keys** only enter via environment (`.env` → `os.environ`); never logged, never in config.
2. **Paid models** are rejected in the adapter before any network call when `allow_paid: false`.
3. **Study material** is chunked and embedded locally; only top-k relevant chunks ever reach
   an API request.
4. **Every provider response** updates the quota ledger (latency, tokens, rate headers);
   failures persist cooldowns so scheduling self-corrects across sessions.
5. **Cached answers** are replayed only from verified, non-budget-exhausted turns;
   semantic hits are limited to fresh single-turn answers that used no tools.
6. **Study answers** must cite retrieved pages when retrieval happened; citations are
   verified for provenance before an answer is accepted (one escalation maximum).
7. **EE numbers are computed, never narrated**: every impedance, power, node voltage
   and transient sample returned to the model comes from `ee/` code. The model
   explains the result but does not produce the arithmetic.
8. **Simulation is a cross-check, not an oracle**: `circuit_sim` always reports the
   error against the closed-form solution, so a disagreement is visible rather than
   silently accepted (DECISIONS #011).
9. **Quiz items must be grounded**: an item whose citation does not match a retrieved
   passage is dropped before the student sees it — no ungrounded question is ever
   graded or scheduled.
10. **Student data stays local**: mastery, attempts, SM-2 state and the study plan
    live in `data/study.db`; they are never sent to a provider except as the
    student's own answer to a quiz question.
