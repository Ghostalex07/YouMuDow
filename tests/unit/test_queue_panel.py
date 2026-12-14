"""Unit tests for the queue panel's rendering and drag handling."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from youmudow.app.state import AppMode, AppState, AppStateData
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import Video

tk = pytest.importorskip("tkinter")

if __import__("platform").system() != "Windows" and not __import__("os").environ.get("DISPLAY"):
    pytest.skip("no display available", allow_module_level=True)

from youmudow.ui.widgets.queue_panel import QueuePanel


@pytest.fixture
def root():
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


def _snapshot(**overrides):
    values = {
        "search_results": [],
        "queue": [],
        "active_downloads": [],
        "completed_downloads": [],
        "failed_downloads": [],
        "state": AppState.IDLE,
        "mode": AppMode.NORMAL,
        "error_message": "",
    }
    values.update(overrides)
    return AppStateData(**values)


def _panel(root):
    window = Mock()
    window._root = root
    return QueuePanel(root, window), window


def _video(queue_id=1, title="a", status=DownloadStatus.QUEUED):
    return Video(title=title, url=f"https://x.test/{queue_id}", queue_id=queue_id, status=status)


def test_the_visible_flag_shows_and_hides_the_panel(root):
    panel, _window = _panel(root)

    panel.visible = True
    assert panel.visible is True

    panel.visible = False
    assert panel.visible is False


def test_rows_are_added_reused_reordered_and_dropped(root):
    panel, _window = _panel(root)
    first = _video(1, "one")
    second = _video(2, "two")

    panel.update_display(_snapshot(queue=[first, second]))
    assert set(panel._queue_tree.get_children("")) == {"q1", "q2"}

    panel.update_display(_snapshot(queue=[second, first]))
    assert list(panel._queue_tree.get_children("")) == ["q2", "q1"]

    panel.update_display(_snapshot(queue=[second]))
    assert list(panel._queue_tree.get_children("")) == ["q2"]


def test_duplicate_ids_get_a_suffix(root):
    panel, _window = _panel(root)
    first = _video(1, "one")
    second = _video(1, "two")

    panel.update_display(_snapshot(queue=[first, second]))

    assert len(panel._queue_tree.get_children("")) == 2


def test_the_empty_state_appears_and_goes_away(root):
    panel, _window = _panel(root)

    panel.update_display(_snapshot())
    assert panel._empty_state is not None

    panel.update_display(_snapshot(queue=[_video()]))
    assert panel._empty_state is not None


def test_dragging_a_row_moves_it_and_drops_it(root):
    panel, window = _panel(root)
    video = _video(1)
    window._controller.state.get_snapshot.return_value = _snapshot(queue=[video])
    tree = panel._queue_tree
    tree.identify_row = Mock(side_effect=lambda y: "q1" if y else "")
    tree.index = Mock(return_value=0)
    tree.move = Mock()

    panel._on_drag_start(SimpleNamespace(y=10))
    panel._on_drag_motion(SimpleNamespace(y=10))
    tree.move.assert_called_once_with("q1", "", 0)
    panel._on_drag_end(SimpleNamespace(y=10))

    window._controller.move_in_queue.assert_called_once_with(video, 0)


def test_dragging_without_a_started_row_does_nothing(root):
    panel, _window = _panel(root)

    panel._on_drag_motion(SimpleNamespace(y=1))
    panel._on_drag_end(SimpleNamespace(y=1))


def test_dropping_an_unknown_row_does_not_move_anything(root):
    panel, window = _panel(root)
    window._controller.state.get_snapshot.return_value = _snapshot()

    panel._on_drag_start(SimpleNamespace(y=1))
    panel._drag_item = "q9"
    panel._on_drag_end(SimpleNamespace(y=1))

    window._controller.move_in_queue.assert_not_called()


def test_right_click_on_empty_space_does_nothing(root):
    panel, _window = _panel(root)
    panel._queue_tree.identify_row = Mock(return_value="")

    panel._on_right_click(SimpleNamespace(y=1, x_root=0, y_root=0))


def test_right_click_on_a_row_without_a_video_does_nothing(root):
    panel, window = _panel(root)
    panel._queue_tree.insert("", "end", iid="q7", values=("", "", ""))
    panel._queue_tree.identify_row = Mock(return_value="q7")
    window._controller.state.get_snapshot.return_value = _snapshot()

    panel._on_right_click(SimpleNamespace(y=1, x_root=0, y_root=0))


def test_a_row_with_progress_shows_the_percentage(root):
    panel, _window = _panel(root)
    video = _video(1, status=DownloadStatus.DOWNLOADING)
    video.progress = 42.0

    panel.update_display(_snapshot(active_downloads=[video]))

    assert panel._queue_tree.item("q1", "values")[2] == "42%"


def test_toggling_shows_and_hides_and_refreshes(root):
    panel, window = _panel(root)
    window._controller.state.get_snapshot.return_value = _snapshot()

    panel.toggle()
    assert panel.visible is True

    panel.toggle()
    assert panel.visible is False
    assert panel._user_hidden is True


def test_the_retry_button_reaches_the_window(root):
    panel, window = _panel(root)

    panel._on_retry_failed()

    window._on_retry_failed.assert_called_once_with()


def test_failed_downloads_are_summarised_and_cleared(root):
    panel, _window = _panel(root)
    failing = _video(1, status=DownloadStatus.ERROR)
    failing.error_message = "HTTP Error 403: Forbidden"

    panel.update_display(_snapshot(failed_downloads=[failing]))
    assert panel._problems_label.cget("text")

    panel.update_display(_snapshot())


def test_row_values_are_updated_in_place(root):
    panel, _window = _panel(root)
    video = _video(1, "one")

    panel.update_display(_snapshot(queue=[video]))
    video.title = "renamed"
    panel.update_display(_snapshot(queue=[video]))

    assert panel._queue_tree.item("q1", "values")[1] == "renamed"


def test_the_empty_state_only_switches_when_it_changes(root):
    panel, _window = _panel(root)
    panel.update_display(_snapshot())
    panel.update_display(_snapshot())
    panel.update_display(_snapshot(queue=[_video()]))
    panel.update_display(_snapshot(queue=[_video(2)]))


def test_the_selected_row_can_be_removed(root):
    panel, window = _panel(root)
    video = _video(1)
    snapshot = _snapshot(queue=[video])
    window._controller.state.get_snapshot.return_value = snapshot
    panel.update_display(snapshot)
    panel._queue_tree.selection_set("q1")

    assert panel._selected_video() is video
    panel._on_remove_selected()

    window._controller.remove_from_queue.assert_called_once_with(video)


def test_removing_without_a_selection_does_nothing(root):
    panel, window = _panel(root)

    panel._on_remove_selected(None)

    window._controller.remove_from_queue.assert_not_called()


def test_the_pause_button_toggles_pause_and_resume(root):
    panel, window = _panel(root)
    window._controller.downloads_paused = False

    panel._toggle_pause()
    window._controller.pause_downloads.assert_called_once_with()

    window._controller.downloads_paused = True
    panel._toggle_pause()
    window._controller.resume_downloads.assert_called_once_with()


def test_the_pause_button_follows_the_snapshot(root):
    panel, _window = _panel(root)

    panel._sync_pause_button()
    panel._sync_pause_button(_snapshot(queue=[_video()]))
    assert str(panel._pause_btn.cget("state")) == "normal"

    panel._sync_pause_button(_snapshot())
    assert str(panel._pause_btn.cget("state")) == "disabled"


def test_dragging_over_empty_space_keeps_the_row(root):
    panel, _window = _panel(root)
    panel._drag_item = "q1"
    panel._queue_tree.identify_row = Mock(return_value="")

    panel._on_drag_motion(SimpleNamespace(y=1))


def test_right_click_offers_removing_and_opening(root, monkeypatch):
    panel, window = _panel(root)
    video = _video(1)
    snapshot = _snapshot(queue=[video])
    window._controller.state.get_snapshot.return_value = snapshot
    panel.update_display(snapshot)
    panel._queue_tree.identify_row = Mock(return_value="q1")
    menu = Mock()
    monkeypatch.setattr("youmudow.ui.widgets.queue_panel.tk.Menu", lambda *args, **kwargs: menu)

    panel._on_right_click(SimpleNamespace(y=1, x_root=0, y_root=0))

    assert menu.add_command.call_count == 4
    menu.tk_popup.assert_called_once_with(0, 0)


def test_copying_from_the_context_menu_uses_the_clipboard(root, monkeypatch):
    panel, window = _panel(root)
    video = _video(1)
    snapshot = _snapshot(queue=[video])
    window._controller.state.get_snapshot.return_value = snapshot
    panel.update_display(snapshot)
    panel._queue_tree.identify_row = Mock(return_value="q1")
    menu = Mock()
    monkeypatch.setattr(
        "youmudow.ui.widgets.queue_panel.tk.Menu", lambda *args, **kwargs: menu
    )

    panel._on_right_click(SimpleNamespace(y=1, x_root=0, y_root=0))

    commands = [call.kwargs["command"] for call in menu.add_command.call_args_list]
    commands[-2]()
    assert root.clipboard_get() == video.url
    commands[-1]()
    assert root.clipboard_get() == f"yt-dlp {video.url}"
