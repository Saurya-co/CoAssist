"""Document generation (Claude-style artifacts) with Word/PDF export.

Generates HTML documents in the workspace, then exports the same content to
Word (.docx — minimal OOXML zip written with `zipfile`) or PDF (via
matplotlib's Agg backend). Word and PDF are therefore available without
extra third-party packages.
"""

from __future__ import annotations

import html as html_lib
import re
import textwrap
import zipfile
from pathlib import Path

from .files_tool import _safe_path
from .registry import ToolSpec

MAX_CHARS = 200_000


def _workspace_path(args: dict) -> Path:
    return _safe_path(args, Path(str(args.get("_workspace") or Path.cwd())))


def _extract_text(content: str) -> str:
    """Plain text from HTML or Markdown-ish content."""
    text = re.sub(r"<br\s*/?>", "\n", content)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = html_lib.unescape(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines)


def _read_doc(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    return text[:MAX_CHARS]


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _write_docx(path: Path, paragraphs: list[str]) -> None:
    """Write a minimal but valid Word (.docx) document."""
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.wordprocessingml.'
        'document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns='
        '"http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/office'
        'Document/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    body = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{_esc(p)}</w:t></w:r></w:p>'
        for p in paragraphs
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{w_ns}"><w:body>{body}</w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document)


def _write_pdf(path: Path, text: str) -> None:
    """Render plain text to PDF with matplotlib (Agg backend)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(8.5, 11))
    lines = textwrap.wrap(text, width=100) if text else []
    for i, line in enumerate(lines[:200], start=1):
        y = 0.95 - i * 0.011
        if y < 0.02:
            break
        fig.text(0.05, y, line, fontsize=10, family="monospace")
    fig.savefig(path, dpi=100)
    plt.close(fig)


def _generate(args: dict) -> str:
    path = _workspace_path(args)
    content = str(args.get("content", "") or "")
    if not content.strip():
        return "ERROR: 'content' is required for action='generate'."
    if len(content) > MAX_CHARS:
        content = content[:MAX_CHARS]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"Generated {path.name} ({len(content)} chars, saved to {path})."


def _export_word(args: dict) -> str:
    path = _workspace_path(args)
    out = path.with_suffix(".docx")
    _write_docx(out, _extract_text(_read_doc(path)).splitlines())
    return f"Exported {path.name} to Word: {out}"


def _export_pdf(args: dict) -> str:
    path = _workspace_path(args)
    out = path.with_suffix(".pdf")
    _write_pdf(out, _extract_text(_read_doc(path)))
    return f"Exported {path.name} to PDF: {out}"


def _handler(args: dict) -> str:
    action = str(args.get("action", "generate"))
    fn = {
        "generate": _generate,
        "export_word": _export_word,
        "export_pdf": _export_pdf,
    }.get(action)
    if fn is None:
        return (
            f"ERROR: unknown action '{action}'. "
            "Use one of: generate, export_word, export_pdf."
        )
    try:
        return fn(args)
    except Exception as exc:  # tools must never crash the agent loop
        return f"ERROR in doc_tool: {type(exc).__name__}: {exc}"


SPEC = ToolSpec(
    name="doc_tool",
    description=(
        "Generate documents as HTML artifacts in the workspace, then export "
        "them as Word (.docx) or PDF. Use when the user asks for a document, "
        "report, or paper to write or save: generate with action='generate', "
        "then export_word/export_pdf to convert the same document."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["generate", "export_word", "export_pdf"],
            },
            "path": {
                "type": "string",
                "description": "Workspace-relative path of the document (e.g. 'report.html').",
            },
            "content": {
                "type": "string",
                "description": "HTML/Markdown document content for action='generate'.",
            },
        },
        "required": ["action", "path"],
    },
    handler=_handler,
)
