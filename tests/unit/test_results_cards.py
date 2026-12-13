"""Tests for the search-result card list."""

import os
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from youmudow.domain.models import Video

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY") and os.name != "nt":
    pytest.skip("needs a display", allow_module_level=True)

from youmudow.ui.widgets.results_cards import ResultsCards


class FakeLoader:
    """Records thumbnail requests instead of touching the network."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, object]] = []

    def request(self, url: str, callback) -> None:
        self.requests.append((url, callback))


def _video(index: int, *, thumbnail: str = "") -> Video:
    return Video(
        title=f"video {index}",
        url=f"https://x.test/{index}",
        uploader="channel",
        duration=60 + index,
        thumbnail=thumbnail,
    )


@pytest.fixture
def cards():
    root = tk.Tk()
    root.withdraw()
    loader = FakeLoader()
    selected: list[int] = []
    double: list[int] = []
    opened: list[str] = []
    widget = ResultsCards(
        root,
        Mock(),
        loader,
        on_select=lambda: selected.append(1),
        on_double_click=lambda: double.append(1),
        on_open_in_browser=opened.append,
    )
    widget.pack()
    yield widget, loader, selected, double, opened
    root.destroy()


def _event(**attrs):
    return SimpleNamespace(**attrs)


def test_results_are_rendered_as_cards(cards):
    widget, loader, _selected, _double, _opened = cards

    widget.update_results([_video(1, thumbnail="https://x.test/1.jpg"), _video(2)])

    assert widget.card_count() == 2
    assert loader.requests[0][0] == "https://x.test/1.jpg"
    assert widget.get_selected() == []


def test_playlist_flags_round_trip(cards):
    widget, *_rest = cards

    widget.is_playlist = True
    widget.playlist_videos = [Video(title="p", url="https://x.test/p")]

    assert widget.is_playlist is True
    assert widget.playlist_videos[0].url == "https://x.test/p"


def test_welcome_guide_can_offer_a_paste_button(cards):
    widget, *_rest = cards
    calls = []

    widget.show_welcome(on_paste=lambda: calls.append(1))
    widget.show_welcome()

    assert calls == []


def test_clearing_and_loading_flip_the_empty_state(cards):
    widget, *_rest = cards
    widget.update_results([_video(1)])

    widget.clear_results()

    assert widget.card_count() == 0
    assert widget._empty_state is not None

    widget.show_loading("Searching...")

    assert widget.card_count() == 0


def test_selecting_without_results_clears_the_selection(cards):
    widget, _loader, selected, _double, _opened = cards

    widget.select(3)

    assert widget.get_selected() == []
    assert selected == [1]


def test_selecting_clamps_to_the_available_results(cards):
    widget, _loader, _selected, _double, _opened = cards
    widget.update_results([_video(1), _video(2)])

    widget.select(99, notify=False)

    assert widget.get_selected() == [1]
    assert widget.get_selected_videos()[0].title == "video 2"


def test_plain_ctrl_and_shift_clicks_build_the_selection(cards):
    widget, _loader, selected, _double, _opened = cards
    widget.update_results([_video(i) for i in range(4)])

    widget._on_card_click(1, _event(state=0))
    assert widget.get_selected() == [1]

    widget._on_card_click(2, _event(state=0x0004))
    assert widget.get_selected() == [1, 2]

    widget._on_card_click(2, _event(state=0x0004))
    assert widget.get_selected() == [1]

    widget._on_card_click(0, _event(state=0))
    widget._on_card_click(3, _event(state=0x0001))
    assert widget.get_selected() == [0, 1, 2, 3]

    assert len(selected) == 5


def test_shift_click_without_an_anchor_selects_only_that_card(cards):
    widget, _loader, _selected, _double, _opened = cards
    widget.update_results([_video(i) for i in range(3)])

    widget._on_card_click(2, _event(state=0x0001))

    assert widget.get_selected() == [2]


def test_double_and_right_clicks_use_the_clicked_card(cards):
    widget, _loader, _selected, double, opened = cards
    widget.update_results([_video(1), _video(2)])

    widget._on_card_double_click(1)
    widget._on_card_right_click(0)
    widget._on_card_right_click(99)

    assert double == [1]
    assert opened == ["https://x.test/1"]


def test_keyboard_navigation_moves_and_opens(cards):
    widget, _loader, _selected, double, _opened = cards
    widget.update_results([_video(i) for i in range(3)])

    widget._on_down()
    assert widget.get_selected() == [0]

    widget._on_down()
    assert widget.get_selected() == [1]

    widget._on_up()
    assert widget.get_selected() == [0]

    widget._selected = set()
    widget._on_up()
    assert widget.get_selected() == [2]

    widget._on_enter()
    assert double == [1]


def test_keyboard_enter_without_a_selection_does_nothing(cards):
    widget, _loader, _selected, double, _opened = cards
    widget._videos = []

    widget._on_down()
    widget._on_enter()

    assert double == []


def test_a_failed_thumbnail_is_retried_only_once(cards):
    widget, loader, _selected, _double, _opened = cards
    widget.update_results([_video(0, thumbnail="https://x.test/0.jpg")])

    widget._on_thumb_ready(0, "https://x.test/0.jpg", None)
    widget._on_thumb_ready(0, "https://x.test/0.jpg", None)

    assert 0 in widget._retried

    widget._retry_thumb(0, "https://x.test/other.jpg")
    assert len(loader.requests) == 1

    widget._retry_thumb(0, "https://x.test/0.jpg")
    assert len(loader.requests) == 2


def test_a_thumbnail_for_another_url_or_index_is_ignored(cards):
    widget, _loader, _selected, _double, _opened = cards
    widget.update_results([_video(0, thumbnail="https://x.test/0.jpg")])

    widget._on_thumb_ready(0, "https://x.test/stale.jpg", b"data")
    widget._on_thumb_ready(7, "https://x.test/0.jpg", b"data")

    assert widget._photo_refs == {}


def test_undecodable_thumbnail_bytes_leave_the_card_blank(cards):
    widget, _loader, _selected, _double, _opened = cards
    widget.update_results([_video(0, thumbnail="https://x.test/0.jpg")])

    widget._on_thumb_ready(0, "https://x.test/0.jpg", b"not an image")

    assert widget._photo_refs == {}


def test_scrolling_past_the_end_loads_more_and_more_thumbnails(cards):
    widget, _loader, _selected, _double, _opened = cards
    widget.update_results([_video(i) for i in range(30)])
    widget._request_thumbnails = Mock()
    widget._load_more_on_scroll = Mock()
    widget._canvas.yview = Mock(return_value=(0.0, 0.95))

    widget._on_canvas_yscroll("0.0", "0.95")

    widget._request_thumbnails.assert_called_once()
    widget._load_more_on_scroll.assert_called_once()


def test_the_wheel_and_resize_handlers_reach_the_canvas(cards):
    widget, *_rest = cards
    widget._canvas.yview_scroll = Mock()
    widget._canvas.configure = Mock()
    widget._canvas.itemconfigure = Mock()

    widget._on_mousewheel(_event(delta=120))
    widget._on_mousewheel(_event(delta=-120))
    widget._on_inner_configure(_event(width=400))
    widget._on_canvas_configure(_event(width=400))

    assert widget._canvas.yview_scroll.call_count == 2
    assert widget._canvas.itemconfigure.call_count == 2


def test_scrolling_the_selection_into_view_guards_the_edges(cards):
    widget, *_rest = cards
    widget._ensure_visible(0)

    widget.update_results([_video(0)])
    widget._ensure_visible(99)

    assert widget.card_count() == 1


def test_a_pending_render_is_cancelled_even_if_tk_complains(cards):
    widget, *_rest = cards
    widget._render_after_id = "after#1"
    widget.after_cancel = Mock(side_effect=tk.TclError("gone"))

    widget._cancel_pending_render()

    assert widget._render_after_id is None


def test_the_sort_combo_offers_the_known_orders(cards):
    widget, *_rest = cards
    widget.update_results([_video(1), _video(2)])
    widget._sort_var.set("Shortest")

    widget._on_sort_selected()

    assert widget._sort_mode == "Shortest"


def test_the_sort_combo_is_ignored_before_it_exists(cards):
    widget, *_rest = cards
    del widget._sort_combo

    widget._sync_sort_state()


def test_the_viewport_loop_gives_up_after_the_attempt_limit(cards):
    widget, *_rest = cards
    widget._videos = [_video(0)]
    widget._cards = []
    widget._canvas.winfo_height = Mock(return_value=500)
    widget._inner.winfo_height = Mock(return_value=0)
    widget._render_from = Mock()

    widget._fill_viewport(attempts=40)

    widget._render_from.assert_not_called()


def test_the_focus_ring_follows_the_canvas_focus(cards):
    widget, *_rest = cards
    widget._canvas.configure = Mock()

    widget._set_focus_ring(True)
    widget._set_focus_ring(False)

    assert [
        call.kwargs["highlightthickness"] for call in widget._canvas.configure.call_args_list
    ] == [2, 0]


def test_the_longest_and_unknown_sort_orders(cards):
    widget, *_rest = cards
    widget.update_results([_video(1), _video(3), _video(2)])

    widget.set_sort_mode("Longest")
    assert widget._videos[0].duration == 63

    widget._sort_var.set("Banana")
    widget._on_sort_selected()
    assert widget._sort_mode == "Longest"


def test_the_card_handlers_forward_to_the_selection(cards):
    widget, _loader, selected, double, opened = cards
    widget.update_results([_video(0), _video(1)])

    widget._make_click_handler(1)(_event(state=0))
    widget._make_double_click_handler(0)(_event(state=0))
    widget._make_right_click_handler(1)(_event(state=0))

    assert widget.get_selected() == [0]
    assert len(selected) == 1
    assert double == [1]
    assert opened == ["https://x.test/1"]


def test_untitled_and_bare_videos_get_readable_placeholders(cards):
    widget, *_rest = cards

    assert widget._title_text(Video(title="  ", url="https://x.test/a")) == "Untitled video"
    assert widget._meta_text(Video(title="a", url="https://x.test/a")) == "Metadata unavailable"


def test_missing_callbacks_are_tolerated(cards):
    root = tk.Tk()
    root.withdraw()
    widget = ResultsCards(root, Mock(), FakeLoader())
    widget.pack()
    try:
        widget.update_results([_video(0)])
        widget._on_card_click(0, _event(state=0))
        widget._on_card_double_click(0)
        widget._on_enter()
        assert widget.get_selected() == [0]
    finally:
        root.destroy()


def test_a_thumbnail_ready_for_a_card_that_vanished_is_ignored(cards):
    widget, *_rest = cards
    widget.update_results([_video(0)])
    widget._thumb_urls[7] = "https://x.test/7.jpg"

    widget._on_thumb_ready(7, "https://x.test/7.jpg", b"data")

    assert 7 not in widget._photo_refs


def test_a_decodable_thumbnail_is_placed_on_the_card(cards):
    import io

    from PIL import Image

    widget, *_rest = cards
    widget.update_results([_video(0, thumbnail="https://x.test/0.jpg")])
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buffer, "PNG")

    widget._on_thumb_ready(0, "https://x.test/0.jpg", buffer.getvalue())

    assert 0 in widget._photo_refs


def test_scrolling_near_the_top_does_not_load_more(cards):
    widget, *_rest = cards
    widget.update_results([_video(i) for i in range(30)])
    widget._request_thumbnails = Mock()
    widget._load_more_on_scroll = Mock()
    widget._canvas.yview = Mock(return_value=(0.0, 0.5))

    widget._on_canvas_yscroll("0.0", "0.5")

    widget._request_thumbnails.assert_not_called()


def test_rendering_no_results_shows_the_empty_state(cards):
    widget, *_rest = cards

    widget.update_results([])

    assert widget._empty_state is not None
    assert widget.card_count() == 0


def test_the_viewport_loop_stops_when_the_cards_already_fill_it(cards):
    widget, *_rest = cards
    widget._videos = [_video(0)]
    widget._cards = []
    widget._canvas.winfo_height = Mock(return_value=500)
    widget._inner.winfo_height = Mock(return_value=600)
    widget._render_from = Mock()

    widget._fill_viewport()

    widget._render_from.assert_not_called()


def test_scrolling_loads_the_next_batch_of_cards(cards):
    widget, *_rest = cards
    widget.update_results([_video(i) for i in range(30)])
    widget._render_from = Mock()

    widget._load_more_on_scroll()

    widget._render_from.assert_called_once_with(widget.card_count())


def test_the_thumbnail_handler_reports_to_the_card(cards):
    widget, _loader, _selected, _double, _opened = cards
    widget.update_results([_video(0, thumbnail="https://x.test/0.jpg")])
    widget._on_thumb_ready = Mock()

    _url, callback = _loader.requests[0]
    callback("https://x.test/0.jpg", b"data")

    widget._on_thumb_ready.assert_called_once_with(0, "https://x.test/0.jpg", b"data")


def test_the_viewport_builds_the_next_batch_while_it_is_short(cards):
    widget, *_rest = cards
    widget._videos = [_video(0), _video(1)]
    widget._cards = []
    widget._canvas.winfo_height = Mock(return_value=500)
    widget._inner.winfo_height = Mock(return_value=10)
    widget._render_from = Mock()

    widget._fill_viewport()

    widget._render_from.assert_called_once_with(0)


def test_scrolling_with_every_card_already_built_does_nothing(cards):
    widget, *_rest = cards
    widget.update_results([_video(0)])
    widget._render_from = Mock()

    widget._load_more_on_scroll()

    widget._render_from.assert_not_called()
