"""Menu, language and update-checking wiring for the main window."""

from __future__ import annotations

import logging
import tkinter as tk
import webbrowser
from typing import TYPE_CHECKING, Any

from youmudow import __version__
from youmudow.i18n import t
from youmudow.services.app_update_service import check_for_update
from youmudow.ui.background import run_in_background
from youmudow.ui.menubar import MenuCallbacks, create_menubar

if TYPE_CHECKING:
    from youmudow.ui.window import MainWindow

logger = logging.getLogger(__name__)


class WindowMenu:
    """Owns the menubar, the language switch and the release check."""

    def __init__(self, window: MainWindow) -> None:
        self._window = window

    def create(self) -> None:
        window = self._window
        window._debug_var = tk.BooleanVar(value=window._debug_mode)
        config = window._config
        tray_enabled = bool(config.get("minimize_to_tray", False)) if config else False
        window._tray_var = tk.BooleanVar(value=tray_enabled)
        language = config.get_str("language", "auto") if config else "auto"
        window._language_var = tk.StringVar(value=language)
        window._update_url = None
        callbacks = MenuCallbacks(
            set_output=window._on_set_output,
            open_output_folder=window._on_open_folder,
            export_logs=window._on_export_logs,
            import_urls=window._on_import_urls,
            clear_thumbnail_cache=window._on_clear_thumbnail_cache,
            close=window._on_close,
            quit=window._on_quit,
            start_queue=window._on_start_queue,
            clear_queue=window._on_clear_queue,
            toggle_shutdown=window._on_toggle_shutdown,
            toggle_debug=window._on_toggle_debug,
            open_guide=window._open_guide_tab,
            toggle_theme=window._on_toggle_theme,
            toggle_tray=window._on_toggle_tray,
            update_ytdlp=window._on_update_ytdlp,
            repair_youtube=window._on_repair_youtube,
            show_ytdlp_version=window._on_show_ytdlp_version,
            export_diagnostics=window._on_export_diagnostics,
            download_update=window._on_download_update,
            set_language=window._on_set_language,
            toggle_font_scale=window._on_toggle_font_scale,
            toggle_contrast=window._on_toggle_contrast,
            about=window._on_about,
        )
        window._menubar = create_menubar(
            window._tk_root,
            callbacks,
            window._debug_var,
            window._tray_var,
            window._language_var,
        )

    def set_language(self, code: str) -> None:
        window = self._window
        if window._config is None:
            return
        window._config.set("language", code)
        window._config.save()
        window._set_status(t("Restart to apply"))

    def download_update(self) -> None:
        url = self._window._update_url
        if url:
            webbrowser.open(url)

    def update_available(self, info: object) -> None:
        version = getattr(info, "version", "")
        self._window._update_url = getattr(info, "url", None)
        self._window._set_status(t("Update {version} available", version=version))

    def check_updates_on_start(self) -> None:
        window = self._window
        if window._config is None or not window._config.get("check_for_updates", True):
            return

        def worker() -> Any:
            return check_for_update(__version__)

        def done(info: Any) -> None:
            if info is not None:
                self.update_available(info)

        run_in_background(window, worker, done, name="update-check")

    def update_debug_visibility(self) -> None:
        window = self._window
        paned_window = window._paned_window
        log_frame = window._log_frame
        log_terminal = window._log_terminal
        if paned_window is None or log_frame is None or log_terminal is None:
            return
        if window._debug_mode and not window._debug_panel_visible:
            paned_window.add(log_frame, weight=1)
            window._debug_panel_visible = True
            log_terminal.append("YouMuDow initialized", level="info")
        elif not window._debug_mode and window._debug_panel_visible:
            paned_window.forget(log_frame)
            window._debug_panel_visible = False
