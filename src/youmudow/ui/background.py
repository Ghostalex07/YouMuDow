"""Run work off the UI thread and deliver the result back on it.

Tkinter may only be touched from the main thread, so every background job in
the UI follows the same shape: do the slow thing in a worker, then hand the
result to ``MainWindow._schedule``. This module keeps that shape in one place
so a new job cannot forget the marshal step and call Tk from a worker.
"""

import logging
import queue
import threading
import tkinter as tk
from collections.abc import Callable
from typing import Any, Protocol

logger = logging.getLogger(__name__)

# Callbacks run per drain before yielding back to Tk, so a flood of log lines
# cannot starve the widget loop.
_BATCH = 100


class TkEventPump:
    """Deliver work from worker threads to the Tk thread.

    Tkinter may only be touched from the thread that owns the interpreter, so
    producers never call ``after()``: they only append to a ``SimpleQueue``
    (or replace the pending coalesced callback) and return. A single periodic
    callback, started and drained on the Tk thread, moves the work across.

    The pump self-schedules: 16 ms while there is work, 100 ms when idle, so
    an idle window does not spin and a producer is never blocked on Tk.
    """

    def __init__(
        self,
        root: Any,
        *,
        active_ms: int = 16,
        idle_ms: int = 100,
    ) -> None:
        self._root = root
        self._active_ms = active_ms
        self._idle_ms = idle_ms
        self._tasks: queue.SimpleQueue[tuple[Callable[..., Any], tuple[Any, ...]]] = (
            queue.SimpleQueue()
        )
        self._lock = threading.Lock()
        self._latest: Callable[[], None] | None = None
        self._running = False
        self._closed = False
        self._after_token: Any = None
        self._owner = threading.get_ident()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> None:
        """Begin draining. Must be called from the Tk thread."""
        with self._lock:
            if self._running or self._closed:
                return
            self._running = True
        self._schedule(0)

    def stop(self) -> None:
        """Drop pending work and stop draining.

        Safe from any thread: off the Tk thread it only marks the pump closed
        and clears the queue, leaving the scheduled callback to notice the
        closure when Tk runs it. Tk is never touched from a worker.
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._running = False
            token, self._after_token = self._after_token, None
            self._latest = None

        while True:
            try:
                self._tasks.get_nowait()
            except queue.Empty:
                break

        if token is not None and threading.get_ident() == self._owner:
            try:
                self._root.after_cancel(token)
            except (tk.TclError, RuntimeError):
                pass

    def call_soon(self, callback: Callable[..., Any], *args: Any) -> None:
        """Queue a callback in order. Safe from any thread.

        Every producer, including the Tk thread, appends to the same FIFO, so
        an event cannot overtake one queued before it. Owner-thread work wakes
        the pump immediately instead of waiting for the idle backoff.
        """
        with self._lock:
            if self._closed:
                return
            owner = threading.get_ident() == self._owner
        self._tasks.put((callback, args))
        if owner:
            self._wake()

    def call_latest(self, callback: Callable[[], None]) -> None:
        """Replace the pending coalesced callback. Safe from any thread."""
        with self._lock:
            if self._closed:
                return
            self._latest = callback
            owner = threading.get_ident() == self._owner
        if owner:
            self._wake()

    def _wake(self) -> None:
        """Bring the next drain forward (Tk thread only)."""
        with self._lock:
            if not self._running:
                return
            token, self._after_token = self._after_token, None
        if token is not None:
            try:
                self._root.after_cancel(token)
            except (tk.TclError, RuntimeError):
                return
        self._schedule(0)

    def _schedule(self, delay: int) -> None:
        with self._lock:
            if not self._running:
                return
        try:
            token = self._root.after(delay, self._drain)
        except (tk.TclError, RuntimeError):
            logger.debug("The Tk loop is gone; the event pump stops")
            with self._lock:
                self._running = False
                self._after_token = None
            return
        with self._lock:
            self._after_token = token

    def _run(self, callback: Callable[..., Any], args: tuple[Any, ...]) -> None:
        try:
            callback(*args)
        except Exception:
            logger.exception("A marshalled UI callback failed")

    def _drain(self) -> None:
        with self._lock:
            self._after_token = None
            if not self._running or self._closed:
                return

        did_work = False
        for _ in range(_BATCH):
            with self._lock:
                if self._closed:
                    return
            try:
                callback, args = self._tasks.get_nowait()
            except queue.Empty:
                break
            did_work = True
            self._run(callback, args)

        # A stop() from inside a callback must not run the coalesced work.
        with self._lock:
            if self._closed:
                return
            latest, self._latest = self._latest, None
        if latest is not None:
            did_work = True
            self._run(latest, ())

        self._schedule(self._active_ms if did_work else self._idle_ms)


class Scheduler(Protocol):
    def _schedule(self, callback: Callable[..., Any], *args: Any) -> None: ...


def run_in_background(
    owner: Scheduler,
    work: Callable[[], Any],
    on_result: Callable[[Any], None],
    *,
    on_error: Callable[[BaseException], None] | None = None,
    name: str | None = None,
) -> threading.Thread:
    """Run ``work`` in a daemon thread and call ``on_result`` on the Tk loop.

    Exceptions are logged and passed to ``on_error`` (also on the Tk loop), or
    swallowed with a log line when no handler is given: a background failure
    must never take the window down.
    """

    def runner() -> None:
        try:
            result = work()
        except BaseException as exc:
            logger.exception("Background job %s failed", name or "unnamed")
            if on_error is not None:
                owner._schedule(on_error, exc)
            return
        owner._schedule(on_result, result)

    thread = threading.Thread(target=runner, name=name, daemon=True)
    thread.start()
    return thread
