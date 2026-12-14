"""Tests for the playlist paging flow."""

from unittest.mock import Mock

from youmudow.domain.models import Video
from youmudow.ui.window_search import WindowSearch


def _window():
    w = Mock()
    w._config.playlist_limit = 50
    w._controller = Mock()
    w._results_cards = Mock()
    w._detail_panel_widget = Mock()
    w._is_searching = False
    return w


def test_a_page_that_arrives_after_cancelling_is_dropped():
    w = _window()
    search = WindowSearch(w)
    search.cancel()

    search.on_page_result(search.generation - 1, 1, [Video(title="late", url="u")])

    w._results_cards.update_results.assert_not_called()
    assert w._is_searching is False


def test_the_current_page_is_still_applied():
    w = _window()
    search = WindowSearch(w)
    video = Video(title="t", url="u")

    search.on_page_result(search.generation, 1, [video])

    w._results_cards.update_results.assert_called_once_with([video])


def test_starting_a_search_without_the_widgets_is_a_noop():
    w = _window()
    w._search_bar = None

    WindowSearch(w).start()

    w._results_cards.clear_results.assert_not_called()
    w._controller.search.assert_not_called()
