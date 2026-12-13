"""Application controller for YouMuDow.

Coordinates between UI layer and services layer.
Handles user actions and state management.
"""

import logging
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from youmudow.adapters.ytdlp_process import shutdown_all
from youmudow.app.events import emit_log
from youmudow.app.state import AppState, StateManager
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.formats import estimate_size
from youmudow.domain.models import HistoryEntry, Video
from youmudow.domain.validators import is_valid_youtube_url, sanitize_filename
from youmudow.services.download_service import (
    DownloadEventType,
    DownloadProgress,
    DownloadService,
)
from youmudow.services.folder_scan import ScannedFile, find_orphans, media_files
from youmudow.services.history_service import HistoryService
from youmudow.services.library_store import LibraryStats
from youmudow.services.search_service import SearchService
from youmudow.services.thumbnail_service import ThumbnailService

logger = logging.getLogger(__name__)


class DownloadCompleteCallback(Protocol):
    """Callback for download completion."""

    def __call__(self, video: Video) -> None: ...


class SearchCompleteCallback(Protocol):
    """Callback for search completion."""

    def __call__(self, results: list[Video]) -> None: ...


class FormatsReadyCallback(Protocol):
    """Callback for a finished format lookup: the video and its estimated size."""

    def __call__(self, video: Video, size_bytes: int | None) -> None: ...


class AppController:
    """Main application controller.

    Acts as intermediary between UI and services.
    Does not contain yt-dlp logic directly.
    """

    def __init__(
        self,
        search_service: SearchService | None = None,
        download_service: DownloadService | None = None,
        thumbnail_service: ThumbnailService | None = None,
        state_manager: StateManager | None = None,
        history_service: HistoryService | None = None,
        config: Any | None = None,
        queue_file: Path | None = None,
        library_store: Any | None = None,
    ) -> None:
        self._config = config
        self._queue_file = queue_file
        self._library_store = library_store
        self._search_service = search_service or SearchService()
        concurrent = self._config.get("concurrent_downloads", 1) if self._config else 1
        retries = 2
        if self._config is not None:
            try:
                retries = max(0, min(5, int(self._config.get("max_retries", 2))))
            except (TypeError, ValueError):
                logger.warning("Ignoring invalid max_retries in config, using 2")
        self._download_service = download_service or DownloadService(
            max_concurrent=concurrent,
            max_retries=retries,
            queue_file=queue_file,
            library_store=library_store,
        )
        self._thumbnail_service = thumbnail_service or ThumbnailService()
        self._state_manager = state_manager or StateManager()
        self._history = history_service or HistoryService(store=library_store)

        self._shutdown_armed = False
        self._failures_at_arm = 0
        self._search_thread: threading.Thread | None = None
        self._url_search_thread: threading.Thread | None = None
        self._search_epoch = 0
        self._search_epoch_lock = threading.Lock()
        self._search_cancel: threading.Event | None = None
        self._download_complete_callback: DownloadCompleteCallback | None = None
        self._search_complete_callback: SearchCompleteCallback | None = None
        self._formats_ready_callback: FormatsReadyCallback | None = None
        self._debug_mode = False

        self._setup_download_callbacks()
        self._setup_log_callback()

    @property
    def state(self) -> StateManager:
        return self._state_manager

    @property
    def history(self) -> HistoryService:
        return self._history

    def set_output_path(self, path: Path) -> None:
        self._download_service.set_output_path(path)

    def get_output_path(self) -> Path:
        return self._download_service.get_output_path()

    def set_max_concurrent(self, value: int) -> None:
        """Change how many downloads may run at once."""
        self._download_service.set_max_concurrent(value)

    def on_download_complete(self, callback: DownloadCompleteCallback) -> None:
        self._download_complete_callback = callback

    def on_search_complete(self, callback: SearchCompleteCallback) -> None:
        self._search_complete_callback = callback

    def on_formats_ready(self, callback: FormatsReadyCallback) -> None:
        self._formats_ready_callback = callback

    def load_formats(self, video: Video) -> None:
        """Look up the video's formats and report an estimated size in the background."""
        threading.Thread(target=self._load_formats_worker, args=(video,), daemon=True).start()

    def _load_formats_worker(self, video: Video) -> None:
        size: int | None = None
        try:
            formats = self._search_service.get_formats(video.url, video)
            size = estimate_size(formats, video.options, video.duration)
        except Exception:
            logger.exception("Format lookup failed for %s", video.url)

        callback = self._formats_ready_callback
        if callback is not None:
            try:
                callback(video, size)
            except Exception:
                logger.exception("Formats callback failed for %s", video.url)

    def search(self, query: str) -> None:
        if not query or not query.strip():
            return

        with self._search_epoch_lock:
            self._search_epoch += 1
            epoch = self._search_epoch

        self._state_manager.set_state(AppState.SEARCHING)
        self._state_manager.clear_search_results()

        self._search_thread = threading.Thread(
            target=self._perform_search,
            args=(query, epoch),
            daemon=True,
        )
        self._search_thread.start()

    def _perform_search(self, query: str, epoch: int) -> None:
        try:
            results = self._search_service.search(query)

            with self._search_epoch_lock:
                if epoch != self._search_epoch:
                    self._state_manager.set_state(AppState.IDLE)
                    return

            for video in results:
                self._apply_thumbnail(video)

            with self._search_epoch_lock:
                if epoch != self._search_epoch:
                    self._state_manager.set_state(AppState.IDLE)
                    return

            self._state_manager.set_search_results(results)
            self._state_manager.set_state(AppState.IDLE)

            if self._search_complete_callback:
                self._search_complete_callback(results)

        except Exception as e:
            with self._search_epoch_lock:
                if epoch != self._search_epoch:
                    self._state_manager.set_state(AppState.IDLE)
                    return
            self._state_manager.set_error(f"Search failed: {e}")
            logger.exception("Search failed for query %r", query)

    def search_url(self, url: str) -> None:
        if not url:
            return

        with self._search_epoch_lock:
            self._search_epoch += 1
            epoch = self._search_epoch
        self._state_manager.set_state(AppState.SEARCHING)

        self._url_search_thread = threading.Thread(
            target=self._perform_search_url,
            args=(url, epoch),
            daemon=True,
        )
        self._url_search_thread.start()

    def _perform_search_url(self, url: str, epoch: int) -> None:
        try:
            with self._search_epoch_lock:
                if epoch != self._search_epoch:
                    self._state_manager.set_state(AppState.IDLE)
                    return

            video = self._search_service.get_metadata(url)

            with self._search_epoch_lock:
                if epoch != self._search_epoch:
                    self._state_manager.set_state(AppState.IDLE)
                    return

            if video:
                self._apply_thumbnail(video)
            self._state_manager.set_state(AppState.IDLE)
            if self._search_complete_callback:
                self._search_complete_callback([video] if video else [])
        except Exception as e:
            with self._search_epoch_lock:
                if epoch != self._search_epoch:
                    self._state_manager.set_state(AppState.IDLE)
                    return
            self._state_manager.set_error(f"Failed to fetch URL: {e}")
            self._state_manager.set_state(AppState.IDLE)
            logger.exception("URL metadata fetch failed for %s", url)

    def _apply_thumbnail(self, video: Video) -> None:
        if not video.thumbnail and is_valid_youtube_url(video.url):
            video.thumbnail = self._thumbnail_service.get_thumbnail_url(video.url)

    def cancel_search(self) -> None:
        with self._search_epoch_lock:
            self._search_epoch += 1
            event = self._search_cancel
        if event is not None:
            # A playlist fetch may be blocked inside yt-dlp: stop the process.
            event.set()
        self._state_manager.set_state(AppState.IDLE)

    def search_playlist(
        self,
        url: str,
        limit: int | None = None,
        start: int = 1,
        cancel_event: threading.Event | None = None,
    ) -> list[Video]:
        if not url:
            return []

        if limit is None:
            # The property clamps to 1..500 and coerces bad JSON values, which
            # a raw config.get() would hand straight to yt-dlp.
            limit = self._config.playlist_limit if self._config else 50

        with self._search_epoch_lock:
            event = cancel_event or threading.Event()
            self._search_cancel = event

        self._state_manager.set_state(AppState.SEARCHING)

        try:
            videos = self._search_service.get_playlist(url, limit, start, cancel_event=event)
            for video in videos:
                self._apply_thumbnail(video)
            self._state_manager.set_search_results(videos)
            self._state_manager.set_state(AppState.IDLE)
            return videos
        except Exception as e:
            self._state_manager.set_error(f"Failed to fetch playlist: {e}")
            self._state_manager.set_state(AppState.IDLE)
            logger.exception("Playlist fetch failed for %s", url)
            return []

    def enqueue(self, video: Video) -> None:
        self._state_manager.add_to_queue(video)
        if self._download_service.is_running:
            self._download_service.add_to_queue(video)

    def enqueue_multiple(self, videos: list[Video]) -> None:
        for video in videos:
            self.enqueue(video)

    def enqueue_new(self, videos: list[Video]) -> tuple[int, int]:
        """Queue only the videos the library has not downloaded yet.

        Returns ``(queued, skipped)`` so the UI can say how much was actually
        added instead of repeating a whole playlist on every run.
        """
        queued = 0
        skipped = 0
        for video in videos:
            if self._library_store is not None and self._library_store.has_url(video.url):
                skipped += 1
                continue
            before = len(self._state_manager.get_queue())
            self.enqueue(video)
            if len(self._state_manager.get_queue()) > before:
                queued += 1
            else:
                skipped += 1
        return queued, skipped

    def restore_queue(self) -> int:
        """Restore the pending downloads left by the previous session.

        The videos are added to the state manager too: the queue panel and
        ``start_downloads()`` read from there, so a restored entry would
        otherwise be invisible and unstoppable.
        """
        restored = self._download_service.restore_queue()
        for video in self._download_service.queued_videos():
            self._state_manager.add_to_queue(video)
        return restored

    def enqueue_urls(self, urls: list[str]) -> int:
        """Queue one entry per link, skipping ones already waiting."""
        existing = {video.url for video in self._state_manager.get_queue()}
        added = 0
        for url in urls:
            if url in existing:
                continue
            existing.add(url)
            self.enqueue(Video(title=url, url=url))
            added += 1
        return added

    def scan_library_folder(self) -> list[ScannedFile]:
        """Media files in the output folder that the library does not know about."""
        if self._library_store is None:
            return []
        files = media_files(self._download_service.get_output_path())
        return find_orphans(files, self._library_store.history_paths())

    def import_scanned_files(self, files: Sequence[ScannedFile]) -> int:
        """Record files found on disk so the library reflects the folder."""
        if self._library_store is None:
            return 0
        return int(self._library_store.add_scanned_files(files))

    def library_stats(self) -> LibraryStats:
        if self._library_store is None:
            return {
                "count": 0,
                "total_bytes": 0,
                "by_month": [],
                "by_format": [],
                "by_uploader": [],
            }
        stats: LibraryStats = self._library_store.stats()
        return stats

    def missing_downloads(self) -> list[HistoryEntry]:
        return self._library_store.missing_downloads() if self._library_store else []

    def requeue_missing(self) -> int:
        """Queue the history entries whose file is gone. Returns how many."""
        added = 0
        for entry in self.missing_downloads():
            self.enqueue(
                Video(
                    title=entry.title,
                    url=entry.url,
                    uploader=entry.uploader,
                    duration=entry.duration,
                    thumbnail=entry.thumbnail,
                )
            )
            added += 1
        return added

    def move_in_queue(self, video: Video, new_index: int) -> bool:
        moved = self._state_manager.move_in_queue(video, new_index)
        if moved:
            self._download_service.move_in_queue(video, new_index)
        return moved

    def pause_downloads(self) -> None:
        self._download_service.pause()

    def resume_downloads(self) -> None:
        self._download_service.resume()

    @property
    def downloads_paused(self) -> bool:
        return self._download_service.is_paused

    def search_library(self, term: str) -> list[HistoryEntry]:
        """Search the download history by title, channel or path."""
        if self._library_store is None:
            return []
        entries: list[HistoryEntry] = self._library_store.search_history(term)
        return entries

    @property
    def shutdown_armed(self) -> bool:
        return self._shutdown_armed

    def arm_shutdown(self) -> None:
        """Ask the app to power the machine off once the queue drains."""
        self._shutdown_armed = True
        self._failures_at_arm = len(self._state_manager.get_failed_downloads())

    def disarm_shutdown(self) -> None:
        self._shutdown_armed = False

    def should_auto_shutdown(self) -> bool:
        """True when the queue finished cleanly since shutdown was armed."""
        if not self._shutdown_armed:
            return False
        if self._download_service.queue_size or self._download_service.active_count:
            return False
        return len(self._state_manager.get_failed_downloads()) <= self._failures_at_arm

    def find_duplicates(self):
        """Return groups of downloads that share size and duration."""
        from youmudow.domain.duplicates import find_duplicate_groups

        if self._library_store is None:
            return []
        return find_duplicate_groups(self._library_store.history())

    def delete_duplicates(self, groups) -> tuple[int, int]:
        """Delete the extra copies of each group; returns (deleted, bytes)."""
        deleted = 0
        freed = 0
        for group in groups:
            for entry in group.extras:
                try:
                    Path(entry.output_path).unlink(missing_ok=True)
                except OSError as exc:
                    logger.warning("Could not delete %s: %s", entry.output_path, exc)
                    continue
                if self._library_store is not None:
                    self._library_store.remove_history(entry)
                deleted += 1
                freed += entry.file_size_bytes
        return deleted, freed

    def requeue_failed(self) -> int:
        """Send every failed download back to the queue, fresh and unmarked."""
        failed = self._state_manager.get_failed_downloads()
        for video in failed:
            self._state_manager.remove_from_queue(video)
            video.status = DownloadStatus.READY
            video.error_message = ""
            video.progress = 0.0
            self.enqueue(video)
        return len(failed)

    def remove_from_queue(self, video: Video) -> None:
        """Remove a video from the queue, cancelling it if actively downloading.

        For active downloads the state is updated once the worker confirms the
        cancellation (see the ``on_cancelled`` event handler).
        """
        self._state_manager.remove_from_queue(video)
        self._download_service.cancel_video(video)

    def clear_queue(self) -> None:
        self._state_manager.clear_queue()
        self._download_service.clear_queue()

    def start_downloads(self) -> None:
        queue = self._state_manager.get_queue()
        if not queue:
            return

        # The download service is the source of truth for the download
        # lifecycle (queue -> active -> terminal). StateManager is updated from
        # its events: a video moves from `queue` to `active_downloads` only when
        # the service actually dispatches it (STARTED), never eagerly.
        self._download_service.add_multiple(queue)
        self._download_service.start()

    def stop_downloads(self) -> None:
        self._download_service.stop()
        self._state_manager.stop_all()
        self._state_manager.requeue_interrupted(self._download_service.queued_videos())

    def close(self) -> None:
        """Release the library store and take down any child process left."""
        if self._library_store is not None:
            self._library_store.close()
        shutdown_all()

    def download_now(self, video: Video, path: Path | None = None) -> Video:
        self._state_manager.start_download(video)
        return self._download_service.download_now(video, path)

    def cancel_download(self, video: Video) -> None:
        """Cancel a single download (queued or active)."""
        self.remove_from_queue(video)

    def set_debug_mode(self, enabled: bool) -> None:
        from youmudow.app.state import AppMode

        self._debug_mode = enabled
        mode = AppMode.DEBUG if enabled else AppMode.NORMAL
        self._state_manager.set_mode(mode)

    def _resolve_history_path(self, video: Video, file_format: str) -> Path:
        if video.path is not None and video.path.is_file():
            return video.path
        output_dir = self._download_service.get_output_path()
        return output_dir / f"{sanitize_filename(video.title or 'unknown')}.{file_format}"

    def reset(self) -> None:
        """Reset download state while preserving the configured concurrency and
        output path across the fresh service instance."""
        self._search_thread = None
        output_path = self._download_service.get_output_path()
        self._download_service.stop()
        self._download_service = DownloadService(
            max_concurrent=self._max_concurrent(),
            max_retries=self._max_retries(),
            queue_file=self._queue_file,
            library_store=self._library_store,
        )
        self._download_service.set_output_path(output_path)
        self._setup_download_callbacks()
        self._setup_log_callback()
        self._state_manager.reset()

    def _max_retries(self) -> int:
        config = self._config
        if not config:
            return 0
        try:
            return max(0, min(5, int(config.get("max_retries", 2))))
        except (TypeError, ValueError):
            return 2

    def _max_concurrent(self) -> int:
        config = self._config
        if config:
            try:
                return max(1, int(config.get("concurrent_downloads", 1) or 1))
            except (TypeError, ValueError):
                return 1
        try:
            return max(1, int(self._download_service.max_concurrent))
        except (TypeError, ValueError):
            return 1

    def _setup_download_callbacks(self) -> None:
        def on_progress(progress: DownloadProgress) -> None:
            if progress.video:
                self._state_manager.update_progress(
                    progress.video, progress.progress, progress.speed, progress.eta
                )
            if self._debug_mode and progress.video:
                emit_log(
                    f"[download] {progress.progress:.1f}% - {progress.video.title}", level="debug"
                )

        def on_complete(video: Video) -> None:
            self._state_manager.finish_download(video)
            emit_log(f"[DONE] {video.title} - Download completed", level="success")
            from youmudow.services.notification_service import notify

            notify("YouMuDow", f"Downloaded: {video.title}")
            fmt = video.options.file_format if video.options else "mp3"
            path = self._resolve_history_path(video, fmt)
            size = 0
            try:
                if path.is_file():
                    size = path.stat().st_size
            except OSError:
                size = 0
            self._history.add(
                video=video,
                output_path=str(path),
                file_format=fmt,
                file_size_bytes=size,
            )
            if self._download_complete_callback:
                self._download_complete_callback(video)

        def on_error(video: Video) -> None:
            self._state_manager.finish_download(video)
            msg = video.error_message or "Download failed"
            emit_log(f"[ERROR] {video.title} - {msg}", level="error")
            from youmudow.services.notification_service import notify

            def retry_failed() -> None:
                self.requeue_failed()

            notify("YouMuDow", f"Failed: {video.title}", on_click=retry_failed)
            if self._download_complete_callback:
                self._download_complete_callback(video)

        def on_cancelled(video: Video) -> None:
            self._state_manager.cancel_download(video)
            emit_log(f"[CANCELLED] {video.title}", level="warning")

        def on_started(video: Video) -> None:
            self._state_manager.start_download(video)
            emit_log(f"[DOWNLOAD] Starting: {video.title}", level="info")

        self._download_service.on_progress(on_progress)
        self._download_service.on_complete(on_complete)
        self._download_service.on_event(
            lambda e: on_started(e.video) if e.type is DownloadEventType.STARTED else None
        )

        self._download_service.on_error(on_error)
        self._download_service.on_cancelled(on_cancelled)

    def _setup_log_callback(self) -> None:
        def on_log_message(message: str) -> None:
            level = "info"
            if "[ERROR]" in message or "[FATAL]" in message:
                level = "error"
            elif "[WARNING]" in message or "[RETRY]" in message:
                level = "warning"
            elif "[DONE]" in message:
                level = "success"
            elif "[download]" in message:
                level = "info"
            emit_log(message, level)

        self._search_service.set_log_callback(on_log_message)
        self._download_service.set_log_callback(on_log_message)
