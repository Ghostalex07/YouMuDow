"""System desktop notifications for YouMuDow."""

import logging
import platform
import subprocess
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)


def _notify_with_action(title: str, message: str, on_click: Callable[[], None]) -> None:
    """Show a bubble with a Retry button and call back when it is pressed.

    ``notify-send --wait`` blocks until the bubble is dismissed, so it runs on a
    daemon thread; the callback returns to whatever thread the desktop uses.
    """

    def worker() -> None:
        try:
            result = subprocess.run(
                ["notify-send", "--wait", "--action=default=Retry", title, message],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError, subprocess.TimeoutExpired) as exc:
            logger.debug("Could not show desktop notification: %s", exc)
            return
        if "default" in (result.stdout or ""):
            try:
                on_click()
            except Exception:
                logger.exception("Notification action failed")

    threading.Thread(target=worker, name="notify-action", daemon=True).start()


def notify(title: str, message: str, on_click: Callable[[], None] | None = None) -> None:
    try:
        system = platform.system()
        if system == "Linux":
            if on_click is not None:
                _notify_with_action(title, message, on_click)
                return
            subprocess.Popen(
                ["notify-send", title, message],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif system == "Darwin":
            safe_msg = message.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            safe_title = title.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            script = f'display notification "{safe_msg}" with title "{safe_title}"'
            subprocess.Popen(
                ["osascript", "-e", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif system == "Windows":
            try:
                import plyer.notification  # type: ignore[import-not-found]

                plyer.notification.notify(title=title, message=message, timeout=5)
            except ImportError:
                logger.debug("plyer not installed; skipping desktop notification")
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("Could not show desktop notification: %s", e)
