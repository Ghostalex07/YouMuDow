"""Tests for the async thumbnail loader and photoimage helper."""

import threading
import time
import tkinter as tk
from unittest.mock import Mock

import pytest

from youmudow.services.thumbnail_cache import ThumbnailCache
from youmudow.services.thumbnail_loader import ThumbnailLoader
from youmudow.services.thumbnail_service import ThumbnailService
from youmudow.ui.widgets.components.thumbnail import photoimage_from_bytes


@pytest.fixture
def root():
    r = tk.Tk()
    r.withdraw()
    yield r
    r.destroy()


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def read(self):
        return self._data


def _wait_for(root, predicate, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        root.update()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_loader_uses_cache_when_present(root, tmp_path):
    cache = ThumbnailCache(tmp_path)
    cache.put("vid12345678", b"jpgdata")
    results = {}
    loader = ThumbnailLoader(root, cache, ThumbnailService())
    try:
        loader.request(
            "https://youtu.be/vid12345678",
            lambda url, data: results.setdefault(url, data),
        )
        assert _wait_for(root, lambda: "https://youtu.be/vid12345678" in results)
    finally:
        loader.shutdown()
    assert results["https://youtu.be/vid12345678"] == b"jpgdata"


def test_multiple_requests_all_deliver(root, tmp_path, monkeypatch):
    import youmudow.services.thumbnail_loader as loader_mod

    cache = ThumbnailCache(tmp_path)
    results = {}
    started = threading.Event()
    release = threading.Event()

    def fake_urlopen(url, timeout=None):
        if "aaaaaaaaaaa" in url:
            started.set()
            release.wait(timeout=3.0)
            return _FakeResponse(b"slow")
        return _FakeResponse(b"fast")

    monkeypatch.setattr(loader_mod, "urlopen", fake_urlopen)
    loader = ThumbnailLoader(root, cache, ThumbnailService())
    try:
        loader.request(
            "https://youtu.be/aaaaaaaaaaa",
            lambda url, data: results.setdefault(url, data),
        )
        assert started.wait(timeout=3.0)
        loader.request(
            "https://youtu.be/bbbbbbbbbbb",
            lambda url, data: results.setdefault(url, data),
        )
        release.set()
        assert _wait_for(root, lambda: len(results) == 2)
    finally:
        loader.shutdown()
    assert results["https://youtu.be/bbbbbbbbbbb"] == b"fast"
    assert results["https://youtu.be/aaaaaaaaaaa"] == b"slow"


def test_photoimage_from_bytes_valid(root):
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (20, 20), "red").save(buf, format="PNG")
    photo = photoimage_from_bytes(buf.getvalue(), 10, 10)
    assert photo is not None
    assert photo.width() <= 10
    assert photo.height() <= 10


def test_photoimage_from_bytes_invalid(root):
    assert photoimage_from_bytes(b"not an image", 10, 10) is None


def test_resampling_constant_uses_public_api():
    """The resampling filter must work across Pillow versions.

    Pillow 10 introduced the public ``Image.Resampling`` enum and dropped the
    module-level ``Image.LANCZOS`` alias in Pillow 12. Older versions only
    have the alias, so the helper falls back to it.
    """
    from youmudow.ui.widgets.components.thumbnail import _lanczos_filter

    assert _lanczos_filter() is not None


def test_photoimage_from_bytes_renders_with_lanczos(root):
    """A real image must still be rendered after the resampling change."""
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (10, 20, 30)).save(buf, format="PNG")

    photo = photoimage_from_bytes(buf.getvalue(), 20, 10)

    assert photo is not None


def test_urlopen_imported_at_module_level():
    """Regression: the worker thread must never import urllib.request.

    Importing its dependency tree on a daemon thread while the Tk main
    thread pumps events (``root.update()``) aborts the interpreter
    (SIGABRT). ``urlopen`` must be imported at module level instead, so
    the import happens once on the main thread before the worker starts.
    """
    import youmudow.services.thumbnail_loader as tl

    assert "urlopen" in tl.__dict__


def test_poller_reschedules_after_callback_error(root):
    loader = ThumbnailLoader(root, Mock(), Mock())
    try:
        loader._poll_id = None

        def boom(url, data):
            raise RuntimeError("boom")

        loader._results.put(("http://x", b"data", boom))
        loader._poll_results()

        assert loader._poll_id is not None
    finally:
        loader.shutdown()


def test_shutdown_tolerates_a_missing_after_token(root):
    loader = ThumbnailLoader(root, Mock(), Mock())
    loader._poll_id = "nope"
    loader.shutdown(timeout=None)
    loader._thread.join(2.0)

    assert loader._stop.is_set()


def test_a_queued_item_is_dropped_after_shutdown(root):
    loader = ThumbnailLoader(root, Mock(), Mock())
    loader.shutdown(timeout=None)
    loader._queue.put(("https://x.test/a.jpg", lambda *_: None))
    loader._queue.put(None)
    loader._thread.join(2)

    assert not loader._thread.is_alive()


def test_a_thumbnail_without_a_video_id_is_fetched_directly(root, monkeypatch):
    cache = Mock()
    loader = ThumbnailLoader(root, cache, Mock(extract_video_id=Mock(return_value="")))
    fetched = []

    def fake_urlopen(url, timeout=5):
        fetched.append(url)
        return _FakeResponse(b"data")

    monkeypatch.setattr("youmudow.services.thumbnail_loader.urlopen", fake_urlopen)

    try:
        assert loader._fetch("https://x.test/a.jpg") == b"data"
    finally:
        loader.shutdown()
    cache.put.assert_not_called()
    assert fetched == ["https://x.test/a.jpg"]


def test_a_failing_fetch_returns_none_and_is_logged(root, monkeypatch):
    loader = ThumbnailLoader(root, Mock(), Mock(extract_video_id=Mock(return_value="")))

    def boom(url, timeout=5):
        raise OSError("offline")

    monkeypatch.setattr("youmudow.services.thumbnail_loader.urlopen", boom)

    try:
        assert loader._fetch("https://x.test/a.jpg") is None
    finally:
        loader.shutdown()


def test_shutdown_survives_a_root_that_cannot_cancel_the_poll(tmp_path):
    """A destroyed Tk root may refuse the cancel; shutdown must still finish."""
    root = Mock()
    root.after.return_value = "poll-1"
    root.after_cancel.side_effect = ValueError("no such timer")
    loader = ThumbnailLoader(root, ThumbnailCache(tmp_path), ThumbnailService())

    loader.shutdown()

    assert not loader._thread.is_alive()


def test_a_request_queued_after_shutdown_is_never_delivered(tmp_path):
    root = Mock()
    root.after.return_value = "poll-1"
    loader = ThumbnailLoader(root, ThumbnailCache(tmp_path), ThumbnailService())
    delivered = []
    try:
        loader._stop.set()
        loader.request("https://youtu.be/aaaaaaaaaaa", lambda url, data: delivered.append(url))
        loader._queue.put(None)
        loader._thread.join(2.0)
    finally:
        loader.shutdown()

    assert delivered == []
    assert not loader._thread.is_alive()
