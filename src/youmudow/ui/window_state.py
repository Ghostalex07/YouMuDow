"""State snapshots rendered into the window.

The controller emits several snapshots per download, so they are coalesced
before painting: every applied snapshot repaints the queue and the status bar.
"""

from __future__ import annotations

import logging
import tkinter as tk
from typing import TYPE_CHECKING

from youmudow.app.state import AppMode, AppState, AppStateData
from youmudow.i18n import t
from youmudow.ui.styles.constants import _c

if TYPE_CHECKING:
    from youmudow.ui.window import MainWindow

logger = logging.getLogger(__name__)


class WindowState:
    """Subscribes to the state manager and paints each snapshot once."""

    def __init__(self, window: MainWindow) -> None:
        self._w = window
        self._pending: AppStateData | None = None
        self._scheduled = False

    def attach(self) -> None:
        def on_state_change(snapshot: AppStateData) -> None:
            # Coalesce bursts: the service emits several events per download and
            # applying every snapshot costs a full queue repaint each time.
            self._pending = snapshot
            if self._scheduled:
                return
            self._scheduled = True
            try:
                self._w._tk_root.after(16, self._w._flush_state_refresh)
            except (tk.TclError, RuntimeError):
                self._scheduled = False

        self._w._controller.state.on_change(on_state_change)

    def flush(self) -> None:
        snapshot, self._pending = self._pending, None
        self._scheduled = False
        if snapshot is not None:
            self._w._update_from_snapshot(snapshot)

    def apply(self, snapshot: AppStateData) -> None:
        w = self._w
        w._is_downloading = snapshot.state is AppState.DOWNLOADING
        status_bar = w._status_bar
        detail_panel = w._detail_panel_widget

        if snapshot.state is AppState.SEARCHING:
            w._is_searching = True
            w._set_status(t("Searching..."))
        elif snapshot.state is AppState.DOWNLOADING:
            w._is_searching = False
            if snapshot.active_downloads:
                active = snapshot.active_downloads[0]
                if status_bar is not None:
                    status_bar.progress_var.set(active.progress)
                speed_info = (
                    f" · {active.speed}"
                    if active.speed and active.speed != "Calculating..."
                    else ""
                )
                eta_info = f" · ETA {active.eta}" if active.eta and active.eta != "00:00" else ""
                w._set_status(
                    t(
                        "Downloading: {percent}",
                        percent=f"{active.progress:.1f}%{speed_info}{eta_info}",
                    )
                )
                if status_bar is not None:
                    status_bar.set_progress_color(_c("primary"))
            else:
                if status_bar is not None:
                    status_bar.progress_var.set(0)
                    status_bar.set_progress_color(_c("primary"))
                w._set_status(t("Downloading..."))
        elif snapshot.state is AppState.ERROR:
            search_failed = w._is_searching
            w._is_searching = False
            w._is_downloading = False
            if search_failed:
                results_cards = w._results_cards
                if results_cards is not None:
                    results_cards.clear_results()
            w._set_status(
                t("Error: {message}", message=snapshot.error_message)
                if snapshot.error_message
                else t("Error occurred")
            )
            if status_bar is not None:
                status_bar.progress_var.set(0)
                status_bar.set_progress_color(_c("error"))
        else:
            w._is_searching = False
            w._is_downloading = False
            if snapshot.state is AppState.IDLE:
                # A terminal message set by the download-complete callback must
                # survive the IDLE flush that arrives right after it; only reset
                # the status to "Ready" when it still holds a transient value.
                status_bar = w._status_bar
                current = status_bar.status if status_bar is not None else ""
                if not current.startswith(("Downloaded:", "Error:", "Failed:")):
                    w._set_status(t("Ready"))
            else:
                w._set_status(snapshot.state.name)
            if not snapshot.active_downloads and status_bar is not None:
                status_bar.progress_var.set(0)
                status_bar.set_progress_color(_c("border"))

        w._update_button_states()
        if detail_panel is not None:
            # Always feed the panel: it decides by itself whether it has enough
            # work to appear, which keeps the first-run window free of an empty
            # table.
            detail_panel.update_queue(snapshot)
        if status_bar is not None:
            w._tk_root.after(50, status_bar.update_progress_bar)

        mode_is_debug = snapshot.mode is AppMode.DEBUG
        if mode_is_debug != w._debug_mode:
            w._debug_mode = mode_is_debug
            w._debug_var.set(mode_is_debug)
            w._update_debug_visibility()
