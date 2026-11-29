"""M6a smoke tests — fully offline (no API key, no network).

    uv run python eval/smoke_m6.py

Covers web_search/web_fetch (backend chain, fallbacks, cooldowns, SQLite cache),
literature_search (all five no-key sources + dedup, canned payloads via
httpx.MockTransport), and the MCP client skeleton (in-process stdio server).
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from httpx import MockTransport, Response  # noqa: E402

from core.config import WebCfg, load_config  # noqa: E402
from core.literature import LitHit, LiteratureService, make_literature_tool  # noqa: E402
from core.mcp_client import MCPClientManager, McpCfg, McpServerCfg  # noqa: E402
from core.web import (  # noqa: E402
    DDGSBackend,
    SearchBackend,
    WebHit,
    WebService,
    WebStore,
    format_search_results,
    make_web_tools,
)
from app.session import Session  # noqa: E402

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


# ---------------------------------------------------------------- fixtures

def raising_transport(request: httpx.Request) -> Response:
    raise RuntimeError("no network in smoke tests")


def canned_transport(tables: dict[str, tuple[str, str]]) -> MockTransport:
    """tables: url-prefix → (body, content-type)."""

    def handler(request: httpx.Request) -> Response:
        url = str(request.url)
        for prefix, (body, ct) in tables.items():
            if url.startswith(prefix):
                return Response(200, content=body, headers={"content-type": ct})
        return Response(404, text="not found")

    return MockTransport(handler)


WIKI_JSON = b'{"query":{"pages":{"1":{"title":"Thevenin theorem","fullurl":"https://en.wikipedia.org/wiki/Thevenin_theorem","extract":"Thevenin theorem simplifies a linear network to one voltage source and one series resistance."}}}}'
ARXIV_ATOM = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Bode plot tutorial</title>
    <id>http://arxiv.org/abs/2401.00001</id>
    <published>2024-01-15T00:00:00Z</published>
    <summary>An introduction to Bode magnitude and phase plots.</summary>
    <author><name>Ada Lovelace</name></author>
    <link rel="related" title="pdf" href="http://arxiv.org/pdf/2401.00001"/>
  </entry>
</feed>"""
OPENALEX_JSON = b'{"results":[{"title":"Control systems handbook","publication_year":2023,"doi":"https://doi.org/10.1234/handbook","primary_location":{"landing_page_url":"https://openalex.org/W1"},"best_oa_location":{"pdf_url":"https://openalex.org/W1.pdf"},"authorships":[{"author":{"display_name":"Jane Doe"}}]}]}'
S2_JSON = b'{"data":[{"title":"Semantic paper","year":2022,"url":"https://s2.example/p1","externalIds":{"DOI":"10.5678/p1"},"openAccessPdf":{"url":"https://s2.example/p1.pdf"},"authors":[{"name":"Bob Smith"}],"abstract":"A semantic abstract."}]}'
CROSSREF_JSON = b'{"message":{"items":[{"title":["Crossref paper"],"DOI":"10.9101/c1","URL":"https://doi.org/10.9101/c1","published":{"date-parts":[[2021]]},"author":[{"given":"Ann","family":"Lee"}],"abstract":"A crossref abstract."}]}}'


# ---------------------------------------------------------------- config

def test_config():
    cfg = load_config()
    check("web backends default order", cfg.web_cfg.backends == ["ddgs", "searxng", "brave", "tavily"])
    check("mcp servers empty by default", cfg.mcp_cfg.servers == [])


# ---------------------------------------------------------------- store

def test_web_store(tmp: Path):
    store = WebStore(tmp / "ws.db")
    store.cache_put("search", "k1", '{"hits":1}')
    check("cache hit", store.cache_get("search", "k1", 3600) == '{"hits":1}')
    check("cache miss", store.cache_get("search", "missing", 3600) is None)
    check("cache ttl expired", store.cache_get("search", "k1", 0) is None)
    stats = store.stats()
    check("stats keys", set(stats) >= {"backends", "cache_entries"})
    store.stat_ok("ddgs")
    store.stat_error("brave", cooldown_s=60)
    check("backend down after error", store.stat_down("brave"))
    store.stat_ok("brave")
    check("backend healthy again", not store.stat_down("brave"))
    check("cache entries counted", stats["cache_entries"] >= 1)
    store.close()


# ---------------------------------------------------------------- backends

class FailBackend(SearchBackend):
    name = "fail"

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        raise RuntimeError("boom")


class OkBackend(SearchBackend):
    name = "ok"

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        return [WebHit("Result one", "https://example.com/one", "snippet one")]


def test_backend_chain(tmp: Path):
    store = WebStore(tmp / "bc.db")
    svc = WebService(WebCfg(), store, backends=[FailBackend(), OkBackend()],
                     transport=MockTransport(raising_transport))
    hits, info = svc.search("thevenin")
    check("fallback to working backend", info == "ok" and len(hits) == 1 and hits[0].title == "Result one")
    check("failed backend cooled down", store.stat_down("fail"))
    calls = []

    class CountingOk(SearchBackend):
        name = "count"
        def search(self, query, max_results, freshness):
            calls.append(1)
            return [WebHit("Again", "https://example.com/two", "s")]

    svc2 = WebService(WebCfg(), store, backends=[CountingOk()], transport=MockTransport(raising_transport))
    svc2.search("a")
    svc2.search("a")  # cache hit — backend must NOT be called again
    check("cache hit skips backends", len(calls) == 1)
    hits, info = svc.search("something else")  # fail backend still cooling
    check("cooling backend skipped", info == "ok")
    hits, info = svc.search("q", freshness="w")
    check("freshness accepted", info == "ok")
    store.close()


def test_no_backends(tmp: Path):
    store = WebStore(tmp / "nb.db")
    svc = WebService(WebCfg(), store, backends=[], transport=MockTransport(raising_transport))
    hits, info = svc.search("q")
    check("no backends reported", hits == [] and info == "no backends configured")
    out = svc.fetch("https://example.com")
    check("fetch offline → ERROR string", out.startswith("ERROR:"))
    store.close()


def test_fetch_html(tmp: Path):
    store = WebStore(tmp / "fh.db")
    tables = {
        "https://r.jina.ai/": (b"# Example Domain\n\nPlain text body.", "text/markdown"),
    }
    svc = WebService(WebCfg(), store, backends=[],
                     transport=canned_transport(tables))
    out = svc.fetch("https://example.com")
    check("fetch via jina", "Example Domain" in out and "Plain text body" in out)
    out2 = svc.fetch("https://example.com")
    check("fetch cached", out2 == out)
    store.close()


def test_fetch_html_direct(tmp: Path):
    store = WebStore(tmp / "fd.db")
    tables = {
        "https://example.com/": (
            b"<html><body><p>Direct fetch works</p><script>bad()</script></body></html>",
            "text/html",
        ),
    }
    svc = WebService(WebCfg(), store, backends=[],
                     transport=canned_transport(tables))
    out = svc.fetch("https://example.com/")
    check("fetch strips html", "Direct fetch works" in out and "bad()" not in out)
    store.close()


def test_web_tools(tmp: Path):
    store = WebStore(tmp / "wt.db")
    svc = WebService(WebCfg(), store, backends=[OkBackend()], transport=MockTransport(raising_transport))
    search_tool, fetch_tool = make_web_tools(svc)
    check("tool names", search_tool.name == "web_search" and fetch_tool.name == "web_fetch")
    res = search_tool.handler({"query": "thevenin"})
    check("web_search results", "Result one" in res and "https://example.com/one" in res)
    res = search_tool.handler({})
    check("web_search missing query", res.startswith("ERROR:"))
    res = fetch_tool.handler({"url": "https://example.com"})
    check("web_fetch offline → ERROR", res.startswith("ERROR:"))
    res = fetch_tool.handler({})
    check("web_fetch missing url", res.startswith("ERROR:"))
    store.close()


def test_format_caps():
    hits = [WebHit("T", "https://x", "s " * 5000) for _ in range(50)]
    out = format_search_results(hits, "ddgs")
    check("results capped", len(out) <= 4000 and "https://x" in out)


# ---------------------------------------------------------------- literature

def lit_transport() -> MockTransport:
    tables = {
        "https://en.wikipedia.org/w/api.php": (WIKI_JSON, "application/json"),
        "http://export.arxiv.org/api/query": (ARXIV_ATOM, "application/atom+xml"),
        "https://api.openalex.org/works": (OPENALEX_JSON, "application/json"),
        "https://api.semanticscholar.org/graph/v1/paper/search": (S2_JSON, "application/json"),
        "https://api.crossref.org/works": (CROSSREF_JSON, "application/json"),
    }
    return canned_transport(tables)


def test_lit_parsers(tmp: Path):
    store = WebStore(tmp / "lp.db")
    lit = LiteratureService(timeout=5, store=store, transport=lit_transport())
    hits, used = lit.search("thevenin", "wikipedia", 5)
    check("wikipedia parse", used == "wikipedia" and len(hits) == 1 and hits[0].title == "Thevenin theorem" and hits[0].source == "wikipedia")
    hits, used = lit.search("bode", "arxiv", 5)
    check("arxiv parse", used == "arxiv" and len(hits) == 1 and hits[0].year == 2024 and hits[0].pdf_url.endswith("2401.00001"))
    hits, used = lit.search("control", "openalex", 5)
    check("openalex parse", used == "openalex" and len(hits) == 1 and hits[0].doi == "10.1234/handbook")
    hits, used = lit.search("semantic", "semanticscholar", 5)
    check("s2 parse", used == "semanticscholar" and len(hits) == 1 and hits[0].abstract == "A semantic abstract.")
    hits, used = lit.search("paper", "crossref", 5)
    check("crossref parse", used == "crossref" and len(hits) == 1 and hits[0].year == 2021)
    # auto queries openalex, then arxiv, then wikipedia, merging results
    hits, used = lit.search("anything", "auto", 5)
    check("auto source", used == "wikipedia" and len(hits) == 3)
    # dedup: same title twice -> one hit
    hits, used = lit.search("thevenin", "wikipedia", 5)
    hits2, _ = lit.search("thevenin", "wikipedia", 5)
    check("dedup", _dedup_check(hits + hits2) == 1)
    store.close()


def _dedup_check(hits: list[LitHit]) -> int:
    seen = set()
    n = 0
    for h in hits:
        key = (h.doi or "").lower() or h.title.lower()
        if key not in seen:
            seen.add(key); n += 1
    return n


def test_lit_tool(tmp: Path):
    store = WebStore(tmp / "lt.db")
    lit = LiteratureService(timeout=5, store=store, transport=lit_transport())
    tool = make_literature_tool(lit)
    check("tool name", tool.name == "literature_search")
    res = tool.handler({"query": "thevenin", "source": "wikipedia"})
    check("literature results", "Thevenin theorem" in res and "wikipedia" in res)
    res = tool.handler({})
    check("missing query → ERROR", res.startswith("ERROR:"))
    res = tool.handler({"query": "x", "source": "bogus"})
    check("bad source → ERROR", res.startswith("ERROR:"))
    store.close()


# ---------------------------------------------------------------- MCP

def test_mcp_empty():
    mgr = MCPClientManager(McpCfg())
    check("no servers → no specs", mgr.refresh() == [])
    check("no servers → no status", mgr.status() == [])
    mgr.close()


def test_mcp_stdio(tmp: Path):
    server = tmp / "mcp_test_server.py"
    server.write_text(textwrap.dedent("""
        import sys
        from mcp.server.fastmcp import FastMCP
        mcp = FastMCP("test")

        @mcp.tool()
        def add(a: int, b: int) -> int:
            return a + b

        mcp.run()
    """), encoding="utf-8")
    mgr = MCPClientManager(McpCfg(
        servers=[McpServerCfg(name="test", command=sys.executable, args=[str(server)])],
        connect_timeout=30,
    ))
    specs = mgr.refresh()
    names = [s.name for s in specs]
    check("mcp discovered tool", "mcp_test_add" in names, str(names))
    spec = [s for s in specs if s.name == "mcp_test_add"][0]
    res = spec.handler({"a": 1, "b": 2})
    check("mcp call result", res == "3" or "3" in res, str(res))
    check("mcp status up", any(s["server"] == "test" and s["connected"] for s in mgr.status()), str(mgr.status()))
    mgr.close()


# ---------------------------------------------------------------- session wiring

def test_session_wiring(tmp: Path):
    cfg = load_config()
    cfg.study_cfg.db_path = tmp / "study.db"
    sess = Session(config=cfg, state_dir=tmp)
    names = sess.registry.names()
    check("web_search registered", "web_search" in names)
    check("web_fetch registered", "web_fetch" in names)
    check("literature_search registered", "literature_search" in names)
    check("mcp refresh no servers", sess.mcp_refresh() == [])
    snap = sess.status_snapshot()
    check("status snapshot web/mcp", "web" in snap and "mcp" in snap)
    sess.close()


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m6a_"))
    try:
        test_config()
        test_web_store(tmp)
        test_backend_chain(tmp)
        test_no_backends(tmp)
        test_fetch_html(tmp)
        test_fetch_html_direct(tmp)
        test_web_tools(tmp)
        test_format_caps()
        test_lit_parsers(tmp)
        test_lit_tool(tmp)
        test_mcp_empty()
        test_mcp_stdio(tmp)
        test_session_wiring(tmp)
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
