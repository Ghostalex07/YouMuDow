"""Download service: worker pool, dispatch loop and lifecycle management."""

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from youmudow.adapters.ytdlp_adapter import ProgressCallback, YtdlpAdapter
from youmudow.adapters.ytdlp_process import shutdown_downloads
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import Video

# Re-exported so historical imports from this module keep working; the
# implementations live in the focused modules below.
from youmudow.services.download_events import (
    DownloadEvent,
    DownloadEventType,
    DownloadProgress,
)
from youmudow.services.download_queue import (
    DownloadQueue,
    find_entry_index,
    find_video_index,
    is_same_video,
)
from youmudow.services.download_worker import DownloadWorker, _format_speed
from youmudow.services.queue_store import load_queue, save_queue, video_from_dict, video_to_dict

__all__ = [
    "DownloadEvent",
    "DownloadEventType",
    "DownloadProgress",
    "DownloadQueue",
    "DownloadService",
    "DownloadWorker",
    "_format_speed",
    "find_entry_index",
    "find_video_index",
    "is_same_video",
]

logger = logging.getLogger(__name__)


class DownloadService:
    """Service for downloading videos with queue and progress tracking.

    Supports multiple concurrent downloads and detailed progress events, fully
    decoupled from the UI layer. Lifecycle is event-based: the service is
    *running* while ``_run_event`` is set; ``start()`` is idempotent and
    ``stop()`` is safe to call repeatedly and from any thread.
    """

    def __init__(
        self,
        adapter: YtdlpAdapter | None = None,
        default_output_path: Path | None = None,
        max_concurrent: int = 1,
        max_retries: int = 0,
        queue_file: Path | None = None,
        library_store: Any | None = None,
    ) -> None:
        self._adapter = adapter or YtdlpAdapter()
        self._library_store = library_store
        self._max_retries = max(0, max_retries)
        self._log_callback = None
        self._sync_adapter_retries()
        self._persist_dirty = False
        self._persist_event = threading.Event()
        self._persist_thread: threading.Thread | None = None
        self._queue_file = queue_file
        self._queue = DownloadQueue()
        self._output_path = default_output_path or Path.home() / "Downloads"
        self._max_concurrent = max_concurrent
        self._workers: list[DownloadWorker] = []
        self._run_event = threading.Event()
        self._event_callbacks: list[Callable[[DownloadEvent], None]] = []
        self._lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._callbacks_lock = threading.Lock()
        # Held while event callbacks run, so stop() can wait for the one in
        # flight and then refuse any later one. Re-entrant because a callback
        # may itself call back into the service.
        self._events_lock = threading.Lock()
        self._events_idle = threading.Condition(self._events_lock)
        self._events_in_flight: dict[int, int] = {}
        self._accept_events = True
        self._active_downloads: dict[int, Video] = {}
        self._queue_event = threading.Event()
        self._paused = threading.Event()
        self._persist_lock = threading.Lock()
        # Serializes whole flushes (snapshot + write) so a slow write cannot
        # finish after a newer one and put an older queue back on disk.
        self._flush_lock = threading.Lock()
        self._queue_thread: threading.Thread | None = None

    @property
    def queue_size(self) -> int:
        return self._queue.size()

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active_downloads)

    @property
    def is_running(self) -> bool:
        return self._run_event.is_set()

    @property
    def max_concurrent(self) -> int:
        with self._lock:
            return self._max_concurrent

    @property
    def is_paused(self) -> bool:
        return self._paused.is_set()

    def pause(self) -> None:
        """Hold the dispatcher: running downloads finish, no new one starts."""
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()
        self._queue_event.set()

    def move_in_queue(self, video: Video, new_index: int) -> bool:
        """Reorder a pending entry. Returns whether it moved."""
        moved = self._queue.move_entry(video, new_index)
        if moved:
            self._persist_queue()
            self._queue_event.set()
        return moved

    def set_max_concurrent(self, value: int) -> None:
        with self._lock:
            self._max_concurrent = max(1, value)

    @property
    def max_retries(self) -> int:
        return self._max_retries

    def set_max_retries(self, value: int) -> None:
        self._max_retries = max(0, min(5, value))
        self._sync_adapter_retries()

    def _sync_adapter_retries(self) -> None:
        """Let the adapter know whether the service owns the retry backoff.

        yt-dlp retries ten times on its own; stacking our retries on top of
        those multiplies both the attempts and the wait. When the service
        retries, yt-dlp is told not to.
        """
        if hasattr(self._adapter, "set_retry_override"):
            self._adapter.set_retry_override(0 if self._max_retries else None)

    def set_log_callback(self, callback) -> None:
        self._log_callback = callback
        if hasattr(self._adapter, "set_log_callback"):
            self._adapter.set_log_callback(callback)

    def set_output_path(self, path: Path) -> None:
        with self._lock:
            self._output_path = path

    def get_output_path(self) -> Path:
        with self._lock:
            return self._output_path

    def on_event(self, callback: Callable[[DownloadEvent], None]) -> None:
        with self._callbacks_lock:
            self._event_callbacks.append(callback)

    def on_progress(self, callback: Callable[[DownloadProgress], None]) -> None:
        def wrapper(event: DownloadEvent) -> None:
            if event.type == DownloadEventType.PROGRESS and event.progress:
                callback(event.progress)

        with self._callbacks_lock:
            self._event_callbacks.append(wrapper)

    def on_complete(self, callback: Callable[[Video], None]) -> None:
        self._on_terminal(DownloadEventType.COMPLETED, callback)

    def on_error(self, callback: Callable[[Video], None]) -> None:
        self._on_terminal(DownloadEventType.ERROR, callback)

    def on_cancelled(self, callback: Callable[[Video], None]) -> None:
        """Register a callback invoked when a worker confirms a cancellation."""
        self._on_terminal(DownloadEventType.CANCELLED, callback)

    def _on_terminal(self, event_type: DownloadEventType, emit: Callable[[Video], None]) -> None:
        """Register a callback receiving the video of one terminal event type."""

        def wrapper(event: DownloadEvent) -> None:
            if event.type == event_type:
                emit(event.video)

        with self._callbacks_lock:
            self._event_callbacks.append(wrapper)

    def clear_queue(self) -> None:
        self._queue.clear()
        self._persist_queue()
        self._queue_event.set()

    def _persist_queue(self) -> None:
        """Mark the queue dirty and let the writer thread save it.

        Writing from the caller would put a file write on the Tk thread for
        every enqueue, so a playlist of fifty shows fifty writes; the thread
        coalesces them into one.
        """
        if self._queue_file is None and self._library_store is None:
            return
        with self._persist_lock:
            self._persist_dirty = True
            start_writer = self._persist_thread is None or not self._persist_thread.is_alive()
        if start_writer:
            self._persist_thread = threading.Thread(
                target=self._persist_loop, name="queue-writer", daemon=True
            )
            self._persist_thread.start()
        self._persist_event.set()

    def _persist_loop(self) -> None:
        while True:
            if not self._persist_event.wait(timeout=0.5):
                return  # nothing to do for half a second: the thread retires
            self._persist_event.clear()
            self._flush_queue()

    def _flush_queue(self) -> None:
        with self._flush_lock:
            with self._persist_lock:
                if not self._persist_dirty:
                    return
                if self._queue_file is None and self._library_store is None:
                    return
                # Snapshot under the lock: the dispatcher can drop entries while
                # the file is being written. The flush lock is held until the
                # write completes so two writers cannot overtake each other.
                videos = list(self._queue.peek())
                self._persist_dirty = False
            try:
                if self._library_store is not None:
                    self._library_store.replace_queue(
                        [json.dumps(video_to_dict(video)) for video in videos]
                    )
                elif self._queue_file is not None:
                    save_queue(self._queue_file, videos)
            except (OSError, sqlite3.Error) as exc:
                logger.debug("Could not persist the queue: %s", exc)

    def flush_queue(self) -> None:
        """Write a pending queue change now, from the calling thread."""
        self._flush_queue()

    def active_videos(self) -> list[Video]:
        """Snapshot of the videos a worker is processing right now."""
        with self._lock:
            return list(self._active_downloads.values())

    def queued_videos(self) -> list[Video]:
        """A snapshot of the pending queue, oldest first."""
        return self._queue.peek()

    def restore_queue(self) -> int:
        """Re-add the videos left in the queue file by the previous session."""
        if self._library_store is not None:
            videos = []
            for payload in self._library_store.queue_payloads():
                parsed = video_from_dict(json.loads(payload))
                if parsed is not None:
                    videos.append(parsed)
        elif self._queue_file is not None:
            videos = load_queue(self._queue_file)
        else:
            return 0
        with self._lock:
            added = self._queue.add_many_if_new(videos, self._active_downloads.values())
        restored = len(added)
        if restored:
            logger.info("Restored %s queued download(s)", restored)
            self._persist_queue()
        # With nothing restored the file is left alone on purpose: it may be a
        # corrupt queue kept for inspection, and rewriting it would erase it.
        return restored

    def add_to_queue(self, video: Video) -> None:
        # Check and append under one lock: a duplicate would download twice and
        # emit two terminal events for one URL. A finished download is no longer
        # "known", so it may be queued again.
        with self._lock:
            added = self._queue.add_if_new(video, self._active_downloads.values())
        if not added:
            logger.debug("Ignoring duplicate queue entry for %s", video.url)
            return
        self._persist_queue()
        self._queue_event.set()
        self._emit_event(DownloadEvent(type=DownloadEventType.QUEUED, video=video))

    def add_multiple(self, videos: list[Video]) -> None:
        """Queue many videos at once: one lock, one pass, one persist."""
        with self._lock:
            added = self._queue.add_many_if_new(videos, self._active_downloads.values())
        if not added:
            return
        self._persist_queue()
        self._queue_event.set()
        for video in added:
            self._emit_event(DownloadEvent(type=DownloadEventType.QUEUED, video=video))

    def _is_known(self, video: Video) -> bool:
        """True when a video with the same URL is queued or active."""
        with self._lock:
            return self._queue.is_known(self._active_downloads.values(), video)

    def start(self) -> None:
        """Start the dispatch loop and spawn workers. Idempotent.

        Serialized with ``stop()`` through ``_lifecycle_lock``, so a racing
        ``start()`` either wins completely or is shut down by ``stop()``.
        """
        with self._lifecycle_lock:
            if self._run_event.is_set():
                # Already running (or a caller raced with us).
                return
            previous_thread = self._queue_thread
            if previous_thread is not None and previous_thread.is_alive():
                # Only after an abnormal stop(); avoid two queue threads.
                previous_thread.join(timeout=1.0)
            with self._events_lock:
                self._accept_events = True
            self._run_event.set()
            self._workers.clear()
            with self._lock:
                max_concurrent = self._max_concurrent
            for i in range(max_concurrent):
                worker = DownloadWorker(
                    worker_id=i,
                    adapter=self._adapter,
                    output_path_getter=self.get_output_path,
                    progress_callback=self._handle_worker_event,
                    max_retries=self._max_retries,
                    log_callback=self._log_callback,
                )
                self._workers.append(worker)
                worker.start()

            self._queue_thread = threading.Thread(target=self._process_queue, daemon=True)
            self._queue_thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the service and wait for workers and subprocesses to finish.

        Workers are signalled to cancel and stop and joined for up to
        ``timeout`` seconds each; one that refuses to terminate is logged. No
        further download events are broadcast once stopped. Serialized with
        ``start()`` through ``_lifecycle_lock``, so a concurrent ``start()``
        cannot leave workers half-stopped or leak threads.
        """
        with self._lifecycle_lock:
            if not self._run_event.is_set() and not self._workers:
                return

            self._run_event.clear()
            self._paused.clear()
            workers = list(self._workers)

            for worker in workers:
                worker.cancel()
                worker.stop()
            # One deadline for the whole pool: waiting ``timeout`` per worker
            # would make a close with three stuck workers take 15 s.
            deadline = time.monotonic() + timeout
            for worker in workers:
                if worker is threading.current_thread():
                    # A callback may call stop() from the worker's own thread.
                    continue
                worker.join(timeout=max(0.0, deadline - time.monotonic()))
                if worker.is_alive():
                    logger.error(
                        "Worker %s did not terminate within %.1fs; its subprocess "
                        "may have ignored the terminate/cancel request.",
                        worker.worker_id,
                        timeout,
                    )

            survivors = [
                worker
                for worker in workers
                if worker is not threading.current_thread() and worker.is_alive()
            ]
            if survivors:
                # Tracked download processes may be what keeps the workers
                # blocked: kill them, then give the workers a short grace
                # period to unwind before the store is closed.
                shutdown_downloads()
                grace = time.monotonic() + min(timeout, 1.0)
                for worker in survivors:
                    worker.join(timeout=max(0.0, grace - time.monotonic()))

            # A racing start() may have spawned a fresh worker set while we were
            # joining; that set becomes the live one. Otherwise any leftover
            # workers are shut down so none can be orphaned.
            if self._workers and not self._run_event.is_set():
                stray = [w for w in self._workers if w not in workers]
                self._workers.clear()
                for worker in stray:
                    worker.stop()
                for worker in stray:
                    if worker is not threading.current_thread():
                        worker.join(timeout=min(timeout, 1.0))
            else:
                self._workers = [w for w in self._workers if w not in workers]

        with self._lock:
            still_active = list(self._active_downloads.values())
            self._active_downloads.clear()

        requeue: list[Video] = []
        for video in still_active:
            if video.status is DownloadStatus.DONE:
                # Finished just as we stopped: still record it, don't lose it.
                self._emit_event(DownloadEvent(type=DownloadEventType.COMPLETED, video=video))
                continue
            if video.status is DownloadStatus.ERROR:
                # Already failed terminally: retrying it forever is not wanted.
                continue
            # DOWNLOADING / QUEUED / CANCELLED: interrupted by shutdown or a
            # cancel that raced the shutdown, so keep it for the next session.
            video.status = DownloadStatus.CANCELLED
            video.error_message = "Cancelled by shutdown"
            requeue.append(video)

        persisted = False
        for video in requeue:
            if self._queue.has_url(video.url):
                continue
            video.status = DownloadStatus.READY
            video.error_message = ""
            self._queue.add(video)
            persisted = True
        if persisted:
            self._persist_queue()

        self.flush_queue()

        # Wake the dispatcher so it observes the stop at once.
        self._queue_event.set()

        queue_thread = self._queue_thread
        if queue_thread is not None and queue_thread is not threading.current_thread():
            queue_thread.join(timeout=max(0.5, min(timeout, 1.0)))
            if queue_thread.is_alive():
                logger.error(
                    "Queue thread still alive after stop(); it will exit after its "
                    "current wait cycle and cannot dispatch further downloads."
                )
        self._queue_thread = None

        persist_thread = self._persist_thread
        if persist_thread is not None and persist_thread is not threading.current_thread():
            persist_thread.join(timeout=1.0)
        self._persist_thread = None

        # No callback may run after stop() returns: the window and SQLite are
        # closed right after it, and a straggling worker must not touch them.
        self._seal_events()

    def cancel_video(self, video: Video) -> bool:
        """Cancel a video.

        Removes it from the pending queue if present, marking it CANCELLED and
        emitting one ``CANCELLED`` event. If a worker is processing it, the
        worker is signalled and removal happens on its terminal event.

        Returns True if the video was cancelled synchronously (still queued);
        False if the worker will confirm cancellation via an event.
        """
        removed = self._queue.remove(video)
        with self._lock:
            for worker in self._workers:
                if is_same_video(worker.current_video, video):
                    worker.cancel()
                    return False
        if removed is not None:
            self._persist_queue()
            removed.status = DownloadStatus.CANCELLED
            removed.error_message = "Cancelled by user"
            self._emit_event(DownloadEvent(type=DownloadEventType.CANCELLED, video=removed))
            return True
        return False

    def _process_queue(self) -> None:
        while self._run_event.is_set():
            if self._paused.is_set() and self._run_event.is_set():
                self._queue_event.wait(timeout=0.1)
                self._queue_event.clear()
                continue
            if self._queue.is_empty():
                # Woken by add_to_queue/clear_queue/stop; the timeout is a net.
                self._queue_event.wait(timeout=0.1)
                self._queue_event.clear()
                continue

            with self._lock:
                idle_workers = [w for w in self._workers if not w.is_busy]
            if not idle_workers:
                # Woken when a worker finishes; the timeout is only a net.
                self._queue_event.wait(timeout=0.05)
                self._queue_event.clear()
                continue

            with self._lock:
                if not self._run_event.is_set():
                    break
                if len(self._active_downloads) >= self._max_concurrent:
                    self._queue_event.wait(timeout=0.05)
                    self._queue_event.clear()
                    continue
                worker = idle_workers[0]
                if worker not in self._workers:
                    continue
                video = self._queue.get()
                if video is None:
                    continue
                if not worker.submit(video):
                    self._queue.put_front(video)
                    continue
                self._persist_queue()
                self._active_downloads[worker.worker_id] = video
            if not self._run_event.is_set():
                # stop() ran between dispatch and the broadcast below; the
                # worker was already signalled, so do not announce a stale start.
                continue
            self._emit_event(DownloadEvent(type=DownloadEventType.STARTED, video=video))

    def _handle_worker_event(self, event: DownloadEvent) -> None:
        if not self._run_event.is_set():
            # Service stopped: no event from a lingering worker may reach
            # callbacks or mutate state again.
            logger.debug(
                "Ignoring %s event for %s: service stopped",
                event.type.value,
                event.video.url,
            )
            return

        if event.type == DownloadEventType.PROGRESS:
            self._emit_event(event)
            return

        with self._lock:
            found = False
            for wid, vid in list(self._active_downloads.items()):
                if vid is event.video:
                    del self._active_downloads[wid]
                    found = True
                    break

        if not found:
            # Terminal event for a video that is no longer active: a duplicate
            # broadcast or a leftover from an earlier run. Broadcasting it could
            # corrupt state (e.g. a COMPLETED for a retry of the same URL), so
            # identity matching is used and the event is dropped.
            logger.debug(
                "Ignoring %s event for %s: video is not active",
                event.type.value,
                event.video.url,
            )
            return

        # The emitting worker is free for the next dispatch: wake the queue
        # thread immediately instead of letting it poll.
        self._queue_event.set()

        if event.type == DownloadEventType.ERROR:
            self._emit_event(self._error_event(event.video))
        elif event.type in (DownloadEventType.COMPLETED, DownloadEventType.CANCELLED):
            self._emit_event(event)

    @staticmethod
    def _error_event(video: Video) -> DownloadEvent:
        """Build the canonical error event for a failed video."""
        message = video.error_message or "Download failed"
        return DownloadEvent(type=DownloadEventType.ERROR, video=video, error=message)

    def _seal_events(self, timeout: float = 2.0) -> None:
        """Stop delivering events and wait for callbacks already running.

        A callback may itself call ``stop()`` (a menu action that stops the
        queue), so callbacks running on the caller's thread are not waited
        for: that would deadlock against the join that stop() just did. A
        genuinely stuck callback is bounded by ``timeout`` so closing can
        never hang forever.
        """
        me = threading.get_ident()
        deadline = time.monotonic() + timeout
        with self._events_idle:
            self._accept_events = False
            while any(tid != me for tid in self._events_in_flight):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.error("Event callbacks still running at shutdown; closing anyway")
                    return
                self._events_idle.wait(timeout=remaining)

    def _emit_event(self, event: DownloadEvent) -> None:
        with self._events_lock:
            if not self._accept_events:
                logger.debug(
                    "Ignoring %s event for %s: the service is stopping",
                    event.type.value,
                    event.video.url,
                )
                return
            thread_id = threading.get_ident()
            self._events_in_flight[thread_id] = self._events_in_flight.get(thread_id, 0) + 1
            with self._callbacks_lock:
                callbacks = list(self._event_callbacks)
        try:
            # Callbacks run without the registry lock: a worker finishing while
            # another thread stops the service must not block on it.
            for callback in callbacks:
                try:
                    callback(event)
                except Exception:
                    logger.exception("Event callback failed for %s", event.type.value)
        finally:
            with self._events_idle:
                depth = self._events_in_flight.get(thread_id, 1) - 1
                if depth > 0:
                    self._events_in_flight[thread_id] = depth
                else:
                    self._events_in_flight.pop(thread_id, None)
                if not self._events_in_flight:
                    self._events_idle.notify_all()

    def download_now(
        self,
        video: Video,
        path: Path | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> Video:
        output_path = path or self._output_path
        try:
            result_video = self._adapter.download(video, output_path, progress_callback)
        except Exception as e:
            video.status = DownloadStatus.ERROR
            video.error_message = str(e)
            logger.exception("download_now failed for %s", video.url)
            result_video = video

        if result_video.status == DownloadStatus.DONE:
            self._emit_event(DownloadEvent(type=DownloadEventType.COMPLETED, video=result_video))
        else:
            self._emit_event(self._error_event(result_video))

        return result_video
