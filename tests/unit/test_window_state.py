"""Unit tests for the state-snapshot rendering."""

from types import SimpleNamespace
from unittest.mock import Mock

from youmudow.app.state import AppMode, AppState, AppStateData
from youmudow.ui.window_state import WindowState


def _snap(state=AppState.IDLE, mode=AppMode.NORMAL, message="", active=()):
    return AppStateData(
        search_results=[],
        queue=[],
        active_downloads=list(active),
        completed_downloads=[],
        failed_downloads=[],
        state=state,
        mode=mode,
        error_message=message,
    )


def _window(**attrs):
    w = Mock()
    w._is_searching = False
    w._is_downloading = False
    w._debug_mode = False
    w._debug_var = Mock()
    w._status_bar = Mock()
    w._status_bar.status = "Ready"
    w._detail_panel_widget = Mock()
    w._results_cards = Mock()
    w._tk_root = Mock()
    for key, value in attrs.items():
        setattr(w, key, value)
    return w


def test_error_snapshot_with_a_message_shows_it():
    w = _window(_is_searching=True)
    WindowState(w).apply(_snap(state=AppState.ERROR, message="boom"))
    assert "boom" in w._set_status.call_args.args[0]


def test_error_snapshot_without_a_message_falls_back():
    w = _window()
    WindowState(w).apply(_snap(state=AppState.ERROR))
    assert "Error" in w._set_status.call_args.args[0]


def test_a_search_error_clears_the_results_cards():
    w = _window(_is_searching=True)
    WindowState(w).apply(_snap(state=AppState.ERROR, message="boom"))
    w._results_cards.clear_results.assert_called_once_with()


def test_idle_snapshot_sets_ready():
    w = _window()
    WindowState(w).apply(_snap(state=AppState.IDLE))
    w._set_status.assert_called_once_with("Ready")


def test_idle_snapshot_keeps_a_terminal_status_message():
    w = _window()
    w._status_bar.status = "Downloaded: song"
    WindowState(w).apply(_snap(state=AppState.IDLE))
    w._set_status.assert_not_called()


def test_debug_mode_change_updates_the_var_and_visibility():
    w = _window(_debug_mode=False)
    WindowState(w).apply(_snap(mode=AppMode.DEBUG))
    assert w._debug_mode is True
    w._debug_var.set.assert_called_once_with(True)
    w._update_debug_visibility.assert_called_once_with()


def test_a_searching_snapshot_flags_the_search_and_reports_it():
    w = _window()

    WindowState(w).apply(_snap(state=AppState.SEARCHING))

    assert w._is_searching is True
    w._set_status.assert_called_once_with("Searching...")


def _active_video():
    return SimpleNamespace(progress=0.0, speed="", eta="")


def _finished_snapshot(done=2, failed=1):
    return AppStateData(
        search_results=[],
        queue=[],
        active_downloads=[],
        completed_downloads=[Mock() for _ in range(done)],
        failed_downloads=[Mock() for _ in range(failed)],
        state=AppState.IDLE,
        mode=AppMode.NORMAL,
        error_message="",
    )


def test_draining_the_queue_sends_a_notification(monkeypatch):
    from youmudow.ui import window_state

    calls = []
    monkeypatch.setattr(
        window_state, "notify", lambda title, message: calls.append((title, message))
    )
    w = _window()
    state = window_state.WindowState(w)
    state.apply(_snap(state=AppState.DOWNLOADING, active=[_active_video()]))
    state.apply(_finished_snapshot())

    assert calls == [("Queue finished", "2 downloaded, 1 failed")]


def test_the_finish_notification_can_be_turned_off(monkeypatch):
    from youmudow.ui import window_state

    calls = []
    monkeypatch.setattr(window_state, "notify", lambda title, message: calls.append(title))
    w = _window()
    w._config.get.return_value = False
    state = window_state.WindowState(w)
    state.apply(_snap(state=AppState.DOWNLOADING, active=[_active_video()]))
    state.apply(_finished_snapshot())

    assert calls == []


def test_an_idle_start_does_not_notify(monkeypatch):
    from youmudow.ui import window_state

    calls = []
    monkeypatch.setattr(window_state, "notify", lambda title, message: calls.append(title))
    WindowState(_window()).apply(_finished_snapshot())

    assert calls == []


def test_an_empty_finish_is_not_announced(monkeypatch):
    from youmudow.ui import window_state

    calls = []
    monkeypatch.setattr(window_state, "notify", lambda title, message: calls.append(title))
    state = window_state.WindowState(_window())
    state.apply(_snap(state=AppState.DOWNLOADING, active=[_active_video()]))
    state.apply(_snap(state=AppState.IDLE))

    assert calls == []
