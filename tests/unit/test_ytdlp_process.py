"""Tests for the subprocess helper that owns captured yt-dlp runs."""

import os
import sys
import threading
import time

import pytest

from youmudow.adapters.ytdlp_process import (
    CANCELLED_RETURNCODE,
    TIMEOUT_RETURNCODE,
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


class _FakeStdout:
    def __init__(self, lines=(), *, fail_close=False):
        self._lines = list(lines)
        self._fail_close = fail_close

    def __iter__(self):
        return iter(self._lines)

    def close(self):
        if self._fail_close:
            raise OSError("already closed")


class _FakeProcess:
    def __init__(self, stdout, *, wait_error=None):
        self.stdout = stdout
        self.stderr = None
        self.pid = 999_999
        self.returncode = 0
        self._wait_error = wait_error

    def poll(self):
        return 0

    def wait(self, timeout=None):
        if self._wait_error is not None:
            raise self._wait_error
        return 0

    def terminate(self):
        pass

    def kill(self):
        pass


def _video():
    from youmudow.domain.models import Video

    return Video(title="v", url="https://x.test/v")


def _config():
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig

    return YtdlpConfig()


def test_run_process_handles_a_missing_stdout(monkeypatch, tmp_path):
    import youmudow.adapters.ytdlp_process as module

    fake = _FakeProcess(None)
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **k: fake)

    result = module.run_process(["yt-dlp"], tmp_path, _video(), None, None, _config())

    assert result == (0, [], [], [])


def test_run_process_survives_a_stdout_that_cannot_be_closed(monkeypatch, tmp_path):
    import youmudow.adapters.ytdlp_process as module

    fake = _FakeProcess(_FakeStdout(["line"], fail_close=True))
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **k: fake)

    result = module.run_process(["yt-dlp"], tmp_path, _video(), None, None, _config())

    assert result[0] == 0


def test_run_process_reports_an_inactivity_timeout(monkeypatch, tmp_path):
    import subprocess

    import youmudow.adapters.ytdlp_process as module

    fake = _FakeProcess(_FakeStdout(), wait_error=subprocess.TimeoutExpired("yt-dlp", 1))
    fake.poll = lambda: 1
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **k: fake)

    code, _errors, _destinations, _already = module.run_process(
        ["yt-dlp"], tmp_path, _video(), None, None, _config()
    )

    assert code == module.TIMEOUT_RETURNCODE


def test_finished_tolerates_a_process_that_does_not_die(monkeypatch):
    import subprocess
    from unittest.mock import Mock

    import youmudow.adapters.ytdlp_process as module

    process = Mock(pid=1)
    process.communicate.side_effect = subprocess.TimeoutExpired("yt-dlp", 2)

    done = module._finished(["yt-dlp"], process, -7)

    assert done.returncode == -7
    assert done.stdout == ""


def test_terminate_all_skips_finished_processes_and_warns(monkeypatch, caplog):
    import subprocess
    from unittest.mock import Mock

    import youmudow.adapters.ytdlp_process as module

    finished = Mock()
    finished.poll.return_value = 0
    stuck = Mock(pid=999_999)
    stuck.poll.return_value = None
    stuck.wait.side_effect = subprocess.TimeoutExpired("yt-dlp", 1)

    module._terminate_all([finished, stuck], 0.1, "download")

    assert "did not exit" in caplog.text


@pytest.mark.skipif(not hasattr(os, "getpgid"), reason="POSIX only")
def test_signalling_falls_back_when_the_group_is_gone(monkeypatch):
    import signal
    from unittest.mock import Mock

    import youmudow.adapters.ytdlp_process as module

    def gone(_pid):
        raise ProcessLookupError

    monkeypatch.setattr(module.os, "getpgid", gone)
    process = Mock(pid=1)
    module.signal_process_group(process, signal.SIGKILL)
    process.kill.assert_called_once()

    process = Mock(pid=1)
    module.signal_process_group(process, signal.SIGTERM)
    process.terminate.assert_called_once()


@pytest.mark.skipif(not hasattr(os, "getpgid"), reason="POSIX only")
def test_killing_falls_back_to_the_process_when_the_group_is_gone(monkeypatch):
    from unittest.mock import Mock

    import youmudow.adapters.ytdlp_process as module

    def gone(_pid):
        raise PermissionError

    monkeypatch.setattr(module.os, "getpgid", gone)
    process = Mock(pid=1)
    module.kill_process_group(process)
    process.kill.assert_called_once()


def test_run_capture_returns_the_timeout_marker_when_time_is_already_up():
    result = run_capture(_sleep_args(30), timeout=0)

    assert result.returncode == TIMEOUT_RETURNCODE
    assert result.stdout == ""


class _ExplodingPopen:
    """A child whose output pipe cannot be read at all."""

    pid = 999_999
    stdout = None
    stderr = None
    returncode = None

    def __init__(self) -> None:
        self.terminated = False
        self.killed = False

    def communicate(self, timeout=None):
        raise RuntimeError("the pipe was closed underneath us")

    def poll(self):
        return None

    def wait(self, timeout=None):
        return 0

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


def test_run_capture_terminates_the_child_when_reading_it_fails(monkeypatch):
    import pytest

    import youmudow.adapters.ytdlp_process as module

    fake = _ExplodingPopen()
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **k: fake)

    with pytest.raises(RuntimeError):
        module.run_capture(["yt-dlp", "https://x.test/v"], timeout=5)

    assert fake.terminated or fake.killed, "a child that cannot be read must not be left running"


class _ExplodingStdout:
    """Yields one usable line, then fails the way a closed pipe does."""

    def __iter__(self):
        yield "[download] Destination: /tmp/x.mp3\n"
        raise OSError("stream died")

    def close(self):
        pass


def test_run_process_keeps_what_it_read_before_the_pipe_broke(monkeypatch, tmp_path, caplog):
    import logging

    import youmudow.adapters.ytdlp_process as module

    fake = _FakeProcess(_ExplodingStdout())
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **k: fake)

    with caplog.at_level(logging.DEBUG, logger="youmudow.adapters.ytdlp_process"):
        code, errors, destinations, already = module.run_process(
            ["yt-dlp"], tmp_path, _video(), None, None, _config()
        )

    assert code == 0
    assert errors == []
    assert destinations == ["/tmp/x.mp3"]
    assert already == []
    assert "Output reader stopped" in caplog.text
