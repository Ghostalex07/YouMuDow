"""Unit tests for the Tk marshalling pump.

These run without a display: ``FakeRoot`` records the callbacks Tk would run
and executes them on the thread that drains the pump, which is exactly the
contract the real ``root.after`` relies on.
"""

import threading
import tkinter as tk
from unittest.mock import Mock

import pytest

from youmudow.ui.background import TkEventPump

MAIN = threading.get_ident()


class FakeRoot:
    def __init__(self) -> None:
        self.scheduled: list[tuple[str, tuple]] = []
        self.after_delays: list[int] = []
        self.cancelled: list[str] = []
        self.ran_on: list[int] = []
        self._counter = 0

    def after(self, delay, callback, *args):
        if threading.get_ident() != MAIN:
            raise RuntimeError("Tk was called from a worker thread")
        self._counter += 1
        token = f"after-{self._counter}"
        self.after_delays.append(delay)
        self.scheduled.append((token, (callback, args)))
        return token

    def after_cancel(self, token):
        if threading.get_ident() != MAIN:
            raise RuntimeError("Tk was called from a worker thread")
        self.cancelled.append(token)
        self.scheduled = [entry for entry in self.scheduled if entry[0] != token]

    def run_pending(self, limit: int = 20) -> None:
        for _ in range(limit):
            if not self.scheduled:
                return
            _token, (callback, args) = self.scheduled.pop(0)
            self.ran_on.append(threading.get_ident())
            callback(*args)


@pytest.fixture
def root():
    return FakeRoot()


@pytest.fixture
def pump(root):
    pump = TkEventPump(root)
    pump.start()
    yield pump
    pump.stop()


def test_a_worker_thread_never_touches_tk(root, pump):
    called: list[int] = []

    def produce() -> None:
        for value in range(50):
            pump.call_soon(lambda value=value: called.append(value))

    thread = threading.Thread(target=produce)
    thread.start()
    thread.join(timeout=2)

    assert not thread.is_alive()
    assert threading.get_ident() not in root.ran_on
    root.run_pending()
    assert called == list(range(50))
    assert all(thread_id == MAIN for thread_id in root.ran_on)


def test_producers_do_not_wait_for_the_main_thread(root, pump):
    def produce() -> None:
        for _ in range(1000):
            pump.call_soon(lambda: None)

    thread = threading.Thread(target=produce)
    thread.start()
    thread.join(timeout=0.5)

    assert not thread.is_alive()
    assert len(root.scheduled) >= 1  # work is queued, not lost or blocking


def test_call_latest_only_runs_the_newest_request(root, pump):
    calls: list[int] = []

    for value in range(5):
        pump.call_latest(lambda value=value: calls.append(value))

    root.run_pending(limit=1)

    assert calls == [4]


def test_stop_drops_pending_work_and_stops_scheduling(root, pump):
    calls: list[int] = []

    def produce() -> None:
        pump.call_soon(lambda: calls.append(1))

    thread = threading.Thread(target=produce)
    thread.start()
    thread.join(timeout=2)

    pump.stop()

    assert root.cancelled
    pump.call_soon(lambda: calls.append(2))
    root.run_pending()
    assert calls == []


def test_a_destroyed_root_is_not_an_error():
    class BrokenRoot(FakeRoot):
        def after(self, delay, callback, *args):
            raise tk.TclError("application has been destroyed")

    pump = TkEventPump(BrokenRoot())
    pump.start()  # schedules through the broken root

    assert pump.running is False
    pump.call_soon(lambda: None)  # must not raise either


def test_the_pump_backs_off_when_it_has_nothing_to_do(root):
    pump = TkEventPump(root, active_ms=16, idle_ms=100)
    pump.start()
    assert root.after_delays[-1] == 0

    root.run_pending(limit=1)
    assert root.after_delays[-1] == 100

    def produce() -> None:
        pump.call_soon(lambda: None)

    thread = threading.Thread(target=produce)
    thread.start()
    thread.join(timeout=2)
    root.run_pending(limit=1)
    assert root.after_delays[-1] == 16
    pump.stop()


def test_work_posted_on_the_tk_thread_runs_as_soon_as_tk_is_idle(root):
    pump = TkEventPump(root)
    calls: list[int] = []
    pump.start()

    pump.call_soon(lambda: calls.append(1))

    # Main-thread work does not wait for the next drain: it is an after(0).
    assert root.after_delays[-1] == 0
    root.run_pending(limit=2)
    assert calls == [1]
    pump.stop()


def test_window_state_notifications_from_a_worker_are_marshalled():
    from youmudow.ui.window_state import WindowState

    registered: dict = {}
    state = Mock()
    state.on_change = lambda callback: registered.setdefault("callback", callback)
    window = Mock()
    window._tk_root = FakeRoot()
    window._controller.state = state

    window_state = WindowState(window)
    window_state.attach()
    callback = registered["callback"]

    for _ in range(3):
        callback(object())
    thread = threading.Thread(target=lambda: callback(object()))
    thread.start()
    thread.join(timeout=2)

    assert not thread.is_alive()
    assert all(thread_id == MAIN for thread_id in window._tk_root.ran_on)

    window._tk_root.run_pending()
    window._update_from_snapshot.assert_called_once()
    window_state.close()


def test_tk_thread_work_keeps_fifo_order_behind_worker_work(root, pump):
    calls: list[str] = []
    root.run_pending(limit=1)  # let the pump go idle first

    producer = threading.Thread(target=lambda: pump.call_soon(lambda: calls.append("worker")))
    producer.start()
    producer.join(timeout=2)
    pump.call_soon(lambda: calls.append("main"))

    root.run_pending()

    assert calls == ["worker", "main"]


def test_stop_from_inside_a_callback_stops_the_batch(root, pump):
    calls: list[str] = []

    def first() -> None:
        pump.stop()
        calls.append("first")

    pump.call_soon(first)
    pump.call_soon(lambda: calls.append("second"))

    root.run_pending()

    assert calls == ["first"]


def test_stop_from_a_worker_thread_never_touches_tk(root, pump):
    errors: list[BaseException] = []

    def stop() -> None:
        try:
            pump.stop()
        except BaseException as exc:  # noqa: BLE001 - the test records it
            errors.append(exc)

    thread = threading.Thread(target=stop)
    thread.start()
    thread.join(timeout=2)

    assert not thread.is_alive()
    assert errors == []
    assert pump.running is False

    ran: list[str] = []
    root.run_pending()
    pump.call_soon(lambda: ran.append("late"))
    root.run_pending()
    assert ran == []
