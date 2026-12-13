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


def test_exporting_an_empty_playlist_is_a_noop():
    cards = Mock(playlist_videos=[])
    window = _window(_results_cards=cards)
    with patch("youmudow.ui.window_actions.filedialog.asksaveasfilename") as save:
        WindowActions(window).export_playlist()
    save.assert_not_called()


def test_importing_from_a_cancelled_dialog_does_nothing():
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.askopenfilename", return_value=""):
        WindowActions(window).import_urls()
    window._set_status.assert_not_called()


def test_importing_from_an_unreadable_file_is_reported(tmp_path):
    window = _window()
    with patch(
        "youmudow.ui.window_actions.filedialog.askopenfilename",
        return_value=str(tmp_path / "missing.txt"),
    ):
        WindowActions(window).import_urls()
    assert "Could not read the list" in window._set_status.call_args.args[0]


def test_importing_a_readable_file_enqueues_its_urls(tmp_path):
    listing = tmp_path / "urls.txt"
    listing.write_text("https://x.test/a\n", encoding="utf-8")
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.askopenfilename", return_value=str(listing)):
        WindowActions(window).import_urls()
    window._controller.enqueue_urls.assert_called_once()
    window._update_button_states.assert_called_once()


def test_a_diagnostics_failure_is_reported():
    window = _window()
    window._current_config.return_value = {}
    with (
        patch("youmudow.ui.window_actions.filedialog.asksaveasfilename", return_value="/tmp/r.txt"),
        patch("youmudow.ui.window_actions.run_in_background") as background,
    ):
        WindowActions(window).export_diagnostics()

    failed = background.call_args.kwargs["on_error"]
    failed(RuntimeError("boom"))
    assert "Could not save diagnostics" in window._set_status.call_args.args[0]


def test_the_library_helpers_delegate_and_report():
    window = _window()
    window._controller.scan_library_folder.return_value = ["a"]
    window._controller.import_scanned_files.return_value = 3
    window._controller.missing_downloads.return_value = [Mock(title="gone")]
    window._controller.requeue_missing.return_value = 2
    actions = WindowActions(window)

    assert actions.scan_folder() == ["a"]
    assert actions.import_files(["a"]) == 3
    assert actions.check_library() == ["gone"]
    assert actions.requeue_missing() == 2
    window._update_button_states.assert_called_once()


def test_cancelling_the_diagnostics_dialog_does_nothing():
    window = _window()
    with patch("youmudow.ui.window_actions.filedialog.asksaveasfilename", return_value=""):
        WindowActions(window).export_diagnostics()
    window._set_status.assert_not_called()


def test_the_diagnostics_job_writes_and_reports(tmp_path):
    window = _window()
    window._current_config.return_value = {}
    destination = tmp_path / "report.txt"
    with (
        patch(
            "youmudow.ui.window_actions.filedialog.asksaveasfilename",
            return_value=str(destination),
        ),
        patch("youmudow.ui.window_actions.run_in_background") as background,
        patch("youmudow.app.diagnostics.export_diagnostics", return_value=destination),
    ):
        WindowActions(window).export_diagnostics()

    write = background.call_args.args[1]
    done = background.call_args.args[2]
    assert write() == destination
    done(destination)
    assert "Diagnostics saved" in window._set_status.call_args.args[0]
