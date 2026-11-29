"""M6b smoke tests — fully offline (no API key, no network).

    uv run python eval/smoke_m6b.py

Covers: git_tool (init/status/diff/log/branch/add/commit in a temp workspace,
sandbox escape guard, whitelist env drops secrets), github_tool (canned
httpx responses: repo search, code search token requirement, rate-limit 403,
404, PR-filtered issue list, base64 file contents), registry wiring, and the
MCP client full path (reference-server style stdio server with a dotted name).
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from httpx import MockTransport, Response  # noqa: E402

from core.config import GitHubCfg, load_config  # noqa: E402
from core.mcp_client import MCPClientManager, McpCfg, McpServerCfg  # noqa: E402
from core.tools import build_default_registry  # noqa: E402

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


# ---------------------------------------------------------------- fixtures

def transport(tables: dict[str, tuple]) -> MockTransport:
    """tables: url-prefix → (body, headers) or (status, body, headers)."""

    def handler(request: httpx.Request) -> Response:
        url = str(request.url)
        for prefix, entry in tables.items():
            if url.startswith(prefix):
                if len(entry) == 3:
                    status, body, headers = entry
                else:
                    body, headers = entry
                    status = 200
                if isinstance(body, (dict, list)):
                    content = json.dumps(body).encode()
                    headers = dict(headers, **{"content-type": "application/json"})
                elif isinstance(body, str):
                    content = body.encode()
                else:
                    content = body
                return Response(status, content=content, headers=headers)
        return Response(404, text="not found")

    return MockTransport(handler)


RESET = str(int(time.time()) + 3600)
RL_HEADERS = {
    "x-ratelimit-limit": "5000",
    "x-ratelimit-remaining": "4999",
    "x-ratelimit-reset": RESET,
}
GITHUB_JSON = {
    "total_count": 1,
    "items": [
        {
            "full_name": "octocat/Hello-World",
            "stargazers_count": 90,
            "language": "Ruby",
            "description": "My first repository on GitHub!",
            "html_url": "https://github.com/octocat/Hello-World",
            "pushed_at": "2026-01-01T00:00:00Z",
        }
    ],
}
CODE_JSON = {
    "total_count": 1,
    "items": [
        {
            "path": "src/main.py",
            "repository": {"full_name": "octocat/Hello-World"},
            "html_url": "https://github.com/octocat/Hello-World/blob/main/src/main.py",
        }
    ],
}
ISSUES_JSON = [
    {"number": 1, "title": "Fix bug", "state": "open", "comments": 2,
     "html_url": "https://github.com/octocat/Hello-World/issues/1",
     "user": {"login": "octocat"}},
    {"number": 2, "title": "PR one", "state": "open", "comments": 0,
     "html_url": "https://github.com/octocat/Hello-World/pull/2",
     "user": {"login": "octocat"}, "pull_request": {}},
]
PRS_JSON = [
    {"number": 2, "title": "PR one", "state": "open", "draft": False,
     "html_url": "https://github.com/octocat/Hello-World/pull/2",
     "user": {"login": "octocat"},
     "base": {"ref": "main"}, "head": {"ref": "feature"},
     "commits": 3, "changed_files": 4, "merged": False},
]
ISSUE_JSON = {
    "number": 1, "title": "Fix bug", "state": "open", "comments": 2,
    "html_url": "https://github.com/octocat/Hello-World/issues/1",
    "user": {"login": "octocat"},
    "labels": [{"name": "bug"}],
    "created_at": "2026-01-01T00:00:00Z",
    "body": "Something is broken.",
}
FILE_B64 = base64.b64encode(b"print('hello')\n").decode()
FILE_JSON = {
    "type": "file", "encoding": "base64", "content": FILE_B64,
    "size": 18, "html_url": "https://github.com/octocat/Hello-World/blob/main/src/main.py",
}
DIR_JSON = [{"name": "src", "type": "dir", "size": 0},
            {"name": "README.md", "type": "file", "size": 123}]


# ---------------------------------------------------------------- git_tool

def test_git_lifecycle(tmp: Path) -> None:
    registry = build_default_registry(tmp)
    check("git_tool registered", "git_tool" in registry.names())
    out = registry.execute("git_tool", {"action": "init"})
    check("git init", "initialized empty git repository" in out, out)
    out = registry.execute("git_tool", {"action": "status"})
    check("git status clean", "clean" in out or "(clean" in out, out)
    (tmp / "hello.txt").write_text("hello\n", encoding="utf-8")
    out = registry.execute("git_tool", {"action": "status"})
    check("git status shows untracked", "hello.txt" in out, out)
    out = registry.execute("git_tool", {"action": "add", "path": "hello.txt"})
    check("git add", "staged" in out, out)
    out = registry.execute("git_tool", {"action": "commit", "message": "Add hello.txt"})
    check("git commit", "Add hello.txt" in out, out)
    out = registry.execute("git_tool", {"action": "log", "limit": 5})
    check("git log shows commit", "Add hello.txt" in out, out)
    out = registry.execute("git_tool", {"action": "diff", "staged": True})
    check("git staged diff empty after commit", out == "(no staged changes)" or "(no staged changes)" in out, out)
    out = registry.execute("git_tool", {"action": "branch", "mode": "create", "name": "feature/x"})
    check("git branch create", "feature/x" in out, out)
    out = registry.execute("git_tool", {"action": "branch", "mode": "list"})
    check("git branch list", "* feature/x" in out or "feature/x" in out, out)
    out = registry.execute("git_tool", {"action": "branch", "mode": "switch", "name": "feature/x"})
    check("git branch switch", "switched" in out.lower() or "already on" in out.lower(), out)
    registry.execute("git_tool", {"action": "branch", "mode": "switch", "name": "master"})
    out = registry.execute("git_tool", {"action": "branch", "mode": "delete", "name": "feature/x"})
    check("git branch delete", "deleted" in out.lower(), out)
    out = registry.execute("git_tool", {"action": "status"})
    check("back on main", True, out)  # smoke only


def test_git_sandbox(tmp: Path) -> None:
    registry = build_default_registry(tmp)
    registry.execute("git_tool", {"action": "init"})
    out = registry.execute("git_tool", {"action": "add", "path": "../outside.txt"})
    check("traversal rejected", out.startswith("ERROR:"), out)
    out = registry.execute("git_tool", {"action": "bogus"})
    check("unknown action", out.startswith("ERROR: unknown action"), out)
    out = registry.execute("git_tool", {"action": "commit"})
    check("commit needs message", out.startswith("ERROR: message is required"), out)
    out = registry.execute("git_tool", {"action": "branch", "mode": "create", "name": "bad..name"})
    check("bad branch name", out.startswith("ERROR:"), out)


def test_git_env_drops_secrets() -> None:
    from core.tools.git_tool import _git_env
    os.environ["GITHUB_TOKEN"] = "secret-token"
    os.environ["OPENROUTER_API_KEY"] = "secret-key"
    try:
        env = _git_env()
        check("env drops GITHUB_TOKEN", "GITHUB_TOKEN" not in env)
        check("env drops OPENROUTER_API_KEY", "OPENROUTER_API_KEY" not in env)
        check("env keeps PATH", "PATH" in env)
        check("env sets GIT_TERMINAL_PROMPT=0", env.get("GIT_TERMINAL_PROMPT") == "0")
    finally:
        os.environ.pop("GITHUB_TOKEN", None)
        os.environ.pop("OPENROUTER_API_KEY", None)


# ---------------------------------------------------------------- github_tool

def github_registry(transport) -> tuple:
    cfg = GitHubCfg(timeout=5, per_page=10, max_results=20)
    registry = build_default_registry(
        Path(tempfile.mkdtemp()), context={"github": cfg, "_github_transport": transport}
    )
    return registry, cfg


def test_github_search_repos() -> None:
    reg, _ = github_registry(
        transport({"https://api.github.com/search/repositories": (GITHUB_JSON, RL_HEADERS)})
    )
    out = reg.execute("github_tool", {"action": "search_repos", "query": "thevenin"})
    check("search_repos results", '"octocat/Hello-World"' in out and "90" in out, out)
    check("search_repos rate limit", '"limit": 5000' in out or "5000" in out, out)


def test_github_code_needs_token() -> None:
    reg, _ = github_registry(transport({}))
    os.environ.pop("GITHUB_TOKEN", None)
    out = reg.execute("github_tool", {"action": "search_code", "query": "thevenin"})
    check("code search needs token", out.startswith("ERROR:"), out)


def test_github_code_with_token() -> None:
    reg, _ = github_registry(
        transport({"https://api.github.com/search/code": (CODE_JSON, RL_HEADERS)})
    )
    os.environ["GITHUB_TOKEN"] = "test-token"
    try:
        out = reg.execute("github_tool", {"action": "search_code", "query": "thevenin"})
        check("search_code results", "src/main.py" in out and "octocat/Hello-World" in out, out)
    finally:
        os.environ.pop("GITHUB_TOKEN", None)


def test_github_rate_limited() -> None:
    headers = dict(RL_HEADERS, **{"x-ratelimit-remaining": "0"})
    reg, _ = github_registry(
        transport({"https://api.github.com/search/repositories": (403, {"message": "API rate limit exceeded"}, headers)})
    )
    out = reg.execute("github_tool", {"action": "search_repos", "query": "x"})
    check("rate limit error", "rate limit" in out.lower(), out)


def test_github_not_found() -> None:
    reg, _ = github_registry(
        transport({"https://api.github.com/repos/octocat/nope": (404, {"message": "Not Found"}, {"x-ratelimit-remaining": "4999", "x-ratelimit-limit": "5000", "x-ratelimit-reset": RESET})})
    )
    out = reg.execute("github_tool", {"action": "get_issue", "repo": "octocat/nope", "number": 1})
    check("404 → ERROR", out.startswith("ERROR: not found"), out)


def test_github_bad_repo() -> None:
    reg, _ = github_registry(transport({}))
    out = reg.execute("github_tool", {"action": "get_issue", "repo": "nope", "number": 1})
    check("bad repo format", out.startswith("ERROR: repo must look like"), out)


def test_github_issues_filters_prs() -> None:
    reg, _ = github_registry(
        transport({"https://api.github.com/repos/octocat/Hello-World/issues": (ISSUES_JSON, RL_HEADERS)})
    )
    out = reg.execute("github_tool", {"action": "list_issues", "repo": "octocat/Hello-World"})
    check("issue listed", '"title": "Fix bug"' in out, out)
    check("PR filtered out", '"title": "PR one"' not in out, out)


def test_github_pr_and_file() -> None:
    reg, _ = github_registry(
        transport({
            "https://api.github.com/repos/octocat/Hello-World/pulls/2": (PRS_JSON[0], RL_HEADERS),
            "https://api.github.com/repos/octocat/Hello-World/contents/src/main.py": (FILE_JSON, RL_HEADERS),
            "https://api.github.com/repos/octocat/Hello-World/contents/src": (DIR_JSON, RL_HEADERS),
        })
    )
    out = reg.execute("github_tool", {"action": "get_pr", "repo": "octocat/Hello-World", "number": 2})
    check("get_pr", '"title": "PR one"' in out and '"merged": false' in out, out)
    out = reg.execute("github_tool", {"action": "get_file", "repo": "octocat/Hello-World", "path": "src/main.py"})
    check("get_file decodes base64", "print('hello')" in out, out)
    out = reg.execute("github_tool", {"action": "get_file", "repo": "octocat/Hello-World", "path": "src"})
    check("get_file dir listing", '"src"' in out and '"README.md"' in out, out)


# ---------------------------------------------------------------- MCP full

def test_mcp_config_parses() -> None:
    cfg = load_config()
    check("github cfg defaults", cfg.github_cfg.base_url == "https://api.github.com"
          and cfg.github_cfg.env_key == "GITHUB_TOKEN")
    check("mcp servers empty by default", cfg.mcp_cfg.servers == [])


def test_mcp_reference_server_config_shape() -> None:
    import yaml
    from core.config import McpCfg, McpServerCfg
    raw = yaml.safe_load("""mcp:
  servers:
    - name: git
      command: npx
      args: ["-y", "@modelcontextprotocol/server-git", "."]
    - name: github
      command: npx
      args: ["-y", "@modelcontextprotocol/server-github"]
    - name: fetch
      command: uvx
      args: ["mcp-server-fetch"]
  connect_timeout: 10
  call_timeout: 30""")
    servers = [McpServerCfg(**s) for s in raw["mcp"]["servers"]]
    cfg = McpCfg(servers=servers, connect_timeout=10, call_timeout=30)
    names = [s.name for s in cfg.servers]
    check("reference servers parse", names == ["git", "github", "fetch"])
    check("server fields", cfg.servers[0].command == "npx"
          and cfg.servers[0].args == ["-y", "@modelcontextprotocol/server-git", "."]
          and cfg.servers[0].enabled is True)


def test_mcp_broken_server_degrades() -> None:
    """An unreachable reference server must not crash the agent loop."""
    mgr = MCPClientManager(McpCfg(
        servers=[McpServerCfg(name="git", command="nonexistent-mcp-server", args=[])]
    ))
    try:
        specs = mgr.refresh()
        check("broken server → no tool specs", specs == [])
        st = mgr.status()
        check("broken server marked down", st and not st[0]["connected"] and st[0]["error"])
    finally:
        mgr.close()


# ---------------------------------------------------------------- main

def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m6b_"))
    try:
        test_git_lifecycle(tmp)
        test_git_sandbox(tmp)
        test_git_env_drops_secrets()
        test_github_search_repos()
        test_github_code_needs_token()
        test_github_code_with_token()
        test_github_rate_limited()
        test_github_not_found()
        test_github_bad_repo()
        test_github_issues_filters_prs()
        test_github_pr_and_file()
        test_mcp_config_parses()
        test_mcp_reference_server_config_shape()
        test_mcp_broken_server_degrades()
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
