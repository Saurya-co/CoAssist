# INTEGRATIONS — Research for M6 (next version)

*(Researched 2026-11-29. Draft input for the M6 milestone — scope locks via DECISIONS.md before work starts.)*

Every candidate below was checked against the project's non-negotiables (VISION §2):
**$0 by default, free-first, OSS-only, local-first data, config-driven limits, keys only via
`.env`**. "No key" options run with zero signup; "free key" options have a free tier that
fits the hard `$0` guard as long as the free quota is respected (ledger-tracked, like the
LLM providers).

Current tool inventory (M5): `sympy_solver`, `python_exec`, `file_tool`, `unit_check`,
`doc_tool`, `phasor_tool`, `circuit_tool`, `circuit_sim`, `plotter`, `rag_search`.
**The agent has no web access at all today** — that is the biggest gap.

## 1. Web search + fetch (biggest gap)

Layered backend chain, configured in `config.yaml → web.backends: [...]`, each backend
behind the quota ledger so 429s/rate limits fail over like providers do:

| Backend | Cost / key | Status (checked 2026-11-29) | Notes |
|---|---|---|---|
| `ddgs` (PyPI, MIT) | free, **no key** | live, 3.1k★ | Metasearch: bing/brave/duckduckgo/google/mojeek/startpage/yandex/yahoo; text, images, news, videos, books, plus `extract()` URL→markdown. Ships an MCP server. Scraping-based → best-effort, always behind a fallback. |
| SearXNG public instances | free, **no key** | 73 healthy instances at searx.space | JSON via `?format=json`; instance URL in config with health-probe failover. OSS, self-hostable. |
| Brave Search API | $5/1k req, **$5 free credits/mo** (~1k searches) | live | Own index (no Google/Bing passthrough); `/res/v1/llm/context` returns agent-ready grounded passages; official MCP server (`brave-search-mcp-server`). Key: `BRAVE_SEARCH_API_KEY`. Best quality of the bunch. |
| Tavily | **1,000 credits/mo free, no credit card, keyless mode exists** | live | `tavily-python` SDK; search/extract/crawl/map/research; MCP at `mcp.tavily.com`. Keyless Search/Extract works with no signup at all. Key: `TAVILY_API_KEY`. |
| Page fetch | `r.jina.ai/<url>` reader (also `s.jina.ai/<query>`) | free, rate-limited without key | URL → clean markdown. Complements ddgs `extract()`. |

**Tools:** `web_search` (query → ranked results with URLs) and `web_fetch` (URL →
markdown, size-capped). Results cached in SQLite like everything else.

## 2. MCP client — one integration unlocks dozens

MCP (modelcontextprotocol.io) is the open standard for connecting agents to external
systems. Brave, Tavily and ddgs all ship MCP servers; reference servers exist for
filesystem, git, GitHub, sqlite, fetch, memory, sequential-thinking.

**Decision to log:** add an MCP client (Python `mcp` SDK) that imports server tools into
the existing `ToolRegistry` via config (`mcp.servers:` in `config.yaml`). ~150 lines once,
then every future integration is config, not code. Start with filesystem + sqlite
reference servers.

## 3. Knowledge APIs (no key, free forever) — EE study companion

One `literature_search` tool (query → title / abstract / DOI / arXiv id / OA link):

| API | Key | Notes |
|---|---|---|
| Wikipedia / MediaWiki Action API | none | `en.wikipedia.org/w/api.php` — search, extracts, page HTML. All wikis. |
| arXiv API | none | Free; explicitly fine for independent noncommercial OSS (this project qualifies). arxiv.org/help/api |
| OpenAlex | none (polite pool via `mailto=`; free key optional) | CC0, hundreds of millions of works. api.openalex.org |
| Semantic Scholar Graph API | optional | Free tier without key. api.semanticscholar.org/api-docs |
| Crossref REST | none (polite pool) | DOI metadata. |

## 4. Dev-workflow integrations

- **`git_tool`** — local subprocess in the workspace sandbox: status / diff / log /
  branch / add / commit. Zero cost, zero deps. Natural sibling of `python_exec`.
- **`github_tool`** — GitHub REST API with `GITHUB_TOKEN` (already reserved in
  `.env.example`): 5,000 req/hr authenticated. Repo + code search, issues, PRs, file
  contents, open PRs.
- ⚠️ **Correction to PROVIDERS.md:** **GitHub Models was retired 2026-07-30**
  (playground, catalog and inference API shut down — docs.github.com). Remove it from the
  planned adapters; keep Mistral / Cerebras / SambaNova config blocks instead.

## 5. Fully-local AI (offline anchor, $0 forever)

| Integration | License / deps | Notes |
|---|---|---|
| **Ollama provider adapter** | local server, OpenAI-compatible at `127.0.0.1:11434/v1` | Drops into the existing `OpenAICompatProvider` as a config block. True offline fallback when no API keys work; new `local` capability tier in the scheduler. llama.cpp is the alternative. |
| **faster-whisper** | MIT; CTranslate2 int8 on CPU; PyAV bundles ffmpeg (no system binary — SAC-safe) | `transcribe` tool: lecture recordings → text → study RAG pipeline. |
| **pix2tex (LaTeX-OCR)** | MIT; ViT, HF auto-download, runs on the torch already installed (DECISIONS #009) | `latex_ocr` tool: photo of a textbook formula → LaTeX → SymPy. Also fixes the scanned-PDF gap in `study/ingest.py` (currently detected, not OCR'd). |
| **Pollinations.ai** | free image/TTS API, no key | Optional `image_gen` tool; networked, so config-gated. |

## 6. EE-specific integrations (the differentiator)

| Integration | License / deps | Tool | Covers |
|---|---|---|---|
| **schemdraw** | MIT, pure Python + matplotlib | `schematic` | Circuit schematics (SVG/PNG) from a netlist description, rendered into chat/web like `plotter` output. |
| **python-control** | BSD; numpy+scipy, works without slycot | `control_tool` | Controls: `tf`/`ss`, Bode/Nyquist/root-locus, step response, gain/phase margins, LQR. Upgrades the Bode-only plotter. |
| **scipy DSP** | comes with control | `signals_tool` | FFT/spectrum, FIR/IIR design, sampling. Complements `circuit_sim`. |
| **sympy digital logic** | already a dependency | `logic_tool` | Truth tables, K-map minimization, Boolean simplification. |
| **pandapower** | BSD, pandas + PYPOWER | `powerflow_tool` | Power systems: load flow, bus voltages, line loading on small networks. |
| **PySpice / ngspice** | GPL, needs native ngspice | `spice_tool` (optional) | AC sweeps, non-linear devices, `.cir` netlists. DECISIONS #011 scoped this out (native binary, SAC-blocked on this machine) — keep behind an availability check for machines that have it. |
| **genanki** | MIT, pure Python | `/quiz export` | Export SM-2 quiz items from `study.db` as `.apkg` → import into Anki. Interop without lock-in (complements DECISIONS #012). |

## 7. Smaller cheap wins

- **Data readers** — csv/xlsx/json via pandas/openpyxl → `data_tool` (head / schema /
  summary / query). The agent currently can't do much with a spreadsheet.
- **RSS/news** — `feedparser`, zero-key.
- **Calendar** — read/write local `.ics` (`icalendar`); plan mode could emit real events.
- **Mermaid** — vendored mermaid.js in `web/` (same pattern as the vendored KaTeX) +
  `diagram_tool` producing mermaid source.
- **Translation** — Argos Translate (local, OSS) as an offline `translate` tool.

## 8. Proposed M6 milestone split

| Sub-milestone | Contents |
|---|---|
| **M6a — Web + knowledge** | `web_search` / `web_fetch` (ddgs → searxng → brave/tavily chain in config + ledger), `literature_search` (Wikipedia / arXiv / OpenAlex / Semantic Scholar / Crossref), MCP client skeleton (filesystem + sqlite reference servers first) |
| **M6b — Dev workflow** | `git_tool`, `github_tool`, MCP client full |
| **M6c — Local AI** | Ollama provider adapter (scheduler `local` tier), `transcribe` (faster-whisper), `latex_ocr` (pix2tex) incl. scanned-PDF OCR in ingest |
| **M6d — EE depth** | `schematic` (schemdraw), `control_tool` (python-control), `signals_tool` (scipy), `logic_tool`, `powerflow_tool` (pandapower, optional), Anki `.apkg` export, optional `spice_tool` behind availability check |

## 9. Conformance checklist for every new integration

Fits the existing patterns — no new architecture:

1. Tool → `ToolSpec` in the shared registry (schema-validated, workspace-sandboxed,
   4000-char result cap); provider → config block + adapter subclass; search backend →
   config list + ledger counters.
2. Keys only via `.env` → environment; never logged, never committed.
3. Free-tier limits live in `config.yaml`; paid anything stays unreachable under
   `app.allow_paid: false`.
4. New capabilities get offline smoke tests in `eval/` (same as M1–M5) and benchmark
   tasks in the M5 suite.
5. New decisions append to DECISIONS.md: web-search backend chain, MCP client adoption,
   Ollama local tier, GitHub Models removal, schemdraw/control/pandapower EE stack.
