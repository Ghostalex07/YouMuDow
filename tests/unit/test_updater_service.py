"""Tests for the yt-dlp updater service."""

import threading
import time
from unittest.mock import Mock, patch


class TestGetYtdlpVersion:
    def test_returns_stdout_when_success(self):
        from youmudow.services.updater_service import get_ytdlp_version

        result = Mock()
        result.returncode = 0
        result.stdout = "2026.3.17\n"
        with patch("youmudow.services.updater_service.run_capture", return_value=result):
            assert get_ytdlp_version() == "2026.3.17"

    def test_returns_empty_when_nonzero(self):
        from youmudow.services.updater_service import get_ytdlp_version

        result = Mock()
        result.returncode = 1
        result.stdout = ""
        with patch("youmudow.services.updater_service.run_capture", return_value=result):
            assert get_ytdlp_version() == ""

    def test_returns_empty_on_error(self):
        from youmudow.services.updater_service import get_ytdlp_version

        with patch("youmudow.services.updater_service.run_capture", side_effect=OSError("missing")):
            assert get_ytdlp_version() == ""


class TestUpdateYtdlp:
    def test_success_calls_on_success(self):
        from youmudow.services.updater_service import update_ytdlp

        result = Mock()
        result.returncode = 0
        on_success = Mock()
        on_success_done = threading.Event()
        on_success.side_effect = lambda *_a, **_k: on_success_done.set()
        on_error = Mock()
        with (
            patch("youmudow.services.updater_service.run_capture", return_value=result),
            patch("youmudow.services.updater_service.get_ytdlp_version", return_value="2026.4.1"),
        ):
            update_ytdlp(on_success, on_error)

            assert on_success_done.wait(3), "the callback never fired"
        on_success.assert_called_once_with("2026.4.1")
        on_error.assert_not_called()

    def test_missing_binary_calls_on_error(self):
        from youmudow.services.updater_service import update_ytdlp

        on_success = Mock()
        on_error = Mock()
        on_error_done = threading.Event()
        on_error.side_effect = lambda *_a, **_k: on_error_done.set()
        with patch(
            "youmudow.services.updater_service.run_capture", side_effect=FileNotFoundError("yt-dlp")
        ):
            update_ytdlp(on_success, on_error)

            assert on_error_done.wait(3), "the callback never fired"
        on_success.assert_not_called()
        on_error.assert_called_once()

    def test_missing_binary_falls_back_to_pip(self):
        from youmudow.services.updater_service import update_ytdlp

        pip_result = Mock()
        pip_result.returncode = 0
        pip_result.stderr = ""
        on_success = Mock()
        on_success_done = threading.Event()
        on_success.side_effect = lambda *_a, **_k: on_success_done.set()
        on_error = Mock()
        with (
            patch(
                "youmudow.services.updater_service.run_capture",
                side_effect=[FileNotFoundError("yt-dlp"), pip_result],
            ),
            patch("youmudow.services.updater_service.get_ytdlp_version", return_value="2026.4.1"),
        ):
            update_ytdlp(on_success, on_error)

            assert on_success_done.wait(3), "the callback never fired"
        on_success.assert_called_once_with("2026.4.1")
        on_error.assert_not_called()

    def test_missing_binary_and_pip_failure_report_both_attempts(self):
        from youmudow.services.updater_service import update_ytdlp

        on_success = Mock()
        on_error = Mock()
        on_error_done = threading.Event()
        on_error.side_effect = lambda *_a, **_k: on_error_done.set()
        with patch(
            "youmudow.services.updater_service.run_capture",
            side_effect=[FileNotFoundError("yt-dlp"), FileNotFoundError("no pip either")],
        ):
            update_ytdlp(on_success, on_error)

            assert on_error_done.wait(3), "the callback never fired"
        on_success.assert_not_called()
        on_error.assert_called_once()
        message = on_error.call_args[0][0]
        assert "self-update" in message
        assert "pip" in message
        assert "yt-dlp" in message
        assert "no pip either" in message

    def test_binary_and_pip_nonzero_report_both_attempts(self):
        from youmudow.services.updater_service import update_ytdlp

        binary_result = Mock()
        binary_result.returncode = 1
        binary_result.stderr = "self update refused"
        pip_result = Mock()
        pip_result.returncode = 1
        pip_result.stderr = "no matching distribution"
        on_success = Mock()
        on_error = Mock()
        on_error_done = threading.Event()
        on_error.side_effect = lambda *_a, **_k: on_error_done.set()
        with patch(
            "youmudow.services.updater_service.run_capture", side_effect=[binary_result, pip_result]
        ):
            update_ytdlp(on_success, on_error)

            assert on_error_done.wait(3), "the callback never fired"
        on_success.assert_not_called()
        on_error.assert_called_once()
        message = on_error.call_args[0][0]
        assert "self update refused" in message
        assert "no matching distribution" in message

    def test_update_failure_falls_back_to_pip(self):
        from youmudow.services.updater_service import update_ytdlp

        fail_result = Mock()
        fail_result.returncode = 1
        fail_result.stderr = "boom"
        pip_result = Mock()
        pip_result.returncode = 0
        on_success = Mock()
        on_success_done = threading.Event()
        on_success.side_effect = lambda *_a, **_k: on_success_done.set()
        on_error = Mock()
        with (
            patch(
                "youmudow.services.updater_service.run_capture",
                side_effect=[fail_result, pip_result],
            ),
            patch("youmudow.services.updater_service.get_ytdlp_version", return_value="2026.4.1"),
        ):
            update_ytdlp(on_success, on_error)

            assert on_success_done.wait(3), "the callback never fired"
        on_success.assert_called_once_with("2026.4.1")
        on_error.assert_not_called()


def test_a_failing_self_update_reports_the_error(monkeypatch):
    from youmudow.services import updater_service as updater

    def fake_run(args, **kwargs):
        if args[0].endswith("yt-dlp"):
            raise OSError("no binary")
        raise OSError("no pip")

    monkeypatch.setattr(updater, "run_capture", fake_run)
    errors = []

    updater.update_ytdlp(lambda message: None, errors.append)

    deadline = time.monotonic() + 3.0
    while not errors and time.monotonic() < deadline:
        time.sleep(0.01)
    assert errors and "no pip" in errors[0]


def test_a_frozen_build_does_not_fall_back_to_pip(monkeypatch):
    from youmudow.services import updater_service as updater

    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    result = Mock()
    result.returncode = 1
    result.stderr = "self update refused"
    on_success = Mock()
    on_error = Mock()
    done = threading.Event()
    on_error.side_effect = lambda *_a, **_k: done.set()
    with patch.object(updater, "run_capture", return_value=result) as run:
        updater.update_ytdlp(on_success, on_error)
        assert done.wait(3), "the callback never fired"
    on_success.assert_not_called()
    assert run.call_count == 1
    assert run.call_args[0][0] == ["yt-dlp", "-U"]
    message = on_error.call_args[0][0]
    assert "pip install" in message and "yt-dlp" in message
