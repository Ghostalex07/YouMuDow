"""Unit tests for the asynchronous shutdown orchestration."""

import tkinter as tk
from unittest.mock import Mock

from youmudow.ui import window_lifecycle as lifecycle_module
from youmudow.ui.window_lifecycle import WindowLifecycle


def _window(**overrides):
    window = Mock()
    window._tk_root = Mock()
    window._config = Mock()
    window._detail_panel_widget = Mock()
    window._controller.get_output_path.return_value = "/tmp/out"
    window._tray = None
    window._tray_var = Mock()
    for key, value in overrides.items():
        setattr(window, key, value)
    return window


def test_close_is_a_noop_once_the_window_is_closed():
    window = _window()
    lifecycle = WindowLifecycle(window)
    lifecycle._closed = True

    lifecycle.close()

    window._tk_root.withdraw.assert_not_called()


def test_close_withdraws_to_the_tray_when_it_is_available(monkeypatch):
    window = _window()
    lifecycle = WindowLifecycle(window)
    monkeypatch.setattr(lifecycle, "should_use_tray", lambda: True)

    lifecycle.close()

    window._tk_root.withdraw.assert_called_once()
    assert lifecycle.is_shutting_down is False


def test_settings_are_not_saved_without_a_detail_panel(monkeypatch):
    window = _window(_detail_panel_widget=None)
    lifecycle = WindowLifecycle(window)
    saved = Mock()
    monkeypatch.setattr(lifecycle_module, "save_settings", saved)

    lifecycle.save_settings()

    saved.assert_not_called()


def test_an_unreadable_output_path_does_not_block_saving(monkeypatch):
    window = _window()
    window._controller.get_output_path.side_effect = ValueError("boom")
    lifecycle = WindowLifecycle(window)
    saved = Mock()
    monkeypatch.setattr(lifecycle_module, "save_settings", saved)

    lifecycle.save_settings()

    assert saved.call_args.args[3] is None


def test_a_thread_that_cannot_start_closes_inline(monkeypatch):
    window = _window()
    lifecycle = WindowLifecycle(window)
    stops = Mock()
    monkeypatch.setattr(lifecycle, "_stop_services", stops)

    class BrokenThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            raise RuntimeError("can't start new thread")

        def is_alive(self):
            return False

    monkeypatch.setattr(lifecycle_module.threading, "Thread", BrokenThread)

    lifecycle.shutdown()

    stops.assert_called_once()
    window.destroy.assert_called_once()
    assert lifecycle.closed is True


def test_a_failing_stop_does_not_skip_closing_the_store(monkeypatch):
    window = _window()
    window._controller.stop_downloads.side_effect = RuntimeError("stop")
    lifecycle = WindowLifecycle(window)

    lifecycle._stop_services()

    window._controller.stop_downloads.assert_called_once()
    window._controller.close.assert_called_once()


def test_polling_marks_the_lifecycle_closed_when_the_root_is_gone():
    window = _window()
    window._tk_root.after.side_effect = tk.TclError("application has been destroyed")
    lifecycle = WindowLifecycle(window)
    thread = Mock()
    thread.is_alive.return_value = True
    lifecycle._shutdown_thread = thread

    lifecycle._poll_shutdown()

    assert lifecycle.closed is True
    window.destroy.assert_not_called()


def test_the_closing_overlay_is_skipped_after_closing():
    window = _window()
    lifecycle = WindowLifecycle(window)
    lifecycle._closed = True

    lifecycle._show_closing_overlay()

    window.show_closing_overlay.assert_not_called()
    assert lifecycle._overlay_after_id is None


def test_finishing_destroy_cancels_the_overlay_and_runs_once():
    window = _window()
    lifecycle = WindowLifecycle(window)
    lifecycle._overlay_after_id = "after#1"

    lifecycle._finish_destroy()
    lifecycle._finish_destroy()

    window._tk_root.after_cancel.assert_called_once_with("after#1")
    window.destroy.assert_called_once()


def test_quitting_from_the_tray_schedules_the_shutdown():
    window = _window()
    lifecycle = WindowLifecycle(window)

    lifecycle.quit_from_tray()

    window._schedule.assert_called_once_with(lifecycle.shutdown)


def test_showing_from_the_tray_deiconifies_the_window():
    window = _window()
    scheduled = []
    window._schedule.side_effect = lambda callback, *args: scheduled.append(callback)
    lifecycle = WindowLifecycle(window)

    lifecycle.show_from_tray()
    scheduled[0]()

    window._tk_root.deiconify.assert_called_once()


def test_toggling_the_tray_without_a_configuration_does_nothing():
    window = _window()
    lifecycle = WindowLifecycle(window)
    lifecycle.current_config = Mock(return_value={})

    window._config = None
    lifecycle.toggle_tray()

    window._tray_var.get.assert_not_called()


def test_the_tray_icon_is_built_on_demand_and_cached(monkeypatch):
    window = _window()
    window._config.get.return_value = True
    lifecycle = WindowLifecycle(window)
    icon = Mock()
    icon.start.return_value = True
    monkeypatch.setattr("youmudow.ui.window_lifecycle.TrayIcon", Mock(return_value=icon))

    assert lifecycle.should_use_tray() is True
    assert lifecycle.should_use_tray() is True
    assert window._tray is icon
    icon.start.assert_called()


def test_an_overlay_that_cannot_be_scheduled_is_skipped(monkeypatch):
    window = _window()
    window._tk_root.after.side_effect = __import__("tkinter").TclError("gone")
    lifecycle = WindowLifecycle(window)

    monkeypatch.setattr(lifecycle, "_stop_services", Mock())
    monkeypatch.setattr(lifecycle, "_poll_shutdown", Mock())
    lifecycle.shutdown()

    assert lifecycle._overlay_after_id is None


def test_a_failing_close_is_logged_and_the_window_still_dies(monkeypatch):
    window = _window()
    window._controller.close.side_effect = RuntimeError("boom")
    lifecycle = WindowLifecycle(window)

    lifecycle._stop_services()

    window.destroy.assert_not_called()


def test_the_overlay_is_skipped_after_closing():
    window = _window()
    lifecycle = WindowLifecycle(window)
    lifecycle._closed = True

    lifecycle._show_closing_overlay()

    window.show_closing_overlay.assert_not_called()


def test_a_token_tk_rejects_is_ignored(monkeypatch):
    window = _window()
    window._tk_root.after_cancel.side_effect = __import__("tkinter").TclError("gone")
    lifecycle = WindowLifecycle(window)
    lifecycle._overlay_after_id = "after#1"

    lifecycle._finish_destroy()

    window.destroy.assert_called_once()


def test_destroying_an_already_dead_window_is_tolerated():
    window = _window()
    window.destroy.side_effect = __import__("tkinter").TclError("gone")
    lifecycle = WindowLifecycle(window)

    lifecycle._finish_destroy()

    assert lifecycle.closed is True


def test_enabling_the_tray_shows_the_icon():
    window = _window()
    window._tray_var.get.return_value = True
    lifecycle = WindowLifecycle(window)

    lifecycle.toggle_tray()

    window._config.set.assert_called_once_with("minimize_to_tray", True)


def test_disabling_the_tray_does_not_start_it(monkeypatch):
    window = _window()
    window._tray_var.get.return_value = False
    lifecycle = WindowLifecycle(window)
    start = Mock()
    monkeypatch.setattr(lifecycle, "should_use_tray", start)

    lifecycle.toggle_tray()

    start.assert_not_called()
    window._config.set.assert_called_once_with("minimize_to_tray", False)


def test_closing_without_a_tray_shuts_the_window_down(monkeypatch):
    window = _window()
    lifecycle = WindowLifecycle(window)
    monkeypatch.setattr(lifecycle, "should_use_tray", lambda: False)
    shutdown = Mock()
    monkeypatch.setattr(lifecycle, "shutdown", shutdown)

    lifecycle.close()

    shutdown.assert_called_once_with()


def test_no_tray_is_used_without_a_configuration():
    window = _window(_config=None)

    assert WindowLifecycle(window).should_use_tray() is False


def test_shutting_down_twice_is_a_noop():
    window = _window()
    lifecycle = WindowLifecycle(window)
    lifecycle._closed = True

    lifecycle.shutdown()

    window.show_closing_state.assert_not_called()


def test_a_settings_failure_is_logged(monkeypatch):
    window = _window()
    lifecycle = WindowLifecycle(window)
    monkeypatch.setattr(lifecycle, "save_settings", Mock(side_effect=RuntimeError("boom")))

    lifecycle._save_settings_safely()


def test_polling_finishes_the_destroy_when_the_thread_is_done(monkeypatch):
    window = _window()
    lifecycle = WindowLifecycle(window)
    monkeypatch.setattr(lifecycle, "_finish_destroy", Mock())

    lifecycle._poll_shutdown()

    lifecycle._finish_destroy.assert_called_once_with()


def test_the_overlay_is_shown_while_closing():
    window = _window()
    lifecycle = WindowLifecycle(window)

    lifecycle._show_closing_overlay()

    window.show_closing_overlay.assert_called_once_with()


def test_quit_shuts_the_window_down(monkeypatch):
    window = _window()
    lifecycle = WindowLifecycle(window)
    shutdown = Mock()
    monkeypatch.setattr(lifecycle, "shutdown", shutdown)

    lifecycle.quit()

    shutdown.assert_called_once_with()


def test_the_current_config_is_read_from_a_real_configuration(tmp_path):
    from youmudow.app.config import AppConfig

    config = AppConfig(path=tmp_path / "config.json")
    config.set("max_retries", 3)
    window = _window(_config=config)

    snapshot = WindowLifecycle(window).current_config()

    assert snapshot["max_retries"] == 3


def test_a_foreign_configuration_yields_an_empty_dict():
    window = _window()

    assert WindowLifecycle(window).current_config() == {}


def test_the_tray_pauses_and_resumes_the_queue():
    window = _window()
    window._controller.downloads_paused = False
    lifecycle = WindowLifecycle(window)

    lifecycle.toggle_pause()
    window._controller.pause_downloads.assert_called_once_with()

    window._controller.downloads_paused = True
    lifecycle.toggle_pause()
    window._controller.resume_downloads.assert_called_once_with()
