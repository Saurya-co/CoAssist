"""Web smoke tests — fully offline (no API key needed).

    uv run python eval/smoke_web.py

Covers the reply renderer: markdown structure, bullet normalisation, LaTeX
repair, equation extraction (inline vs. display), code-block protection and
the sanitiser rules that keep model output safe to insert into the page.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web.formatting import (  # noqa: E402
    has_equation,
    normalize_source,
    render_inline,
    render_reply,
)

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="smoke-web-"))

    # ---------------------------------------------------------------- bullets
    html = render_reply(". first item\n. second item\n")
    check("dot bullets become a list", "<ul>" in html and html.count("<li>") == 2)

    html = render_reply("• first item\n‣ second item\n")
    check("unicode bullets become a list", "<ul>" in html and html.count("<li>") == 2)

    html = render_reply("1) first step\n2) second step\n")
    check("parenthesised numbers become an ordered list", "<ol>" in html)

    html = render_reply(". item")
    check("single dot bullet still normalises", html.strip().startswith("<ul>"))

    html = render_reply("Sentence ends. Next line")
    check("a full stop mid-line is not a bullet", "<li>" not in html)

    # --------------------------------------------------------------- headings
    html = render_reply("# Title\n\nBody text\n")
    check("headings render", "<h1>Title</h1>" in html)

    # ------------------------------------------------------------------ maths
    html = render_reply("The value is $E = mc^2$ in vacuum.")
    check(
        "inline dollar equation",
        '<span class="math-inline">E = mc^2</span>' in html,
    )
    check("inline equation stays in the paragraph", "<p>" in html)

    html = render_reply("Result:\n\n$$\\int_0^1 x^2 dx = \\frac{1}{3}$$\n\nDone.")
    check("display dollar equation", '<span class="math-block">' in html)
    check("display equation is not inside a paragraph", "<p>xXequation" not in html)

    html = render_reply("Inline \\(x^2\\) math.")
    check("inline bracket equation", '<span class="math-inline">x^2</span>' in html)

    html = render_reply("Display \\[x^2\\] math.")
    check("display bracket equation", '<span class="math-block">x^2</span>' in html)

    # The exact shape the models produce: a bracket equation on its own line.
    html = render_reply("Ratio:\n\n[\\frac{V_A}{V_B}]\n\nThat is it.")
    check(
        "standalone bracket equation is a display block",
        '<span class="math-block">\\frac{V_A}{V_B}</span>' in html,
    )

    html = render_reply("The ratio is [\\frac{V_A}{V_B}] exactly.")
    check(
        "bracket equation inside a sentence is inline",
        '<span class="math-inline">\\frac{V_A}{V_B}</span>' in html,
    )

    html = render_reply("As shown in [Smith 2020] and [1], it holds.")
    check("citations stay text", "<span class=\"math" not in html)

    # Environments keep their wrapper — ``align`` needs ``&`` and ``\\``.
    html = render_reply(
        "\\begin{align}\na &= b + c \\\\\nd &= e\n\\end{align}"
    )
    check("align environment is kept whole", "\\begin{align}" in html)
    check("align environment is a display block", "math-block" in html)

    html = render_reply(
        "\\begin{cases}\nx & x > 0 \\\\\n-x & x \\le 0\n\\end{cases}"
    )
    check("cases environment is kept whole", "\\begin{cases}" in html)

    # -------------------------------------------------------- inline renderer
    html = render_inline("Simple label")
    check("inline renderer drops the paragraph", html == "Simple label", html)

    html = render_inline("Label with $x^2$")
    check("inline renderer keeps equations", "math-inline" in html, html)

    # ------------------------------------------------------------ latex repair
    html = render_reply("[\\frac{V_Atext{sec}}}{V_{text{pri}}}]")
    check(
        "lost backslashes are restored",
        '\\frac{V_A\\text{sec}}{V_{\\text{pri}}}' in html,
        html,
    )

    html = render_reply("$\\frac{a}{$")
    check("unbalanced braces are closed", html.count("{") == html.count("}"), html)

    # ----------------------------------------------------------- code samples
    html = render_reply("```\n$x^2$\n```\n")
    check("equations inside code stay literal", "math-inline" not in html)
    check("code block is still a code block", "<pre>" in html)

    html = render_reply("Use `a + b` in the sum.")
    check("inline code stays inline", "<code>a + b</code>" in html)

    # ------------------------------------------------------------- sanitising
    html = render_reply("before <script>alert('x')</script> after")
    check("script tags are removed", "<script" not in html.lower())

    html = render_reply('<img src=x onerror="alert(1)">')
    check("event handlers are removed", "onerror" not in html.lower())

    html = render_reply('<a href="javascript:alert(1)">x</a>')
    check("javascript URLs are removed", "javascript:" not in html.lower())

    # ----------------------------------------------------------- source fixes
    check(
        "unsafe tags stripped from the source",
        "<script" not in normalize_source("<script>x</script>").lower(),
    )
    check("has_equation is false for prose", has_equation("just words") is False)
    check("has_equation is true for maths", has_equation("$x$") is True)

    # --------------------------------------------------------------- plumbing
    html = render_reply("")
    check("empty reply renders empty", html.strip() == "")

    html = render_reply("| a | b |\n|---|---|\n| 1 | 2 |")
    check("tables render", "<table>" in html)

    html = render_reply("[Click](https://example.com)")
    check("links render", 'href="https://example.com"' in html)

    # ------------------------------------------------------------- doc tool
    from core.tools import build_default_registry  # noqa: E402

    registry = build_default_registry(tmp)
    check(
        "doc_tool is registered",
        "doc_tool" in registry.names(),
        ", ".join(registry.names()),
    )
    result = registry.execute(
        "doc_tool",
        {"action": "generate", "path": "report.html", "content": "<h1>Hi</h1>"},
    )
    check("doc_tool generates a document", "Generated report.html" in result, result)
    result = registry.execute(
        "doc_tool", {"action": "export_word", "path": "report.html"}
    )
    check("doc_tool exports Word", ".docx" in result, result)
    result = registry.execute(
        "doc_tool", {"action": "export_pdf", "path": "report.html"}
    )
    check("doc_tool exports PDF", ".pdf" in result, result)

    from web.chat import DOC_RE  # noqa: E402

    found = [raw for raw in DOC_RE.findall(result) if Path(raw).is_file()]
    check("chat spots the generated document", len(found) == 1, str(found))

    shutil.rmtree(tmp, ignore_errors=True)

    print(f"\nALL {PASS} CHECKS PASSED")


if __name__ == "__main__":
    main()
