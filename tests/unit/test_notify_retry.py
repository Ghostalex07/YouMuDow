"""Notifications with an action button: retry from the bubble."""

import platform
import threading
from unittest.mock import Mock

from youmudow.services import notification_service


def _wait_for(predicate, timeout=2.0):
    event = threading.Event()
    deadline = timeout
    while deadline > 0:
        if predicate():
            event.set()
            return True
        threading.Event().wait(0.01)
        deadline -= 0.01
    return event.is_set()


def test_linux_notification_offers_a_retry_action(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return Mock(stdout="default\n", returncode=0)

    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(notification_service.subprocess, "run", fake_run)

    clicked = []
    notification_service.notify("YouMuDow", "Failed: song", on_click=lambda: clicked.append(True))

    assert _wait_for(lambda: clicked)
    assert calls and "--action=default=Retry" in calls[0]
    assert "--wait" in calls[0]


def test_linux_notification_without_click_does_nothing(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return Mock(stdout="", returncode=0)

    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(notification_service.subprocess, "run", fake_run)

    clicked = []
    notification_service.notify("YouMuDow", "Failed: song", on_click=lambda: clicked.append(True))

    assert _wait_for(lambda: calls)
    assert clicked == []


def test_plain_notification_does_not_block(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append(args)
        return Mock()

    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(notification_service.subprocess, "Popen", fake_popen)

    notification_service.notify("YouMuDow", "Downloaded: song")

    assert calls and "--action=default=Retry" not in calls[0]
