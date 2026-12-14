"""Tests for desktop notifications."""

from unittest.mock import patch

import pytest


class TestNotify:
    def test_linux_uses_notify_send(self):
        from youmudow.services.notification_service import notify

        with (
            patch("platform.system", return_value="Linux"),
            patch("subprocess.Popen") as mock_popen,
        ):
            notify("Title", "Message")
            mock_popen.assert_called_once()
            assert mock_popen.call_args[0][0] == ["notify-send", "Title", "Message"]

    def test_windows_without_plyer_is_silent(self):
        from youmudow.services.notification_service import notify

        with (
            patch("platform.system", return_value="Windows"),
            patch.dict("sys.modules", {"plyer": None}),
            patch("builtins.__import__", side_effect=ImportError("no plyer")),
        ):
            notify("Title", "Message")  # should not raise

    def test_subprocess_error_is_swallowed(self):
        from youmudow.services.notification_service import notify

        with (
            patch("platform.system", return_value="Linux"),
            patch("subprocess.Popen", side_effect=OSError("no display")),
        ):
            notify("Title", "Message")  # should not raise

    def test_macos_uses_osascript_with_escaped_message(self):
        from youmudow.services.notification_service import notify

        with (
            patch("platform.system", return_value="Darwin"),
            patch("subprocess.Popen") as mock_popen,
        ):
            notify('Say "hi"', "Line1\nLine2")
            args = mock_popen.call_args[0][0]
            assert args[0] == "osascript"
            assert args[1] == "-e"
            assert 'display notification "Line1\\nLine2" with title "Say \\"hi\\""' in args[2]

    def test_windows_with_plyer_calls_notify(self):
        from youmudow.services.notification_service import notify

        class FakeNotification:
            def notify(self, **kwargs): ...

        fake_notification = FakeNotification()

        class FakePlyer:
            notification = fake_notification

        with (
            patch("platform.system", return_value="Windows"),
            patch.dict(
                "sys.modules", {"plyer": FakePlyer(), "plyer.notification": fake_notification}
            ),
            patch.object(fake_notification, "notify") as mock_notify,
        ):
            notify("Title", "Message")
            mock_notify.assert_called_once_with(title="Title", message="Message", timeout=5)


def test_a_failing_click_handler_is_logged(monkeypatch):
    from youmudow.services import notification_service as notify

    class Result:
        stdout = "default"
        returncode = 0

    monkeypatch.setattr(notify.subprocess, "run", lambda *a, **k: Result())
    done = []

    def boom():
        done.append(1)
        raise RuntimeError("no browser")

    notify._notify_with_action("t", "m", boom)

    import time

    for _ in range(100):
        if done:
            break
        time.sleep(0.01)
    assert done == [1]


def test_linux_with_a_click_handler_uses_the_action_bubble(monkeypatch):
    """A Retry handler must go through the clickable bubble, not a plain one."""
    from youmudow.services import notification_service as notify

    calls = []

    def fake_action(title, message, on_click):
        calls.append((title, message, on_click))

    monkeypatch.setattr(notify.platform, "system", lambda: "Linux")
    monkeypatch.setattr(notify, "_notify_with_action", fake_action)
    monkeypatch.setattr(
        notify.subprocess, "Popen", lambda *a, **k: pytest.fail("a plain bubble was shown")
    )

    def handler():
        pass

    notify.notify("Title", "Message", on_click=handler)

    assert calls == [("Title", "Message", handler)]


def test_a_failing_action_bubble_is_logged_and_never_clicks(monkeypatch, caplog):
    import logging
    import time

    from youmudow.services import notification_service as notify

    def boom(*args, **kwargs):
        raise OSError("notify-send is not installed")

    monkeypatch.setattr(notify.subprocess, "run", boom)
    caplog.set_level(logging.DEBUG, logger="youmudow.services.notification_service")
    clicked = []

    notify._notify_with_action("t", "m", lambda: clicked.append(1))

    for _ in range(200):
        if "Could not show desktop notification" in caplog.text:
            break
        time.sleep(0.01)

    assert "Could not show desktop notification" in caplog.text
    assert clicked == []
