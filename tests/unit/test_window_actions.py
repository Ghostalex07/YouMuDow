"""Exports and URL imports from the window actions."""

from pathlib import Path
from unittest.mock import Mock, patch

import pytest

pytest.importorskip("tkinter")

from youmudow.domain.models import Video
from youmudow.ui.window_actions import WindowActions


def _window(**attrs):
    window = Mock()
    window._results_cards = None
    window._set_status = Mock()
    window._update_button_states = Mock()
    window._controller = Mock()
    window._controller.enqueue_urls.return_value = 2
    for key, value in attrs.items():
        setattr(window, key, value)
    return window


def test_exporting_without_results_does_nothing():
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.asksaveasfilename") as save:
        WindowActions(window).export_playlist()
    save.assert_not_called()


def test_cancelling_the_playlist_save_writes_nothing():
    cards = Mock(playlist_videos=[Video(title="a", url="https://x.test/a")])
    window = _window(_results_cards=cards)
    with patch("youmudow.ui.window_actions.filedialog.asksaveasfilename", return_value=""):
        WindowActions(window).export_playlist()
    window._set_status.assert_not_called()


def test_a_playlist_that_cannot_be_written_is_reported(tmp_path):
    cards = Mock(playlist_videos=[Video(title="a", url="https://x.test/a")])
    window = _window(_results_cards=cards)
    with patch(
        "youmudow.ui.window_actions.filedialog.asksaveasfilename",
        return_value=str(tmp_path),
    ):
        WindowActions(window).export_playlist()
    assert "Could not save the file" in window._set_status.call_args.args[0]


def test_a_written_playlist_reports_its_path(tmp_path):
    cards = Mock(playlist_videos=[Video(title="a", url="https://x.test/a")])
    window = _window(_results_cards=cards)
    target = tmp_path / "list.m3u"
    with patch("youmudow.ui.window_actions.filedialog.asksaveasfilename", return_value=str(target)):
        WindowActions(window).export_playlist()
    assert target.is_file()
    assert "Playlist saved" in window._set_status.call_args.args[0]


def test_cancelling_the_url_import_does_nothing():
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.askopenfilename", return_value=""):
        WindowActions(window).import_urls()
    window._controller.enqueue_urls.assert_not_called()


def test_an_unreadable_url_file_is_reported(tmp_path):
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.askopenfilename", return_value=str(tmp_path)):
        WindowActions(window).import_urls()
    assert "Could not read the list" in window._set_status.call_args.args[0]


def test_a_read_url_file_is_queued(tmp_path):
    listing = tmp_path / "links.txt"
    listing.write_text("https://x.test/a\n", encoding="utf-8")
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.askopenfilename", return_value=str(listing)):
        WindowActions(window).import_urls()
    window._controller.enqueue_urls.assert_called_once_with(["https://x.test/a"])
    window._update_button_states.assert_called_once()


def test_a_failed_diagnostics_export_is_reported(tmp_path):
    from youmudow.ui.window_actions import WindowActions as Actions

    window = _window()
    window._current_config.return_value = {}
    captured = {}

    def fake_run(_window, _work, _done, on_error=None, name=""):
        captured["on_error"] = on_error

    with (
        patch("youmudow.ui.window_actions.run_in_background", fake_run),
        patch(
            "youmudow.ui.window_actions.filedialog.asksaveasfilename",
            return_value=str(tmp_path / "report.txt"),
        ),
    ):
        Actions(window).export_diagnostics()

    captured["on_error"](RuntimeError("disk full"))
    assert "Could not save diagnostics" in window._set_status.call_args.args[0]
    assert Path(tmp_path).exists()
