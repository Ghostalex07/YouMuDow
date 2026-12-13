"""Tests for the headless HTTP server."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from youmudow.app.config import AppConfig
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import HistoryEntry
from youmudow.server import make_server
from youmudow.services.download_service import DownloadService
from youmudow.services.library_store import LibraryStore


class FakeAdapter:
    def download(self, video, output_path, progress_callback=None, cancel_event=None):
        video.status = DownloadStatus.DONE
        return video


@pytest.fixture
def server(tmp_path):
    service = DownloadService(adapter=FakeAdapter(), default_output_path=tmp_path)
    store = LibraryStore(tmp_path / "library.db")
    config = AppConfig(path=tmp_path / "config.json")
    httpd = make_server("127.0.0.1", 0, service, token="secret", store=store, config=config)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", service, store, config, tmp_path
    httpd.shutdown()
    httpd.server_close()
    service.stop()
    store.close()


def call(base, method, path, body=None, token="secret"):
    data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, method=method)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def test_health_reports_the_version(server):
    base, *_ = server
    status, payload = call(base, "GET", "/api/health")
    assert status == 200
    assert payload["status"] == "ok"
    assert payload["version"]


def test_requests_without_the_token_are_rejected(server):
    base, *_ = server
    status, _payload = call(base, "GET", "/api/health", token=None)
    assert status == 401


def test_enqueue_adds_to_the_shared_queue(server):
    base, _service, *_ = server
    status, payload = call(base, "POST", "/api/downloads", {"url": "https://x.test/a"})
    assert status == 202
    assert payload["queued"] == 1

    status, listing = call(base, "GET", "/api/downloads")
    assert status == 200
    assert [item["url"] for item in listing["queue"]] == ["https://x.test/a"]


def test_unsupported_url_is_rejected(server):
    base, *_ = server
    status, payload = call(base, "POST", "/api/downloads", {"url": "not a url"})
    assert status == 400
    assert "url" in payload["error"].lower()


def test_unknown_format_is_rejected(server):
    base, *_ = server
    status, payload = call(
        base, "POST", "/api/downloads", {"url": "https://x.test/a", "format": "wav9"}
    )
    assert status == 400
    assert "format" in payload["error"].lower()


def test_malformed_json_is_rejected(server):
    base, *_ = server
    status, _payload = call(base, "POST", "/api/downloads", b"{not json")
    assert status == 400


def test_pause_and_resume(server):
    base, _service, *_ = server
    assert call(base, "POST", "/api/queue/pause")[0] == 200
    assert call(base, "GET", "/api/downloads")[1]["paused"] is True
    assert call(base, "POST", "/api/queue/resume")[0] == 200
    assert call(base, "GET", "/api/downloads")[1]["paused"] is False


def test_delete_removes_a_queued_entry(server):
    base, service, *_ = server
    call(base, "POST", "/api/downloads", {"url": "https://x.test/a"})
    call(base, "POST", "/api/downloads", {"url": "https://x.test/b"})
    first = service.queued_videos()[0]
    status, payload = call(base, "DELETE", f"/api/queue/{first.queue_id}")
    assert status == 200
    assert payload["removed"] is True
    assert [v.url for v in service.queued_videos()] == ["https://x.test/b"]


def test_delete_of_an_unknown_entry_is_a_404(server):
    base, *_ = server
    status, _payload = call(base, "DELETE", "/api/queue/nope")
    assert status == 404


def test_unknown_route_is_a_404(server):
    base, *_ = server
    assert call(base, "GET", "/api/nope")[0] == 404


def test_non_loopback_binds_require_a_token(tmp_path):
    service = DownloadService(adapter=FakeAdapter(), default_output_path=tmp_path)
    with pytest.raises(ValueError):
        make_server("0.0.0.0", 0, service, token=None)


def test_batch_endpoint_queues_and_skips(server):
    base, service, *_ = server
    status, payload = call(
        base,
        "POST",
        "/api/downloads/batch",
        {
            "urls": [
                "https://x.test/a",
                "https://x.test/b",
                "https://x.test/a",
                "not a url",
            ]
        },
    )
    assert status == 202
    assert payload["queued"] == 2
    assert payload["skipped"] == 1
    assert payload["rejected"] == ["not a url"]
    assert [v.url for v in service.queued_videos()] == ["https://x.test/a", "https://x.test/b"]


def test_batch_endpoint_rejects_a_missing_list(server):
    base, *_ = server
    status, payload = call(base, "POST", "/api/downloads/batch", {"urls": "nope"})
    assert status == 400
    assert "urls" in payload["error"]


def test_event_stream_pushes_download_events(server):
    import http.client

    base, _service, *_ = server
    host_port = base.replace("http://", "").split(":")
    connection = http.client.HTTPConnection(host_port[0], int(host_port[1]), timeout=5)
    connection.request("GET", "/api/events", headers={"Authorization": "Bearer secret"})
    response = connection.getresponse()
    assert response.status == 200
    assert response.getheader("Content-Type") == "text/event-stream"
    assert response.fp.readline().startswith(b": ready")

    call(base, "POST", "/api/downloads", {"url": "https://x.test/streamed"})

    payload = None
    for _ in range(20):
        line = response.fp.readline()
        if line.startswith(b"data: "):
            payload = json.loads(line[len(b"data: ") :])
            break
    connection.close()

    assert payload is not None
    assert payload["url"] == "https://x.test/streamed"
    assert payload["event"] == "QUEUED"


def test_event_stream_requires_the_token(server):
    base, *_ = server
    status, _payload = call(base, "GET", "/api/events", token=None)
    assert status == 401


def _seed(store, folder, name, size, duration, when):
    path = folder / name
    path.write_bytes(b"x" * size)
    store.add_history(
        HistoryEntry(
            title=name,
            url=f"https://x.test/{name}",
            uploader="U",
            file_format="mp3",
            output_path=str(path),
            file_size_bytes=size,
            duration=duration,
            downloaded_at=when,
        )
    )
    return path


def test_library_stats_route_summarizes_the_library(server):
    base, _service, store, _config, folder = server
    _seed(store, folder, "a.mp3", 100, 30, "2026-12-01T10:00:00+00:00")

    status, payload = call(base, "GET", "/api/library/stats")

    assert status == 200
    assert payload["count"] == 1
    assert payload["total_bytes"] == 100


def test_duplicates_route_lists_groups_without_touching_files(server):
    base, _service, store, _config, folder = server
    first = _seed(store, folder, "one.mp3", 100, 30, "2026-12-01T10:00:00+00:00")
    second = _seed(store, folder, "two.mp3", 100, 30, "2026-12-02T10:00:00+00:00")

    status, payload = call(base, "POST", "/api/library/duplicates", {})

    assert status == 200
    assert len(payload["groups"]) == 1
    assert first.exists() and second.exists()
    assert "deleted" not in payload


def test_duplicates_route_can_delete_the_extra_copies(server):
    base, _service, store, config, folder = server
    config.set("output_path", str(folder))
    config.save()
    first = _seed(store, folder, "one.mp3", 100, 30, "2026-12-01T10:00:00+00:00")
    second = _seed(store, folder, "two.mp3", 100, 30, "2026-12-02T10:00:00+00:00")

    status, payload = call(base, "POST", "/api/library/duplicates", {"delete": True})

    assert status == 200
    assert payload["deleted"] == 1
    assert payload["freed_bytes"] == 100
    assert second.exists()  # the newest copy is the keeper
    assert not first.exists()


def test_settings_route_returns_the_current_configuration(server):
    base, *_rest = server
    status, payload = call(base, "GET", "/api/settings")

    assert status == 200
    assert payload["settings"]["format"] == "mp3"


def test_settings_route_updates_known_keys(server):
    base, _service, _store, config, _folder = server
    status, payload = call(base, "PATCH", "/api/settings", {"max_retries": "4"})

    assert status == 200
    assert payload["updated"] == ["max_retries"]
    assert config.get("max_retries") == 4


def test_settings_route_rejects_unknown_keys(server):
    base, *_rest = server
    status, payload = call(base, "PATCH", "/api/settings", {"nope": 1})

    assert status == 400
    assert payload["keys"] == ["nope"]


def test_library_routes_say_so_when_there_is_no_library(tmp_path):
    service = DownloadService(adapter=FakeAdapter(), default_output_path=tmp_path)
    httpd = make_server("127.0.0.1", 0, service, token="secret")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert call(base, "GET", "/api/library/stats")[0] == 503
        assert call(base, "POST", "/api/library/duplicates", {})[0] == 503
        assert call(base, "GET", "/api/settings")[0] == 503
    finally:
        httpd.shutdown()
        httpd.server_close()
        service.stop()


def test_unknown_quality_is_rejected(server):
    base, *_rest = server
    status, payload = call(
        base, "POST", "/api/downloads", {"url": "https://x.test/a", "quality": "9999k"}
    )

    assert status == 400
    assert "unknown quality" in payload["error"]


def test_stats_route_reports_the_format_breakdown(server):
    base, _service, store, _config, folder = server
    _seed(store, folder, "a.mp3", 100, 30, "2026-12-01T10:00:00+00:00")

    _status, payload = call(base, "GET", "/api/library/stats")

    assert payload["by_format"][0][0] == "mp3"


def test_enqueue_assigns_unique_ids_and_delete_targets_the_right_one(server):
    base, service, *_rest = server
    _s1, payload1 = call(base, "POST", "/api/downloads", {"url": "https://x.test/a"})
    _s2, payload2 = call(base, "POST", "/api/downloads", {"url": "https://x.test/b"})

    assert payload1["id"] != payload2["id"]
    assert str(payload1["id"]) != "0"

    # Deleting the second id must leave the first queued.
    status, _payload = call(base, "DELETE", f"/api/queue/{payload2['id']}")
    assert status == 200
    assert [v.url for v in service.queued_videos()] == ["https://x.test/a"]


def test_settings_get_redacts_sensitive_keys(server):
    base, _service, _store, config, _folder = server
    config.set("cookies_file", "/secret/cookies.txt")
    config.set("output_path", "/home/you/music")

    _status, payload = call(base, "GET", "/api/settings")

    assert payload["settings"]["cookies_file"] == "<redacted>"
    assert payload["settings"]["output_path"] == "<redacted>"


def test_oversized_body_is_rejected(server):
    base, *_rest = server
    big = json.dumps({"url": "https://x.test/a", "pad": "x" * (2 * 1024 * 1024)}).encode()

    status, _payload = call(base, "POST", "/api/downloads", body=big)

    assert status == 400


def test_a_client_that_sends_headers_too_slowly_is_disconnected(server, monkeypatch):
    import socket

    from youmudow.server import _Handler

    monkeypatch.setattr(_Handler, "timeout", 0.2)
    base, *_ = server
    host, port = base.removeprefix("http://").split(":")

    with socket.create_connection((host, int(port)), timeout=5) as client:
        client.sendall(b"GET /api/health HTTP/1.1\r\n")
        client.settimeout(5)
        assert client.recv(1) == b""


def test_the_server_refuses_connections_beyond_the_cap(server):
    from unittest.mock import Mock

    from youmudow.server import MAX_CONNECTIONS, DownloadHTTPServer

    _base, service, store, config, _folder = server
    httpd = DownloadHTTPServer(("127.0.0.1", 0), service, "secret", store, config)
    try:
        for _ in range(MAX_CONNECTIONS):
            assert httpd._connections.acquire(blocking=False)
        client = Mock()
        httpd.process_request(client, ("203.0.113.7", 1234))
        client.close.assert_called_once()
    finally:
        for _ in range(MAX_CONNECTIONS):
            httpd._connections.release()
        httpd.server_close()


def test_finishing_a_connection_releases_its_slot(server):
    from unittest.mock import Mock

    from youmudow.server import MAX_CONNECTIONS, DownloadHTTPServer

    _base, service, store, config, _folder = server
    httpd = DownloadHTTPServer(("127.0.0.1", 0), service, "secret", store, config)
    try:
        assert httpd._connections.acquire(blocking=False)
        httpd.shutdown_request(Mock())
        # The slot came back: all MAX_CONNECTIONS are available again.
        for _ in range(MAX_CONNECTIONS):
            assert httpd._connections.acquire(blocking=False)
    finally:
        for _ in range(MAX_CONNECTIONS):
            httpd._connections.release()
        httpd.server_close()


def test_a_terminal_event_displaces_a_queued_progress(server):
    from youmudow.server import DownloadHTTPServer

    _base, service, store, config, _folder = server
    httpd = DownloadHTTPServer(("127.0.0.1", 0), service, "secret", store, config)
    try:
        subscriber = httpd.subscribe()
        for _ in range(200):
            subscriber.put_nowait({"event": "PROGRESS", "progress": 1})
        assert subscriber.full()

        httpd.broadcast({"event": "COMPLETED", "title": "done"})

        drained = []
        while not subscriber.empty():
            drained.append(subscriber.get_nowait())
        assert drained[-1]["event"] == "COMPLETED"
        assert drained[-1]["title"] == "done"
        assert len(drained) == 200
    finally:
        httpd.server_close()


def test_make_server_requires_a_token_even_on_loopback(tmp_path):
    service = DownloadService(adapter=FakeAdapter(), default_output_path=tmp_path)

    with pytest.raises(ValueError, match="token"):
        make_server("127.0.0.1", 0, service)


def test_settings_patch_rejects_a_relative_output_path(server):
    base, _service, _store, config, _folder = server

    status, payload = call(base, "PATCH", "/api/settings", {"output_path": "relative/music"})

    assert status == 400
    assert "absolute" in payload["error"]
    assert config.snapshot()["output_path"] != "relative/music"


def test_duplicate_cleanup_refuses_to_delete_outside_the_output_folder(server):
    from youmudow.domain.models import HistoryEntry

    base, _service, store, config, folder = server
    output_dir = folder / "output"
    output_dir.mkdir()
    inside = output_dir / "inside.mp3"
    outside = folder / "outside.mp3"
    inside.write_bytes(b"inside")
    outside.write_bytes(b"outside")
    config.set("output_path", str(output_dir))
    config.save()

    store.add_history(
        HistoryEntry(
            title="outside",
            url="https://x.test/outside",
            uploader="",
            file_format="mp3",
            output_path=str(outside),
            downloaded_at="2026-12-02T00:00:00",
            duration=10,
            file_size_bytes=6,
        )
    )
    store.add_history(
        HistoryEntry(
            title="inside",
            url="https://x.test/inside",
            uploader="",
            file_format="mp3",
            output_path=str(inside),
            downloaded_at="2026-12-01T00:00:00",
            duration=10,
            file_size_bytes=6,
        )
    )

    status, _payload = call(base, "POST", "/api/library/duplicates", {"delete": True})

    assert status == 200
    assert outside.exists(), "a file outside the output folder must never be deleted"
    assert any(entry.url == "https://x.test/outside" for entry in store.history())
    assert not inside.exists()


def test_the_server_does_not_reuse_a_restored_queue_id(server):
    from youmudow.domain.models import Video

    _base, service, *_rest = server
    restored = Video(title="old", url="https://x.test/restored")
    restored.queue_id = 9
    service._queue.add(restored)

    httpd = make_server("127.0.0.1", 0, service, token="secret")
    try:
        assert httpd.next_queue_id() == 10
    finally:
        httpd.server_close()


def test_stopping_the_server_closes_sse_streams_and_joins_handlers(tmp_path):
    import socket
    import time

    service = DownloadService(adapter=FakeAdapter(), default_output_path=tmp_path)
    store = LibraryStore(tmp_path / "library.db")
    config = AppConfig(path=tmp_path / "config.json")
    httpd = make_server("127.0.0.1", 0, service, token="secret", store=store, config=config)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    client = socket.create_connection(("127.0.0.1", httpd.server_address[1]), timeout=5)
    try:
        client.sendall(
            b"GET /api/events HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer secret\r\n\r\n"
        )
        received = b""
        while b": ready" not in received:
            chunk = client.recv(4096)
            assert chunk, "the SSE stream closed before it was ready"
            received += chunk

        started = time.monotonic()
        httpd.shutdown()
        httpd.server_close()
        elapsed = time.monotonic() - started
    finally:
        client.close()
        service.stop()
        store.close()

    # The SSE loop polls once a second: shutdown must not wait for anything else.
    assert elapsed < 5
    assert list(httpd._threads) == []


def test_reconnecting_with_last_event_id_replays_the_missed_events(server):
    import http.client

    base, *_ = server
    host, port = base.replace("http://", "").split(":")

    for name in ("one", "two", "three"):
        call(base, "POST", "/api/downloads", {"url": f"https://x.test/{name}"})

    connection = http.client.HTTPConnection(host, int(port), timeout=5)
    connection.request(
        "GET",
        "/api/events",
        headers={"Authorization": "Bearer secret", "Last-Event-ID": "1"},
    )
    response = connection.getresponse()
    assert response.status == 200

    events = []
    for _ in range(40):
        line = response.fp.readline()
        if line.startswith(b"data: "):
            events.append(json.loads(line[len(b"data: ") :]))
            if len(events) == 2:
                break
    connection.close()

    assert [e["url"] for e in events] == ["https://x.test/two", "https://x.test/three"]
    assert [e["seq"] for e in events] == [2, 3]
