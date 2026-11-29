# PROVIDERS — The Free Pool

**Rule #1: every limit lives in `config.yaml`, never in code.** Free tiers change
without notice; from M2 the scheduler also self-corrects from real 429 responses
and rate-limit headers.

## Active adapters (M3 + M6c)

| Provider | Env key | Free signup | Role | Notes |
|---|---|---|---|---|
| **OpenRouter** ⭐ primary | `OPENROUTER_API_KEY` | https://openrouter.ai/keys | One key → many `:free` models | `:free`-only guard enforced in adapter; `/model` fetches the live free list (public endpoint, no key needed) |
| **Groq** | `GROQ_API_KEY` | https://console.groq.com/keys | Ultra-fast Llama/Qwen | OpenAI-compatible; model names drift — edit `config.yaml` |
| **Google AI Studio** | `GEMINI_API_KEY` | https://aistudio.google.com/apikey | Gemini Flash workhorse, long context | Native REST streaming (`streamGenerateContent`, SSE) |
| **Ollama** (M6c, local) | — (none) | https://ollama.com | Offline fallback LLM | OpenAI-compatible at `127.0.0.1:11434/v1`; **tier 3 = local**, so it is tried only after the remote free providers — the anchor when no API key works. No key, no quota, no cost. Absent server → `configured()` is False, never a hang. |

The system runs with **even one key** — or with none at all, if Ollama is
running locally. Current setup: OpenRouter only.

## Local embeddings (M3, no key, free forever)

| Backend | Role | Notes |
|---|---|---|
| **sentence-transformers MiniLM** ⭐ | Study RAG embeddings (384-d, CPU) | `all-MiniLM-L6-v2`, ~90 MB one-time download, then fully offline; lazy-loaded |
| Hashing embedder | Automatic fallback | Pure Python, zero downloads; lexical/FTS5 retrieval still fully works |

Embedding vectors and the model identity live in `data/study.db`. Changing models
requires `/reindex` (or `uv run python -m study.ingest --reindex`), and mixed
vector spaces are refused rather than silently compared.

## Planned adapters (post-M0, config blocks already reserved in `.env.example`)

| Provider | Env key | Free signup |
|---|---|---|
| Mistral La Plateforme | `MISTRAL_API_KEY` | https://console.mistral.ai |
| Cerebras | `CEREBRAS_API_KEY` | https://cloud.cerebras.ai |
| SambaNova | `SAMBANOVA_API_KEY` | https://cloud.sambanova.ai |

⚠️ **GitHub Models retired 2026-07-30** — playground, catalog and inference API
shut down (docs.github.com). Removed from planned adapters. `GITHUB_TOKEN` is
now used by `github_tool` (M6b) instead; unauthenticated GitHub REST reads work
at 60 req/hr, code search needs a token.

## Free-tier caveats

- **OpenRouter `:free`**: shared capacity, occasional upstream 429s; daily request
  caps tied to account credit balance (free signup gets a small daily allowance).
  The live list at the time of M0 had 12 free models; default:
  `nvidia/nemotron-3-ultra-550b-a55b:free` (1M ctx), fast alternative:
  `google/gemma-4-31b-it:free`.
- **Groq**: aggressive RPM/TPM limits but very low latency; ideal for tool calls (M1+).
- **Gemini**: generous daily quota on Flash; free-tier prompts may be used for
  training by Google — keep sensitive material out, or use paid tier explicitly
  (never by default). Our study PDFs stay local; only minimal chunks are sent (M3).
- All providers: limits in `config.yaml → providers.<name>.quota` are *estimates*;
  the M2 ledger replaces them with observed reality.

## How the scheduler uses providers

```
implemented (M2):
  capability match → quota remaining ∧ not cooling down
  → rank: latency history → quota health → quality tier
  → 429/5xx: cooldown + instant failover (retry-after honored)
  → verification failure: escalate to stronger free model ONCE
```

## Adding a provider

1. Write `core/providers/<name>.py` (subclass `OpenAICompatProvider` if the API is
   OpenAI-compatible — most are; otherwise implement `Provider` directly).
2. Register it in `core/providers/__init__.py::_ADAPTERS`.
3. Add a block to `config.yaml` and the key name to `.env.example`.
4. Add its name to `scheduler.order`.
