"""Readable rendering of assistant replies.

Model output is markdown-ish but rarely clean.  Bullets arrive as ``.`` or
``•``, equations use ``\\[ ... \\]`` / ``$ ... $`` delimiters, and JSON escaping
regularly eats backslashes (``\\text`` becomes a tab).  :func:`render_reply`
cleans the text up, renders it with markdown2 and parks every equation in a
placeholder so the browser can typeset it with KaTeX.

The result is plain HTML: the caller decides how to insert it (``ui.html``
keeps the client-side DOMPurify sanitiser enabled).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, replace

import markdown2

# markdown2 extras.  ``breaks`` keeps the line structure of prose replies,
# ``middle-word-em`` stops snake_case identifiers turning into italics and
# ``smarty-pants`` gives the text proper typography.
MARKDOWN_EXTRAS: dict[str, dict] = {
    "fenced-code-blocks": {},
    "tables": {},
    "breaks": {"on_newline": True},
    "middle-word-em": {},
    "strike": {},
    "smarty-pants": {},
}

# ---------------------------------------------------------------------------
# source clean-up
# ---------------------------------------------------------------------------

# Bullets the models use that markdown does not understand.
_BULLET_RE = re.compile(
    r"^(?P<indent>[ \t]{0,8})(?P<bullet>[.·•‣∙⁃])(?P<space>[ \t]+)(?=\S)",
    re.MULTILINE,
)
# "1) item" is a common alternative to "1. item".
_ORDERED_RE = re.compile(
    r"^(?P<indent>[ \t]{0,8})(?P<number>\d{1,2})\)(?P<space>[ \t]+)(?=\S)",
    re.MULTILINE,
)
# Raw HTML the model should never get away with; DOMPurify would strip it
# anyway, but ``ui.html`` refuses content containing a closing script tag.
_UNSAFE_TAG_RE = re.compile(
    r"</?(?:script|style|iframe|object|embed|form|meta|link)\b[^>]*>",
    re.IGNORECASE,
)
# Inline event handlers (``onclick=``, ``onerror=`` …) and ``javascript:``
# URLs are stripped before the text reaches the browser.
_EVENT_ATTR_RE = re.compile(
    r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
_JS_URL_RE = re.compile(
    r"""\s+(?:href|src|xlink:href)\s*=\s*(?:"\s*javascript:[^"]*"|'\s*javascript:[^']*')""",
    re.IGNORECASE,
)

# Fenced code blocks and inline code spans: their contents are examples, not
# prose, so equations inside them must stay literal.
_CODE_FENCE_RE = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^[ \t]*(?P=fence)[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")

# ---------------------------------------------------------------------------
# equations
# ---------------------------------------------------------------------------

_DISPLAY_PATTERNS = (
    re.compile(r"\$\$(?P<tex>.+?)\$\$", re.DOTALL),
    re.compile(r"\\\[(?P<tex>.+?)\\\]", re.DOTALL),
    # The whole environment is kept — ``align`` needs ``&`` and ``\\`` to
    # work, so only the wrapper could be dropped, never the body.
    re.compile(
        r"(?P<tex>\\begin\{(?P<env>equation|align|aligned|alignedat|gather|"
        r"gathered|multline|eqnarray|cases|dcases|rcases|array|matrix|"
        r"pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|split)\*?\}"
        r".+?"
        r"\\end\{(?P=env)\*?\})",
        re.DOTALL,
    ),
)
_INLINE_PATTERNS = (
    re.compile(r"\\\((?P<tex>.+?)\\\)", re.DOTALL),
    # ``$x$`` but not ``$5 and $10`` (currency) and not ``$$`` display math.
    re.compile(r"(?<![\\$])\$(?!\s)(?P<tex>[^$\n]{1,400}?)(?<!\s)\$(?!\$)"),
)
# Models also write display math as a bare ``[ ... ]`` line.  It is only
# treated as an equation when the content really looks like TeX, so plain
# citations such as ``[1]`` or ``[Smith 2020]`` stay untouched.
_BARE_BRACKET_RE = re.compile(r"\[(?P<tex>[^\[\]]{1,600})\]")
_TEX_COMMAND_RE = re.compile(r"\\[A-Za-z]+")
_TEX_SCRIPT_RE = re.compile(r"[A-Za-z0-9]\s*[_^]\s*[A-Za-z0-9{]")

# Commands that take a braced argument, e.g. ``\frac{a}{b}``.
_TEX_BRACE_COMMANDS = (
    "text", "textrm", "textbf", "textit", "textsf", "texttt",
    "mathrm", "mathbf", "mathit", "mathsf", "mathtt", "mathcal", "mathbb",
    "operatorname", "frac", "dfrac", "tfrac", "cfrac", "sqrt", "overline",
    "underline", "widehat", "widetilde", "overline", "boxed", "color",
    "textcolor", "begin", "end", "left", "right", "hat", "bar", "vec",
    "dot", "ddot", "tilde", "label", "ref", "align", "aligned", "split",
    "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "array",
)
# Commands used on their own, e.g. ``\sum`` or ``\alpha``.
_TEX_SYMBOL_COMMANDS = (
    "times", "cdot", "pm", "mp", "div", "approx", "neq", "ne", "leq", "le",
    "geq", "ge", "equiv", "sim", "simeq", "propto", "infty", "partial",
    "nabla", "int", "iint", "iiint", "oint", "sum", "prod", "lim", "log",
    "ln", "lg", "exp", "sin", "cos", "tan", "cot", "sec", "csc", "arcsin",
    "arccos", "arctan", "max", "min", "sup", "inf", "arg", "deg", "det",
    "dim", "ker", "in", "alpha", "beta", "gamma", "delta", "epsilon",
    "varepsilon", "zeta", "eta", "theta", "vartheta", "iota", "kappa",
    "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon",
    "phi", "varphi", "chi", "psi", "omega", "Gamma", "Delta", "Theta",
    "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega",
)

_BRACE_COMMAND_RE = re.compile(
    r"(?<![\\a-z])(" + "|".join(_TEX_BRACE_COMMANDS) + r")\s*\{"
)
_SYMBOL_COMMAND_RE = re.compile(
    r"(?<![\\A-Za-z0-9{])("
    + "|".join(_TEX_SYMBOL_COMMANDS)
    + r")(?![A-Za-z0-9}])"
)


@dataclass(frozen=True)
class Equation:
    """One equation extracted from a reply."""

    tex: str
    display: bool
    placeholder: str

    def to_html(self) -> str:
        css = "math-block" if self.display else "math-inline"
        return f'<span class="{css}">{html.escape(self.tex)}</span>'


def normalize_source(text: str) -> str:
    """Repair the small syntax mistakes models make in prose."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _UNSAFE_TAG_RE.sub("", text)
    text = _EVENT_ATTR_RE.sub("", text)
    text = _JS_URL_RE.sub("", text)
    text = _ORDERED_RE.sub(
        lambda match: f"{match.group('indent')}{match.group('number')}. ", text
    )
    text = _BULLET_RE.sub(lambda match: f"{match.group('indent')}- ", text)
    return text


def _mask_code(text: str) -> tuple[str, dict[str, str]]:
    """Replace code blocks with placeholders so their content is left alone.

    Equations written inside a code sample (``$x^2$``) are examples, not
    prose — they must stay literal.  The placeholders are put back right
    after the equation pass, so markdown still renders the code as code.
    """
    blocks: dict[str, str] = {}
    index = 0

    def store(match: re.Match[str]) -> str:
        nonlocal index
        token = f"xXcodeblock{index}xX"
        blocks[token] = match.group(0)
        index += 1
        return token

    text = _CODE_FENCE_RE.sub(store, text)
    text = _INLINE_CODE_RE.sub(store, text)
    return text, blocks


def _unmask_code(text: str, blocks: dict[str, str]) -> str:
    """Put the masked code blocks back."""
    for token, block in blocks.items():
        text = text.replace(token, block)
    return text


def _looks_like_tex(text: str) -> bool:
    """True when the fragment is an equation rather than a citation."""
    stripped = text.strip()
    if not stripped:
        return False
    if _TEX_COMMAND_RE.search(stripped):
        return True
    # Subscripts/superscripts only count when the fragment is compact, so
    # references such as ``[Eq. 2_1]`` are not mistaken for equations.
    if " " not in stripped and _TEX_SCRIPT_RE.search(stripped):
        return True
    return False


def _extract_equations(text: str) -> tuple[str, list[Equation]]:
    """Replace every equation with a placeholder and return the equations."""
    equations: list[Equation] = []

    def store(match: re.Match[str], display: bool) -> str:
        token = f"xXequation{len(equations)}xX"
        equations.append(
            Equation(
                tex=match.group("tex").strip(),
                display=display,
                placeholder=token,
            )
        )
        return token

    def bare(match: re.Match[str]) -> str:
        if not _looks_like_tex(match.group("tex")):
            return match.group(0)
        line_start = masked.rfind("\n", 0, match.start()) + 1
        line_end = masked.find("\n", match.end())
        if line_end < 0:
            line_end = len(masked)
        standalone = (
            not masked[line_start : match.start()].strip()
            and not masked[match.end() : line_end].strip()
        )
        return store(match, standalone)

    # Code samples are masked first: an equation inside a code block is an
    # example, not prose, so it must stay literal.
    masked, blocks = _mask_code(text)
    for pattern in _DISPLAY_PATTERNS:
        masked = pattern.sub(lambda match: store(match, True), masked)
    for pattern in _INLINE_PATTERNS:
        masked = pattern.sub(lambda match: store(match, False), masked)
    masked = _BARE_BRACKET_RE.sub(bare, masked)
    return _unmask_code(masked, blocks), equations


_BLOCK_SPAN_RE = re.compile(
    r'<span class="math-block">.*?</span>', re.DOTALL
)
_PARAGRAPH_RE = re.compile(r"<p>(.*?)</p>", re.DOTALL)


def _hoist_blocks(html: str) -> str:
    """Move block equations out of the paragraph that contains them.

    markdown2 keeps a lone ``$$…$$`` line inside the surrounding paragraph
    when the model did not leave a blank line around it.  A display equation
    inside a paragraph breaks the vertical rhythm, so it is lifted out and
    the surrounding text is split into separate paragraphs.
    """

    def rewrite(match: re.Match[str]) -> str:
        inner = match.group(1)
        if '<span class="math-block">' not in inner:
            return match.group(0)
        parts = _BLOCK_SPAN_RE.split(inner)
        blocks = _BLOCK_SPAN_RE.findall(inner)
        out: list[str] = []
        for index, part in enumerate(parts):
            if index:
                out.append(blocks[index - 1])
            if part.strip():
                out.append(f"<p>{part.strip()}</p>")
        return "".join(out)

    return _PARAGRAPH_RE.sub(rewrite, html)


def _balance_braces(tex: str) -> str:
    """Drop closing braces that never opened and close the ones left open."""
    out: list[str] = []
    depth = 0
    for char in tex:
        if char == "{":
            depth += 1
        elif char == "}":
            if depth == 0:
                continue
            depth -= 1
        out.append(char)
    if depth > 0:
        out.append("}" * depth)
    return "".join(out)


def repair_tex(tex: str) -> str:
    """Restore LaTeX commands mangled by escaping or truncation."""
    # ``\text`` in JSON arrives as a tab character.
    tex = tex.replace("\t", "\\")
    tex = _BRACE_COMMAND_RE.sub(r"\\\1{", tex)
    tex = _SYMBOL_COMMAND_RE.sub(r"\\\1", tex)
    return _balance_braces(tex)


def render_reply(text: str) -> str:
    """Render an assistant reply as HTML.

    The HTML contains ``span.math-inline`` / ``span.math-block`` elements
    whose text is the raw TeX source; the browser replaces them with KaTeX
    output (see ``web/main.py``).  If KaTeX is unavailable the equation stays
    readable as plain text.
    """
    if not text:
        return ""
    source = normalize_source(text)
    prepared, equations = _extract_equations(source)
    repaired = [
        replace(equation, tex=repair_tex(equation.tex)) for equation in equations
    ]
    rendered = markdown2.markdown(prepared, extras=MARKDOWN_EXTRAS)
    for equation in repaired:
        block = equation.to_html()
        if equation.display:
            # A display equation that owns its paragraph should not stay
            # wrapped in ``<p>`` — otherwise it inherits paragraph spacing.
            rendered = rendered.replace(f"<p>{equation.placeholder}</p>", block)
        rendered = rendered.replace(equation.placeholder, block)
    return _hoist_blocks(rendered)


def render_inline(text: str) -> str:
    """Render a short dynamic label without the outer paragraph wrapper.

    Plan/Progress panels put topic names and status lines inside chips and
    compact rows.  ``render_reply`` is still used so markdown and equations
    behave consistently, but a single paragraph is unwrapped so the label
    keeps the surrounding line box.
    """
    rendered = render_reply(text or "")
    match = re.fullmatch(r"\s*<p>(.*?)</p>\s*", rendered, re.DOTALL)
    return match.group(1) if match else rendered


def has_equation(text: str) -> bool:
    """True when the text contains something worth typesetting."""
    _, equations = _extract_equations(normalize_source(text))
    return bool(equations)
