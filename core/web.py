"""Web access for the agent: `web_search` + `web_fetch`.

Keyless-first backend chain (config `web.backends`, tried in order):

* `ddgs`     — zero-key metasearch (PyPI `ddgs`) + URL extraction
* `searxng`  — zero-key public instances (JSON API)
* `brave`    — keyed free tier ($5 free credits/mo), own index
* `tavily`   — keyed free tier (1,000 free credits/mo, no card)

Results and fetched pages are cached in SQLite (`data/web.db`) with a TTL;
per-backend call/error counters + cooldowns live in the same database and
surface in `/status`. Backends that 429/5xx cool down for 60 s and the chain
falls through to the next one, so a flaky backend never hard-fails a turn.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import os
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from .config import WebCfg
from .tools.registry import ToolSpec

UA = (
    "Mozilla/5.0 (compatible; AgenticAI/0.2.0; "
    "+local study assistant; contact: study@example.invalid)"
)

MAX_RESULT_CHARS = 3800
FETCH_MIN_CHARS = 200

HTML_TAG_RE = re.compile(r"<[^>]+>")


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()


@dataclass
class WebHit:
    title: str
    url: str
    snippet: str = ""


class WebStore:
    """SQLite store shared by `WebService` and `LiteratureService` (data/web.db).

    `web_cache(kind, key, payload, created_at)` — TTL-cached responses.
    `web_stats(backend, calls, errors, last_ok, last_error, down_until)` —
    per-backend health so bad backends cool down and /status can show them.
    """

    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS web_cache (
                kind TEXT NOT NULL,
                key TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (kind, key)
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS web_stats (
                backend TEXT PRIMARY KEY,
                calls INTEGER NOT NULL DEFAULT 0,
                errors INTEGER NOT NULL DEFAULT 0,
                last_ok REAL NOT NULL DEFAULT 0,
                last_error REAL NOT NULL DEFAULT 0,
                down_until REAL NOT NULL DEFAULT 0
            )
            """
        )
        self._conn.commit()

    def cache_get(self, kind: str, key: str, ttl_s: float) -> str | None:
        if ttl_s <= 0:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT payload, created_at FROM web_cache WHERE kind=? AND key=?",
                (kind, key),
            ).fetchone()
        if row is None:
            return None
        payload, created_at = row
        if time.time() - created_at > ttl_s:
            return None
        return payload

    def cache_put(self, kind: str, key: str, payload: str) -> None:
        if not payload:
            return
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO web_cache(kind, key, payload, created_at) "
                "VALUES(?,?,?,?)",
                (kind, key, payload, time.time()),
            )
            self._conn.commit()

    def stat_ok(self, backend: str) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT calls FROM web_stats WHERE backend=?", (backend,)
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO web_stats(backend, calls, errors, last_ok, "
                    "last_error, down_until) VALUES(?,1,0,?,0,0)",
                    (backend, time.time()),
                )
            else:
                self._conn.execute(
                    "UPDATE web_stats SET calls=calls+1, last_ok=?, down_until=0 "
                    "WHERE backend=?",
                    (time.time(), backend),
                )
            self._conn.commit()

    def stat_error(self, backend: str, cooldown_s: float = 60.0) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT errors FROM web_stats WHERE backend=?", (backend,)
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO web_stats(backend, calls, errors, last_ok, "
                    "last_error, down_until) VALUES(?,0,1,0,?,?)",
                    (backend, time.time(), time.time() + cooldown_s),
                )
            else:
                self._conn.execute(
                    "UPDATE web_stats SET errors=errors+1, last_error=?, "
                    "down_until=? WHERE backend=?",
                    (time.time(), time.time() + cooldown_s, backend),
                )
            self._conn.commit()

    def stat_down(self, backend: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT down_until FROM web_stats WHERE backend=?", (backend,)
            ).fetchone()
        return bool(row and row[0] > time.time())

    def stats(self) -> dict:
        with self._lock:
            rows = self._conn.execute(
                "SELECT backend, calls, errors, down_until FROM web_stats"
            ).fetchall()
            cache = self._conn.execute(
                "SELECT COUNT(*) FROM web_cache"
            ).fetchone()[0]
        backends = [
            {
                "name": r[0],
                "calls": r[1],
                "errors": r[2],
                "healthy": r[3] <= time.time(),
            }
            for r in rows
        ]
        return {"backends": backends, "cache_entries": cache}

    def close(self) -> None:
        with self._lock:
            self._conn.close()


# ------------------------------------------------------------------- backends

class SearchBackend:
    name = "base"

    def available(self) -> bool:
        return True

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        raise NotImplementedError


class DDGSBackend(SearchBackend):
    """ddgs — zero-key metasearch over bing/brave/duckduckgo/google/..."""

    name = "ddgs"

    def __init__(self) -> None:
        self._ddgs: Any = None
        self._tried = False

    def _client(self) -> Any:
        if not self._tried:
            self._tried = True
            try:
                from ddgs import DDGS

                self._ddgs = DDGS()
            except Exception:  # noqa: BLE001
                self._ddgs = None
        return self._ddgs

    def available(self) -> bool:
        return self._client() is not None

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        client = self._client()
        if client is None:
            raise RuntimeError("ddgs not installed")
        kwargs: dict[str, Any] = {"max_results": max_results}
        if freshness in ("d", "w", "m", "y"):
            kwargs["timelimit"] = freshness
        rows = client.text(query, **kwargs)
        return [
            WebHit(
                title=str(r.get("title", "")),
                url=str(r.get("href") or r.get("url", "")),
                snippet=str(r.get("body", "")),
            )
            for r in rows
        ]

    def extract(self, url: str, fmt: str = "text_markdown") -> str:
        client = self._client()
        if client is None:
            raise RuntimeError("ddgs not installed")
        return str(client.extract(url, fmt=fmt).get("content", ""))


class SearXNGBackend(SearchBackend):
    """Public SearXNG instances (JSON API, no key)."""

    name = "searxng"

    def __init__(self, instances: list[str], timeout: float, http: httpx.Client) -> None:
        self.instances = instances
        self.timeout = timeout
        self.http = http

    def available(self) -> bool:
        return bool(self.instances)

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        last_error = ""
        for instance in self.instances:
            try:
                r = self.http.get(
                    instance.rstrip("/") + "/search",
                    params={
                        "q": query,
                        "format": "json",
                        "safesearch": "moderate",
                    },
                    timeout=self.timeout,
                )
                if r.status_code != 200:
                    last_error = f"{instance}: HTTP {r.status_code}"
                    continue
                data = r.json()
                hits = [
                    WebHit(
                        title=str(x.get("title", "")),
                        url=str(x.get("url", "")),
                        snippet=str(x.get("content", "")),
                    )
                    for x in data.get("results", [])[:max_results]
                ]
                if hits:
                    return hits
            except Exception as exc:  # noqa: BLE001 - fall through to next instance
                last_error = f"{instance}: {type(exc).__name__}"
        raise RuntimeError(f"all searxng instances failed ({last_error})")


class BraveBackend(SearchBackend):
    """Brave Search API — own index, $5 free credits per month."""

    name = "brave"

    def __init__(self, api_key: str, timeout: float, http: httpx.Client) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.http = http

    def available(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        params: dict[str, str | int] = {"q": query, "count": max_results}
        if freshness:
            params["freshness"] = {"d": "pd", "w": "pw", "m": "pm", "y": "py"}.get(
                freshness, "pd"
            )
        r = self.http.get(
            "https://api.search.brave.com/res/v1/web/search",
            params=params,
            headers={
                "X-Subscription-Token": self.api_key,
                "Accept": "application/json",
            },
            timeout=self.timeout,
        )
        if r.status_code == 429:
            raise RuntimeError("brave rate-limited (429)")
        r.raise_for_status()
        data = r.json()
        return [
            WebHit(
                title=str(x.get("title", "")),
                url=str(x.get("url", "")),
                snippet=str(x.get("description", "")),
            )
            for x in data.get("web", {}).get("results", [])[:max_results]
        ]


class TavilyBackend(SearchBackend):
    """Tavily Search API — 1,000 free credits per month, no credit card."""

    name = "tavily"

    def __init__(self, api_key: str, timeout: float, http: httpx.Client) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.http = http

    def available(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, max_results: int, freshness: str | None) -> list[WebHit]:
        r = self.http.post(
            "https://api.tavily.com/search",
            json={
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
                "include_answer": False,
                "include_raw_content": False,
            },
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=self.timeout,
        )
        if r.status_code == 429:
            raise RuntimeError("tavily rate-limited (429)")
        r.raise_for_status()
        data = r.json()
        return [
            WebHit(
                title=str(x.get("title", "")),
                url=str(x.get("url", "")),
                snippet=str(x.get("content", "")),
            )
            for x in data.get("results", [])[:max_results]
        ]


# ---------------------------------------------------------------- HTML -> text


class _TextExtractor(HTMLParser):
    """Crude HTML -> plain text (stdlib only; no bs4 dependency)."""

    BLOCK = ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "br")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self.parts.append(data)

    def text(self) -> str:
        raw = html.unescape("".join(self.parts))
        raw = HTML_TAG_RE.sub("\n", raw)
        lines = [ln.strip() for ln in raw.splitlines()]
        lines = [ln for ln in lines if ln]
        return "\n".join(lines)


def _html_to_text(html_text: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html_text)
    return extractor.text()


# ------------------------------------------------------------------- service


class WebService:
    """`web_search`/`web_fetch` with a keyless-first backend chain + SQLite cache."""

    def __init__(
        self,
        cfg: WebCfg,
        store: WebStore,
        backends: list[SearchBackend] | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.cfg = cfg
        self.store = store
        self._http = httpx.Client(
            transport=transport,
            timeout=cfg.timeout,
            headers={"User-Agent": UA},
            follow_redirects=True,
        )
        if backends is not None:
            self.backends = backends
        else:
            self.backends = [
                DDGSBackend(),
                SearXNGBackend(cfg.searxng_instances, cfg.timeout, self._http),
                BraveBackend(os.environ.get(cfg.brave_env_key, ""), cfg.timeout, self._http),
                TavilyBackend(os.environ.get(cfg.tavily_env_key, ""), cfg.timeout, self._http),
            ]
        self._by_name = {b.name: b for b in self.backends}

    def _ordered(self) -> list[SearchBackend]:
        order: list[SearchBackend] = []
        for name in self.cfg.backends:
            b = self._by_name.get(name)
            if b is not None and b not in order:
                order.append(b)
        for b in self.backends:
            if b not in order:
                order.append(b)
        return order

    def search(
        self, query: str, max_results: int | None = None, freshness: str | None = None
    ) -> tuple[list[WebHit], str]:
        """Return (hits, backend-used). backend is '' when served from cache."""
        if not self.cfg.enabled:
            return [], ""
        max_results = max(1, min(int(max_results or self.cfg.max_results), 20))
        key = _hash("search", query, str(max_results), str(freshness))
        cached = self.store.cache_get("search", key, self.cfg.cache_ttl_hours * 3600)
        if cached is not None:
            return [WebHit(**h) for h in json.loads(cached)], "cache"

        tried: list[str] = []
        for b in self._ordered():
            if not b.available():
                tried.append(f"{b.name}(unavailable)")
                continue
            if self.store.stat_down(b.name):
                tried.append(f"{b.name}(cooling)")
                continue
            try:
                hits = b.search(query, max_results, freshness)
                self.store.stat_ok(b.name)
                if hits:
                    payload = json.dumps([asdict(h) for h in hits])
                    self.store.cache_put("search", key, payload)
                    return hits, b.name
                tried.append(f"{b.name}(no results)")
            except Exception as exc:  # noqa: BLE001 - fall through
                self.store.stat_error(b.name, cooldown_s=60.0)
                tried.append(f"{b.name}({type(exc).__name__})")
        return [], "; ".join(tried) or "no backends configured"

    def fetch(self, url: str, max_chars: int | None = None) -> str:
        if not self.cfg.enabled:
            return "ERROR: web access disabled in config."
        max_chars = max(FETCH_MIN_CHARS, min(int(max_chars or self.cfg.fetch_max_chars), 20000))
        if not re.match(r"^https?://", url, re.I):
            return "ERROR: only http(s) URLs may be fetched."
        key = _hash("fetch", url)
        cached = self.store.cache_get("fetch", key, self.cfg.cache_ttl_hours * 3600)
        if cached is not None:
            return cached[:max_chars] + ("\n...[cached]" if len(cached) > max_chars else "")

        errors: list[str] = []
        ddgs = self._by_name.get("ddgs")
        if ddgs is not None and ddgs.available():
            try:
                content = ddgs.extract(url)
                if content and len(content) > 50:
                    return self._store_fetch(key, content, max_chars)
                errors.append("ddgs(empty)")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"ddgs({type(exc).__name__})")
        try:
            r = self.http.get("https://r.jina.ai/" + url, timeout=self.cfg.timeout)
            if r.status_code == 200 and r.text.strip():
                return self._store_fetch(key, r.text, max_chars)
            errors.append(f"jina(HTTP {r.status_code})")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"jina({type(exc).__name__})")
        try:
            r = self.http.get(url, timeout=self.cfg.timeout)
            r.raise_for_status()
            ctype = r.headers.get("content-type", "")
            text = (
                _html_to_text(r.text)
                if "html" in ctype.lower()
                else r.text
            )
            if text.strip():
                return self._store_fetch(key, text, max_chars)
            errors.append("direct(empty)")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"direct({type(exc).__name__})")
        return f"ERROR: could not fetch {url} (" + "; ".join(errors) + ")"

    @property
    def http(self) -> httpx.Client:
        return self._http

    def _store_fetch(self, key: str, text: str, max_chars: int) -> str:
        text = text[:max_chars]
        self.store.cache_put("fetch", key, text)
        return text

    def stats(self) -> dict:
        return self.store.stats()


def format_search_results(hits: list[WebHit], backend: str) -> str:
    lines = [f"Web results ({backend}, {len(hits)}):"]
    used = len(lines[0])
    for i, h in enumerate(hits, start=1):
        head = f"\n{i}. {h.title}\n   {h.url}"
        body = h.snippet.strip()
        remaining = MAX_RESULT_CHARS - used - len(head) - 2
        if remaining <= 60:
            break
        body = body[:remaining]
        block = f"{head}\n   {body}"
        lines.append(block)
        used += len(block)
    return "\n".join(lines)[:MAX_RESULT_CHARS]


def make_web_tools(service: WebService) -> list[ToolSpec]:
    def _search_handler(args: dict) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "ERROR: 'query' is required."
        backend = str(args.get("backend", "")).strip() or None
        freshness = str(args.get("freshness", "")).strip() or None
        try:
            max_results = int(args.get("max_results") or service.cfg.max_results)
        except (TypeError, ValueError):
            max_results = service.cfg.max_results
        if backend:
            b = service._by_name.get(backend)
            if b is None:
                return (
                    f"ERROR: unknown backend '{backend}'. "
                    f"Available: {', '.join(service._by_name)}."
                )
            try:
                hits = b.search(query, max_results, freshness)
                service.store.stat_ok(b.name)
            except Exception as exc:  # noqa: BLE001
                return f"ERROR in web_search ({backend}): {type(exc).__name__}: {exc}"
            if not hits:
                return f"NO_RESULTS from backend '{backend}'."
            return format_search_results(hits, backend)
        hits, info = service.search(query, max_results, freshness)
        if not hits:
            return f"NO_RESULTS from web search ({info}). Report this honestly; do not invent URLs."
        return format_search_results(hits, info)

    def _fetch_handler(args: dict) -> str:
        url = str(args.get("url", "")).strip()
        if not url:
            return "ERROR: 'url' is required."
        try:
            max_chars = int(args.get("max_chars") or service.cfg.fetch_max_chars)
        except (TypeError, ValueError):
            max_chars = service.cfg.fetch_max_chars
        try:
            return service.fetch(url, max_chars)
        except Exception as exc:  # noqa: BLE001 - tools never crash the loop
            return f"ERROR in web_fetch: {type(exc).__name__}: {exc}"

    return [
        ToolSpec(
            name="web_search",
            description=(
                "Search the public web and return ranked results (title, URL, "
                "snippet). Backends tried in config order: ddgs (no key), "
                "searxng (no key), brave, tavily (keys optional). Use freshness "
                "= d/w/m/y for results from the past day/week/month/year."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search terms, e.g. 'Norton equivalent circuit example'.",
                    },
                    "max_results": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 20,
                        "description": "Results to return (default from config).",
                    },
                    "freshness": {
                        "type": "string",
                        "enum": ["d", "w", "m", "y"],
                        "description": "Past day / week / month / year.",
                    },
                    "backend": {
                        "type": "string",
                        "enum": ["ddgs", "searxng", "brave", "tavily"],
                        "description": "Force one backend instead of the chain.",
                    },
                },
                "required": ["query"],
            },
            handler=_search_handler,
        ),
        ToolSpec(
            name="web_fetch",
            description=(
                "Fetch a URL and return its text (markdown where possible). "
                "Size-capped; respects the same free-tier backends as web_search."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "http(s) URL to fetch.",
                    },
                    "max_chars": {
                        "type": "integer",
                        "minimum": FETCH_MIN_CHARS,
                        "maximum": 20000,
                        "description": "Chars to return (default from config).",
                    },
                },
                "required": ["url"],
            },
            handler=_fetch_handler,
        ),
    ]
