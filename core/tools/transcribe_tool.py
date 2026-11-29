"""Audio/video transcription via faster-whisper (CPU, int8).

Transcribes a media file inside the workspace and saves the full transcript
to `workspace/transcripts/<name>.txt` so it can feed the study RAG pipeline
(ingest that .txt, or point `rag_search` at it once the connector lands).

Heavy deps are optional: without `faster-whisper` and `ffmpeg` the tool
returns a usable ERROR instead of crashing the agent.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    from faster_whisper import WhisperModel
except ImportError:  # optional dependency
    WhisperModel = None

from .files_tool import _safe_path
from .registry import ToolSpec

DEFAULT_MODEL = "base"
MODELS = ("tiny", "base", "small", "medium", "large-v1", "large-v2", "large-v3", "large")
MEDIA_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".wma", ".mp4", ".mov", ".mkv", ".webm"}
FFMPEG_TIMEOUT = 300


def _model_name(raw: str) -> str:
    name = str(raw or DEFAULT_MODEL).strip().lower()
    if name not in MODELS:
        raise ValueError(
            f"unknown model {name!r} — use one of {', '.join(MODELS)}"
        )
    return name


def _ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def _to_wav(ffmpeg: str, src: Path, dst: Path) -> None:
    subprocess.run(
        [
            ffmpeg, "-v", "error", "-hide_banner", "-nostats",
            "-i", str(src), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
            "-f", "wav", "-y", str(dst),
        ],
        capture_output=True,
        timeout=FFMPEG_TIMEOUT,
        check=True,
    )


def _transcribe(
    path: Path,
    model: str = DEFAULT_MODEL,
    language: str | None = None,
    *,
    ffmpeg: str | None = None,
    model_class: type | None = None,
) -> str:
    Whisper = model_class or WhisperModel
    if Whisper is None:
        raise RuntimeError(
            "faster-whisper is not installed — `pip install faster-whisper` "
            "(and ffmpeg on PATH) to use transcribe"
        )
    fmpeg = ffmpeg or _ffmpeg_path()
    if not fmpeg:
        raise RuntimeError(
            "ffmpeg not found on PATH — install ffmpeg to use transcribe"
        )
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        _to_wav(fmpeg, path, wav)
        asr = Whisper(model, device="cpu", compute_type="int8")
        segments, info = asr.transcribe(
            str(wav), language=language, beam_size=5, vad_filter=True
        )
        segs = list(segments)
        text = "".join(seg.text for seg in segs).strip()
    return text, getattr(info, "language", "?"), len(segs)


def _handler(args: dict) -> str:
    workspace = Path(args.get("_workspace") or Path.cwd()).resolve()
    raw = str(args.get("path", "") or "").strip()
    if not raw:
        return "ERROR: path is required"
    try:
        path = _safe_path({"path": raw}, workspace)
    except PermissionError as exc:
        return f"ERROR: {exc}"
    if not path.is_file():
        return f"ERROR: not found: {raw}"
    if path.suffix.lower() not in MEDIA_EXTENSIONS:
        return f"ERROR: {path.suffix} is not a supported media file"
    try:
        model = _model_name(args.get("model"))
    except ValueError as exc:
        return f"ERROR: {exc}"
    language = args.get("language") or None
    if language and len(str(language)) != 2:
        return "ERROR: language must be an ISO-639-1 code (e.g. 'en')"
    try:
        text, lang, n_segments = _transcribe(path, model, language)
    except RuntimeError as exc:
        return f"ERROR: {exc}"
    except Exception as exc:  # ffmpeg / model errors surface as tool errors
        return f"ERROR in transcribe: {type(exc).__name__}: {exc}"

    out_dir = workspace / "transcripts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{path.stem}.txt"
    out.write_text(text, encoding="utf-8")
    rel = out.relative_to(workspace)
    summary = (
        f"transcribed {path.name} ({n_segments} segments, language={lang}) "
        f"→ {rel}  (full text saved to {rel})"
    )
    result = summary + "\n\n" + text
    if len(result) > 4000:
        result = result[:4000] + f"\n...[truncated, full text in {rel}]"
    return result


SPEC = ToolSpec(
    name="transcribe",
    description=(
        "Transcribe audio/video (mp3/wav/m4a/mp4/…) inside the workspace with "
        "faster-whisper on CPU (int8). Full text is saved to "
        "workspace/transcripts/<name>.txt for ingestion into the study RAG "
        "pipeline. Requires faster-whisper + ffmpeg."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Workspace-relative media file to transcribe."},
            "model": {
                "type": "string",
                "enum": list(MODELS),
                "description": f"Whisper model size (default {DEFAULT_MODEL}).",
            },
            "language": {
                "type": "string",
                "description": "ISO-639-1 language code (auto-detect when omitted).",
            },
        },
        "required": ["path"],
    },
    handler=_handler,
)
