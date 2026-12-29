"""Menu, maintenance and library commands of the main window.."""

from __future__ import annotations

import logging
from pathlib import Path
from tkinter import messagebox
from typing import TYPE_CHECKING, Any, cast

from youmudow.domain.sizes import format_size
from youmudow.i18n import t
from youmudow.services.folder_scan import ScannedFile
from youmudow.ui.actions import choose_output_folder, export_logs, open_output_folder
from youmudow.ui.startup_checks import (
    check_clipboard,
    check_ytdlp,
    install_ytdlp_update,
    repair_environment,
    show_about,
    show_ytdlp_version,
)

if TYPE_CHECKING:
    from youmudow.ui.window_actions import WindowActions

logger = logging.getLogger(__name__)


class WindowCommandsMixin:
    # Filled in by MainWindow.__init__; typed loosely so the mixin stays standalone.
    _tk_root: Any
    _log_terminal: Any
    _thumbnail_cache: Any
    _menu: Any
    _search_bar: Any
    _actions: WindowActions
    _controller: Any
    _config: Any
    _schedule: Any
    _set_status: Any
    _on_search: Any

    def _on_set_language(self: Any, code: str) -> None:
        self._menu.set_language(code)

    def _on_download_update(self: Any) -> None:
        self._menu.download_update()

    def _on_update_available(self: Any, info: object) -> None:
        self._menu.update_available(info)

    def _check_updates_on_start(self: Any) -> None:
        self._menu.check_updates_on_start()

    def _update_debug_visibility(self: Any) -> None:
        self._menu.update_debug_visibility()

    def _on_scan_folder(self: Any) -> list[ScannedFile]:
        return cast("list[ScannedFile]", self._actions.scan_folder())

    def _on_import_files(self: Any, files: list[ScannedFile]) -> int:
        return cast("int", self._actions.import_files(files))

    def _on_check_library(self: Any) -> list[str]:
        return cast("list[str]", self._actions.check_library())

    def _on_find_duplicates(self: Any) -> None:
        groups = self._controller.find_duplicates()
        if not groups:
            self._set_status(t("No duplicates found"))
            return
        total = sum(group.reclaim_bytes for group in groups)
        extras = sum(len(group.extras) for group in groups)
        if not messagebox.askyesno(
            t("Find duplicates"),
            t(
                "Delete {count} duplicate file(s) to free {size}?",
                count=extras,
                size=format_size(total),
            ),
        ):
            return
        warnings: list[str] = []
        deleted, freed = self._controller.delete_duplicates(groups, on_warning=warnings.append)
        self._set_status(
            t("Deleted {count} file(s), freed {size}", count=deleted, size=format_size(freed))
        )
        if warnings:
            messagebox.showwarning(t("Some duplicates were kept"), "\n".join(warnings))

    def _on_requeue_missing(self: Any) -> int:
        return cast("int", self._actions.requeue_missing())

    def _import_urls_text(self: Any, text: str) -> int:
        return cast("int", self._actions.import_urls_text(text))

    def _on_import_urls(self: Any) -> None:
        self._actions.import_urls()

    def _check_clipboard_on_start(self: Any) -> None:
        search_bar = self._search_bar
        if search_bar is not None:
            check_clipboard(self._tk_root, search_bar.search_var.set)

    def _check_ytdlp_on_start(self: Any) -> None:
        check_ytdlp(self._schedule, self._set_status)

    def _on_repair_youtube(self: Any) -> None:
        repair_environment(self._schedule, self._set_status)

    def _on_update_ytdlp(self: Any) -> None:
        install_ytdlp_update(self._schedule, self._set_status)

    def _on_show_ytdlp_version(self: Any) -> None:
        show_ytdlp_version(self._schedule, self._set_status)

    def _on_about(self: Any) -> None:
        show_about(self._schedule, self._set_status)

    def _on_export_logs(self: Any) -> None:
        if not self._log_terminal:
            return
        export_logs(self._log_terminal, self._set_status)

    def _on_clear_thumbnail_cache(self: Any) -> None:
        """Drop the on-disk and in-memory thumbnails from the File menu."""
        cache = self._thumbnail_cache
        if cache is None:
            return
        cache.clear()
        self._set_status(t("Thumbnail cache cleared"))

    def _on_open_folder(self: Any) -> None:
        path = self._controller.get_output_path()
        if not open_output_folder(path):
            self._set_status(t("Output: {path}", path=path))

    def _on_set_output(self: Any) -> None:
        folder = choose_output_folder()
        if folder:
            self._controller.set_output_path(Path(folder))
            self._set_status(t("Output: {path}", path=folder))
