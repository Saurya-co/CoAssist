"""Application service layer — UI-agnostic session used by every front end.

`app.session.Session` owns the wiring that used to live inside the rich CLI
(`cli/main.py`): providers, scheduler, quota ledger, cache, memory, the study
subsystem, the student profile, the tool registry and the agent loop.

The rule of this package: **no printing, no console, no UI imports.** Every
method returns plain data (dicts / dataclasses) and every long-running
operation reports progress through callbacks. The CLI renders those results
with rich; the desktop app (NiceGUI) renders the same results in the browser.
"""

from __future__ import annotations

from .session import Session, SessionError, SessionEvents

__all__ = ["Session", "SessionError", "SessionEvents"]
