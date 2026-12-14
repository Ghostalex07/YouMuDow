"""Unit tests for the window menu/language/update wiring."""

from unittest.mock import Mock, patch

from youmudow.ui.window_menu import WindowMenu


def _menu(**attrs):
    window = Mock()
    window._debug_mode = False
    window._config = Mock()
    window._config.get.return_value = False
    window._config.get_str.return_value = "auto"
    window._tk_root = Mock()
    window._paned_window = Mock()
    window._log_frame = Mock()
    window._log_terminal = Mock()
    window._debug_panel_visible = False
    for key, value in attrs.items():
        setattr(window, key, value)
    return WindowMenu(window), window


def test_set_language_without_config_is_a_noop():
    menu, window = _menu(_config=None)
    menu.set_language("es")
    window._set_status.assert_not_called()


def test_download_update_without_a_url_does_nothing():
    menu, _window = _menu(_update_url=None)
    with patch("youmudow.ui.window_menu.webbrowser.open") as open_:
        menu.download_update()
    open_.assert_not_called()


def test_update_available_sets_the_url_and_status():
    menu, window = _menu()
    menu.update_available(Mock(version="1.9.0", url="https://example.com"))
    assert window._update_url == "https://example.com"
    window._set_status.assert_called_once()


def test_check_updates_is_skipped_when_disabled():
    menu, window = _menu()
    window._config.get.return_value = False
    with patch("youmudow.ui.window_menu.run_in_background") as bg:
        menu.check_updates_on_start()
    bg.assert_not_called()


def test_check_updates_is_skipped_without_config():
    menu, _window = _menu(_config=None)
    with patch("youmudow.ui.window_menu.run_in_background") as bg:
        menu.check_updates_on_start()
    bg.assert_not_called()


def test_update_debug_visibility_bails_on_missing_widgets():
    menu, _window = _menu(_paned_window=None)
    menu.update_debug_visibility()  # must not raise


def _menu_window(**attrs):
    window = Mock()
    window._config = None
    window._update_url = None
    window._paned_window = None
    window._log_frame = None
    window._log_terminal = None
    window._debug_mode = False
    window._debug_panel_visible = False
    for key, value in attrs.items():
        setattr(window, key, value)
    return window


def test_setting_a_language_without_a_config_does_nothing():
    window = _menu_window()
    WindowMenu(window).set_language("es")
    window._set_status.assert_not_called()


def test_downloading_an_update_opens_the_stored_url(monkeypatch):
    window = _menu_window(_update_url="https://github.com/x/y/releases/tag/v2")
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)

    WindowMenu(window).download_update()

    assert opened == ["https://github.com/x/y/releases/tag/v2"]


def test_an_update_without_a_url_does_not_open_anything(monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    window = _menu_window()

    WindowMenu(window).download_update()

    assert opened == []


def test_an_available_update_is_remembered_and_reported():
    window = _menu_window()
    info = Mock(version="2.0", url="https://github.com/x/y/releases/tag/v2")

    WindowMenu(window).update_available(info)

    assert window._update_url == "https://github.com/x/y/releases/tag/v2"
    assert "2.0" in window._set_status.call_args.args[0]


def test_startup_update_checks_can_be_disabled(monkeypatch):
    config = Mock()
    config.get.return_value = False
    window = _menu_window(_config=config)
    started = []
    monkeypatch.setattr(
        "youmudow.ui.window_menu.run_in_background", lambda *a, **k: started.append(a)
    )

    WindowMenu(window).check_updates_on_start()

    assert started == []


def test_startup_update_checks_run_when_enabled(monkeypatch):
    config = Mock()
    config.get.return_value = True
    window = _menu_window(_config=config)
    started = []
    monkeypatch.setattr(
        "youmudow.ui.window_menu.run_in_background", lambda *a, **k: started.append(a)
    )

    WindowMenu(window).check_updates_on_start()

    assert started


def test_the_debug_panel_is_added_and_removed():
    paned = Mock()
    log_frame = Mock()
    terminal = Mock()
    window = _menu_window(
        _paned_window=paned,
        _log_frame=log_frame,
        _log_terminal=terminal,
        _debug_mode=True,
    )
    menu = WindowMenu(window)

    menu.update_debug_visibility()
    paned.add.assert_called_once_with(log_frame, weight=1)
    assert window._debug_panel_visible is True
    terminal.append.assert_called_once()

    window._debug_mode = False
    menu.update_debug_visibility()
    paned.forget.assert_called_once_with(log_frame)
    assert window._debug_panel_visible is False


def test_the_debug_panel_is_ignored_before_the_layout_exists():
    WindowMenu(_menu_window()).update_debug_visibility()


def test_downloading_an_update_opens_its_url(monkeypatch):
    opened = []
    monkeypatch.setattr("youmudow.ui.window_menu.webbrowser.open", opened.append)
    window = _menu_window()
    window._update_url = "https://github.com/x/y/releases/tag/v9"

    WindowMenu(window).download_update()

    assert opened == ["https://github.com/x/y/releases/tag/v9"]


def test_the_startup_check_runs_when_enabled(monkeypatch):
    window = _menu_window()
    window._config = Mock()
    window._config.get.return_value = True
    background = Mock()
    monkeypatch.setattr("youmudow.ui.window_menu.run_in_background", background)

    WindowMenu(window).check_updates_on_start()

    background.assert_called_once()
    done = background.call_args.args[2]
    done(None)
    done(Mock(version="9.9", url="https://x.test"))
    assert "9.9" in window._set_status.call_args.args[0]


def test_setting_a_language_saves_it_and_asks_for_a_restart():
    config = Mock()
    window = _menu_window(_config=config)

    WindowMenu(window).set_language("es")

    config.set.assert_called_once_with("language", "es")
    config.save.assert_called_once_with()
    assert "Restart" in window._set_status.call_args.args[0]


def test_the_startup_check_worker_queries_the_release_feed(monkeypatch):
    window = _menu_window(_config=Mock())
    window._config.get.return_value = True
    background = Mock()
    monkeypatch.setattr("youmudow.ui.window_menu.run_in_background", background)
    info = Mock(version="3.1", url="https://x.test/rel")
    monkeypatch.setattr("youmudow.ui.window_menu.check_for_update", lambda _version: info)

    WindowMenu(window).check_updates_on_start()

    worker, done = background.call_args.args[1], background.call_args.args[2]
    assert worker() is info
    done(info)
    assert window._update_url == "https://x.test/rel"
    assert "3.1" in window._set_status.call_args.args[0]
