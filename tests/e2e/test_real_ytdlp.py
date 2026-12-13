"""Opt-in end-to-end checks against the real yt-dlp binary.

These are skipped by default: they need the real yt-dlp package and, for the
download test, a local HTTP server. Run them with::

    YOUMUDOW_E2E=1 pytest tests/e2e -q

They are deliberately outside the normal suite so CI stays hermetic.
"""

import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec

import pytest

from youmudow.adapters.ytdlp_process import run_capture

pytestmark = pytest.mark.e2e

E2E_ENABLED = os.environ.get("YOUMUDOW_E2E") == "1"
YTDLP_AVAILABLE = find_spec("yt_dlp") is not None

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not E2E_ENABLED, reason="set YOUMUDOW_E2E=1 to run the end-to-end suite"),
    pytest.mark.skipif(not YTDLP_AVAILABLE, reason="yt-dlp is not installed in this environment"),
]


def _ytdlp(*args: str) -> list[str]:
    # Run the installed package through this interpreter, so the test does not
    # depend on a `yt-dlp` script being on PATH.
    return [sys.executable, "-m", "yt_dlp", *args]


def test_the_real_yt_dlp_reports_a_version():
    result = run_capture(_ytdlp("--version"), timeout=60)

    assert result.returncode == 0
    assert result.stdout.strip()[:4].isdigit()


class _ClipHandler(BaseHTTPRequestHandler):
    payload = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 128

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        self.wfile.write(self.payload)

    def log_message(self, *_args) -> None:
        pass


def test_a_real_download_writes_the_file(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ClipHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/clip.mp4"
        result = run_capture(
            _ytdlp("--no-playlist", "--paths", str(tmp_path), "-o", "clip.%(ext)s", url),
            timeout=120,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "clip.mp4").is_file()
