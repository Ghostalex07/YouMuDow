"""The optional system tray icon."""

import sys
import types
from unittest.mock import Mock

from youmudow.ui.tray import TrayIcon


def _install_fake_pystray(monkeypatch):
    module = types.ModuleType("pystray")

    class MenuItem:
        def __init__(self, text, action=None, default=False):
            self.text = text
            self.action = action
            self.default = default

    class Menu(list):
        def __init__(self, *items):
            super().__init__(items)

    class Icon:
        def __init__(self, name, image, title, menu):
            self.name = name
            self.image = image
            self.title = title
            self.menu = menu
            self.stopped = False
            self.visible = False

        def run(self, setup=None):
            self.visible = True
            if setup is not None:
                setup(self)

        def stop(self):
            self.stopped = True

    module.MenuItem = MenuItem
    module.Menu = Menu
    module.Icon = Icon
    monkeypatch.setitem(sys.modules, "pystray", module)
    return module


def test_tray_degrades_without_pystray(monkeypatch):
    monkeypatch.setitem(sys.modules, "pystray", None)
    tray = TrayIcon(lambda: None, lambda: None, lambda: None, lambda: None)
    assert tray.start() is False
    assert tray.available is False


def test_tray_menu_labels_stop_and_callbacks(monkeypatch):
    _install_fake_pystray(monkeypatch)
    calls = []
    tray = TrayIcon(
        lambda: calls.append("show"),
        lambda: calls.append("quit"),
        lambda: calls.append("start"),
        lambda: None,
    )
    assert tray.start() is True
    assert tray.available is True
    icon = tray._icon
    assert [item.text for item in icon.menu] == ["Show", "Start downloads", "Quit"]
    for item in icon.menu:
        item.action()
    assert calls == ["show", "start", "quit"]
    tray.stop()
    assert icon.stopped is True
    assert tray._icon is None


def _tray(monkeypatch, icon):
    import sys
    import types

    fake = types.SimpleNamespace(
        Menu=lambda *items: items,
        MenuItem=lambda *args, **kwargs: args,
        Icon=lambda *args, **kwargs: icon,
    )
    monkeypatch.setitem(sys.modules, "pystray", fake)
    tray = TrayIcon(lambda: None, lambda: None, lambda: None, image_factory=lambda: object())
    return tray


def test_starting_twice_reuses_the_icon(monkeypatch):
    icon = Mock(visible=True)
    icon.run = lambda setup: setup(icon)
    tray = _tray(monkeypatch, icon)
    assert tray.start(timeout=1) is True
    assert tray.start(timeout=1) is True


def test_a_backend_that_is_not_installed_disables_the_tray(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "pystray", None)
    tray = TrayIcon(lambda: None, lambda: None, lambda: None)
    assert tray.start() is False


def test_an_icon_that_cannot_be_created_disables_the_tray(monkeypatch):
    import sys
    import types

    def explode(*_args, **_kwargs):
        raise RuntimeError("no display")

    fake = types.SimpleNamespace(Menu=lambda *i: i, MenuItem=lambda *a, **k: a, Icon=explode)
    monkeypatch.setitem(sys.modules, "pystray", fake)
    tray = TrayIcon(lambda: None, lambda: None, lambda: None)
    assert tray.start() is False


def test_a_backend_that_stops_immediately_disables_the_tray(monkeypatch):
    icon = Mock(visible=True)

    def explode(_setup):
        raise RuntimeError("crashed")

    icon.run = explode
    tray = _tray(monkeypatch, icon)
    assert tray.start(timeout=1) is False
    assert tray.available is False


def test_an_invisible_icon_disables_the_tray(monkeypatch):
    icon = Mock(visible=False)
    icon.run = lambda setup: setup(icon)
    tray = _tray(monkeypatch, icon)
    assert tray.start(timeout=1) is False


def test_stopping_an_icon_that_raises_is_tolerated(monkeypatch):
    icon = Mock(visible=True)
    icon.run = lambda setup: setup(icon)
    tray = _tray(monkeypatch, icon)
    assert tray.start(timeout=1) is True
    icon.stop.side_effect = RuntimeError("dead")
    tray.stop()
    assert tray.available is False


def test_stopping_without_an_icon_does_nothing():
    TrayIcon(lambda: None, lambda: None, lambda: None).stop()


def test_stopping_a_secondary_icon_tolerates_a_dead_backend():
    from unittest.mock import Mock

    from youmudow.ui.tray import TrayIcon

    tray = TrayIcon(on_show=lambda: None, on_quit=lambda: None, on_start_queue=lambda: None)
    icon = Mock()
    icon.stop.side_effect = RuntimeError("dead")

    tray._stop_icon(icon)


def test_the_tray_offers_pause_and_open_folder_when_available(monkeypatch):
    _install_fake_pystray(monkeypatch)
    calls = []
    tray = TrayIcon(
        lambda: calls.append("show"),
        lambda: calls.append("quit"),
        lambda: calls.append("start"),
        on_toggle_pause=lambda: calls.append("pause"),
        on_open_folder=lambda: calls.append("folder"),
    )

    assert tray.start() is True

    labels = [item.text for item in tray._icon.menu]
    assert "Pause or resume" in labels
    assert "Open downloads folder" in labels
    for item in tray._icon.menu:
        item.action()
    assert calls == ["show", "start", "pause", "folder", "quit"]
