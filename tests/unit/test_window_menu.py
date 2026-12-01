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
