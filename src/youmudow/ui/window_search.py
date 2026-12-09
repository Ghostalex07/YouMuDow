"""Search and playlist flows for the main window.

Kept out of :mod:`youmudow.ui.window` so the window class stays a view: this
object owns the paging state and talks to the controller on its behalf.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from youmudow.domain.models import Video
from youmudow.domain.validators import is_playlist_url, is_supported_url
from youmudow.i18n import t
from youmudow.ui.background import run_in_background

if TYPE_CHECKING:
    from youmudow.ui.window import MainWindow

logger = logging.getLogger(__name__)


class WindowSearch:
    """Search, URL and playlist paging for one window."""

    def __init__(self, window: MainWindow) -> None:
        self._w = window
        self._url = ""
        self._loaded: list[Video] = []
        self._has_more = False
        self._page_size = 50
        # Bumped on every new search and on cancel, so a page that arrives
        # late (the fetch was killed, or a newer search replaced this one)
        # is dropped instead of repainting the results.
        self._generation = 0

    @property
    def has_more(self) -> bool:
        return self._has_more

    @property
    def generation(self) -> int:
        return self._generation

    def start(self) -> None:
        w = self._w
        search_bar = w._search_bar
        results_cards = w._results_cards
        if search_bar is None or results_cards is None:
            return
        query = search_bar.get_query()
        if not query or w._is_searching:
            return

        self._generation += 1
        w._is_searching = True
        w._set_status(t("Searching..."))
        w._update_button_states()
        results_cards.is_playlist = False
        results_cards.playlist_videos = []
        results_cards.clear_results()
        self._url = ""
        self._loaded = []
        self._has_more = False

        if w._config:
            w._config.add_search(query)
            search_bar.update_history(w._config.get_search_history())

        if is_supported_url(query):
            if is_playlist_url(query):
                results_cards.is_playlist = True
                self.handle_playlist(query)
            else:
                self.handle_url(query)
        else:
            results_cards.show_loading()
            w._controller.search(query)

    def handle_url(self, url: str) -> None:
        self._w._set_status(t("Fetching video info..."))
        self._w._controller.search_url(url)

    def cancel(self) -> None:
        w = self._w
        self._generation += 1
        w._controller.cancel_search()
        w._is_searching = False
        w._set_status(t("Search cancelled"))
        w._update_button_states()

    def handle_playlist(self, url: str) -> None:
        self._url = url
        self._loaded = []
        self._has_more = False
        self._page_size = self._w._config.playlist_limit if self._w._config else 50
        self.request_page(start=1)

    def load_more(self) -> None:
        """Fetch the next page of the playlist currently on screen."""
        if not self._has_more or self._w._is_searching:
            return
        self.request_page(start=len(self._loaded) + 1)

    def request_page(self, start: int) -> None:
        w = self._w
        url = self._url
        page_size = self._page_size
        generation = self._generation
        w._is_searching = True
        w._set_status("Loading more..." if start > 1 else "Fetching playlist...")
        w._update_button_states()

        def do_fetch() -> list[Video]:
            return w._controller.search_playlist(url, limit=page_size, start=start)

        def done(videos: list[Video]) -> None:
            self.on_page_result(generation, start, videos)

        run_in_background(w, do_fetch, done, name="playlist-fetch")

    def on_page_result(self, generation: int, start: int, videos: list[Video]) -> None:
        if generation != self._generation:
            return
        self.on_page(start, videos)

    def on_page(self, start: int, videos: list[Video]) -> None:
        if start <= 1:
            self._loaded = list(videos)
        else:
            known = {video.url for video in self._loaded}
            self._loaded.extend(v for v in videos if v.url not in known)
        # A full page means there may be more; yt-dlp gives no total upfront.
        self._has_more = len(videos) == self._page_size
        self.on_complete(self._loaded)

    def on_complete(self, videos: list[Video]) -> None:
        w = self._w
        results_cards = w._results_cards
        if videos:
            if results_cards is not None:
                results_cards.update_results(videos)
                results_cards.playlist_videos = videos
                results_cards.select(0, notify=False)
            w._selected_video_impl = videos[0]
            detail_panel = w._detail_panel_widget
            if detail_panel is not None:
                detail_panel.update_detail_panel(videos[0])
            w._load_formats_for(videos[0])
            w._set_status(t("Playlist: {count} videos", count=len(videos)))
        else:
            w._set_status(t("Failed to fetch playlist"))
        w._is_searching = False
        w._update_button_states()
