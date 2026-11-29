"""GitHub REST API tool: repo/code search, issues, PRs, file contents.

Read-only surface of api.github.com behind `GITHUB_TOKEN` (5,000 req/hr
authenticated; 60 req/hr unauthenticated — code search needs a token).
Limits and base URL live in `config.yaml → github:`; the key enters only via
`.env` → environment (DECISIONS #007). Every response is size-capped and the
rate-limit headers are surfaced so the model can back off instead of hammering
the API.

Offline tests inject an `httpx.MockTransport` through the registry context
(`_github_transport`), so no smoke test touches the network.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
from typing import Any
from urllib.parse import quote

import httpx

from ..config import GitHubCfg
from .registry import ToolSpec

DEFAULT_LIMIT = 10
MAX_BODY_CHARS = 12000
MAX_FILE_CHARS = 16000

_REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_ACTIONS = (
    "search_repos",
    "search_code",
    "search_issues",
    "list_issues",
    "get_issue",
    "list_prs",
    "get_pr",
    "get_file",
)


def _cfg(args: dict) -> GitHubCfg:
    cfg = args.get("github")
    return cfg if isinstance(cfg, GitHubCfg) else GitHubCfg()


def _token(cfg: GitHubCfg) -> str:
    return os.environ.get(cfg.env_key, "").strip()


def _headers(cfg: GitHubCfg) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agentic-ai",
    }
    token = _token(cfg)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _rate_limit(resp: httpx.Response) -> dict[str, Any]:
    out: dict[str, Any] = {}
    limit = resp.headers.get("x-ratelimit-limit")
    remaining = resp.headers.get("x-ratelimit-remaining")
    reset = resp.headers.get("x-ratelimit-reset")
    if limit:
        out["limit"] = int(limit)
    if remaining:
        out["remaining"] = int(remaining)
    if reset:
        out["resets_in_min"] = max(0, round((int(float(reset)) - time.time()) / 60))
    return out


def _request(
    cfg: GitHubCfg, path: str, params: dict | None, transport: Any = None
) -> tuple[httpx.Response | None, str | None]:
    """GET api.github.com path. Returns (response, ERROR-string)."""
    try:
        with httpx.Client(
            base_url=cfg.base_url,
            timeout=cfg.timeout,
            transport=transport,
            follow_redirects=True,
        ) as client:
            resp = client.get(path, params=params or {}, headers=_headers(cfg))
    except httpx.HTTPError as exc:
        return None, f"ERROR: network failure calling GitHub API: {exc}"

    if resp.status_code == 401:
        return resp, "ERROR: GitHub rejected the token (401) — check GITHUB_TOKEN in .env."
    if resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0":
        rl = _rate_limit(resp)
        return (
            resp,
            "ERROR: GitHub API rate limit exhausted "
            f"(limit {rl.get('limit', '?')}, resets in {rl.get('resets_in_min', '?')} min).",
        )
    if resp.status_code == 403:
        return resp, f"ERROR: GitHub forbidden (403): {_message(resp)}"
    if resp.status_code == 404:
        return resp, f"ERROR: not found (404): {_message(resp)}"
    if resp.status_code >= 400:
        return resp, f"ERROR: GitHub API {resp.status_code}: {_message(resp)}"
    return resp, None


def _message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        msg = data.get("message") if isinstance(data, dict) else None
        if msg:
            errors = data.get("errors")
            if isinstance(errors, list) and errors:
                detail = "; ".join(
                    str(e.get("message", e)) if isinstance(e, dict) else str(e)
                    for e in errors
                )
                return f"{msg} — {detail}"
            return str(msg)
    except Exception:
        pass
    return (resp.text or "").strip()[:300] or "(no message)"


def _repo_name(value: str) -> str:
    repo = str(value or "").strip()
    if not _REPO_RE.fullmatch(repo):
        raise ValueError(f"repo must look like 'owner/name', got {value!r}")
    return repo


def _limit(args: dict, cfg: GitHubCfg) -> int:
    try:
        n = int(args.get("limit", DEFAULT_LIMIT))
    except (TypeError, ValueError):
        n = DEFAULT_LIMIT
    return max(1, min(n, cfg.max_results, 100))


def _emit(resp: httpx.Response, payload: dict) -> str:
    body = {"rate_limit": _rate_limit(resp), **payload}
    text = json.dumps(body, indent=1, ensure_ascii=False, default=str)
    if len(text) > MAX_BODY_CHARS:
        text = text[:MAX_BODY_CHARS] + f"\n...[truncated, {len(text)} chars total]"
    return text


def _load(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception:
        return None


# --------------------------------------------------------------------- actions


def _search_repos(args: dict, cfg: GitHubCfg, transport) -> str:
    q = str(args.get("query", "") or "").strip()
    if not q:
        return "ERROR: query is required"
    params: dict[str, Any] = {"q": q, "per_page": _limit(args, cfg)}
    if args.get("sort"):
        params["sort"] = str(args["sort"])
    if args.get("order"):
        params["order"] = str(args["order"])
    resp, err = _request(cfg, "/search/repositories", params, transport)
    if err:
        return err
    data = _load(resp) or {}
    items = data.get("items", []) if isinstance(data, dict) else []
    results = [
        {
            "repo": it.get("full_name"),
            "stars": it.get("stargazers_count"),
            "language": it.get("language"),
            "description": (it.get("description") or "")[:200] or None,
            "url": it.get("html_url"),
            "updated": (it.get("pushed_at") or "")[:10],
        }
        for it in items[: _limit(args, cfg)]
    ]
    return _emit(resp, {"total": data.get("total_count", len(results)), "results": results})


def _search_code(args: dict, cfg: GitHubCfg, transport) -> str:
    if not _token(cfg):
        return (
            "ERROR: code search requires authentication — set GITHUB_TOKEN in .env "
            "(unauthenticated GitHub API cannot search code)."
        )
    q = str(args.get("query", "") or "").strip()
    if not q:
        return "ERROR: query is required"
    repo = str(args.get("repo", "") or "").strip()
    if repo:
        q = f"{q} repo:{_repo_name(repo)}"
    resp, err = _request(
        cfg, "/search/code", {"q": q, "per_page": _limit(args, cfg)}, transport
    )
    if err:
        return err
    data = _load(resp) or {}
    items = data.get("items", []) if isinstance(data, dict) else []
    results = [
        {
            "path": it.get("path"),
            "repo": (it.get("repository") or {}).get("full_name"),
            "url": it.get("html_url"),
        }
        for it in items[: _limit(args, cfg)]
    ]
    return _emit(resp, {"total": data.get("total_count", len(results)), "results": results})


def _search_issues(args: dict, cfg: GitHubCfg, transport) -> str:
    q = str(args.get("query", "") or "").strip()
    if not q:
        return "ERROR: query is required"
    repo = str(args.get("repo", "") or "").strip()
    if repo:
        q = f"{q} repo:{_repo_name(repo)}"
    resp, err = _request(
        cfg, "/search/issues", {"q": q, "per_page": _limit(args, cfg)}, transport
    )
    if err:
        return err
    data = _load(resp) or {}
    items = data.get("items", []) if isinstance(data, dict) else []
    results = [
        {
            "title": (it.get("title") or "")[:200],
            "number": it.get("number"),
            "state": it.get("state"),
            "is_pr": "pull_request" in it,
            "comments": it.get("comments"),
            "url": it.get("html_url"),
        }
        for it in items[: _limit(args, cfg)]
    ]
    return _emit(resp, {"total": data.get("total_count", len(results)), "results": results})


def _list_issues(args: dict, cfg: GitHubCfg, transport) -> str:
    repo = _repo_name(args.get("repo", ""))
    state = str(args.get("state", "open")).lower()
    if state not in ("open", "closed", "all"):
        return "ERROR: state must be open, closed, or all"
    resp, err = _request(
        cfg,
        f"/repos/{repo}/issues",
        {"state": state, "per_page": _limit(args, cfg)},
        transport,
    )
    if err:
        return err
    items = _load(resp) or []
    # GitHub's issues endpoint also returns pull requests — filter them out.
    results = [
        {
            "number": it.get("number"),
            "title": (it.get("title") or "")[:200],
            "state": it.get("state"),
            "comments": it.get("comments"),
            "url": it.get("html_url"),
        }
        for it in items
        if isinstance(it, dict) and "pull_request" not in it
    ][: _limit(args, cfg)]
    return _emit(resp, {"repo": repo, "results": results})


def _get_issue(args: dict, cfg: GitHubCfg, transport) -> str:
    repo = _repo_name(args.get("repo", ""))
    number = _number(args)
    resp, err = _request(cfg, f"/repos/{repo}/issues/{number}", None, transport)
    if err:
        return err
    it = _load(resp) or {}
    payload = {
        "repo": repo,
        "number": it.get("number"),
        "title": it.get("title"),
        "state": it.get("state"),
        "author": (it.get("user") or {}).get("login"),
        "labels": [l.get("name") for l in it.get("labels", []) if isinstance(l, dict)],
        "comments": it.get("comments"),
        "created": it.get("created_at"),
        "body": (it.get("body") or "")[:2000],
        "url": it.get("html_url"),
    }
    return _emit(resp, {"issue": payload})


def _list_prs(args: dict, cfg: GitHubCfg, transport) -> str:
    repo = _repo_name(args.get("repo", ""))
    state = str(args.get("state", "open")).lower()
    if state not in ("open", "closed", "all"):
        return "ERROR: state must be open, closed, or all"
    resp, err = _request(
        cfg,
        f"/repos/{repo}/pulls",
        {"state": state, "per_page": _limit(args, cfg)},
        transport,
    )
    if err:
        return err
    items = _load(resp) or []
    results = [
        {
            "number": it.get("number"),
            "title": (it.get("title") or "")[:200],
            "state": it.get("state"),
            "draft": it.get("draft"),
            "author": (it.get("user") or {}).get("login"),
            "url": it.get("html_url"),
        }
        for it in items
        if isinstance(it, dict)
    ][: _limit(args, cfg)]
    return _emit(resp, {"repo": repo, "results": results})


def _get_pr(args: dict, cfg: GitHubCfg, transport) -> str:
    repo = _repo_name(args.get("repo", ""))
    number = _number(args)
    resp, err = _request(cfg, f"/repos/{repo}/pulls/{number}", None, transport)
    if err:
        return err
    it = _load(resp) or {}
    payload = {
        "repo": repo,
        "number": it.get("number"),
        "title": it.get("title"),
        "state": it.get("state"),
        "merged": bool(it.get("merged")),
        "draft": it.get("draft"),
        "author": (it.get("user") or {}).get("login"),
        "base": (it.get("base") or {}).get("ref"),
        "head": (it.get("head") or {}).get("ref"),
        "commits": it.get("commits"),
        "changed_files": it.get("changed_files"),
        "body": (it.get("body") or "")[:2000],
        "url": it.get("html_url"),
    }
    return _emit(resp, {"pull_request": payload})


def _number(args: dict) -> int:
    try:
        n = int(args.get("number", 0))
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        raise ValueError("number must be a positive integer")
    return n


def _get_file(args: dict, cfg: GitHubCfg, transport) -> str:
    repo = _repo_name(args.get("repo", ""))
    path = str(args.get("path", "") or "").strip().lstrip("/")
    if not path:
        return "ERROR: path is required"
    params: dict[str, Any] = {}
    if args.get("ref"):
        params["ref"] = str(args["ref"])
    resp, err = _request(cfg, f"/repos/{repo}/contents/{quote(path)}", params, transport)
    if err:
        return err
    data = _load(resp)
    if isinstance(data, list):  # directory listing
        results = [
            {
                "name": e.get("name"),
                "type": e.get("type"),
                "size": e.get("size"),
            }
            for e in data
            if isinstance(e, dict)
        ]
        return _emit(resp, {"path": path, "entries": results})
    if not isinstance(data, dict):
        return "ERROR: unexpected GitHub response for file contents"
    if data.get("encoding") == "base64" and data.get("content"):
        try:
            raw = base64.b64decode(data["content"])
            text = raw.decode("utf-8", errors="replace")
        except Exception as exc:
            return f"ERROR: could not decode file contents: {exc}"
        if len(text) > MAX_FILE_CHARS:
            text = text[:MAX_FILE_CHARS] + f"\n...[truncated, {len(text)} chars total]"
        header = (
            f"# {repo}:{path}  ({data.get('size', '?')} bytes"
            f"{', ref ' + str(args['ref']) if args.get('ref') else ''})\n"
        )
        return header + (text or "(empty file)")
    if data.get("type") == "file":
        return (
            f"ERROR: file too large or not text-decodable "
            f"({data.get('size', '?')} bytes) — use the URL: {data.get('html_url')}"
        )
    return _emit(resp, {"entry": {k: data.get(k) for k in ("name", "type", "size", "path")}})


# ---------------------------------------------------------------------- wiring


def _handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    if action not in _ACTIONS:
        return f"ERROR: unknown action '{action}'. Use: {', '.join(_ACTIONS)}"
    cfg = _cfg(args)
    transport = args.get("_github_transport")
    handlers = {
        "search_repos": _search_repos,
        "search_code": _search_code,
        "search_issues": _search_issues,
        "list_issues": _list_issues,
        "get_issue": _get_issue,
        "list_prs": _list_prs,
        "get_pr": _get_pr,
        "get_file": _get_file,
    }
    try:
        return handlers[action](args, cfg, transport)
    except ValueError as exc:
        return f"ERROR: {exc}"


SPEC = ToolSpec(
    name="github_tool",
    description=(
        "Read-only GitHub REST API: repository/code/issue search, issue and "
        "pull-request listings and details, file contents. Authenticated with "
        "GITHUB_TOKEN from .env when present (higher rate limit)."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": list(_ACTIONS),
                "description": "API operation to run.",
            },
            "query": {"type": "string", "description": "Search query (search_* actions)."},
            "repo": {"type": "string", "description": "Repository as 'owner/name'."},
            "path": {"type": "string", "description": "File path inside the repo (get_file)."},
            "ref": {"type": "string", "description": "Branch/tag/commit ref (get_file)."},
            "number": {"type": "integer", "description": "Issue or PR number (get_issue / get_pr)."},
            "state": {
                "type": "string",
                "enum": ["open", "closed", "all"],
                "description": "Filter for list_issues / list_prs (default open).",
            },
            "sort": {
                "type": "string",
                "enum": ["stars", "forks", "help-wanted-issues", "updated"],
                "description": "Sort for search_repos.",
            },
            "order": {"type": "string", "enum": ["asc", "desc"], "description": "Sort order."},
            "limit": {"type": "integer", "description": f"Max results (default {DEFAULT_LIMIT})."},
        },
        "required": ["action"],
    },
    handler=_handler,
)
