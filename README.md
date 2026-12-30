# CoAssist

**Free-first agentic AI and EE study companion with deterministic circuit tools and local textbook RAG.**

CoAssist combines an AI assistant with Electrical Engineering tools and local-first study features—designed for `$0` operating cost.

## Features

- **Free-first routing:** free-tier providers, quota-aware failover, and a hard `$0` guard.
- **Deterministic EE math:** circuit analysis, phasors, RK4 simulation, and plots using SymPy, Pint, and Matplotlib.
- **Local study library:** textbooks stay on your machine; only relevant passages are sent to the model.
- **Study modes:** `solve`, `tutor`, `quiz`, and `plan`.
- **Two interfaces:** NiceGUI desktop app and terminal CLI.

## Quick Start

Requires **Python 3.12+** and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Saurya-co/CoAssist.git
cd CoAssist
uv sync
```

Create your environment file:

```bash
# macOS / Linux
cp .env.example .env
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

Add at least one free API key to `.env`, or leave the keys empty and use a local Ollama instance.

Run CoAssist:

```bash
uv run agentic-web   # desktop app
uv run agentic       # terminal CLI
```

Ingest study material:

```bash
uv run agentic-ingest "path/to/circuits.pdf"
```

## Stack

Python 3.12 · NiceGUI · pywebview · SymPy · SQLite · uv

## License

[MIT License](LICENSE)
