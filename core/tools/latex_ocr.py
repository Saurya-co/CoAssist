"""Image → LaTeX via pix2Tex, with a SymPy sanity check.

`pix2tex` downloads its model weights from Hugging Face on first run, so the
tool degrades gracefully (usable ERROR) when pix2Tex/PIL/torch are missing or
the machine is offline.
"""

from __future__ import annotations

import io
from pathlib import Path

import sympy

from .registry import ToolSpec

try:
    from PIL import Image
except ImportError:  # optional dependency
    Image = None

try:
    from pix2tex.cli import LatexOCR
except ImportError:  # optional dependency
    LatexOCR = None

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}


def ocr_image_bytes(data: bytes) -> str:
    """Return the LaTeX for an image's math content."""
    if LatexOCR is None or Image is None:
        raise RuntimeError(
            "pix2tex/PIL not installed — `pip install pix2tex pillow` to use latex_ocr"
        )
    try:
        model = LatexOCR()  # downloads weights on first run
    except Exception as exc:  # offline / bad weights
        raise RuntimeError(f"pix2tex model unavailable: {exc}") from exc
    img = Image.open(io.BytesIO(data)).convert("RGB")
    return model(img)


def _sympy_check(latex: str) -> str | None:
    """Best-effort LaTeX -> SymPy (antlr4-free subset)."""
    text = latex.strip().strip("$").strip()
    for pair in (r"\left", r"\right", r"\,", r"\ ", r"\displaystyle"):
        text = text.replace(pair, "")
    text = text.replace(r"\frac", "/")  # crude fallback, sympify will likely reject
    try:
        expr = sympy.sympify(text)
        return str(expr)
    except Exception:
        try:
            from sympy.parsing.latex import parse_latex

            return str(parse_latex(latex))
        except Exception:
            return None


def _handler(args: dict) -> str:
    workspace = Path(args.get("_workspace") or Path.cwd()).resolve()
    raw = str(args.get("path", "") or "").strip()
    if not raw:
        return "ERROR: path is required"
    from .files_tool import _safe_path

    try:
        path = _safe_path({"path": raw}, workspace)
    except PermissionError as exc:
        return f"ERROR: {exc}"
    if not path.is_file():
        return f"ERROR: not found: {raw}"
    if path.suffix.lower() not in IMAGE_EXTENSIONS:
        return f"ERROR: {path.suffix} is not a supported image file"
    try:
        latex = ocr_image_bytes(path.read_bytes())
    except RuntimeError as exc:
        return f"ERROR: {exc}"
    except Exception as exc:
        return f"ERROR in latex_ocr: {type(exc).__name__}: {exc}"
    check = _sympy_check(latex)
    lines = [f"latex: {latex}"]
    if check is not None:
        lines.append(f"sympy: {check}")
    else:
        lines.append("sympy: (could not parse as SymPy expression)")
    return "\n".join(lines)


SPEC = ToolSpec(
    name="latex_ocr",
    description=(
        "Convert an image of math (png/jpg/webp/bmp) to LaTeX with pix2tex, "
        "plus a best-effort SymPy parse of the result. Requires pix2tex + "
        "pillow (model weights download from Hugging Face on first run)."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Workspace-relative image file."},
        },
        "required": ["path"],
    },
    handler=_handler,
)
