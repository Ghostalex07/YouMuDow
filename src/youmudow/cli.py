"""Command-line entry point for YouMuDow.

The commands themselves live in :mod:`youmudow.cli_commands`; this module only
builds the parser, dispatches to the chosen command and guarantees that helper
processes are gone before the interpreter exits.
"""

import sys

from youmudow.adapters.ytdlp_process import shutdown_all
from youmudow.app.config import AppConfig
from youmudow.cli_commands import (  # noqa: F401 - re-exported for the parser
    _cmd_completion,
    _cmd_doctor,
    _cmd_download,
    _cmd_download_batch,
    _cmd_history,
    _cmd_library_check,
    _cmd_library_duplicates,
    _cmd_library_remove,
    _cmd_library_scan,
    _cmd_library_stats,
    _cmd_list_formats,
    _cmd_queue,
    _cmd_search,
    _cmd_serve,
    _cmd_settings,
    _cmd_update,
    _describe_plan,
    _download_playlist,
    _log_printer,
    _looks_like_a_bot_check,
    _maybe_power_off,
    _open_cli_store,
    _queue_add,
    _queue_export,
    _queue_remove,
    _queue_run,
    _record_download,
    _resolve_options,
)
from youmudow.cli_parser import _PRESET_ALIASES, CommandFunc  # noqa: F401 - re-exported
from youmudow.cli_parser import build_parser as _build_parser
from youmudow.services.download_service import DownloadService  # noqa: F401 - re-exported
from youmudow.services.library_store import LibraryStore  # noqa: F401 - re-exported
from youmudow.services.search_service import SearchService  # noqa: F401 - re-exported


def main(argv: list[str] | None = None) -> int:
    """Entry point for the youmudow-cli script."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    config = AppConfig(path=args.config) if args.config else AppConfig()
    func: CommandFunc = args.func
    try:
        try:
            return func(args, config)
        except KeyboardInterrupt:
            print("Interrupted.", file=sys.stderr)
            return 130
    finally:
        # pip/yt-dlp helpers started by doctor/update/download must not outlive
        # the command that launched them.
        shutdown_all()
