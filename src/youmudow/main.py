"""Main entry point for YouMuDow application."""

import logging
import sys

from youmudow.app.config import CONFIG_DIR, AppConfig
from youmudow.app.instance_lock import InstanceBusy, InstanceLock
from youmudow.bootstrap import build_services
from youmudow.i18n import resolve_language, set_language
from youmudow.logging_config import setup_logging
from youmudow.ui import MainWindow

logger = logging.getLogger(__name__)


def main() -> int:
    """Run the YouMuDow application; returns the process exit code."""
    config = AppConfig()
    set_language(resolve_language(config.get_str("language", "auto")))
    setup_logging(
        log_dir=CONFIG_DIR, level=logging.DEBUG if config.get("debug_mode", False) else logging.INFO
    )

    logger.info("Starting YouMuDow")
    lock = InstanceLock(CONFIG_DIR / "youmudow.lock")
    try:
        lock.acquire()
    except InstanceBusy:
        logger.error("Another YouMuDow instance is already running; exiting")
        return 1
    try:
        controller = build_services(config).controller

        output_path = config.output_path
        output_path.mkdir(parents=True, exist_ok=True)
        controller.set_output_path(output_path)
        restored = controller.restore_queue()

        debug_mode = config.get("debug_mode", False)
        window = MainWindow(
            controller, debug_mode=debug_mode, config=config, restored_count=restored
        )
        window.run()
    finally:
        lock.release()
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(main())
