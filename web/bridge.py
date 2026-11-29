"""Bridge between NiceGUI's asyncio loop and the single-threaded backend.

Why a dedicated thread?
-----------------------
`core/`, `study/` and `app/session.py` open SQLite connections with the
default `check_same_thread=True` and the agent loop blocks while it streams.
Rather than sprinkling locks through the backend, the desktop app owns the
session in a **one-worker thread pool**:

* the session (and every SQLite connection) is created on that thread,
* every backend call is dispatched to that thread, so calls are serialized,
* streaming callbacks hop back to asyncio through `EventBus.publish`, which
  uses `loop.call_soon_threadsafe` (the callbacks fire on the worker thread),
* the UI thread never blocks, so the window stays responsive.

This also gives the app a free "one turn at a time" guarantee.
"""

from __future__ import annotations

import asyncio
import functools
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

from app.session import Session, SessionEvents

__all__ = ["Event", "EventBus", "SessionHost", "call_with_events", "pump"]


@dataclass(frozen=True)
class Event:
    """One backend event, marshalled from the worker thread to the UI."""

    kind: str  # text | tool | tool_done | error | status | progress
    data: dict[str, Any] = field(default_factory=dict)


class EventBus:
    """Fan-out from the worker thread to every connected client."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue[Event]] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._subscribers.discard(queue)

    def publish(self, event: Event) -> None:
        """Thread-safe: may be called from the session's worker thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._fan_out, event)

    def _fan_out(self, event: Event) -> None:
        for queue in list(self._subscribers):
            queue.put_nowait(event)


class SessionHost:
    """Owns the `Session` and the worker thread it lives on."""

    def __init__(self) -> None:
        self.bus = EventBus()
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="agentic-session"
        )
        self._session: Session | None = None
        self.error: str | None = None
        # Worker-side: True while a job is actually running on the session
        # thread. A cancelled asyncio task cannot stop that thread, so after a
        # UI timeout this stays True until the orphaned turn really finishes —
        # and the next turn waits instead of queueing behind it.
        self._busy = False
        # UI-side: True from submitting a turn until its await settles, which
        # closes the race where two clicks land before the worker starts.
        self.turn_inflight = False
        self.ui_timeout: float = 600.0

    @property
    def busy(self) -> bool:
        """A session call is running (or an orphaned turn is still draining)."""
        return self._busy

    # ------------------------------------------------------------- lifecycle

    @property
    def ready(self) -> bool:
        return self._session is not None

    async def start(self) -> None:
        """Create the session on the worker thread (idempotent)."""
        self.bus.bind(asyncio.get_running_loop())
        if self._session is not None:
            return
        try:
            self._session = await self._submit(self._create)
            self.error = None
        except Exception as exc:  # surfaced in the UI instead of a dead window
            self.error = f"{type(exc).__name__}: {exc}"

    async def close(self) -> None:
        if self._session is not None:
            try:
                await self._submit(self._session.close)
            finally:
                self._session = None
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------ calls

    def _create(self) -> Session:
        session = Session(
            events=SessionEvents(
                text=lambda delta: self.bus.publish(Event("text", {"text": delta})),
                tool=lambda name, args: self.bus.publish(
                    Event("tool", {"name": name, "args": args})
                ),
                tool_done=lambda name, result: self.bus.publish(
                    Event("tool_done", {"name": name, "result": result})
                ),
                error=lambda message: self.bus.publish(
                    Event("error", {"message": message})
                ),
                status=lambda message: self.bus.publish(
                    Event("status", {"message": message})
                ),
            )
        )
        # A multi-provider failover can spend one request_timeout per provider,
        # so the UI ceiling lives above the per-request one and is not fixed.
        self.ui_timeout = float(getattr(session.config, "ui_timeout", 600.0))
        return session

    def _run(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        self._busy = True
        try:
            return fn(*args, **kwargs)
        finally:
            self._busy = False

    async def _submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            self._executor, functools.partial(self._run, fn, *args, **kwargs)
        )

    async def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Invoke `Session.<method>(*args)` on the worker thread."""
        if self._session is None:
            await self.start()
        if self._session is None:
            raise RuntimeError(self.error or "session failed to start")
        return await self._submit(getattr(self._session, method), *args, **kwargs)

    # ---------------------------------------------------------------- helpers

    def make_progress(self, label: str) -> Callable[[int, int], None]:
        """Progress callback that streams through the bus (thread-safe)."""

        def progress(done: int, total: int) -> None:
            self.bus.publish(
                Event("progress", {"label": label, "done": done, "total": total})
            )

        return progress


async def pump(
    task: asyncio.Task,
    queue: asyncio.Queue[Event],
    handler: Callable[[Event], None],
) -> None:
    """Drive `task` while applying every event it produces, in order."""
    while not task.done():
        getter = asyncio.create_task(queue.get())
        try:
            done, _ = await asyncio.wait(
                {task, getter}, return_when=asyncio.FIRST_COMPLETED
            )
        except asyncio.CancelledError:
            getter.cancel()
            raise
        if getter in done:
            handler(getter.result())
        else:
            getter.cancel()
    # Events scheduled just before the task resolved.
    while not queue.empty():
        handler(queue.get_nowait())


async def call_with_events(
    host: SessionHost,
    queue: asyncio.Queue[Event],
    handler: Callable[[Event], None],
    method: str,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Await `Session.<method>` on the worker thread, applying its events live.

    The returned value is the session method's return value; exceptions are
    re-raised on the UI thread after any pending events were delivered.

    A hard timeout keeps the UI from staying stuck at "Thinking" when the
    model backend never returns; the caller surfaces the error instead.

    The timeout is a *UI* ceiling only: `task.cancel()` cannot interrupt the
    worker thread that is already streaming, so on expiry we leave the turn
    running and refuse to queue a second one behind it until it drains.
    """
    if host.turn_inflight or host.busy:
        raise TimeoutError(
            "still working on the previous request — wait for it to finish"
        )
    host.turn_inflight = True
    task = asyncio.create_task(host.call(method, *args, **kwargs))
    try:
        # Deliver live events while the call runs, then return its result.
        await asyncio.wait_for(pump(task, queue, handler), timeout=host.ui_timeout)
    except asyncio.TimeoutError:
        # Do NOT cancel: the underlying thread keeps going either way, and a
        # cancelled task would raise when it later completes.
        task.add_done_callback(_swallow_orphan)
        raise TimeoutError(
            f"the model backend did not respond within {int(host.ui_timeout)}s"
            " — it may still be running; try again shortly"
        )
    finally:
        host.turn_inflight = False
    return task.result()


def _swallow_orphan(task: asyncio.Task) -> None:
    """Retrieve (and discard) a late exception so it is not logged as leaked."""
    if not task.cancelled():
        task.exception()
