"""Workspace-scoped file tools: read / write / list.

Everything is confined to the project workspace directory — path traversal
(`../`, absolute paths outside, symlink escapes) is rejected.
"""

from __future__ import annotations

from pathlib import Path

from .registry import ToolSpec

MAX_READ_CHARS = 20000
MAX_WRITE_CHARS = 200000


def _safe_path(args: dict, workspace: Path) -> Path:
    raw = str(args.get("path", "")).strip()
    if not raw:
        raise ValueError("path is required")
    root = workspace.resolve()
    p = Path(raw)
    candidate = (root / p).resolve() if not p.is_absolute() else p.resolve()
    if not candidate.is_relative_to(root):
        raise PermissionError(
            f"path escapes the workspace ({raw!r} is outside {root})"
        )
    return candidate


def _read(args: dict) -> str:
    workspace = Path(args["_workspace"])
    p = _safe_path(args, workspace)
    if not p.exists():
        return f"ERROR: not found: {p.relative_to(workspace)}"
    if p.is_dir():
        return f"ERROR: {p.relative_to(workspace)} is a directory — use action='list'"
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_READ_CHARS:
        text = text[:MAX_READ_CHARS] + f"\n...[truncated, {len(text)} chars total]"
    return text or "(empty file)"


def _write(args: dict) -> str:
    workspace = Path(args["_workspace"])
    p = _safe_path(args, workspace)
    content = str(args.get("content", ""))
    if len(content) > MAX_WRITE_CHARS:
        return f"ERROR: content too large ({len(content)} > {MAX_WRITE_CHARS})"
    p.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if args.get("append") else "w"
    if mode == "a" and p.exists():
        content = "\n" + content
    p.write_text(content, encoding="utf-8")
    rel = p.relative_to(workspace)
    return f"wrote {len(content)} chars to {rel}"


def _list(args: dict) -> str:
    workspace = Path(args["_workspace"])
    raw = str(args.get("path", ".")).strip() or "."
    p = _safe_path({"path": raw}, workspace)
    if not p.exists():
        return f"ERROR: not found: {raw}"
    if p.is_file():
        return f"{p.name}  ({p.stat().st_size} bytes)"
    entries = sorted(p.iterdir(), key=lambda e: (e.is_file(), e.name.lower()))
    if not entries:
        return "(empty directory)"
    lines = []
    for e in entries[:200]:
        if e.is_dir():
            lines.append(f"  {e.name}/")
        else:
            lines.append(f"  {e.name}  ({e.stat().st_size} bytes)")
    more = f"\n  ... {len(entries) - 200} more" if len(entries) > 200 else ""
    return "\n".join(lines) + more


def _handler(args: dict) -> str:
    action = args.get("action", "read")
    handlers = {"read": _read, "write": _write, "list": _list}
    fn = handlers.get(action)
    if fn is None:
        return f"ERROR: unknown action '{action}'. Use: read, write, list"
    return fn(args)


SPEC = ToolSpec(
    name="file_tool",
    description=(
        "Read, write, and list files inside the project workspace. Use to "
        "inspect code/data, save generated solutions or notes, and explore "
        "directories. Paths are relative to the workspace root."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["read", "write", "list"]},
            "path": {"type": "string", "description": "File or directory path (workspace-relative)."},
            "content": {"type": "string", "description": "Text to write (action='write')."},
            "append": {"type": "boolean", "description": "Append instead of overwrite (action='write')."},
        },
        "required": ["action", "path"],
    },
    handler=_handler,
)
