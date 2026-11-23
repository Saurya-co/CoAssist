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
│  cooldowns/failover│   │  phasor_tool · plotter · rag_search│
│  latency history   │   │  web_search (later) · circuit_sim │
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
│  quiz (SM-2 spaced repetition) · plan (syllabus→schedule)   │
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

## What exists today (M3)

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
| Tool registry | `core/tools/registry.py` | ✅ Typed `ToolSpec`, JSON schemas, error-normalizing `execute()`, shared context injection |
| Tools | `core/tools/{sympy,unit,exec,files}_tool.py` | ✅ 4 tools, 12 actions — see ROADMAP M1 |
| Agent loop | `core/agent.py` | ✅ Step budget, parallel tools, failover reporting, cache integration, verify-once escalation |
| Memory | `core/memory.py` | ✅ SQLite persistence, windowed load, `_sanitize` for API-valid history |
| CLI | `cli/main.py` | ✅ streaming chat, `/ingest` `/docs` `/reindex` `/mode` `/cost` `/tools` `/keys` `/model` `/status` `/clear` `/help` |
| PDF ingestion | `study/ingest.py`, `study/chunking.py` | ✅ PyMuPDF extraction, scanned-PDF detection, header/footer removal, de-hyphenation, section metadata, sha256 dedup/force |
| Embeddings | `study/embeddings.py` | ✅ MiniLM CPU (384-d, lazy), pure-Python hashing fallback |
| Study store | `study/store.py` | ✅ SQLite: documents/chunks, cosine KNN (sqlite-vec or brute force), FTS5 BM25, hybrid RRF, model-change guard + reindex |
| RAG + citations | `study/rag.py`, `study/citations.py` | ✅ `rag_search` tool with page/section citations; provenance verifier |
| Study modes | `study/prompts.py`, `study/service.py` | ✅ solve (worked + verified) and tutor (Socratic hints) system prompts; lazy study service |
| EE tools | `ee/` | ⬜ M4 |
| Eval suite | `eval/` | ⬜ M5 (smoke tests: `eval/smoke_m0.py`, `eval/smoke_m1.py`, `eval/smoke_m2.py`, `eval/smoke_m3.py`) |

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
