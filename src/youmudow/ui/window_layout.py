"""Window construction for the main window.."""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk
from typing import Any

from youmudow.i18n import t
from youmudow.paths import cache_dir
from youmudow.services.thumbnail_cache import ThumbnailCache
from youmudow.services.thumbnail_loader import ThumbnailLoader
from youmudow.services.thumbnail_service import ThumbnailService
from youmudow.ui.styles.constants import FONT, SPACING, _c
from youmudow.ui.styles.styles import apply_theme
from youmudow.ui.styles.theme_apply import apply_theme_colors
from youmudow.ui.widgets.detail_panel import DetailPanel
from youmudow.ui.widgets.log_terminal import LogTerminal
from youmudow.ui.widgets.results_cards import ResultsCards
from youmudow.ui.widgets.search_bar import SearchBar
from youmudow.ui.widgets.status_bar import StatusBar

logger = logging.getLogger(__name__)


class WindowLayoutMixin:
    # Filled in by MainWindow.__init__; typed loosely so the mixin stays standalone.
    _tk_root: Any
    _notebook_widget: Any
    _main_tab: Any
    _history_tab: Any
    _library_tab: Any
    _paned_window: Any
    _main_content_frame_impl: Any
    _search_bar_impl: Any
    _results_cards_impl: Any
    _detail_panel_widget: Any
    _status_bar_impl: Any
    _thumbnail_cache: Any
    _thumbnail_loader: Any
    _formats_after_id: Any
    _log_frame: Any
    _log_terminal: Any
    _menu: Any
    _menubar: Any
    _closing_overlay: Any
    _config: Any
    _state: Any
    _controller: Any
    _theme_manager: Any
    _update_button_states: Any
    _paste_from_clipboard: Any
    _on_result_select: Any
    _on_download_now: Any
    _on_open_in_browser: Any
    _on_tab_changed: Any
    _open_guide_tab: Any
    _update_debug_visibility: Any

    def _setup_ui(self: Any) -> None:
        self._tk_root.columnconfigure(0, weight=1)
        self._tk_root.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(self._tk_root, style="Modern.TNotebook")
        notebook.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
        self._notebook_widget = notebook

        self._main_tab = tk.Frame(notebook, bg=_c("bg"))
        notebook.add(self._main_tab, text="  Search  ")

        self._history_tab = tk.Frame(notebook, bg=_c("bg"))
        notebook.add(self._history_tab, text="  History  ")

        self._library_tab = tk.Frame(notebook, bg=_c("bg"))
        notebook.add(self._library_tab, text="  Library  ")

        self._main_tab.columnconfigure(0, weight=1)
        self._main_tab.rowconfigure(0, weight=1)

        self._paned_window = ttk.PanedWindow(self._main_tab, orient=tk.VERTICAL)
        self._paned_window.grid(row=0, column=0, columnspan=2, sticky="nsew")

        self._create_main_content()
        self._create_log_panel()
        self._create_menu()

        # The panels stay unbuilt (see __init__) until a tab is first opened:
        # constructing both costs ~25 ms of startup for tabs many runs never open.

        notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._tk_root.bind("<F1>", lambda _event: self._open_guide_tab())

        self._update_debug_visibility()

    def _create_main_content(self: Any) -> None:
        paned_window = self._paned_window
        if paned_window is None:
            return
        main_frame = tk.Frame(paned_window, bg=_c("bg"))
        self._main_content_frame_impl = main_frame
        paned_window.add(main_frame, weight=3)

        main_frame.columnconfigure(0, weight=3)
        main_frame.columnconfigure(1, weight=2)
        main_frame.rowconfigure(1, weight=1)
        main_frame.rowconfigure(2, weight=0)

        self._search_bar_impl = SearchBar(main_frame, self)
        self._thumbnail_cache = ThumbnailCache(cache_dir())
        self._formats_after_id: str | None = None
        self._thumbnail_loader = ThumbnailLoader(
            self._tk_root, self._thumbnail_cache, ThumbnailService()
        )
        self._results_cards_impl = ResultsCards(
            main_frame,
            self._controller.state,
            self._thumbnail_loader,
            on_select=self._on_result_select,
            on_double_click=self._on_download_now,
            on_open_in_browser=self._on_open_in_browser,
        )
        self._detail_panel_widget = DetailPanel(
            main_frame, self, thumbnail_loader=self._thumbnail_loader
        )
        results_cards = self._results_cards
        if results_cards is not None:
            results_cards.show_welcome(self._paste_from_clipboard)
        self._update_button_states()
        self._status_bar_impl = StatusBar(self._main_tab, self)

        history = self._config.get_search_history() if self._config else []
        if history:
            self._search_bar_impl.update_history(history)

    def _create_log_panel(self: Any) -> None:
        self._log_frame = tk.Frame(self._paned_window, bg=_c("bg"))
        label = tk.Label(
            self._log_frame,
            text="  OUTPUT",
            bg=_c("bg"),
            fg=_c("text_secondary"),
            font=FONT["label"],
            anchor="w",
        )
        label.pack(fill="x", pady=(SPACING["sm"], SPACING["xs"]))
        log_container = tk.Frame(self._log_frame, bg=_c("bg"))
        log_container.pack(fill="both", expand=True, padx=SPACING["sm"], pady=(0, SPACING["sm"]))
        self._log_terminal = LogTerminal(log_container)
        self._log_terminal.pack(fill="both", expand=True)

    def _create_menu(self: Any) -> None:
        self._menu.create()

    def _apply_theme_colors(self: Any) -> None:
        colors = self._theme_manager.colors
        self._tk_root.configure(bg=colors.BACKGROUND)
        apply_theme(self._tk_root, colors)
        menubar = self._menubar
        if menubar is not None:
            apply_theme_colors(menubar, colors)
        status_bar = self._status_bar
        if status_bar is not None:
            try:
                status_bar.set_progress_color(colors.PRIMARY)
            except tk.TclError:
                pass

    def show_closing_overlay(self: Any) -> None:
        """Cover the window while a slow shutdown finishes.

        The overlay blocks clicks on the widgets underneath, so nothing can be
        queued while the download service and the store are closing.
        """
        if self._closing_overlay is not None:
            return
        try:
            overlay = tk.Frame(self._tk_root, bg=_c("bg"))
            tk.Label(
                overlay,
                text=t("Closing application..."),
                bg=_c("bg"),
                fg=_c("text"),
            ).place(relx=0.5, rely=0.5, anchor="center")
            overlay.place(relwidth=1, relheight=1)
            overlay.lift()
        except tk.TclError:
            logger.debug("Could not show the closing overlay")
            return
        self._closing_overlay = overlay
