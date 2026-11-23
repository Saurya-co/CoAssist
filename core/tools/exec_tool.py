"""Sandboxed Python execution — subprocess, timeout, no network, no secrets.

Safety layers:
1. Runs in a SEPARATE subprocess (crashes don't take down the agent).
2. Network disabled: socket creation is blocked inside the child.
3. Secrets stripped: the child gets a whitelist environment (no API keys).
4. Timeout with hard kill (taskkill /T on Windows to reap children).
5. Output truncated to keep context bounded.
6. cwd is the workspace dir (file tools and exec share the same sandbox root).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .registry import ToolSpec

DEFAULT_TIMEOUT = 10
MAX_TIMEOUT = 20
MAX_OUTPUT = 4000

# Environment whitelist — everything else (API keys, tokens) is dropped.
_ENV_WHITELIST = {
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "PATH",
    "COMSPEC",
    "TEMP",
    "TMP",
    "WINDIR",
    "PYTHONIOENCODING",
    "PYTHONUTF8",
}

_RUNNER = r'''
import io, socket, sys, traceback

def _blocked(*a, **k):
    raise OSError("network access is disabled in the sandbox")

socket.socket = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.gethostbyname = _blocked
socket.gethostbyname_ex = _blocked

code_path, out_path = sys.argv[1], sys.argv[2]
captured = io.StringIO()
old_out, old_err = sys.stdout, sys.stderr
sys.stdout = captured
sys.stderr = captured
status = 0
try:
    with open(code_path, encoding="utf-8") as f:
        source = f.read()
    exec(compile(source, "<sandbox>", "exec"), {"__name__": "__main__"})
except SystemExit:
    pass
except BaseException:
    traceback.print_exc(file=captured)
    status = 1
finally:
    sys.stdout, sys.stderr = old_out, old_err
    with open(out_path, "w", encoding="utf-8", errors="replace") as f:
        f.write(captured.getvalue())
sys.exit(status)
'''


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        proc.kill()


def _run_sandboxed(code: str, workspace: Path, timeout: float) -> str:
    workspace.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV_WHITELIST}
    env["PYTHONIOENCODING"] = "utf-8"

    with tempfile.TemporaryDirectory(dir=workspace) as tmp:
        tmp_path = Path(tmp)
        code_file = tmp_path / "code.py"
        out_file = tmp_path / "out.txt"
        runner_file = tmp_path / "runner.py"
        code_file.write_text(code, encoding="utf-8")
        runner_file.write_text(_RUNNER, encoding="utf-8")

        proc = subprocess.Popen(
            [sys.executable, str(runner_file), str(code_file), str(out_file)],
            cwd=workspace,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            proc.wait()
            return f"TIMEOUT: execution exceeded {timeout}s and was killed."

        output = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
        if not output and err:
            output = err.decode("utf-8", errors="replace")
        output = output.rstrip()
        if not output:
            output = "(no output)"
        if len(output) > MAX_OUTPUT:
            output = output[:MAX_OUTPUT] + f"\n...[truncated, {len(output)} chars total]"
        return output


def _handler(args: dict) -> str:
    code = args.get("code", "")
    if not code.strip():
        return "ERROR: no code provided."
    timeout = min(float(args.get("timeout", DEFAULT_TIMEOUT)), MAX_TIMEOUT)
    workspace = Path(args.get("_workspace") or Path.cwd())
    return _run_sandboxed(code, workspace, timeout)


SPEC = ToolSpec(
    name="python_exec",
    description=(
        "Run Python code in a sandboxed subprocess (no network, no secrets, "
        "timeout). Use for computation, numeric work, plotting prep, and any "
        "calculation that is easier in code than in prose. print() your results."
    ),
    parameters={
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Python source to execute."},
            "timeout": {
                "type": "number",
                "description": f"Seconds before kill (max {MAX_TIMEOUT}, default {DEFAULT_TIMEOUT}).",
            },
        },
        "required": ["code"],
    },
    handler=_handler,
)
