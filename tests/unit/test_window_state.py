"""Unit tests for the state-snapshot rendering."""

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
