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


# --- A3: download processes must be tracked like captured runs -------------


def _wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not met before the deadline")


def _sleep_args(seconds=30):
    return [sys.executable, "-c", f"import time; time.sleep({seconds})"]


def test_run_process_registers_the_download_while_it_runs(tmp_path):
    from youmudow.adapters import ytdlp_process as process_module
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.domain.models import Video

    cancel = threading.Event()
    outcome = {}

    def run():
        outcome["rc"] = process_module.run_process(
            _sleep_args(),
            tmp_path,
            Video(title="t", url="https://x.test/t"),
            cancel,
            None,
            YtdlpConfig(download_timeout=60),
        )[0]

    thread = threading.Thread(target=run)
    thread.start()
    try:
        _wait_until(lambda: len(process_module._DOWNLOADS) == 1)
    finally:
        cancel.set()
        thread.join(timeout=10)

    assert not thread.is_alive()
    assert outcome["rc"] != 0
    assert process_module._DOWNLOADS == set()


def test_run_process_forgets_the_download_when_it_finishes(tmp_path):
    from youmudow.adapters import ytdlp_process as process_module
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.domain.models import Video

    rc, *_ = process_module.run_process(
        [sys.executable, "-c", "pass"],
        tmp_path,
        Video(title="t", url="https://x.test/t"),
        None,
        None,
        YtdlpConfig(download_timeout=10),
    )

    assert rc == 0
    assert process_module._LIVE == set()


def test_a_tracked_process_is_forgotten_when_the_body_raises():
    import subprocess

    import pytest

    from youmudow.adapters import ytdlp_process as process_module
    from youmudow.adapters.ytdlp_process import _tracked

    process = subprocess.Popen(_sleep_args(), start_new_session=True)
    try:
        with pytest.raises(RuntimeError), _tracked(process):
            assert process in process_module._LIVE
            raise RuntimeError("boom")
        assert process not in process_module._LIVE
    finally:
        process.kill()
        process.wait(timeout=5)


def test_shutdown_all_kills_a_download_in_flight(tmp_path):
    from youmudow.adapters import ytdlp_process as process_module
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.domain.models import Video

    outcome = {}

    def run():
        outcome["rc"] = process_module.run_process(
            _sleep_args(),
            tmp_path,
            Video(title="t", url="https://x.test/t"),
            None,
            None,
            YtdlpConfig(download_timeout=60),
        )[0]

    thread = threading.Thread(target=run)
    thread.start()
    try:
        _wait_until(lambda: len(process_module._DOWNLOADS) == 1)
        shutdown_all(timeout=2.0)
        thread.join(timeout=10)
    finally:
        # Keep the suite from leaking a process if an assertion fires early.
        shutdown_all(timeout=2.0)

    assert not thread.is_alive()
    assert outcome["rc"] != 0
    assert process_module._DOWNLOADS == set()


def test_shutdown_all_leaves_unrelated_processes_alone():
    import subprocess

    other = subprocess.Popen(_sleep_args(), start_new_session=True)
    try:
        shutdown_all(timeout=1.0)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait(timeout=5)


def test_run_process_cancel_stops_the_download(tmp_path):
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.adapters.ytdlp_process import run_process
    from youmudow.domain.models import Video

    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    started = time.monotonic()

    rc, *_ = run_process(
        _sleep_args(),
        tmp_path,
        Video(title="t", url="https://x.test/t"),
        cancel,
        None,
        YtdlpConfig(download_timeout=60),
    )

    assert rc != 0
    assert time.monotonic() - started < 10


def test_shutdown_downloads_leaves_a_captured_query_alone():
    from youmudow.adapters import ytdlp_process as process_module
    from youmudow.adapters.ytdlp_process import shutdown_downloads

    cancel = threading.Event()
    outcome = {}

    def run():
        outcome["rc"] = run_capture(_sleep_args(), timeout=60, cancel_event=cancel).returncode

    thread = threading.Thread(target=run)
    thread.start()
    try:
        _wait_until(lambda: len(process_module._LIVE) == 1)
        shutdown_downloads(timeout=1.0)
        assert thread.is_alive(), "a captured query must not die with the downloads"
        cancel.set()
        thread.join(timeout=10)
    finally:
        cancel.set()
        thread.join(timeout=10)
        shutdown_all(timeout=2.0)

    assert outcome["rc"] == CANCELLED_RETURNCODE


def test_run_process_registers_as_a_download_not_a_capture(tmp_path):
    from youmudow.adapters import ytdlp_process as process_module
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.domain.models import Video

    cancel = threading.Event()
    thread = threading.Thread(
        target=process_module.run_process,
        args=(
            _sleep_args(),
            tmp_path,
            Video(title="t", url="https://x.test/t"),
            cancel,
            None,
            YtdlpConfig(download_timeout=60),
        ),
    )
    thread.start()
    try:
        _wait_until(lambda: len(process_module._DOWNLOADS) == 1)
        assert process_module._LIVE == set()
    finally:
        cancel.set()
        thread.join(timeout=10)
        shutdown_all(timeout=2.0)

    assert process_module._DOWNLOADS == set()


def test_shutdown_all_tolerates_a_process_that_already_finished():
    import subprocess

    from youmudow.adapters import ytdlp_process as process_module

    process = subprocess.Popen([sys.executable, "-c", "pass"])
    assert process.wait(timeout=5) == 0
    with process_module._LIVE_LOCK:
        process_module._LIVE.add(process)
    try:
        shutdown_all(timeout=0.1)  # a dead group must not raise
    finally:
        with process_module._LIVE_LOCK:
            process_module._LIVE.discard(process)
