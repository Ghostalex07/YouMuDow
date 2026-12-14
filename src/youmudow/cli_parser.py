"""Argument parsing for youmudow-cli."""

import argparse
from collections.abc import Callable
from pathlib import Path

from youmudow import __version__
from youmudow.app.config import AppConfig
from youmudow.domain.validators import (
    AUDIO_FORMATS,
    SUPPORTED_FORMATS,
    SUPPORTED_QUALITIES,
)

_FORMATS = SUPPORTED_FORMATS
_QUALITIES = SUPPORTED_QUALITIES

_FORMAT_HELP = f"audio ({', '.join(sorted(AUDIO_FORMATS))}) or video (mp4)"
_QUALITY_HELP = "audio bitrate (64kbps..320kbps) or video resolution (360p..1080p, best)"

CommandFunc = Callable[[argparse.Namespace, AppConfig], int]

_PRESET_ALIASES = {
    "music-320": "Music 320",
    "video-1080": "Video 1080",
    "archive-flac": "Archive FLAC",
}


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from None
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _retries_type(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from None
    if not 0 <= parsed <= 5:
        raise argparse.ArgumentTypeError("must be between 0 and 5")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Imported lazily so this module never imports the command handlers at
    module load time (they live in ``youmudow.cli``).
    """
    from youmudow import cli

    parser = argparse.ArgumentParser(
        prog="youmudow-cli",
        description="YouMuDow command-line downloader and search tool.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  youmudow-cli download https://youtu.be/ID --format mp3
  youmudow-cli download --from-file urls.txt --preset archive-flac
  youmudow-cli search "lofi beats" --limit 5 --json
  youmudow-cli queue add URL... && youmudow-cli queue run
  youmudow-cli serve --port 8765""",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", type=Path, help="use this configuration file")
    parser.add_argument("-v", "--verbose", action="store_true", help="print yt-dlp chatter")
    parser.add_argument("-q", "--quiet", action="store_true", help="only print results")
    parser.add_argument("--no-color", dest="no_color", action="store_true", help="never colour")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def _output_flags(target: argparse.ArgumentParser) -> None:
        # Duplicated on each subcommand so both `--quiet` and `download --quiet`
        # work; SUPPRESS keeps a root-level value from being overwritten.
        target.add_argument(
            "-v",
            "--verbose",
            action="store_true",
            default=argparse.SUPPRESS,
            help="print yt-dlp chatter (also a global flag)",
        )
        target.add_argument(
            "-q",
            "--quiet",
            action="store_true",
            default=argparse.SUPPRESS,
            help="only print results (also a global flag)",
        )
        target.add_argument(
            "--no-color",
            dest="no_color",
            action="store_true",
            default=argparse.SUPPRESS,
            help="never colour (also a global flag)",
        )

    download = subparsers.add_parser("download", help="download a URL or a list of URLs")
    download.add_argument("url", nargs="?", help="video or audio URL")
    download.add_argument(
        "--from-file",
        type=Path,
        help="download every URL listed in this file (one per line, # comments allowed)",
    )
    download.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="print a JSON summary instead of progress lines",
    )
    download.add_argument(
        "--format",
        dest="file_format",
        choices=sorted(_FORMATS),
        help=_FORMAT_HELP,
    )
    download.add_argument("--quality", choices=sorted(_QUALITIES), help=_QUALITY_HELP)
    download.add_argument(
        "--split-chapters",
        action="store_true",
        help="write one file per chapter (album videos split into tracks)",
    )
    download.add_argument(
        "--output",
        type=Path,
        help="output directory (default: configured output folder)",
    )
    download.add_argument(
        "--limit",
        type=_positive_int,
        default=50,
        help="maximum playlist or channel entries (default: 50)",
    )
    download.add_argument(
        "--cookies",
        type=Path,
        help="Netscape cookie file to use for this run",
    )
    download.add_argument(
        "--browser",
        help="read cookies from this browser instead of the configured one",
    )
    download.add_argument(
        "--rate-limit",
        dest="rate_limit",
        help='download speed limit, e.g. "1M" or "500K"',
    )
    download.add_argument(
        "--sleep",
        dest="sleep_requests",
        type=float,
        default=None,
        help="seconds to wait between yt-dlp requests (default: none)",
    )
    download.add_argument(
        "--polite",
        action="store_true",
        help="slow down (1M limit and 2s between requests) to avoid YouTube throttling",
    )
    download.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="describe what would be downloaded without touching the network",
    )
    download.add_argument(
        "--list-formats",
        dest="list_formats",
        action="store_true",
        help="print the available formats for the URL and exit without downloading",
    )
    download.add_argument("--proxy", help="route yt-dlp through this proxy")
    download.add_argument(
        "--retries",
        type=_retries_type,
        help="retry a failed download this many times (0-5)",
    )
    download.add_argument(
        "--preset",
        choices=sorted(_PRESET_ALIASES),
        help="start from a named preset (music-320, video-1080, archive-flac)",
    )
    download.add_argument(
        "--subtitles",
        nargs="?",
        const="",
        metavar="LANGS",
        help="download subtitles, optionally for these languages (e.g. es,en)",
    )
    download.add_argument(
        "--embed-subs",
        dest="embed_subs",
        action="store_true",
        help="mux the subtitles into the media file",
    )
    download.add_argument(
        "--concurrent",
        type=_positive_int,
        help="how many downloads to run at once",
    )
    download.add_argument(
        "--shutdown-when-done",
        dest="shutdown_when_done",
        action="store_true",
        help="power the machine off after a run with no failures",
    )
    download.add_argument(
        "--skip-metadata",
        action="store_true",
        help="download without resolving the title via metadata",
    )
    download.set_defaults(func=cli._cmd_download)

    search = subparsers.add_parser("search", help="search for videos")
    search.add_argument("query", help="search query or URL")
    search.add_argument(
        "--limit",
        type=_positive_int,
        default=10,
        help="number of results (default: 10)",
    )
    search.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    search.set_defaults(func=cli._cmd_search)

    serve = subparsers.add_parser("serve", help="run a headless HTTP download server")
    serve.add_argument(
        "--host",
        default="127.0.0.1",
        help="interface to listen on (default: 127.0.0.1)",
    )
    serve.add_argument(
        "--port",
        type=_positive_int,
        default=8765,
        help="TCP port (default: 8765)",
    )
    serve.add_argument(
        "--token",
        help="bearer token (default: generated and printed at startup)",
    )
    serve.add_argument(
        "--output",
        type=Path,
        help="download folder (default: the configured one)",
    )
    serve.set_defaults(func=cli._cmd_serve)

    doctor = subparsers.add_parser("doctor", help="check the environment")
    doctor.add_argument(
        "--output",
        type=Path,
        help="also write a diagnostics report (version, tools, config) to this file",
    )
    doctor.set_defaults(func=cli._cmd_doctor)

    history = subparsers.add_parser("history", help="list recent downloads")
    history.add_argument(
        "--limit",
        type=_positive_int,
        default=20,
        help="how many entries to show (default: 20)",
    )
    history.add_argument(
        "--search",
        dest="search_term",
        help="only rows whose title, channel or path contain this text",
    )
    history.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    history.add_argument(
        "--clear",
        action="store_true",
        help="delete every recorded download",
    )
    history.add_argument(
        "--csv",
        type=Path,
        dest="csv_path",
        help="write the rows to this CSV file",
    )
    history.add_argument(
        "history_command",
        nargs="?",
        choices=["rm"],
        help="`rm` deletes the rows for the URLs that follow",
    )
    history.add_argument("urls", nargs="*", help="URLs whose rows should be deleted")
    history.set_defaults(func=cli._cmd_history)

    queue = subparsers.add_parser(
        "queue",
        help="show, add, remove or run the saved queue",
        description="Show the saved queue (default), add URLs, remove a URL, run it, "
        "or clear it with --clear.",
    )
    queue.add_argument(
        "--clear",
        action="store_true",
        help="drop every pending entry from the saved queue",
    )
    queue.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    queue.add_argument(
        "--csv",
        type=Path,
        dest="csv_path",
        help="with `export`, write the queue to this CSV file",
    )
    queue.add_argument(
        "queue_command",
        nargs="?",
        choices=["list", "add", "rm", "run", "export"],
        default="list",
        help="list (default), add URLs, remove a URL, export it or run it",
    )
    queue.add_argument("urls", nargs="*", help="URLs to add or remove")
    queue.set_defaults(func=cli._cmd_queue)

    library = subparsers.add_parser("library", help="inspect and repair the library")
    library_sub = library.add_subparsers(dest="library_command", required=True)
    check = library_sub.add_parser("check", help="list downloads whose file is missing")
    check.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    check.set_defaults(func=cli._cmd_library_check)
    scan = library_sub.add_parser("scan", help="find files in a folder that are not recorded")
    scan.add_argument("folder", type=Path, help="folder to scan")
    scan.add_argument(
        "--import",
        dest="do_import",
        action="store_true",
        help="record the files found (default: only report them)",
    )
    scan.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    scan.set_defaults(func=cli._cmd_library_scan)
    remove = library_sub.add_parser("remove", help="forget a download or the missing files")
    remove.add_argument("target", nargs="?", help="URL whose history row should be dropped")
    remove.add_argument(
        "--missing",
        dest="remove_missing",
        action="store_true",
        help="drop every entry whose file is gone",
    )
    remove.set_defaults(func=cli._cmd_library_remove)
    stats = library_sub.add_parser("stats", help="totals by month, format and channel")
    stats.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    stats.set_defaults(func=cli._cmd_library_stats)
    duplicates = library_sub.add_parser(
        "duplicates", help="find downloads that share size and duration"
    )
    duplicates.add_argument(
        "--delete",
        dest="do_delete",
        action="store_true",
        help="delete the extra copies (keeps the newest of each group)",
    )
    duplicates.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    duplicates.set_defaults(func=cli._cmd_library_duplicates)

    completion = subparsers.add_parser("completion", help="print a shell completion script")
    completion.add_argument("shell", choices=["bash", "zsh", "fish"])
    completion.set_defaults(func=cli._cmd_completion)

    update = subparsers.add_parser("update", help="check for a newer YouMuDow release")
    update.set_defaults(func=cli._cmd_update)

    settings = subparsers.add_parser(
        "settings",
        help="read or change configuration values",
        description="Read or change configuration values. Examples: "
        "`settings get output_path`, `settings set max_retries 3`, `settings list`, "
        "`settings unset max_retries`, `settings reset`.",
    )
    settings.add_argument(
        "settings_command",
        nargs="?",
        choices=("get", "set", "list", "unset", "reset"),
        help="action: get KEY, set KEY VALUE, list, unset KEY or reset",
    )
    settings.add_argument("key", nargs="?", help="setting name (used by get and set)")
    settings.add_argument("value", nargs="?", help="value to store (used by set)")
    settings.add_argument(
        "--set",
        dest="assignments",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="value to store (repeatable)",
    )
    settings.add_argument("--get", dest="read_key", help="print one value")
    settings.add_argument("--json", dest="as_json", action="store_true", help="print every value")
    settings.set_defaults(func=cli._cmd_settings)

    for subparser in subparsers.choices.values():
        _output_flags(subparser)

    return parser
