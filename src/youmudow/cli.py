"""Command-line interface for YouMuDow.

Reuses the same services and domain models as the desktop GUI, so the CLI
adds no duplicate download or search logic.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from youmudow import __version__
from youmudow.adapters.ytdlp_process import shutdown_all
from youmudow.app.config import AppConfig
from youmudow.cli_parser import _PRESET_ALIASES, CommandFunc
from youmudow.cli_parser import build_parser as _build_parser
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import DownloadOptions, HistoryEntry, Video
from youmudow.domain.url_batch import parse_url_list
from youmudow.domain.validators import is_playlist_url, is_supported_url
from youmudow.services.download_service import DownloadService
from youmudow.services.library_store import LibraryStore
from youmudow.services.search_service import SearchService

POLITE_RATE_LIMIT = "1M"
POLITE_SLEEP_SECONDS = 2.0


def _resolve_options(args: argparse.Namespace, config: AppConfig) -> DownloadOptions:
    options = config.to_download_options()
    preset_name = getattr(args, "preset", None)
    if preset_name:
        from youmudow.domain.presets import find_preset

        preset = find_preset(_PRESET_ALIASES[preset_name])
        if preset is not None:
            options.file_format = preset.options.file_format
            options.quality = preset.options.quality
    if args.file_format:
        options.file_format = args.file_format
    if args.quality:
        options.quality = args.quality
    if args.polite:
        if not options.rate_limit:
            options.rate_limit = POLITE_RATE_LIMIT
        if options.sleep_requests <= 0:
            options.sleep_requests = POLITE_SLEEP_SECONDS
    if getattr(args, "rate_limit", None):
        options.rate_limit = args.rate_limit
    if getattr(args, "sleep_requests", None) is not None:
        options.sleep_requests = max(0.0, args.sleep_requests)
    if getattr(args, "cookies", None):
        options.use_cookies = True
        options.cookies_file = str(args.cookies)
        options.cookies_from_browser = None
    elif getattr(args, "browser", None):
        options.use_cookies = True
        options.cookies_from_browser = args.browser
        options.cookies_file = None
    if getattr(args, "split_chapters", False):
        options.split_chapters = True
    if getattr(args, "subtitles", None) is not None:
        from youmudow.domain.validators import normalize_subtitle_langs

        options.subtitles = True
        if args.subtitles:
            options.subtitle_lang = normalize_subtitle_langs(args.subtitles)
    if getattr(args, "embed_subs", False):
        options.subtitles = True
        options.embed_subtitles = True
    if getattr(args, "proxy", None):
        options.proxy = args.proxy
    return options


def _log_printer(args: argparse.Namespace) -> Callable[[str], None]:
    """yt-dlp chatter, silenced by --quiet."""
    if getattr(args, "quiet", False):
        return lambda line: None
    return print


def _maybe_power_off(args: argparse.Namespace, failures: int) -> None:
    """Power the machine off after a clean run, when the user asked for it."""
    if not getattr(args, "shutdown_when_done", False):
        return
    if failures:
        print(f"Staying up: {failures} download(s) failed.")
        return
    from youmudow.domain.power import poweroff_command

    command = poweroff_command()
    print(f"Shutting down: {' '.join(command)}")
    try:
        subprocess.Popen(command)
    except OSError as exc:
        print(f"Could not shut down: {exc}", file=sys.stderr)


def _open_cli_store():
    """Open the shared library database, or None when it is unavailable."""
    from youmudow.bootstrap import open_library_store

    store = open_library_store(quiet=True)
    if store is None:
        print("(continuing without the download history)", file=sys.stderr)
    return store


_BOT_CHECK_MARKERS = (
    "sign in to confirm",
    "not a bot",
    "confirm your age",
    "cookies",
)


def _looks_like_a_bot_check(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in _BOT_CHECK_MARKERS)


def _cmd_download_batch(args: argparse.Namespace, config: AppConfig) -> int:
    try:
        text = Path(args.from_file).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Could not read {args.from_file}: {exc}", file=sys.stderr)
        return 1

    urls = parse_url_list(text)
    if not urls:
        print("No usable URLs in the file", file=sys.stderr)
        return 1

    options = _resolve_options(args, config)
    output_dir = args.output or config.output_path
    if getattr(args, "dry_run", False):
        return _describe_plan(args, options, output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    store = _open_cli_store()

    service = DownloadService()
    if getattr(args, "concurrent", None):
        service.set_max_concurrent(args.concurrent)
    service.set_log_callback((lambda line: None) if args.as_json else _log_printer(args))

    results: list[dict[str, str]] = []
    downloaded = skipped = failed = 0
    blocked_by_cookies = False
    for index, url in enumerate(urls, start=1):
        if store is not None and store.has_url(url):
            skipped += 1
            results.append({"url": url, "status": "skipped"})
            continue
        video = Video(title=url, url=url, options=options)
        if not args.as_json:
            print(f"[{index}/{len(urls)}] {url}")
        try:
            service.download_now(video, output_dir)
            _record_download(store, video)
            downloaded += 1
            results.append({"url": url, "status": "downloaded"})
        except Exception as exc:  # noqa: BLE001 - one bad URL must not stop the batch
            failed += 1
            reason = str(exc)
            if _looks_like_a_bot_check(reason):
                blocked_by_cookies = True
            results.append({"url": url, "status": "failed", "reason": reason})

    summary: dict[str, object] = {
        "requested": len(urls),
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "results": results,
    }
    if blocked_by_cookies:
        summary["hint"] = (
            "YouTube asked to sign in: pass --cookies cookies.txt (or set cookies "
            "in the app) and try again"
        )
    if args.as_json:
        print(json.dumps(summary))
    else:
        print(f"Downloaded {downloaded}, skipped {skipped}, failed {failed} of {len(urls)}")
        if blocked_by_cookies:
            print(summary["hint"], file=sys.stderr)
    _maybe_power_off(args, failed)
    return 0 if failed == 0 else 1


def _record_download(store: LibraryStore | None, video: Video) -> None:
    """Keep CLI downloads in the shared library so later runs skip them."""
    if store is None or video.status is not DownloadStatus.DONE:
        return
    path = Path(str(video.path)) if video.path else None
    size = 0
    if path is not None:
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
    store.add_history(
        HistoryEntry(
            title=video.title,
            url=video.url,
            uploader=video.uploader,
            file_format=video.options.file_format if video.options else "mp3",
            output_path=str(path) if path is not None else "",
            downloaded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            duration=video.duration or 0,
            thumbnail=video.thumbnail or "",
            file_size_bytes=size,
        )
    )


def _cmd_list_formats(args: argparse.Namespace, config: AppConfig) -> int:
    """Print every format yt-dlp offers for a URL, without downloading."""
    from youmudow.domain.sizes import format_size

    if not is_supported_url(args.url):
        print(f"Invalid URL: {args.url}", file=sys.stderr)
        return 2
    formats = SearchService().get_formats(args.url)
    if not formats:
        print(f"No formats found for {args.url}", file=sys.stderr)
        return 1
    rows: list[dict[str, Any]] = [
        {
            "format_id": fmt.format_id,
            "ext": fmt.ext,
            "height": fmt.height,
            "abr": fmt.abr,
            "tbr": fmt.tbr,
            "filesize": fmt.filesize,
            "vcodec": fmt.vcodec,
            "acodec": fmt.acodec,
        }
        for fmt in formats
    ]
    if getattr(args, "as_json", False):
        print(json.dumps(rows, indent=2))
        return 0
    for row in rows:
        kind = f"{row['height']}p" if row["height"] else "audio"
        bitrate = f"{row['abr']:.0f}k" if row["abr"] else f"{row['tbr']:.0f}k"
        size = format_size(row["filesize"]) if row["filesize"] else "?"
        print(f"{row['format_id']:>6}  {row['ext']:<6} {kind:<7} {bitrate:>7}  {size:>8}")
    return 0


def _cmd_download(args: argparse.Namespace, config: AppConfig) -> int:
    if args.from_file:
        return _cmd_download_batch(args, config)
    if not args.url:
        print("Either a URL or --from-file is required", file=sys.stderr)
        return 2
    if getattr(args, "list_formats", False):
        return _cmd_list_formats(args, config)
    options = _resolve_options(args, config)
    output_dir = args.output or config.output_path
    if getattr(args, "dry_run", False):
        return _describe_plan(args, options, output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not is_supported_url(args.url):
        print(f"Invalid URL: {args.url}", file=sys.stderr)
        return 1

    service = DownloadService()
    if getattr(args, "concurrent", None):
        service.set_max_concurrent(args.concurrent)
    if getattr(args, "retries", None) is not None:
        service.set_max_retries(args.retries)
    service.set_log_callback(_log_printer(args))

    def on_progress(percent: float, speed: str) -> None:
        suffix = f" at {speed}" if speed and speed != "Calculating..." else ""
        print(f"\r[download] {percent:5.1f}%{suffix}", end="", flush=True)

    if is_playlist_url(args.url):
        return _download_playlist(args, service, options, output_dir, on_progress)

    video: Video | None = None
    if not args.skip_metadata:
        video = SearchService().get_metadata(args.url)
    if video is None:
        video = Video(title=args.url, url=args.url)
    video.options = options

    try:
        result = service.download_now(video, output_dir, progress_callback=on_progress)
    except KeyboardInterrupt:
        print("\nCancelled", file=sys.stderr)
        return 130
    print()

    if result.status == DownloadStatus.DONE:
        destination = result.path or output_dir
        store = _open_cli_store()
        if store is not None:
            try:
                _record_download(store, result)
            finally:
                store.close()
        print(f"Downloaded: {result.title} -> {destination}")
        _maybe_power_off(args, failures=0)
        return 0
    print(f"Download failed: {result.error_message or 'unknown error'}", file=sys.stderr)
    _maybe_power_off(args, failures=1)
    return 1


def _download_playlist(
    args: argparse.Namespace,
    service: DownloadService,
    options: DownloadOptions,
    output_dir: Path,
    on_progress: Callable[[float, str], None],
) -> int:
    search = SearchService()
    search.set_log_callback(_log_printer(args))
    videos = search.get_playlist(args.url, min(args.limit, 500))
    if not videos:
        print(f"No videos found in {args.url}", file=sys.stderr)
        return 1

    print(f"Found {len(videos)} video(s)")
    if len(videos) >= min(args.limit, 500):
        print(f"(limited to {min(args.limit, 500)}; use --limit to change)")
    failures = 0
    store = _open_cli_store()
    try:
        for index, video in enumerate(videos, start=1):
            print(f"[{index}/{len(videos)}] {video.title}")
            video.options = options
            try:
                result = service.download_now(video, output_dir, progress_callback=on_progress)
            except KeyboardInterrupt:
                print()  # close the in-place progress line
                print("Cancelled", file=sys.stderr)
                return 130
            if result.status != DownloadStatus.DONE:
                failures += 1
            else:
                _record_download(store, result)
    finally:
        if store is not None:
            store.close()
    _maybe_power_off(args, failures)
    return 0 if failures == 0 else 1


def _cmd_search(args: argparse.Namespace, config: AppConfig) -> int:
    service = SearchService()
    service.set_log_callback((lambda line: None) if args.as_json else _log_printer(args))
    results = service.search(args.query, args.limit)

    if args.as_json:
        payload = [
            {
                "title": video.title,
                "url": video.url,
                "uploader": video.uploader,
                "duration": video.duration,
            }
            for video in results
        ]
        print(json.dumps({"query": args.query, "results": payload}))
        return 0

    for index, video in enumerate(results, start=1):
        print(f"{index:2}. {video.title}")
        print(f"    {video.url}")
    print(f"\n{len(results)} result(s) for {args.query!r}")
    return 0


def _cmd_history(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.domain.sizes import format_size

    store = _open_cli_store()
    if store is None:
        print("The download history is not available", file=sys.stderr)
        return 1
    if getattr(args, "clear", False):
        try:
            store.clear_history()
        finally:
            store.close()
        print("Download history cleared.")
        return 0
    if getattr(args, "history_command", None) == "rm":
        urls = list(getattr(args, "urls", []))
        if not urls:
            store.close()
            print("history rm needs at least one URL", file=sys.stderr)
            return 2
        try:
            removed = sum(store.remove_history_url(url) for url in urls)
        finally:
            store.close()
        if getattr(args, "as_json", False):
            print(json.dumps({"removed": removed}))
        else:
            print(f"Removed {removed} history row(s).")
        return 0 if removed else 1
    try:
        if getattr(args, "search_term", None):
            entries = store.search_history(args.search_term)[: args.limit]
        else:
            entries = store.history(args.limit)
    finally:
        store.close()

    if args.csv_path is not None:
        import csv

        with open(args.csv_path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["title", "url", "format", "size_bytes", "downloaded_at", "path"])
            for entry in entries:
                writer.writerow(
                    [
                        entry.title,
                        entry.url,
                        entry.file_format,
                        entry.file_size_bytes,
                        entry.downloaded_at,
                        entry.output_path,
                    ]
                )
        print(f"Exported {len(entries)} row(s) to {args.csv_path}")
        return 0

    if args.as_json:
        payload = [
            {
                "title": entry.title,
                "url": entry.url,
                "format": entry.file_format,
                "size_bytes": entry.file_size_bytes,
                "downloaded_at": entry.downloaded_at,
                "path": entry.output_path,
            }
            for entry in entries
        ]
        print(json.dumps({"entries": payload}))
        return 0

    if not entries:
        print("No downloads yet.")
        return 0
    for entry in entries:
        date = (entry.downloaded_at or "")[:10]
        size = format_size(entry.file_size_bytes) if entry.file_size_bytes else "-"
        print(f"{date}  {entry.file_format or '-':<5} {size:>9}  {entry.title}")
    return 0


def _cmd_library_check(args: argparse.Namespace, config: AppConfig) -> int:
    store = _open_cli_store()
    if store is None:
        print("The library is not available", file=sys.stderr)
        return 1
    try:
        missing = store.missing_downloads()
    finally:
        store.close()

    if args.as_json:
        payload = [
            {"title": entry.title, "url": entry.url, "path": entry.output_path} for entry in missing
        ]
        print(json.dumps({"missing": payload}))
        return 0
    if not missing:
        print("Every recorded download is still on disk.")
        return 0
    print(f"{len(missing)} recorded download(s) are missing:")
    for entry in missing[:20]:
        print(f"  {entry.title}")
    return 0


def _cmd_library_scan(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.services.folder_scan import find_orphans, media_files

    store = _open_cli_store()
    if store is None:
        print("The library is not available", file=sys.stderr)
        return 1
    try:
        orphans = find_orphans(media_files(args.folder), store.history_paths())
        imported = 0
        if args.do_import and orphans:
            imported = store.add_scanned_files(orphans)
    finally:
        store.close()

    if args.as_json:
        print(
            json.dumps(
                {
                    "found": len(orphans),
                    "imported": imported,
                    "files": [str(item.path) for item in orphans[:50]],
                }
            )
        )
        return 0
    print(f"Found {len(orphans)} file(s) outside the library in {args.folder}.")
    if args.do_import:
        print(f"Imported {imported} file(s).")
    else:
        for item in orphans[:10]:
            print(f"  {item.path.name}")
    return 0


def _cmd_library_stats(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.domain.sizes import format_size

    store = _open_cli_store()
    if store is None:
        print("The library is not available", file=sys.stderr)
        return 1
    try:
        stats = store.stats()
    finally:
        store.close()

    if args.as_json:
        print(
            json.dumps(
                {
                    "count": stats["count"],
                    "total_bytes": stats["total_bytes"],
                    "by_month": [
                        {"month": bucket, "count": count, "bytes": size}
                        for bucket, count, size in stats["by_month"]
                    ],
                    "by_format": [
                        {"format": name, "count": count, "bytes": size}
                        for name, count, size in stats["by_format"]
                    ],
                    "by_uploader": [
                        {"uploader": name, "count": count, "bytes": size}
                        for name, count, size in stats["by_uploader"]
                    ],
                }
            )
        )
        return 0

    print(f"{stats['count']} download(s), {format_size(stats['total_bytes'])}")
    for title, rows in (
        ("By format", stats["by_format"]),
        ("By channel", stats["by_uploader"]),
        ("By month", stats["by_month"]),
    ):
        if not rows:
            continue
        print(f"\n{title}")
        for name, count, size in rows[:20]:
            print(f"  {name or '-':<24} {count:>5}  {format_size(size):>10}")
    return 0


def _cmd_library_duplicates(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.domain.duplicates import find_duplicate_groups
    from youmudow.domain.sizes import format_size

    store = _open_cli_store()
    if store is None:
        print("The library is not available", file=sys.stderr)
        return 1
    deleted = 0
    freed = 0
    try:
        groups = find_duplicate_groups(store.history())
        if args.do_delete:
            for group in groups:
                for extra in group.extras:
                    try:
                        Path(extra.output_path).unlink(missing_ok=True)
                    except OSError as exc:
                        print(f"Could not delete {extra.output_path}: {exc}", file=sys.stderr)
                        continue
                    store.remove_history(extra)
                    deleted += 1
                    freed += extra.file_size_bytes
    finally:
        store.close()

    if args.as_json:
        payload = [
            {
                "keep": group.keep.output_path,
                "extras": [entry.output_path for entry in group.extras],
                "reclaim_bytes": group.reclaim_bytes,
            }
            for group in groups
        ]
        result: dict[str, object] = {"groups": payload}
        if args.do_delete:
            result["deleted"] = deleted
            result["freed_bytes"] = freed
        print(json.dumps(result))
        return 0

    if not groups:
        print("No duplicates found.")
        return 0
    for group in groups:
        print(f"{group.keep.title}  ({format_size(group.keep.file_size_bytes)} each)")
        print(f"  keep:   {group.keep.output_path}")
        for entry in group.extras:
            print(f"  extra:  {entry.output_path}")
    total = format_size(sum(group.reclaim_bytes for group in groups))
    if args.do_delete:
        print(f"\nDeleted {deleted} file(s), freed {format_size(freed)}.")
    else:
        print(f"\n{total} could be reclaimed; run with --delete to remove the extras.")
    return 0


def _describe_plan(args: argparse.Namespace, options: DownloadOptions, output_dir: Path) -> int:
    """--dry-run: say what would happen, without any network access."""
    if args.from_file:
        try:
            text = Path(args.from_file).read_text(encoding="utf-8")
        except OSError as exc:  # pragma: no cover - the batch reader opens it first
            print(f"Could not read {args.from_file}: {exc}", file=sys.stderr)
            return 1
        urls = parse_url_list(text)
        label = f"{len(urls)} URL(s) from {args.from_file}"
        preview = urls[:5]
    else:
        label = "1 URL"
        preview = [args.url] if args.url else []
    print(f"Would download {label} to {output_dir}")
    print(f"  format: {options.file_format}  quality: {options.quality}")
    if options.subtitles:
        print(f"  subtitles: {options.subtitle_lang}")
    if options.proxy:
        print(f"  proxy: {options.proxy}")
    for url in preview:
        print(f"  - {url}")
    return 0


def _queue_run(store: LibraryStore, args: argparse.Namespace, config: AppConfig) -> int:
    """Download everything saved in the queue, then empty it."""
    from youmudow.services.queue_store import video_from_dict

    videos: list[Video] = []
    for payload in store.queue_payloads():
        try:
            video = video_from_dict(json.loads(payload))
        except (ValueError, TypeError):
            continue
        if video is not None:
            videos.append(video)
    if not videos:
        print("The queue is empty.")
        return 0

    output_dir = getattr(args, "output", None) or config.output_path
    output_dir.mkdir(parents=True, exist_ok=True)
    service = DownloadService()
    if getattr(args, "concurrent", None):
        service.set_max_concurrent(args.concurrent)
    service.set_log_callback(_log_printer(args))

    def on_progress(percent: float, speed: str) -> None:
        if getattr(args, "quiet", False):
            return
        suffix = f" at {speed}" if speed and speed != "Calculating..." else ""
        print(f"\r[download] {percent:5.1f}%{suffix}", end="", flush=True)

    failures = 0
    for index, video in enumerate(videos, start=1):
        print(f"[{index}/{len(videos)}] {video.title}")
        try:
            result = service.download_now(video, output_dir, progress_callback=on_progress)
        except KeyboardInterrupt:
            print()
            print("Cancelled", file=sys.stderr)
            return 130
        if result.status != DownloadStatus.DONE:
            failures += 1
        else:
            _record_download(store, result)
    store.replace_queue([])
    _maybe_power_off(args, failures)
    return 0 if failures == 0 else 1


_COMPLETION_TARGETS = (
    "download search serve doctor history queue library settings completion update"
)


def _cmd_completion(args: argparse.Namespace, config: AppConfig) -> int:
    if args.shell == "bash":
        print(
            "_youmudow_cli() {\n"
            f'  COMPREPLY=( $(compgen -W "{_COMPLETION_TARGETS}" -- "${{COMP_WORDS[1]}}") )\n'
            "}\n"
            "complete -F _youmudow_cli youmudow-cli"
        )
    elif args.shell == "zsh":
        print(
            "#compdef youmudow-cli\n"
            "_youmudow_cli() {\n"
            f"  _values 'command' {_COMPLETION_TARGETS}\n"
            "}\n"
            "compdef _youmudow_cli youmudow-cli"
        )
    else:
        print(f'complete -c youmudow-cli -f -a "{_COMPLETION_TARGETS}"')
    return 0


def _cmd_update(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.services.app_update_service import check_for_update

    release = check_for_update(__version__)
    if release is None:
        print(f"YouMuDow {__version__} is up to date.")
        return 0
    print(f"Update available: {release.version} (you have {__version__})")
    print(release.url)
    return 0


def _cmd_library_remove(args: argparse.Namespace, config: AppConfig) -> int:
    if not args.target and not args.remove_missing:
        print("Pass a URL or --missing", file=sys.stderr)
        return 2
    store = _open_cli_store()
    if store is None:
        print("The library is not available", file=sys.stderr)
        return 1
    removed = 0
    try:
        if args.remove_missing:
            for entry in store.missing_downloads():
                store.remove_history(entry)
                removed += 1
        else:
            for entry in store.history():
                if entry.url == args.target:
                    store.remove_history(entry)
                    removed += 1
    finally:
        store.close()
    if removed == 0 and not args.remove_missing:
        print(f"{args.target} is not in the library.", file=sys.stderr)
        return 1
    print(f"Removed {removed} entr{'y' if removed == 1 else 'ies'}.")
    return 0


def _cmd_settings(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.app.settings import DEFAULT_SETTINGS, coerce_setting

    command = getattr(args, "settings_command", None)
    read_key = args.read_key
    assignments = list(args.assignments)
    if command == "get":
        if not args.key:
            print("settings get needs a key", file=sys.stderr)
            return 2
        read_key = args.key
    elif command == "set":
        if not args.key or args.value is None:
            print("settings set needs a key and a value", file=sys.stderr)
            return 2
        assignments.append(f"{args.key}={args.value}")
    elif command == "unset":
        if not args.key:
            print("settings unset needs a key", file=sys.stderr)
            return 2
        if args.key not in DEFAULT_SETTINGS:
            print(f"unknown setting: {args.key}", file=sys.stderr)
            return 1
        defaults: dict[str, Any] = dict(DEFAULT_SETTINGS)
        config.set(args.key, defaults[args.key])
        config.save()
        if args.as_json:
            print(json.dumps(config.snapshot(), indent=2, default=str))
        else:
            print(f"{args.key} = {config.get(args.key)}")
        return 0
    elif command == "reset":
        for key, value in DEFAULT_SETTINGS.items():
            config.set(key, value)
        config.save()
        if args.as_json:
            print(json.dumps(config.snapshot(), indent=2, default=str))
        else:
            print("All settings reset to their defaults.")
        return 0

    changed = False
    for assignment in assignments:
        key, _, value = assignment.partition("=")
        key = key.strip()
        if key not in DEFAULT_SETTINGS:
            print(f"unknown setting: {key}", file=sys.stderr)
            return 1
        config.set(key, coerce_setting(key, value.strip()))
        changed = True
    if changed:
        config.save()

    if read_key:
        if read_key not in DEFAULT_SETTINGS:
            print(f"unknown setting: {read_key}", file=sys.stderr)
            return 1
        print(config.get(read_key))
        return 0
    if args.as_json or changed:
        print(json.dumps(config.snapshot(), indent=2, default=str))
        return 0
    for key in DEFAULT_SETTINGS:
        print(f"{key} = {config.get(key)}")
    return 0


def _queue_add(store: LibraryStore, args: argparse.Namespace) -> int:
    from youmudow.services.queue_store import video_to_dict

    payloads: list[str] = []
    known: set[str] = set()
    for payload in store.queue_payloads():
        try:
            known.add(str(json.loads(payload).get("url", "")))
        except (ValueError, TypeError):
            # A corrupt entry must not stop the queue from growing (or crash
            # when the rewritten queue is stored: replace_queue re-parses it).
            continue
        payloads.append(payload)

    queued = 0
    rejected: list[str] = []
    for url in args.urls:
        if not is_supported_url(url):
            rejected.append(url)
            continue
        if url in known:
            continue
        payloads.append(json.dumps(video_to_dict(Video(title=url, url=url))))
        known.add(url)
        queued += 1
    store.replace_queue(payloads)
    already_queued = len(args.urls) - queued - len(rejected)
    if getattr(args, "as_json", False):
        print(
            json.dumps({"queued": queued, "rejected": rejected, "already_queued": already_queued})
        )
    else:
        print(f"Queued {queued} URL(s), rejected {len(rejected)}, already queued {already_queued}.")
        for url in rejected:
            print(f"Not a supported URL: {url}", file=sys.stderr)
    return 1 if queued == 0 and rejected else 0


def _queue_remove(store: LibraryStore, args: argparse.Namespace) -> int:
    payloads: list[str] = []
    removed = 0
    present: set[str] = set()
    for payload in store.queue_payloads():
        try:
            url = str(json.loads(payload).get("url", ""))
        except (ValueError, TypeError):
            # Same policy as `queue add`: a corrupt row must not block the rewrite.
            continue
        if url in args.urls:
            present.add(url)
            removed += 1
            continue
        payloads.append(payload)
    store.replace_queue(payloads)
    missing = [url for url in args.urls if url not in present]
    if getattr(args, "as_json", False):
        print(json.dumps({"removed": removed, "missing": missing}))
    else:
        print(f"Removed {removed} URL(s) from the queue.")
        for url in missing:
            print(f"Not in the queue: {url}", file=sys.stderr)
    return 0 if removed else 1


def _queue_export(store: LibraryStore, args: argparse.Namespace) -> int:
    """Dump the saved queue as JSON (default) or CSV."""
    entries: list[dict[str, Any]] = []
    for payload in store.queue_payloads():
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        entries.append(
            {
                "title": data.get("title", ""),
                "url": data.get("url", ""),
                "uploader": data.get("uploader", ""),
                "duration": data.get("duration", 0),
            }
        )
    csv_path = getattr(args, "csv_path", None)
    if csv_path is not None:
        import csv

        with open(csv_path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["title", "url", "uploader", "duration"])
            for entry in entries:
                writer.writerow(
                    [entry["title"], entry["url"], entry["uploader"], entry["duration"]]
                )
        print(f"Wrote {len(entries)} queue entry(s) to {csv_path}.")
        return 0
    print(json.dumps(entries, indent=2))
    return 0


def _cmd_queue(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.services.queue_store import video_from_dict

    store = _open_cli_store()
    if store is None:
        print("The download queue is not available", file=sys.stderr)
        return 1
    try:
        if args.queue_command == "add":
            return _queue_add(store, args)
        if args.queue_command == "rm":
            return _queue_remove(store, args)
        if args.queue_command == "export":
            return _queue_export(store, args)
        if args.queue_command == "run":
            return _queue_run(store, args, config)
        if args.clear:
            store.replace_queue([])
            if not args.as_json:
                print("Queue cleared.")
            return 0
        videos = []
        for payload in store.queue_payloads():
            try:
                video = video_from_dict(json.loads(payload))
            except (ValueError, TypeError):
                continue
            if video is not None:
                videos.append(video)
    finally:
        store.close()

    if args.as_json:
        payload = [{"title": video.title, "url": video.url} for video in videos]
        print(json.dumps({"queue": payload}))
        return 0
    if not videos:
        print("The queue is empty.")
        return 0
    for index, video in enumerate(videos, start=1):
        print(f"{index:2}. {video.title}")
        print(f"    {video.url}")
    return 0


def _cmd_serve(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.server import serve

    return serve(
        host=args.host,
        port=args.port,
        token=args.token,
        output=args.output,
        config=config,
    )


def _cmd_doctor(args: argparse.Namespace, config: AppConfig) -> int:
    from youmudow.services.doctor import format_report, run_checks

    results = run_checks(output=config.output_path)
    print(format_report(results))
    destination = getattr(args, "output", None)
    if destination is not None:
        from youmudow.app.diagnostics import export_diagnostics

        snapshot = config.snapshot() if hasattr(config, "snapshot") else None
        written = export_diagnostics(destination, config=snapshot)
        print(f"Diagnostics written to {written}")
    return 0 if all(result.ok for result in results) else 1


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


if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(main())
