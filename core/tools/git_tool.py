"""Workspace-scoped git tool: status / diff / log / branch / add / commit.

Runs the local `git` binary as a subprocess inside the project workspace —
same sandbox contract as `python_exec`:

1. Fixed subcommand allow-list (no arbitrary git arguments, no network verbs
   such as push/pull/fetch/remote).
2. Path arguments are resolved against the workspace and rejected on escape
   (traversal, absolute paths outside, symlink escapes).
3. Whitelist environment (no API keys/tokens) with `GIT_TERMINAL_PROMPT=0` so
   a credential prompt can never hang the agent.
4. Hard timeout with output truncation.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .files_tool import _safe_path
from .registry import ToolSpec

DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 20.0
MAX_OUTPUT = 8000
MAX_LOG = 50
MAX_COMMIT_MSG = 2000

_BRANCH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}")

# Environment whitelist — everything else (API keys, tokens) is dropped.
_ENV_WHITELIST = {
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "PATH",
    "COMSPEC",
    "TEMP",
    "TMP",
    "WINDIR",
    "HOME",
    "USERPROFILE",
    "PYTHONIOENCODING",
    "PYTHONUTF8",
}

_ACTIONS = ("init", "status", "diff", "log", "branch", "add", "commit")


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV_WHITELIST}
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",  # never block on a credential prompt
            "GIT_PAGER": "cat",
            "PAGER": "cat",
            "GIT_OPTIONAL_LOCKS": "0",  # read-only ops don't take the index lock
        }
    )
    return env


def _run_git(repo: Path, argv: list[str], timeout: float) -> tuple[int, str]:
    """Run `git -C repo <argv>` with the sandbox env. Returns (code, output)."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *argv],
            capture_output=True,
            timeout=timeout,
            env=_git_env(),
            cwd=str(repo),
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT: git {' '.join(argv[:2])} exceeded {timeout}s."
    except FileNotFoundError:
        return 127, "ERROR: `git` executable not found on PATH."
    out = (proc.stdout or b"").decode("utf-8", errors="replace")
    err = (proc.stderr or b"").decode("utf-8", errors="replace")
    text = (out + ("\n" + err if err.strip() else "")).strip()
    return proc.returncode, text


def _finish(code: int, text: str, hint: str = "") -> str:
    if not text:
        text = "(no output)"
    if code == 128 and "not a git repository" in text.lower():
        return "ERROR: the workspace is not a git repository — use action='init' first."
    if code != 0 and not text.startswith("ERROR") and not text.startswith("TIMEOUT"):
        text = f"ERROR: git exited {code}: {text}"
    if hint and code != 0:
        text += f"\n{hint}"
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + f"\n...[truncated, {len(text)} chars total]"
    return text


def _repo(args: dict) -> Path:
    return Path(str(args.get("_workspace") or Path.cwd())).resolve()


def _branch_name(raw: object) -> str:
    name = str(raw or "").strip()
    if not name:
        raise ValueError("branch name is required")
    if name.startswith("-") or name.startswith("/") or ".." in name or name.endswith("/"):
        raise ValueError(f"invalid branch name {name!r}")
    if not _BRANCH_RE.fullmatch(name):
        raise ValueError(
            f"invalid branch name {name!r} (letters, digits, '.', '_', '/' only)"
        )
    return name


def _relative_path(args: dict, repo: Path, key: str = "path", must_exist: bool = True) -> str:
    """Validate a workspace-relative path and return it for git argv use."""
    raw = str(args.get(key, "") or "").strip()
    if not raw:
        return ""
    p = _safe_path({key: raw}, repo)
    if must_exist and not p.exists():
        raise ValueError(f"not found: {raw}")
    return str(p.relative_to(repo))


def _init(args: dict) -> str:
    repo = _repo(args)
    if (repo / ".git").exists():
        return "already a git repository"
    code, text = _run_git(repo, ["init"], float(args.get("_git_timeout", DEFAULT_TIMEOUT)))
    if code == 0:
        return "initialized empty git repository"
    return _finish(code, text)


def _status(args: dict) -> str:
    repo = _repo(args)
    code, text = _run_git(
        repo,
        ["status", "--porcelain=v1", "--branch"],
        float(args.get("_git_timeout", DEFAULT_TIMEOUT)),
    )
    if code != 0:
        return _finish(code, text)
    body = "\n".join(l for l in text.splitlines() if not l.startswith("##"))
    header = "\n".join(l for l in text.splitlines() if l.startswith("##"))
    if not body.strip():
        return f"{header}\n(clean — nothing to commit, working tree clean)" if header else "(clean — nothing to commit, working tree clean)"
    return text


def _diff(args: dict) -> str:
    repo = _repo(args)
    argv = ["diff", "--stat", "--patch"]
    if args.get("staged"):
        argv.append("--cached")
    path = _relative_path(args, repo, must_exist=False)
    argv.append("--")
    if path:
        argv.append(path)
    code, text = _run_git(repo, argv, float(args.get("_git_timeout", DEFAULT_TIMEOUT)))
    if code == 0 and not text:
        what = "staged changes" if args.get("staged") else "unstaged changes"
        return f"(no {what})"
    return _finish(code, text)


def _log(args: dict) -> str:
    repo = _repo(args)
    try:
        count = min(max(int(args.get("limit", 20)), 1), MAX_LOG)
    except (TypeError, ValueError):
        count = 20
    argv = [
        "log",
        f"-n{count}",
        "--pretty=format:%h %ad %s",
        "--date=short",
        "--decorate",
    ]
    path = _relative_path(args, repo, must_exist=False)
    if path:
        argv.extend(["--", path])
    code, text = _run_git(repo, argv, float(args.get("_git_timeout", DEFAULT_TIMEOUT)))
    if code == 0 and not text:
        text = "(no commits yet)"
    return _finish(code, text)


def _branch(args: dict) -> str:
    repo = _repo(args)
    mode = str(args.get("mode", "list")).lower()
    timeout = float(args.get("_git_timeout", DEFAULT_TIMEOUT))
    if mode == "list":
        code, text = _run_git(repo, ["branch", "--list"], timeout)
        return _finish(code, text or "(no branches)")
    name = _branch_name(args.get("name"))
    if mode == "create":
        code, text = _run_git(repo, ["switch", "-c", name], timeout)
        return _finish(code, text or f"created and switched to '{name}'")
    if mode == "switch":
        code, text = _run_git(repo, ["switch", name], timeout)
        return _finish(code, text or f"switched to '{name}'")
    if mode == "delete":
        code, text = _run_git(repo, ["branch", "-d", name], timeout)
        return _finish(code, text or f"deleted branch '{name}'")
    return f"ERROR: unknown mode '{mode}'. Use: list, create, switch, delete"


def _add(args: dict) -> str:
    repo = _repo(args)
    timeout = float(args.get("_git_timeout", DEFAULT_TIMEOUT))
    if args.get("all"):
        code, text = _run_git(repo, ["add", "-A"], timeout)
        return _finish(code, text or "staged all changes")
    path = _relative_path(args, repo)
    if not path:
        return "ERROR: path is required (or pass all=true)"
    code, text = _run_git(repo, ["add", "--", path], timeout)
    return _finish(code, text or f"staged {path}")


def _commit(args: dict) -> str:
    repo = _repo(args)
    msg = str(args.get("message", "") or "").strip()
    if not msg:
        return "ERROR: message is required"
    if len(msg) > MAX_COMMIT_MSG:
        return f"ERROR: message too long ({len(msg)} > {MAX_COMMIT_MSG})"
    timeout = float(args.get("_git_timeout", DEFAULT_TIMEOUT))

    # A workspace repo may have no author configured; supply a local fallback
    # instead of failing with "Please tell me who you are".
    _, email = _run_git(repo, ["config", "--get", "user.email"], timeout)
    prefix: list[str] = []
    if not email.strip():
        prefix = [
            "-c", "user.name=Agentic AI",
            "-c", "user.email=agentic@localhost",
        ]

    code, text = _run_git(repo, [*prefix, "commit", "-m", msg], timeout)
    if code != 0 and "nothing to commit" in text:
        return "ERROR: nothing to commit — stage changes first (action='add')"
    if code != 0:
        return _finish(code, text)
    _, head = _run_git(repo, ["log", "-1", "--pretty=format:%h %ad %s", "--date=short"], timeout)
    return head or "committed"


def _handler(args: dict) -> str:
    action = str(args.get("action", "status")).lower()
    if action not in _ACTIONS:
        return f"ERROR: unknown action '{action}'. Use: {', '.join(_ACTIONS)}"
    handlers = {
        "init": _init,
        "status": _status,
        "diff": _diff,
        "log": _log,
        "branch": _branch,
        "add": _add,
        "commit": _commit,
    }
    try:
        return handlers[action](args)
    except ValueError as exc:
        return f"ERROR: {exc}"
    except PermissionError as exc:
        return f"ERROR: {exc}"


SPEC = ToolSpec(
    name="git_tool",
    description=(
        "Local git in the project workspace: status, diff, log, branch, "
        "add, commit, init. Read-mostly view of the repo plus staging and "
        "committing; no network operations (no push/pull/fetch)."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": list(_ACTIONS),
                "description": "What to do (default: status).",
            },
            "path": {
                "type": "string",
                "description": "Workspace-relative path (diff/log filter, or the file to stage).",
            },
            "staged": {"type": "boolean", "description": "Diff the index instead of the worktree (action='diff')."},
            "limit": {"type": "integer", "description": f"Commits to show (action='log', max {MAX_LOG})."},
            "mode": {
                "type": "string",
                "enum": ["list", "create", "switch", "delete"],
                "description": "Branch operation (action='branch').",
            },
            "name": {"type": "string", "description": "Branch name (action='branch')."},
            "all": {"type": "boolean", "description": "Stage every change (action='add')."},
            "message": {"type": "string", "description": "Commit message (action='commit')."},
        },
        "required": ["action"],
    },
    handler=_handler,
)
