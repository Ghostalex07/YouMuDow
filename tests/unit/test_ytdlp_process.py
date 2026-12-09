"""Tests for the subprocess helper that owns captured yt-dlp runs."""

import sys
import threading
import time

from youmudow.adapters.ytdlp_process import (
    CANCELLED_RETURNCODE,
    run_capture,
    shutdown_all,
)


def test_run_capture_returns_output():
    result = run_capture([sys.executable, "-c", "print('hi')"], timeout=10)

    assert result.returncode == 0
    assert result.stdout.strip() == "hi"


def test_cancel_event_kills_the_process():
    event = threading.Event()
    threading.Timer(0.2, event.set).start()
    started = time.monotonic()

    result = run_capture(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        timeout=60,
        cancel_event=event,
    )

    assert result.returncode == CANCELLED_RETURNCODE
    assert time.monotonic() - started < 10


def test_shutdown_all_kills_a_capture_in_flight():
    outcome = {}

    def run() -> None:
        outcome["rc"] = run_capture(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout=60,
        ).returncode

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.3)

    shutdown_all(timeout=2.0)
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert outcome["rc"] != 0
