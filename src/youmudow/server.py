"""Headless HTTP server that feeds the shared download queue.

The server is a thin JSON layer over :class:`DownloadService`: the same queue,
the same SQLite library and the same event contract as the desktop app, so a
download started from a phone shows up in the window and vice versa.
"""

import hmac
import json
import logging
import queue
import secrets
import socket
import threading
from collections import deque
from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import urlparse

from youmudow import __version__
from youmudow.app.config import AppConfig
from youmudow.app.diagnostics import redact_config
from youmudow.app.settings import DEFAULT_SETTINGS, coerce_setting
from youmudow.domain.duplicates import find_duplicate_groups
from youmudow.domain.models import DownloadOptions, Video
from youmudow.domain.validators import (
    SUPPORTED_FORMATS,
    SUPPORTED_QUALITIES,
    is_supported_url,
)
from youmudow.services.download_events import DownloadEvent
from youmudow.services.download_service import DownloadService
from youmudow.services.duplicate_cleanup import delete_duplicate_files
from youmudow.services.library_store import LibraryStore

MAX_BODY_BYTES = 1 << 20  # 1 MiB: the API takes URLs and settings, never files.
DRAIN_LIMIT = 8 << 20  # how much of an oversized body is read before closing
DRAIN_TIMEOUT = 2.0

logger = logging.getLogger(__name__)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_PORT = 8765


def _event_payload(event: DownloadEvent) -> dict[str, object]:
    video = getattr(event, "video", None)
    return {
        "event": getattr(event.type, "name", str(getattr(event, "type", ""))),
        "title": getattr(video, "title", ""),
        "url": getattr(video, "url", ""),
        "progress": round(float(getattr(video, "progress", 0.0) or 0.0), 1),
    }


def _video_summary(video: Video) -> dict[str, object]:
    return {
        "id": str(video.queue_id) if video.queue_id is not None else None,
        "title": video.title,
        "url": video.url,
        "status": video.status.name,
        "progress": round(float(video.progress or 0.0), 1),
    }


# A stalled client must not hold a handler thread (or a connection slot)
# forever: BaseHTTPRequestHandler applies this as the socket timeout.
CLIENT_TIMEOUT = 30.0
# Terminal events are the ones a stalled SSE client cannot afford to miss.
TERMINAL_EVENTS = frozenset({"COMPLETED", "ERROR", "CANCELLED"})
# Bounded number of simultaneous HTTP connections, so a flood cannot exhaust
# threads or file descriptors. SSE clients hold one until they disconnect.
MAX_CONNECTIONS = 64


class _Handler(BaseHTTPRequestHandler):
    server: "DownloadHTTPServer"
    timeout = CLIENT_TIMEOUT

    def log_message(self, fmt: str, *args: object) -> None:
        logger.debug("http %s - %s", self.address_string(), fmt % args)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    # ------------------------------------------------------------------
    # Plumbing
    # ------------------------------------------------------------------

    def _authorized(self) -> bool:
        token = self.server.token
        if token is None:
            return True
        supplied = self.headers.get("Authorization", "")
        return hmac.compare_digest(supplied, f"Bearer {token}")

    def _respond(self, status: HTTPStatus, payload: dict[str, object]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _drain(self, length: int) -> None:
        """Discard up to ``DRAIN_LIMIT`` bytes of an oversized body.

        The client may still be writing; closing the socket now would surface
        as a broken pipe instead of the 400 explaining what went wrong.
        """
        remaining = min(length, DRAIN_LIMIT)
        try:
            self.connection.settimeout(DRAIN_TIMEOUT)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 64 * 1024))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    def _read_body(self) -> dict[str, object] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length <= 0:
            return None
        if length > MAX_BODY_BYTES:
            # Reject, but drain a bounded slice first: closing with the body
            # unread resets the client's connection before it can read the 400.
            self._drain(length)
            self.close_connection = True
            return None
        try:
            parsed = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _dispatch(self, method: str) -> None:
        if not self._authorized():
            self._respond(HTTPStatus.UNAUTHORIZED, {"error": "missing or invalid token"})
            return

        path = urlparse(self.path).path.rstrip("/") or "/"
        service = self.server.service

        if method == "GET" and path == "/api/health":
            self._respond(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "version": __version__,
                    "queued": service.queue_size,
                    "active": service.active_count,
                    "paused": service.is_paused,
                },
            )
            return

        if method == "GET" and path == "/api/events":
            self._stream_events()
            return

        if method == "GET" and path == "/api/downloads":
            self._respond(
                HTTPStatus.OK,
                {
                    "queue": [_video_summary(v) for v in service.queued_videos()],
                    "active": [_video_summary(v) for v in service.active_videos()],
                    "running": service.is_running,
                    "paused": service.is_paused,
                },
            )
            return

        if method == "POST" and path == "/api/downloads/batch":
            self._enqueue_batch()
            return

        if method == "POST" and path == "/api/downloads":
            self._enqueue()
            return

        if method == "POST" and path in ("/api/queue/pause", "/api/queue/resume"):
            if path.endswith("pause"):
                service.pause()
            else:
                service.resume()
            self._respond(HTTPStatus.OK, {"paused": service.is_paused})
            return

        if method == "GET" and path == "/api/library/stats":
            self._library_stats()
            return

        if method == "POST" and path == "/api/library/duplicates":
            self._library_duplicates()
            return

        if path == "/api/settings" and method in ("GET", "PATCH"):
            self._settings(method)
            return

        if method == "DELETE" and path.startswith("/api/queue/"):
            self._delete(path.rsplit("/", 1)[-1])
            return

        self._respond(HTTPStatus.NOT_FOUND, {"error": "unknown route"})

    def _stream_events(self) -> None:
        """Server-sent events: one JSON line per download event."""
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            last_event_id = int(self.headers.get("Last-Event-ID", "0"))
        except ValueError:
            last_event_id = 0
        subscriber = self.server.subscribe()
        try:
            self.wfile.write(b": ready\n\n")
            self.wfile.flush()
            missed, highest = self.server.replay_since(last_event_id)
            for event in missed:
                self._write_event(event)
            while not self.server.stopping.is_set():
                try:
                    payload = subscriber.get(timeout=1.0)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                seq = payload.get("seq")
                if isinstance(seq, int) and seq <= highest:
                    continue  # already sent by the replay above
                if isinstance(seq, int):
                    highest = seq
                self._write_event(payload)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.server.unsubscribe(subscriber)

    def _write_event(self, payload: dict[str, object]) -> None:
        seq = payload.get("seq")
        prefix = f"id: {seq}\n" if isinstance(seq, int) else ""
        self.wfile.write(f"{prefix}data: {json.dumps(payload)}\n\n".encode())
        self.wfile.flush()

    def _download_options_from_body(
        self, body: dict[str, object]
    ) -> tuple[DownloadOptions, str | None]:
        config = self.server.config
        options = config.to_download_options() if config is not None else DownloadOptions()
        fmt = body.get("format")
        if fmt:
            if fmt not in SUPPORTED_FORMATS:
                return options, f"unknown format: {fmt}"
            options.file_format = str(fmt)
        quality = body.get("quality")
        if quality:
            if quality not in SUPPORTED_QUALITIES:
                return options, f"unknown quality: {quality}"
            options.quality = str(quality)
        return options, None

    def _enqueue(self) -> None:
        body = self._read_body()
        if body is None:
            self._respond(HTTPStatus.BAD_REQUEST, {"error": "expected a JSON object"})
            return

        url = str(body.get("url") or "").strip()
        if not is_supported_url(url):
            self._respond(HTTPStatus.BAD_REQUEST, {"error": "unsupported url"})
            return

        options, error = self._download_options_from_body(body)
        if error is not None:
            self._respond(HTTPStatus.BAD_REQUEST, {"error": error})
            return

        video = Video(title=url, url=url, options=options)
        video.queue_id = self.server.next_queue_id()
        self.server.service.add_to_queue(video)
        self._respond(
            HTTPStatus.ACCEPTED,
            {"id": str(video.queue_id), "queued": self.server.service.queue_size},
        )

    def _enqueue_batch(self) -> None:
        body = self._read_body()
        if body is None or not isinstance(body.get("urls"), list):
            self._respond(
                HTTPStatus.BAD_REQUEST,
                {"error": "expected a JSON object with a urls list"},
            )
            return

        options, error = self._download_options_from_body(body)
        if error is not None:
            self._respond(HTTPStatus.BAD_REQUEST, {"error": error})
            return

        service = self.server.service
        known = {v.url for v in service.queued_videos()} | {v.url for v in service.active_videos()}
        queued = skipped = 0
        rejected: list[str] = []
        urls = body["urls"]
        assert isinstance(urls, list)
        for raw in urls:
            url = str(raw or "").strip()
            if not is_supported_url(url):
                rejected.append(url)
                continue
            if url in known:
                skipped += 1
                continue
            known.add(url)
            video = Video(title=url, url=url, options=replace(options))
            video.queue_id = self.server.next_queue_id()
            service.add_to_queue(video)
            queued += 1
        self._respond(
            HTTPStatus.ACCEPTED,
            {"queued": queued, "skipped": skipped, "rejected": rejected},
        )

    def _library_stats(self) -> None:
        store = self.server.store
        if store is None:
            self._respond(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "the library is not available"})
            return
        self._respond(HTTPStatus.OK, dict(store.stats()))

    def _library_duplicates(self) -> None:
        store = self.server.store
        if store is None:
            self._respond(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "the library is not available"})
            return
        body = self._read_body() or {}
        do_delete = bool(body.get("delete", False))
        groups = find_duplicate_groups(store.history())
        output_root: Path | None = None
        if self.server.config is not None:
            output_root = Path(self.server.config.snapshot()["output_path"]).expanduser().resolve()
        deleted = 0
        freed = 0
        warnings: list[str] = []
        if do_delete:
            deleted, freed = delete_duplicate_files(
                groups,
                store,
                output_root=output_root,
                restrict_to_output_root=True,
                on_warning=warnings.append,
            )
        payload: dict[str, object] = {
            "groups": [
                {
                    "keep": group.keep.output_path,
                    "extras": [entry.output_path for entry in group.extras],
                    "reclaim_bytes": group.reclaim_bytes,
                }
                for group in groups
            ]
        }
        if do_delete:
            payload["deleted"] = deleted
            payload["freed_bytes"] = freed
            payload["warnings"] = warnings
        self._respond(HTTPStatus.OK, payload)

    def _settings(self, method: str) -> None:
        config = self.server.config
        if config is None:
            self._respond(
                HTTPStatus.SERVICE_UNAVAILABLE, {"error": "the configuration is not available"}
            )
            return
        if method == "GET":
            self._respond(HTTPStatus.OK, {"settings": redact_config(config.snapshot())})
            return
        body = self._read_body()
        if body is None:
            self._respond(HTTPStatus.BAD_REQUEST, {"error": "expected a JSON object"})
            return
        unknown = sorted(key for key in body if key not in DEFAULT_SETTINGS)
        if unknown:
            self._respond(
                HTTPStatus.BAD_REQUEST,
                {"error": "unknown setting", "keys": unknown},
            )
            return
        updates: dict[str, object] = {}
        for key, value in body.items():
            coerced = coerce_setting(key, value)
            if key in PATH_SETTINGS and coerced != "":
                if not isinstance(coerced, str) or "\x00" in coerced:
                    self._respond(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"{key} must be an absolute path"},
                    )
                    return
                path = Path(coerced).expanduser()
                if not path.is_absolute():
                    self._respond(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"{key} must be an absolute path"},
                    )
                    return
                coerced = str(path)
            updates[key] = coerced
        for key, value in updates.items():
            config.set(key, value)
        config.save()
        if "output_path" in updates and self.server.service is not None:
            self.server.service.set_output_path(Path(str(updates["output_path"])))
        self._respond(HTTPStatus.OK, {"updated": sorted(body)})

    def _delete(self, entry_id: str) -> None:
        service = self.server.service
        for video in service.queued_videos():
            if str(video.queue_id) == entry_id:
                service.cancel_video(video)
                self._respond(HTTPStatus.OK, {"removed": True})
                return
        self._respond(HTTPStatus.NOT_FOUND, {"error": "no queued entry with that id"})


PATH_SETTINGS = frozenset({"output_path", "cookies_file"})


class DownloadHTTPServer(ThreadingHTTPServer):
    """Threading server carrying the service and the optional token."""

    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        service: DownloadService,
        token: str | None,
        store: LibraryStore | None = None,
        config: AppConfig | None = None,
    ) -> None:
        super().__init__(address, _Handler)
        self.service = service
        self.token = token
        self.store = store
        self.config = config
        self.stopping = threading.Event()
        self._connections = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._subscribers: set[queue.Queue] = set()
        self._subscribers_lock = threading.Lock()
        # A short replay buffer so a reconnecting SSE client can catch up: a
        # terminal event that happened while it was away is not lost.
        self._event_seq = 0
        self._replay: deque[dict[str, object]] = deque(maxlen=256)
        self._replay_lock = threading.Lock()
        # Queue ids are persisted with the queue, so a restored entry must not
        # collide with the ids handed out in this process.
        restored_ids = [video.queue_id for video in service.queued_videos() if video.queue_id > 0]
        self._next_queue_id = max(restored_ids, default=0) + 1
        self._id_lock = threading.Lock()

    def process_request(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: tuple[str, int],
    ) -> None:
        """Serve a connection only while a slot is free; refuse the rest.

        ``ThreadingHTTPServer`` always hands over a TCP socket; the union in the
        signature is what ``socketserver`` declares, and the cast is safe for
        this server.
        """
        connection = cast("socket.socket", request)
        if not self._connections.acquire(blocking=False):
            logger.warning(
                "Refusing connection from %s: %d connections already open",
                client_address,
                MAX_CONNECTIONS,
            )
            try:
                connection.close()
            except OSError:
                pass
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._connections.release()
            raise

    def shutdown_request(self, request: socket.socket | tuple[bytes, socket.socket]) -> None:
        try:
            super().shutdown_request(request)
        finally:
            self._connections.release()

    def next_queue_id(self) -> int:
        """Return a fresh, unique queue id for the lifetime of this server."""
        with self._id_lock:
            queue_id = self._next_queue_id
            self._next_queue_id += 1
            return queue_id

    def subscribe(self) -> queue.Queue:
        subscriber: queue.Queue = queue.Queue(maxsize=200)
        with self._subscribers_lock:
            self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: queue.Queue) -> None:
        with self._subscribers_lock:
            self._subscribers.discard(subscriber)

    def broadcast(self, payload: dict[str, object]) -> None:
        with self._replay_lock:
            self._event_seq += 1
            event = {**payload, "seq": self._event_seq}
            self._replay.append(event)
            with self._subscribers_lock:
                subscribers = list(self._subscribers)
        terminal = event.get("event") in TERMINAL_EVENTS
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(event)
            except queue.Full:
                # A stalled client must not block the downloader, but it must
                # still learn that a download finished: make room by dropping
                # the oldest progress event instead of the terminal one.
                if not terminal:
                    continue
                try:
                    subscriber.get_nowait()
                except queue.Empty:
                    pass
                try:
                    subscriber.put_nowait(event)
                except queue.Full:
                    pass

    def replay_since(self, last_event_id: int) -> tuple[list[dict[str, object]], int]:
        """Return the buffered events a reconnecting client has not seen yet."""
        with self._replay_lock:
            missed: list[dict[str, object]] = []
            highest = last_event_id
            for event in self._replay:
                seq = event.get("seq")
                if isinstance(seq, int) and seq > last_event_id:
                    missed.append(event)
                    highest = seq
        return missed, highest

    def shutdown(self) -> None:
        self.stopping.set()
        super().shutdown()


def make_server(
    host: str,
    port: int,
    service: DownloadService,
    token: str | None = None,
    store: LibraryStore | None = None,
    config: AppConfig | None = None,
) -> DownloadHTTPServer:
    """Build (but do not start) the server.

    A token is always required: without one any web page the user visits could
    reach the loopback API (CSRF / DNS rebinding) and queue downloads. ``serve``
    generates and prints one when the caller does not pass it.
    """
    if not token:
        raise ValueError("a token is required")
    httpd = DownloadHTTPServer((host, port), service, token, store=store, config=config)
    service.on_event(lambda event: httpd.broadcast(_event_payload(event)))
    return httpd


def serve(
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    token: str | None = None,
    output: Path | None = None,
    config: AppConfig | None = None,
) -> int:
    """Run the server until Ctrl-C. Returns a process exit code."""
    if host not in LOOPBACK_HOSTS and not token:
        logger.error("Refusing to listen on %s without --token", host)
        return 2

    generated_token: str | None = None
    if token is None:
        # Even on loopback, a browser page can reach 127.0.0.1 via DNS
        # rebinding, so always require a token and hand the user a fresh one.
        generated_token = secrets.token_hex(16)
        token = generated_token

    config = config or AppConfig()
    from youmudow.bootstrap import open_library_store

    store = open_library_store(quiet=True)
    service = DownloadService(
        default_output_path=output or config.output_path,
        max_concurrent=1,
        max_retries=int(config.get("max_retries", 2)),
        library_store=store,
    )
    service.set_log_callback(lambda line: print(line, flush=True))
    restored = service.restore_queue()
    if restored:
        logger.info("Restored %s download(s) from the saved queue", restored)
    service.start()

    httpd = make_server(host, port, service, token, store=store, config=config)
    logger.info("Listening on http://%s:%s", host, httpd.server_address[1])
    if generated_token is not None:
        print(f"Server token: {generated_token}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down")
    finally:
        httpd.shutdown()
        httpd.server_close()
        service.stop()
        if store is not None:
            store.close()
    return 0
