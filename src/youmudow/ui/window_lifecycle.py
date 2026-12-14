"""Window lifecycle: closing, quitting, settings and the tray icon.

Split out of ``MainWindow`` so the shutdown path (save settings, stop
downloads, tear down the root) is one readable unit instead of a dozen
methods scattered between the menu and the search flow.
"""

import logging
import threading
import tkinter as tk
from typing import TYPE_CHECKING, Any

from youmudow.app.config import AppConfig
from youmudow.ui.tray import TrayIcon
from youmudow.ui.window_settings import save_settings

if TYPE_CHECKING:
    from youmudow.ui.window import MainWindow

logger = logging.getLogger(__name__)


class WindowLifecycle:
    """Everything that ends, hides or restores the main window."""

    def __init__(self, window: "MainWindow") -> None:
        self._window = window
        self._shutdown_thread: threading.Thread | None = None
        self._closed = False
        self._overlay_after_id: str | None = None

    @property
    def is_shutting_down(self) -> bool:
        return self._shutdown_thread is not None

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """The WM close button: hide into the tray when that is enabled."""
        if self.is_shutting_down or self._closed:
            return
        self._save_settings_safely()
        if self.should_use_tray():
            self._window._tk_root.withdraw()
            return
        self.shutdown()

    def save_settings(self) -> None:
        window = self._window
        detail_panel = window._detail_panel_widget
        if window._config and detail_panel is not None:
            try:
                output_path = window._controller.get_output_path()
            except (tk.TclError, KeyError, TypeError, ValueError) as e:
                logger.debug("Could not read output path: %s", e)
                output_path = None
            save_settings(window._config, detail_panel.options, window._tk_root, output_path)

    def should_use_tray(self) -> bool:
        """True when closing must only hide the window and keep the queue alive."""
        window = self._window
        if not window._config or not window._config.get("minimize_to_tray", False):
            return False
        if window._tray is None:
            window._tray = TrayIcon(
                on_show=self.show_from_tray,
                on_quit=self.quit_from_tray,
                on_start_queue=lambda: window._schedule(window._on_start_queue),
                on_toggle_pause=lambda: window._schedule(self.toggle_pause),
                on_open_folder=lambda: window._schedule(window._on_open_folder),
            )
        return window._tray.start()

    def shutdown(self) -> None:
        """Start the teardown without blocking the Tk thread.

        ``DownloadService.stop()`` joins workers with real timeouts, so running
        it here would freeze the window (and any worker still trying to
        marshal a progress event). The services stop in a worker thread while
        the main loop keeps pumping; the root is destroyed only once the store
        and the download workers are closed.
        """
        if self.is_shutting_down or self._closed:
            return
        self._save_settings_safely()
        self._window._closing = True
        self._window.show_closing_state()
        thread = threading.Thread(target=self._stop_services, name="youmudow-shutdown")
        self._shutdown_thread = thread
        try:
            thread.start()
        except RuntimeError:
            logger.exception("Could not start the shutdown thread; closing inline")
            self._stop_services()
            self._finish_destroy()
            return
        try:
            self._overlay_after_id = self._window._tk_root.after(150, self._show_closing_overlay)
        except (tk.TclError, RuntimeError):
            self._overlay_after_id = None
        self._poll_shutdown()

    def _save_settings_safely(self) -> None:
        """Persist settings, but never let a failure block the shutdown."""
        try:
            self.save_settings()
        except Exception:
            logger.exception("Failed to save the settings during shutdown")

    def _stop_services(self) -> None:
        controller = self._window._controller
        try:
            controller.stop_downloads()
        except Exception:
            logger.exception("Failed to stop the downloads during shutdown")
        try:
            controller.close()
        except Exception:
            logger.exception("Failed to close the services during shutdown")

    def _poll_shutdown(self) -> None:
        thread = self._shutdown_thread
        if not self._closed and thread is not None and thread.is_alive():
            try:
                self._window._tk_root.after(50, self._poll_shutdown)
            except (tk.TclError, RuntimeError):
                self._closed = True  # the root is already gone
            return
        self._finish_destroy()

    def _show_closing_overlay(self) -> None:
        self._overlay_after_id = None
        if self._closed:
            return
        self._window.show_closing_overlay()

    def _finish_destroy(self) -> None:
        if self._closed:
            return
        self._closed = True
        root = self._window._tk_root
        token, self._overlay_after_id = self._overlay_after_id, None
        if token is not None:
            try:
                root.after_cancel(token)
            except (tk.TclError, RuntimeError):
                pass
        try:
            self._window.destroy()
        except (tk.TclError, RuntimeError):
            logger.debug("The window was already destroyed")

    def toggle_pause(self) -> None:
        """Pause or resume the queue from the tray menu."""
        controller = self._window._controller
        if controller.downloads_paused:
            controller.resume_downloads()
        else:
            controller.pause_downloads()

    def quit(self) -> None:
        """File > Exit: always leaves the application, tray or not."""
        self.shutdown()

    def quit_from_tray(self) -> None:
        self._window._schedule(self.shutdown)

    def show_from_tray(self) -> None:
        self._window._schedule(self._window._tk_root.deiconify)

    def toggle_tray(self) -> None:
        window = self._window
        if window._config is None:
            return
        enabled = bool(window._tray_var.get())
        window._config.set("minimize_to_tray", enabled)
        window._config.save()
        if enabled:
            # Show the icon now: waiting until the first close leaves the user
            # with no clue the option did anything.
            self.should_use_tray()

    def current_config(self) -> dict[str, Any]:
        config = self._window._config
        if not isinstance(config, AppConfig):
            return {}
        return dict(config.snapshot())
