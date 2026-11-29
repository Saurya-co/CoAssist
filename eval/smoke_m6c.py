"""M6c smoke tests — fully offline (no API key, no network).

    uv run python eval/smoke_m6c.py

Covers: Ollama provider (reachable / unreachable, SSE stream, local tier-3
fallback ordering), transcribe (faster-whisper + ffmpeg, graceful when either
is missing, transcript saved to workspace/transcripts/), latex_ocr (pix2tex
→ LaTeX + SymPy check, graceful when deps missing), scanned-PDF OCR in
study/ingest.py, and registry wiring.
"""

from __future__ import annotations

import base64
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path
import types

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fitz  # pymupdf
import httpx  # noqa: E402
from httpx import MockTransport, Response  # noqa: E402

# ------------------------------------------------------------- stub heavy deps
# (faster-whisper, PIL, pix2tex are optional; stub them so every test stays
# offline and deterministic.)

class _FakeSegment:
    def __init__(self, text: str):
        self.text = text


class _FakeInfo:
    def __init__(self, language: str = "en"):
        self.language = language


class _FakeWhisperModel:
    def __init__(self, *a, **k):
        pass

    def transcribe(self, wav, language=None, beam_size=5, vad_filter=True):
        return (
            iter([_FakeSegment("hello world"), _FakeSegment(" this is a test")]),
            _FakeInfo("en"),
        )


fw = types.ModuleType("faster_whisper")
fw.WhisperModel = _FakeWhisperModel
sys.modules["faster_whisper"] = fw


class _FakeImg:
    def convert(self, mode):
        return self


class _FakeImage:
    @staticmethod
    def open(f):
        return _FakeImg()


pil = types.ModuleType("PIL")
pil.Image = _FakeImage
sys.modules["PIL"] = pil
sys.modules["PIL.Image"] = _FakeImage


class _FakeLatexOCR:
    def __call__(self, img):
        return "x = \\frac{1}{2}"


cli = types.ModuleType("pix2tex.cli")
cli.LatexOCR = _FakeLatexOCR
p2t = types.ModuleType("pix2tex")
p2t.cli = cli
sys.modules["pix2tex"] = p2t
sys.modules["pix2tex.cli"] = cli

# ---------------------------------------------------------------- imports

import core.tools.latex_ocr as loc_mod  # noqa: E402
import core.tools.transcribe_tool as tt_mod  # noqa: E402
from core.config import (  # noqa: E402
    ProviderConfig,
    SchedulerCfg,
    StudyCfg,
    load_config,
)
from core.providers import (  # noqa: E402
    OpenRouterProvider,
)
from core.providers.base import Message, TextDelta  # noqa: E402
from core.providers.ollama import OllamaProvider  # noqa: E402
from core.quota import QuotaLedger  # noqa: E402
from core.scheduler import Scheduler  # noqa: E402
from core.tools import build_default_registry  # noqa: E402
from study.embeddings import HashingStudyEmbedder  # noqa: E402
from study.ingest import ingest_document, ingest_pdf  # noqa: E402
from study.store import StudyStore  # noqa: E402

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


# ---------------------------------------------------------------- fixtures

def ollama_transport(request: httpx.Request) -> Response:
    url = str(request.url)
    if "/api/tags" in url:
        return Response(200, content=b'{"models":[]}', headers={"content-type": "application/json"})
    if "/chat/completions" in url:
        body = (
            b'data: {"choices":[{"delta":{"content":"Hello "}}]}\n'
            b'data: {"choices":[{"delta":{"content":"world"}}]}\n'
            b'data: [DONE]\n'
        )
        return Response(200, content=body, headers={"content-type": "text/event-stream"})
    return Response(404, text="not found")


def failing_transport(request: httpx.Request) -> Response:
    raise httpx.ConnectError("boom")


# ---------------------------------------------------------------- config

def test_config() -> None:
    cfg = load_config()
    oc = cfg.providers["ollama"]
    check("ollama block", oc.base_url == "http://127.0.0.1:11434/v1")
    check("ollama local tier", oc.tier == 3 and oc.capabilities == ["tools"])
    check("ollama no input cap", oc.max_input_tokens is None)
    check("ollama quota", oc.quota.get("requests_per_minute") == 1000)


# ---------------------------------------------------------------- ollama

def test_ollama_configured() -> None:
    cfg = ProviderConfig(
        name="ollama",
        enabled=True,
        base_url="http://127.0.0.1:11434/v1",
        env_key="OLLAMA_API_KEY",
        signup_url="https://ollama.com",
        default_model="qwen3:4b",
        models=["qwen3:4b"],
    )
    p = OllamaProvider(cfg, 10.0, False, transport=MockTransport(ollama_transport))
    check("ollama reachable → configured", p.configured() is True)

    p2 = OllamaProvider(cfg, 10.0, False, transport=MockTransport(failing_transport))
    check("ollama down → not configured", p2.configured() is False)
    check("list_models", p.list_models() == ["qwen3:4b"])


def test_ollama_stream() -> None:
    cfg = ProviderConfig(
        name="ollama",
        enabled=True,
        base_url="http://127.0.0.1:11434/v1",
        env_key="OLLAMA_API_KEY",
        signup_url="https://ollama.com",
        default_model="qwen3:4b",
        models=["qwen3:4b"],
    )
    from core.providers.base import Message

    p = OllamaProvider(cfg, 10.0, False, transport=MockTransport(ollama_transport))
    events = list(p.stream_turn([Message(role="user", content="hello ollama")]))
    texts = [e.text for e in events if isinstance(e, TextDelta)]
    check("ollama stream deltas", "".join(texts) == "Hello world", str(texts))
    check("ollama ttft recorded", p.last_ttft_ms is not None and p.last_ttft_ms > 0)
    check("ollama latency recorded", p.last_latency_ms is not None and p.last_latency_ms > 0)
    check("ollama usage estimate", p.last_usage is not None and p.last_usage["prompt_tokens"] >= 0)


# ---------------------------------------------------------------- scheduler

def test_scheduler_local_tier() -> None:
    os.environ["OPENROUTER_API_KEY"] = "test-key"
    try:
        rpcfg = ProviderConfig(
            name="openrouter",
            enabled=True,
            base_url="https://openrouter.ai/api/v1",
            env_key="OPENROUTER_API_KEY",
            signup_url="https://openrouter.ai/keys",
            default_model="m",
            models=["m"],
            tier=2,
            capabilities=["tools"],
            quota={"requests_per_minute": 20, "requests_per_day": 50},
        )
        opcfg = ProviderConfig(
            name="ollama",
            enabled=True,
            base_url="http://127.0.0.1:11434/v1",
            env_key="OLLAMA_API_KEY",
            signup_url="https://ollama.com",
            default_model="qwen3:4b",
            models=["qwen3:4b"],
            tier=3,
            capabilities=["tools"],
            max_input_tokens=None,
            quota={"requests_per_minute": 1000, "requests_per_day": 100000},
        )
        rp = OpenRouterProvider(rpcfg, 10.0, False)
        op = OllamaProvider(opcfg, 10.0, False, transport=MockTransport(ollama_transport))
        ledger = QuotaLedger(Path(tempfile.mkdtemp()) / "ledger.db")
        sched = Scheduler(
            {"openrouter": rp, "ollama": op},
            ["openrouter"],
            ledger,
            SchedulerCfg(),
            provider_cfgs={"openrouter": rpcfg, "ollama": opcfg},
        )
        check("remote before local fallback", sched.pick() is rp)
        check("order puts ollama last", sched.order[-1] == "ollama")

        del os.environ["OPENROUTER_API_KEY"]
        check("local fallback when remotes unconfigured", sched.pick() is op)

        op_bad = OllamaProvider(opcfg, 10.0, False, transport=MockTransport(failing_transport))
        sched_bad = Scheduler(
            {"ollama": op_bad},
            [],
            ledger,
            SchedulerCfg(),
            provider_cfgs={"ollama": opcfg},
        )
        check("nothing configured → None", sched_bad.pick() is None)
    finally:
        os.environ.pop("OPENROUTER_API_KEY", None)


# ---------------------------------------------------------------- transcribe

def _write_ffmpeg_shim(tmp: Path) -> Path:
    shim = tmp / "ffmpeg"
    shim.write_text(
        "#!/usr/bin/env python3\nimport sys\nopen(sys.argv[-1], 'w').close()\n",
        encoding="utf-8",
    )
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    return shim


def test_transcribe_registered(tmp: Path) -> None:
    registry = build_default_registry(tmp)
    check("transcribe registered", "transcribe" in registry.names())
    check("latex_ocr registered", "latex_ocr" in registry.names())


def test_transcribe_stubbed(tmp: Path) -> None:
    (tmp / "audio.mp3").write_bytes(b"fake audio")
    shim = _write_ffmpeg_shim(tmp)
    saved_ffmpeg = tt_mod._ffmpeg_path
    tt_mod._ffmpeg_path = lambda: str(shim)
    try:
        registry = build_default_registry(tmp)
        result = registry.execute(
            "transcribe", {"path": "audio.mp3", "model": "base", "language": "en"}
        )
        check("transcribe text", "hello world this is a test" in result, result)
        check(
            "transcript saved",
            (tmp / "transcripts" / "audio.txt").read_text() == "hello world this is a test",
        )
    finally:
        tt_mod._ffmpeg_path = saved_ffmpeg


def test_transcribe_missing_dep(tmp: Path) -> None:
    (tmp / "audio.mp3").write_bytes(b"fake audio")
    saved = tt_mod.WhisperModel
    tt_mod.WhisperModel = None
    try:
        registry = build_default_registry(tmp)
        result = registry.execute("transcribe", {"path": "audio.mp3"})
        check("missing faster-whisper → ERROR", result.startswith("ERROR: faster-whisper is not installed"), result)
    finally:
        tt_mod.WhisperModel = saved


def test_transcribe_missing_ffmpeg(tmp: Path) -> None:
    (tmp / "audio.mp3").write_bytes(b"fake audio")
    saved = tt_mod._ffmpeg_path
    tt_mod._ffmpeg_path = lambda: None
    try:
        registry = build_default_registry(tmp)
        result = registry.execute("transcribe", {"path": "audio.mp3"})
        check("missing ffmpeg → ERROR", result.startswith("ERROR: ffmpeg not found"), result)
    finally:
        tt_mod._ffmpeg_path = saved


def test_transcribe_traversal(tmp: Path) -> None:
    registry = build_default_registry(tmp)
    result = registry.execute("transcribe", {"path": "../secret.mp3"})
    check("path escape rejected", result.startswith("ERROR:"), result)


# ---------------------------------------------------------------- latex_ocr

def test_latex_ocr_stubbed(tmp: Path) -> None:
    (tmp / "img.png").write_bytes(b"fake image")
    registry = build_default_registry(tmp)
    result = registry.execute("latex_ocr", {"path": "img.png"})
    check("latex_ocr result", "x = \\frac{1}{2}" in result, result)
    check("latex_ocr sympy line", "sympy:" in result, result)


def test_latex_ocr_sympy_check() -> None:
    check("sympy parse works", loc_mod._sympy_check("2*x + 1") == "2*x + 1")
    check("sympy parse fails gracefully", loc_mod._sympy_check("\\frac{1}{2}") is None)


def test_latex_ocr_missing_dep(tmp: Path) -> None:
    (tmp / "img.png").write_bytes(b"fake image")
    saved_img, saved_ocr = loc_mod.Image, loc_mod.LatexOCR
    loc_mod.Image = None
    try:
        registry = build_default_registry(tmp)
        result = registry.execute("latex_ocr", {"path": "img.png"})
        check("missing pix2tex/PIL → ERROR", result.startswith("ERROR: pix2tex/PIL not installed"), result)
    finally:
        loc_mod.Image, loc_mod.LatexOCR = saved_img, saved_ocr


# ---------------------------------------------------------------- ingest OCR

def test_ingest_scanned_pdf_ocr(tmp: Path) -> None:
    doc = fitz.open()
    doc.new_page()  # textless page → treated as scanned
    pdf = tmp / "scanned.pdf"
    doc.save(pdf)
    doc.close()

    store = StudyStore(tmp / "study.db", enable_vec=False)
    embedder = HashingStudyEmbedder()
    cfg = StudyCfg(db_path=tmp / "study.db")
    summary = ingest_pdf(pdf, store, embedder, cfg, force=True)
    store.close()
    check("scanned pdf ingested", summary["chunks"] >= 1, str(summary))
    check("ocr_pages counted", summary["ocr_pages"] == 1, str(summary))


def test_audio_ingests_into_study(tmp: Path) -> None:
    shim = _write_ffmpeg_shim(tmp)
    saved_ffmpeg = tt_mod._ffmpeg_path
    tt_mod._ffmpeg_path = lambda: str(shim)
    try:
        audio = tmp / "lecture.mp3"
        audio.write_bytes(b"fake audio")
        store = StudyStore(tmp / "study.db", enable_vec=False)
        embedder = HashingStudyEmbedder()
        cfg = StudyCfg(db_path=tmp / "study.db")
        summary = ingest_document(audio, store, embedder, cfg, force=True)
        check("audio ingested", summary["chunks"] >= 1, str(summary))
        check("audio title", summary["title"] == "lecture", str(summary))
        check("audio pages == 1", summary["pages"] == 1, str(summary))
        store.close()
    finally:
        tt_mod._ffmpeg_path = saved_ffmpeg


def test_image_ingests_into_study(tmp: Path) -> None:
    image = tmp / "formula.png"
    image.write_bytes(b"fake image")
    store = StudyStore(tmp / "study2.db", enable_vec=False)
    embedder = HashingStudyEmbedder()
    cfg = StudyCfg(db_path=tmp / "study2.db")
    summary = ingest_document(image, store, embedder, cfg, force=True)
    check("image ingested", summary["chunks"] >= 1, str(summary))
    check("image title", summary["title"] == "formula", str(summary))
    check("image pages == 1", summary["pages"] == 1, str(summary))
    store.close()


def test_transcript_feeds_rag(tmp: Path) -> None:
    """A transcript written by the transcribe tool must be ingestible (M6c)."""
    transcript = tmp / "lecture.txt"
    transcript.write_text(
        "Lecture 3: Thevenin theorem. An equivalent voltage source in series "
        "with an equivalent resistance.\f"
        "Second part: Norton theorem is the current-source dual.",
        encoding="utf-8",
    )
    store = StudyStore(tmp / "rag.db", enable_vec=False)
    embedder = HashingStudyEmbedder()
    cfg = StudyCfg(db_path=tmp / "rag.db")
    summary = ingest_document(transcript, store, embedder, cfg, force=True)
    check("transcript ingested", summary["chunks"] >= 1, str(summary))
    check("transcript pages", summary["pages"] == 2, str(summary))
    check("transcript title", summary["title"] == "lecture", str(summary))
    check("chunks stored", store.stats()["chunks"] >= 1, str(store.stats()))
    store.close()


# ---------------------------------------------------------------- main

def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m6c_"))
    try:
        test_config()
        test_ollama_configured()
        test_ollama_stream()
        test_scheduler_local_tier()
        test_transcribe_registered(tmp)
        test_transcribe_stubbed(tmp)
        test_transcribe_missing_dep(tmp)
        test_transcribe_missing_ffmpeg(tmp)
        test_transcribe_traversal(tmp)
        test_latex_ocr_stubbed(tmp)
        test_latex_ocr_sympy_check()
        test_latex_ocr_missing_dep(tmp)
        test_ingest_scanned_pdf_ocr(tmp)
        test_transcript_feeds_rag(tmp)
        test_audio_ingests_into_study(tmp)
        test_image_ingests_into_study(tmp)
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
