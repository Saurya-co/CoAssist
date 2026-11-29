"""No-key literature search for the study companion.

Sources (config `web.timeout`, `web.contact_email` for polite pools):

* **Wikipedia** — MediaWiki Action API (no key)
* **arXiv** — arXiv API (no key; fine for independent noncommercial OSS)
* **OpenAlex** — CC0 open scholarly graph (polite pool via `mailto=`)
* **Semantic Scholar** — Graph API (no key, rate-limited)
* **Crossref** — DOI metadata (polite pool via `mailto=`)

All HTTP goes through an injectable `httpx` transport so smoke tests run fully
offline with `httpx.MockTransport`; URL builders and parse functions are pure
so they can be unit-tested with canned payloads. Results are cached in SQLite
(`data/web.db`, kind `lit`).
"""

from __future__ import annotations

import html
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from .config import WebCfg
from .web import WebStore

_NS = {"atom": "http://www.w3.org/2005/Atom"}
_TAG_RE = re.compile(r"<[^>]+>")


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()


@dataclass
class LitHit:
    source: str
    title: str
    authors: str
    year: int | None
    doi: str | None
    url: str
    abstract: str
    pdf_url: str | None = None


def _clean(text: str) -> str:
    text = _TAG_RE.sub(" ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class LiteratureService:
    """Queries Wikipedia / arXiv / OpenAlex / Semantic Scholar / Crossref."""

    timeout: float = 15.0
    contact_email: str = ""
    enabled: bool = True
    store: WebStore | None = None
    transport: httpx.BaseTransport | None = None

    def __post_init__(self) -> None:
        ua = "AgenticAI/0.2.0"
        if self.contact_email:
            ua += f" (mailto: {self.contact_email})"
        self._http = httpx.Client(
            transport=self.transport,
            timeout=self.timeout,
            headers={"User-Agent": ua},
        )

    def cfg_enabled(self) -> bool:
        return self.enabled

    # ---------------------------------------------------------------- entry

    def search(
        self, query: str, source: str = "auto", max_results: int = 5
    ) -> tuple[list[LitHit], str]:
        if not self.enabled:
            return [], ""
        max_results = max(1, min(int(max_results), 10))
        key = _hash("lit", source, query, str(max_results))
        if self.store is not None:
            cached = self.store.cache_get("lit", key, 24 * 3600)
            if cached is not None:
                return [LitHit(**h) for h in json.loads(cached)], "cache"

        sources = [source] if source != "auto" else ["openalex", "arxiv", "wikipedia"]
        hits: list[LitHit] = []
        used = ""
        for s in sources:
            fn = self._SOURCE_FN[s]
            try:
                got = fn(self, query, max_results)
                if got:
                    hits.extend(got)
                    used = s
                    if source != "auto":
                        break
            except Exception:  # noqa: BLE001 - try the next source
                continue
            if source == "auto" and len(hits) >= max_results:
                break

        hits = _dedup(hits)[:max_results]
        payload = json.dumps([asdict(h) for h in hits])
        if self.store is not None:
            self.store.cache_put("lit", key, payload)
        return hits, used

    # ---------------------------------------------------------------- sources

    @staticmethod
    def _wikipedia(_self, query: str, limit: int) -> list[LitHit]:
        url = "https://en.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": limit,
            "prop": "extracts|info",
            "exintro": "1",
            "explaintext": "1",
            "format": "json",
            "origin": "*",
        }
        data = _self._get_json(url, params)
        out: list[LitHit] = []
        for page in data.get("query", {}).get("pages", {}).values():
            out.append(
                LitHit(
                    source="wikipedia",
                    title=str(page.get("title", "")),
                    authors="Wikipedia",
                    year=None,
                    doi=None,
                    url=str(page.get("fullurl", "")),
                    abstract=_clean(str(page.get("extract", ""))),
                )
            )
        return out

    @staticmethod
    def _arxiv(_self, query: str, limit: int) -> list[LitHit]:
        url = "http://export.arxiv.org/api/query"
        params = {
            "search_query": f'all:"{query}"',
            "start": 0,
            "max_results": limit,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        text = _self._get_text(url, params)
        root = ET.fromstring(text)
        out: list[LitHit] = []
        for entry in root.findall("atom:entry", _NS):
            title_el = entry.find("atom:title", _NS)
            summary_el = entry.find("atom:summary", _NS)
            published_el = entry.find("atom:published", _NS)
            id_el = entry.find("atom:id", _NS)
            authors = [
                a.findtext("atom:name", default="", namespaces=_NS) or ""
                for a in entry.findall("atom:author", _NS)
            ]
            pdf = None
            for link in entry.findall("atom:link", _NS):
                if link.attrib.get("title") == "pdf":
                    pdf = link.attrib.get("href")
            year = None
            if published_el is not None and published_el.text:
                try:
                    year = int(published_el.text[:4])
                except ValueError:
                    pass
            out.append(
                LitHit(
                    source="arxiv",
                    title=_clean(title_el.text or "") if title_el is not None else "",
                    authors=", ".join(authors),
                    year=year,
                    doi=None,
                    url=str(id_el.text or "") if id_el is not None else "",
                    abstract=_clean(summary_el.text or "")
                    if summary_el is not None
                    else "",
                    pdf_url=pdf,
                )
            )
        return out

    @staticmethod
    def _openalex(_self, query: str, limit: int) -> list[LitHit]:
        url = "https://api.openalex.org/works"
        params: dict[str, str | int] = {"search": query, "per-page": limit}
        if _self.contact_email:
            params["mailto"] = _self.contact_email
        data = _self._get_json(url, params)
        out: list[LitHit] = []
        for w in data.get("results", []):
            auth = ", ".join(
                a.get("author", {}).get("display_name", "")
                for a in w.get("authorships", [])
            )
            loc = w.get("best_oa_location") or {}
            out.append(
                LitHit(
                    source="openalex",
                    title=str(w.get("title", "")),
                    authors=auth,
                    year=w.get("publication_year"),
                    doi=str(w.get("doi", "")).replace("https://doi.org/", "") or None,
                    url=str(
                        w.get("primary_location", {}).get("landing_page_url", "") or ""
                    ),
                    abstract="",
                    pdf_url=str(loc.get("pdf_url") or ""),
                )
            )
        return out

    @staticmethod
    def _semanticscholar(_self, query: str, limit: int) -> list[LitHit]:
        url = "https://api.semanticscholar.org/graph/v1/paper/search"
        params = {
            "query": query,
            "limit": limit,
            "fields": "title,abstract,year,authors,externalIds,openAccessPdf,url",
        }
        data = _self._get_json(url, params)
        out: list[LitHit] = []
        for p in data.get("data", []):
            ids = p.get("externalIds") or {}
            oapdf = p.get("openAccessPdf") or {}
            out.append(
                LitHit(
                    source="semanticscholar",
                    title=str(p.get("title", "")),
                    authors=", ".join(a.get("name", "") for a in p.get("authors", [])),
                    year=p.get("year"),
                    doi=ids.get("DOI"),
                    url=str(p.get("url", "")),
                    abstract=_clean(p.get("abstract") or ""),
                    pdf_url=str(oapdf.get("url") or ""),
                )
            )
        return out

    @staticmethod
    def _crossref(_self, query: str, limit: int) -> list[LitHit]:
        url = "https://api.crossref.org/works"
        params: dict[str, str | int] = {"query": query, "rows": limit}
        if _self.contact_email:
            params["mailto"] = _self.contact_email
        data = _self._get_json(url, params)
        out: list[LitHit] = []
        for item in data.get("message", {}).get("items", []):
            title = item.get("title", [])
            out.append(
                LitHit(
                    source="crossref",
                    title=str(title[0]) if title else "",
                    authors=", ".join(
                        f"{a.get('given','')} {a.get('family','')}".strip()
                        for a in item.get("author", [])
                    ),
                    year=_year_from(item.get("published") or item.get("created")),
                    doi=str(item.get("DOI", "")) or None,
                    url=str(item.get("URL", "")),
                    abstract=_clean(item.get("abstract", "")),
                )
            )
        return out

    _SOURCE_FN = {
        "wikipedia": _wikipedia,
        "arxiv": _arxiv,
        "openalex": _openalex,
        "semanticscholar": _semanticscholar,
        "crossref": _crossref,
    }

    # ---------------------------------------------------------------- http

    def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        r = self._http.get(url, params=params)
        if r.status_code == 429:
            raise RuntimeError("rate-limited (429)")
        r.raise_for_status()
        return r.json()

    def _get_text(self, url: str, params: dict[str, Any]) -> str:
        r = self._http.get(url, params=params)
        if r.status_code == 429:
            raise RuntimeError("rate-limited (429)")
        r.raise_for_status()
        return r.text


def _year_from(block: Any) -> int | None:
    if not block:
        return None
    parts = block.get("date-parts") or block.get("timestamp")
    if isinstance(parts, list) and parts:
        try:
            return int(parts[0][0])
        except (IndexError, TypeError, ValueError):
            return None
    if isinstance(parts, (int, str)):
        try:
            return int(str(parts)[:4])
        except ValueError:
            return None
    return None


def _dedup(hits: list[LitHit]) -> list[LitHit]:
    seen: set[str] = set()
    out: list[LitHit] = []
    for h in hits:
        key = (h.doi or "").lower() or re.sub(r"\W+", "", h.title.lower())
        if key and key not in seen:
            seen.add(key)
            out.append(h)
    return out


def make_literature_tool(service: LiteratureService):
    def handler(args: dict) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "ERROR: 'query' is required."
        source = str(args.get("source", "auto")).strip()
        valid = {
            "auto",
            "wikipedia",
            "arxiv",
            "openalex",
            "semanticscholar",
            "crossref",
        }
        if source not in valid:
            return f"ERROR: unknown source '{source}'. Use one of {sorted(valid)}."
        try:
            max_results = int(args.get("max_results") or 5)
        except (TypeError, ValueError):
            max_results = 5
        try:
            hits, used = service.search(query, source, max_results)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR in literature_search: {type(exc).__name__}: {exc}"
        if not hits:
            return f"NO_RESULTS from literature search ({used}). Report this honestly."
        lines = [f"Literature results ({used}, {len(hits)}):"]
        used_chars = len(lines[0])
        for i, h in enumerate(hits, start=1):
            year = f" ({h.year})" if h.year else ""
            doi = f" · DOI: {h.doi}" if h.doi else ""
            head = f"\n{i}. {h.title}{year}{doi}\n   {h.url}"
            if h.authors:
                head += f"\n   authors: {h.authors}"
            if h.pdf_url:
                head += f"\n   pdf: {h.pdf_url}"
            body = h.abstract.strip()
            remaining = 3000 - used_chars - len(head) - 2
            if remaining <= 60:
                break
            body = body[:remaining]
            block = f"{head}\n   {body}"
            lines.append(block)
            used_chars += len(block)
        return "\n".join(lines)[:3000]

    return ToolSpec(
        name="literature_search",
        description=(
            "Search scholarly sources for background material: Wikipedia, arXiv, "
            "OpenAlex, Semantic Scholar, Crossref (all free, no key). Returns title, "
            "authors, year, DOI, URL and abstract. Set source=wikipedia|arxiv|"
            "openalex|semanticscholar|crossref|auto."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search terms, e.g. 'root locus Bode stability margin'.",
                },
                "source": {
                    "type": "string",
                    "enum": [
                        "auto",
                        "wikipedia",
                        "arxiv",
                        "openalex",
                        "semanticscholar",
                        "crossref",
                    ],
                    "description": "Source to query (default auto).",
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "description": "Results to return (default 5).",
                },
            },
            "required": ["query"],
        },
        handler=handler,
    )


from .tools.registry import ToolSpec  # noqa: E402
