import logging
import threading
import time
import tkinter as tk
from typing import ClassVar

from conftest import pump

from youmudow.domain.models import Video


def _wait_closed(stack):
    """Pump Tk until the async shutdown destroys the root.

    ``pump`` cannot be used here: it polls with ``after``, and destroying the
    root cancels every pending callback, so its predicate never observes the
    final state. ``update()`` in a loop keeps processing the shutdown polls
    and tolerates the root disappearing under it.
    """
    lifecycle = stack.window._lifecycle
    deadline = time.monotonic() + 5.0
    while not lifecycle.closed and time.monotonic() < deadline:
        try:
            stack.window._root.update()
        except tk.TclError:
            break
        time.sleep(0.01)
    assert lifecycle.closed, "the shutdown never finished"


def test_close_stops_downloads_and_destroys_the_root(stack):
    stack.controller.enqueue(Video(title="Song", url="https://example.com/song"))
    stack.controller.start_downloads()
    stack.window._on_close()

    _wait_closed(stack)

    assert stack.downloads.is_running is False


def test_terminal_callback_after_destroy_is_harmless(stack, caplog):
    callback = stack.controller._download_complete_callback
    video = Video(title="Late", url="https://example.com/late")
    stack.window.destroy()
    with caplog.at_level(logging.DEBUG):
        callback(video)  # a worker finishing after the window is gone
    assert "Late" not in caplog.text  # nothing rendered, nothing raised


class FakeTray:
    instances: ClassVar[list] = []

    def __init__(self, *args, **kwargs):
        self.started = False
        self.stopped = False
        FakeTray.instances.append(self)

    def start(self):
        self.started = True
        return True

    def stop(self):
        self.stopped = True


def test_close_with_tray_enabled_hides_the_window_and_keeps_downloading(stack, monkeypatch):
    from youmudow.ui import window_lifecycle as lifecycle_module

    FakeTray.instances.clear()
    monkeypatch.setattr(lifecycle_module, "TrayIcon", FakeTray)
    stack.config.set("minimize_to_tray", True)
    stack.controller.enqueue(Video(title="Song", url="https://example.com/song"))
    stack.controller.start_downloads()
    stack.window._on_close()
    assert stack.window._root.state() == "withdrawn"
    assert stack.downloads.is_running is True
    assert FakeTray.instances and FakeTray.instances[-1].started is True


def test_quit_from_tray_uses_the_real_shutdown_path(stack, monkeypatch):
    from youmudow.ui import window_lifecycle as lifecycle_module

    FakeTray.instances.clear()
    monkeypatch.setattr(lifecycle_module, "TrayIcon", FakeTray)
    # Tray callbacks arrive on a worker thread; here we are already on the UI
    # thread, so run the marshalled call inline instead of waiting for a loop.
    monkeypatch.setattr(stack.window, "_schedule", lambda callback, *args: callback(*args))
    stack.config.set("minimize_to_tray", True)
    stack.window._on_close()
    stack.window._quit_from_tray()
    _wait_closed(stack)
    assert stack.downloads.is_running is False
    assert FakeTray.instances[-1].stopped is True


def test_exit_menu_quits_even_when_the_tray_is_enabled(stack, monkeypatch):
    stack.config.set("minimize_to_tray", True)
    monkeypatch.setattr(stack.window, "_should_use_tray", lambda: True)
    stack.window._on_quit()
    _wait_closed(stack)
    assert stack.downloads.is_running is False


def test_shutdown_saves_the_settings_before_destroying(stack, monkeypatch):
    from youmudow.ui import window_lifecycle as lifecycle_module

    order = []
    real_destroy = type(stack.window).destroy

    def destroy(self):
        order.append("destroy")
        real_destroy(self)

    monkeypatch.setattr(
        lifecycle_module.WindowLifecycle, "save_settings", lambda self: order.append("save")
    )
    monkeypatch.setattr(type(stack.window), "destroy", destroy)
    stack.window._shutdown()
    _wait_closed(stack)
    assert order == ["save", "destroy"]


def test_enabling_the_tray_option_starts_the_icon_immediately(stack, monkeypatch):
    from youmudow.ui import window_lifecycle as window_module

    started: list[str] = []

    class FakeTray:
        def __init__(self, **kwargs):
            pass

        def start(self):
            started.append("start")
            return True

        def stop(self):
            pass

    monkeypatch.setattr(window_module, "TrayIcon", FakeTray)
    stack.window._tray_var.set(True)
    stack.window._on_toggle_tray()
    assert started == ["start"]


# --- A2: closing must not block the Tk thread ------------------------------


def test_closing_does_not_wait_for_workers_that_ignore_the_cancel(stack, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(stack.controller, "stop_downloads", lambda: release.wait(5))
    started = time.monotonic()

    try:
        stack.window._on_close()
        elapsed = time.monotonic() - started

        assert elapsed < 0.5, "the close handler must return without joining workers"
        ticks: list[int] = []
        stack.window._root.after(10, lambda: ticks.append(1))
        pump(stack.window, lambda: ticks)
        assert ticks, "the Tk loop must keep running while the shutdown thread works"
    finally:
        release.set()

    _wait_closed(stack)


def test_the_shutdown_runs_only_once(stack, monkeypatch):
    release = threading.Event()
    calls: list[int] = []

    def stop_downloads() -> None:
        calls.append(1)
        release.wait(5)

    monkeypatch.setattr(stack.controller, "stop_downloads", stop_downloads)
    try:
        stack.window._on_close()
        stack.window._on_close()
        stack.window._shutdown()
    finally:
        release.set()

    _wait_closed(stack)
    assert calls == [1]


def test_sqlite_is_closed_only_after_downloads_stop(stack, monkeypatch):
    release = threading.Event()
    order: list[str] = []

    def stop_downloads() -> None:
        order.append("stop")
        release.wait(5)

    monkeypatch.setattr(stack.controller, "stop_downloads", stop_downloads)
    monkeypatch.setattr(stack.controller, "close", lambda: order.append("close"))

    try:
        stack.window._on_close()
        assert order == ["stop"], "the store must not close behind running workers"
    finally:
        release.set()

    _wait_closed(stack)
    assert order == ["stop", "close"]


def test_a_shutdown_error_is_logged_and_the_window_still_closes(stack, monkeypatch, caplog):
    def boom() -> None:
        raise RuntimeError("stop failed")

    closed: list[int] = []
    monkeypatch.setattr(stack.controller, "stop_downloads", boom)
    monkeypatch.setattr(stack.controller, "close", lambda: closed.append(1))

    with caplog.at_level(logging.ERROR):
        stack.window._on_close()
        _wait_closed(stack)

    assert "stop failed" in caplog.text
    assert closed, "a failed stop must not leave the library store open"


def test_a_settings_failure_does_not_block_the_shutdown(stack, monkeypatch, caplog):
    from youmudow.ui import window_lifecycle as lifecycle_module

    def boom(self) -> None:
        raise RuntimeError("settings failed")

    closed: list[int] = []
    monkeypatch.setattr(lifecycle_module.WindowLifecycle, "save_settings", boom)
    monkeypatch.setattr(stack.controller, "close", lambda: closed.append(1))

    with caplog.at_level(logging.ERROR):
        stack.window._on_close()
        _wait_closed(stack)

    assert "settings failed" in caplog.text
    assert closed, "a failed settings save must not abort the shutdown"


def test_three_slow_downloads_close_without_blocking_the_ui(stack, monkeypatch):
    from youmudow.domain.enums import DownloadStatus

    real_update = stack.window._update_from_snapshot
    rendered: list[object] = []

    def track(snapshot):
        rendered.append(snapshot)
        real_update(snapshot)

    monkeypatch.setattr(stack.window, "_update_from_snapshot", track)

    def slow_download(video, output_path, progress_callback=None, cancel_event=None):
        for _ in range(200):
            if cancel_event is not None and cancel_event.is_set():
                video.status = DownloadStatus.CANCELLED
                return video
            if progress_callback is not None:
                progress_callback(10.0, "1.0MiB/s")
            time.sleep(0.01)
        video.status = DownloadStatus.DONE
        return video

    monkeypatch.setattr(stack.download_adapter, "download", slow_download)

    stack.downloads.set_max_concurrent(3)
    for index in range(3):
        stack.controller.enqueue(Video(title=f"Song {index}", url=f"https://e.test/{index}"))
    stack.controller.start_downloads()
    pump(stack.window, lambda: stack.downloads.active_count == 3)

    started = time.monotonic()
    stack.window._on_close()
    assert time.monotonic() - started < 0.5, "closing must not join workers on the Tk thread"

    ticks: list[int] = []
    stack.window._root.after(10, lambda: ticks.append(1))
    deadline = time.monotonic() + 1.0
    while not ticks and time.monotonic() < deadline:
        try:
            stack.window._root.update()
        except tk.TclError:
            break
        time.sleep(0.005)
    assert ticks, "Tk must keep processing events while the shutdown runs"

    _wait_closed(stack)

    assert stack.downloads.is_running is False
    assert stack.window._state._pump.running is False
    painted = len(rendered)
    time.sleep(0.05)
    assert len(rendered) == painted, "no snapshot may be painted after the window dies"
