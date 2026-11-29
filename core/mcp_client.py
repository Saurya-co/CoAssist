"""Config-driven MCP client: remote MCP server tools become local `ToolSpec`s.

Config (`config.yaml → mcp.servers`), one entry per server:

    servers:
      - name: fs
        command: uvx                # stdio transport
        args: ["mcp-server-filesystem", "/path"]
        enabled: true
      - name: remote
        url: https://mcp.example.com/mcp   # streamable-HTTP transport
        enabled: true

Servers start lazily on first `refresh()` (one background event-loop thread per
server) and degrade gracefully: unreachable/broken servers are marked down and
their tools return ERROR strings instead of crashing the agent loop. With the
default `servers: []` this is a zero-cost no-op.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from typing import Any

from .config import McpCfg, McpServerCfg
from .tools.registry import ToolSpec

_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _safe(name: str) -> str:
    return _NAME_RE.sub("_", name).strip("_")[:60] or "tool"


def _text_of(result: Any) -> str:
    """Flatten an MCP CallToolResult into text."""
    if getattr(result, "isError", False):
        parts: list[str] = []
        for c in getattr(result, "content", []) or []:
            t = getattr(c, "text", None)
            if t:
                parts.append(t)
        return "ERROR: " + "; ".join(parts) if parts else "ERROR: MCP tool call failed"
    sc = getattr(result, "structuredContent", None)
    if sc is not None:
        return json.dumps(sc, ensure_ascii=False)
    parts = []
    for c in getattr(result, "content", []) or []:
        t = getattr(c, "text", None)
        if t:
            parts.append(t)
    return "\n".join(parts)


class _ServerHandle:
    """One MCP server: owns a background loop thread + a ClientSession."""

    def __init__(self, cfg: McpServerCfg) -> None:
        self.cfg = cfg
        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self._ready = threading.Event()
        self.session: Any = None
        self._cms: list[Any] = []
        self.tools: list[Any] = []
        self.down = False
        self.error: str | None = None
        self._close_lock = threading.Lock()

    # ---- loop management

    def _run(self) -> None:
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self._ready.set()
        try:
            self.loop.run_forever()
        finally:
            self.loop.close()

    def _ensure_started(self) -> None:
        with self._close_lock:
            if self.thread is None:
                self._ready.clear()
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()
                self._ready.wait(10)

    def _submit(self, coro: Any, timeout: float) -> Any:
        self._ensure_started()
        assert self.loop is not None
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return fut.result(timeout=timeout)

    # ---- async work on the loop

    async def _connect(self, timeout: float) -> None:
        from mcp import ClientSession, StdioServerParameters

        if self.session is not None:
            return
        if self.cfg.url:
            from mcp.client.streamable_http import streamablehttp_client

            cm = streamablehttp_client(self.cfg.url)
        else:
            from mcp.client.stdio import stdio_client

            params = StdioServerParameters(
                command=self.cfg.command or "uvx",
                args=list(self.cfg.args or []),
                env={**os.environ, **self.cfg.env},
            )
            cm = stdio_client(params)

        read, write = await asyncio.wait_for(cm.__aenter__(), timeout)
        session_cm = ClientSession(read, write)
        session = await asyncio.wait_for(session_cm.__aenter__(), timeout)
        await asyncio.wait_for(session.initialize(), timeout)
        result = await asyncio.wait_for(session.list_tools(), timeout)
        self._cms = [cm, session_cm]
        self.session = session
        self.tools = list(getattr(result, "tools", []) or [])
        self.down = False
        self.error = None

    async def _call(self, name: str, arguments: dict, timeout: float) -> Any:
        from mcp import ClientSession

        if self.session is None or not isinstance(self.session, ClientSession):
            await self._connect(timeout)
        else:
            await asyncio.wait_for(self._connect(timeout), 0.1)
        res = await asyncio.wait_for(
            self.session.call_tool(name, arguments), timeout
        )
        return res

    def discover(self, timeout: float) -> None:
        self._submit(self._connect(timeout), timeout)

    def call(self, name: str, arguments: dict, timeout: float) -> str | None:
        try:
            res = self._submit(self._call(name, arguments, timeout), timeout + 5)
        except Exception as exc:  # noqa: BLE001
            self._mark_down(f"{type(exc).__name__}: {exc}")
            return None
        self.down = False
        self.error = None
        return _text_of(res)

    def _mark_down(self, error: str) -> None:
        self.down = True
        self.error = error
        self.session = None
        self._cms = []

    def close(self) -> None:
        with self._close_lock:
            if self.loop is None:
                return

            async def _shutdown() -> None:
                for cm in reversed(self._cms):
                    try:
                        await cm.__aexit__(None, None, None)
                    except Exception:  # noqa: BLE001
                        pass

            try:
                fut = asyncio.run_coroutine_threadsafe(_shutdown(), self.loop)
                fut.result(5)
            except Exception:  # noqa: BLE001
                pass
            self.loop.call_soon_threadsafe(self.loop.stop)
            self._cms = []
            self.session = None


class MCPClientManager:
    """Holds MCP server handles; `refresh()` turns remote tools into ToolSpecs."""

    def __init__(self, cfg: McpCfg) -> None:
        self.cfg = cfg
        self.handles: dict[str, _ServerHandle] = {
            s.name: _ServerHandle(s) for s in cfg.servers if s.enabled
        }

    def refresh(self) -> list[ToolSpec]:
        """ (re)connect every server and return one ToolSpec per remote tool."""
        specs: list[ToolSpec] = []
        for name, handle in self.handles.items():
            try:
                handle.discover(self.cfg.connect_timeout)
            except Exception as exc:  # noqa: BLE001
                handle._mark_down(f"{type(exc).__name__}: {exc}")
                continue
            for tool in handle.tools:
                specs.append(self._spec(name, tool))
        return specs

    def _spec(self, server: str, tool: Any) -> ToolSpec:
        tname = getattr(tool, "name", "tool")
        tdesc = getattr(tool, "description", "") or ""
        schema = getattr(tool, "inputSchema", None) or {
            "type": "object",
            "properties": {},
        }

        def handler(args: dict, _s: str = server, _t: str = tname) -> str:
            res = self.call(_s, _t, args or {})
            if res is None:
                h = self.handles[_s]
                return f"ERROR: MCP server '{_s}' unavailable ({h.error})"
            return res

        return ToolSpec(
            name=f"mcp_{_safe(server)}_{_safe(tname)}",
            description=f"[MCP:{server}] {tdesc or tname}",
            parameters=schema,
            handler=handler,
        )

    def call(self, server: str, tool: str, arguments: dict) -> str | None:
        handle = self.handles.get(server)
        if handle is None:
            return None
        return handle.call(tool, arguments, self.cfg.call_timeout)

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "server": name,
                "transport": "http" if h.cfg.url else "stdio",
                "connected": h.session is not None and not h.down,
                "tools": [getattr(t, "name", "?") for t in h.tools],
                "error": h.error,
            }
            for name, h in self.handles.items()
        ]

    def close(self) -> None:
        for handle in self.handles.values():
            handle.close()
