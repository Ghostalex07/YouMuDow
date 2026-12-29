"""Unit tests for the window command mixin."""

from pathlib import Path
from unittest.mock import Mock, patch

from youmudow.ui.window_commands import WindowCommandsMixin


def _window(**attrs):
    window = Mock(spec=WindowCommandsMixin)
    window._search_bar = None
    window._log_terminal = None
    window._thumbnail_cache = None
    window._controller = Mock()
    window._tk_root = Mock()
    window._schedule = Mock()
    window._set_status = Mock()
    for key, value in attrs.items():
        setattr(window, key, value)
    return window


def test_the_clipboard_check_needs_a_search_bar():
    window = _window()
    with patch("youmudow.ui.window_commands.check_clipboard") as check:
        WindowCommandsMixin._check_clipboard_on_start(window)
    check.assert_not_called()


def test_the_clipboard_check_feeds_the_search_box():
    search_bar = Mock()
    window = _window(_search_bar=search_bar)
    with patch("youmudow.ui.window_commands.check_clipboard") as check:
        WindowCommandsMixin._check_clipboard_on_start(window)
    check.assert_called_once_with(window._tk_root, search_bar.search_var.set)


def test_the_startup_and_maintenance_commands_delegate():
    window = _window()
    with (
        patch("youmudow.ui.window_commands.check_ytdlp") as ytdlp,
        patch("youmudow.ui.window_commands.repair_environment") as repair,
        patch("youmudow.ui.window_commands.install_ytdlp_update") as install,
        patch("youmudow.ui.window_commands.show_ytdlp_version") as version,
        patch("youmudow.ui.window_commands.show_about") as about,
    ):
        WindowCommandsMixin._check_ytdlp_on_start(window)
        WindowCommandsMixin._on_repair_youtube(window)
        WindowCommandsMixin._on_update_ytdlp(window)
        WindowCommandsMixin._on_show_ytdlp_version(window)
        WindowCommandsMixin._on_about(window)

    ytdlp.assert_called_once_with(window._schedule, window._set_status)
    repair.assert_called_once_with(window._schedule, window._set_status)
    install.assert_called_once_with(window._schedule, window._set_status)
    version.assert_called_once_with(window._schedule, window._set_status)
    about.assert_called_once_with(window._schedule, window._set_status)


def test_exporting_logs_without_a_terminal_does_nothing():
    window = _window()
    with patch("youmudow.ui.window_commands.export_logs") as export:
        WindowCommandsMixin._on_export_logs(window)
    export.assert_not_called()


def test_exporting_logs_with_a_terminal_delegates():
    terminal = Mock()
    window = _window(_log_terminal=terminal)
    with patch("youmudow.ui.window_commands.export_logs") as export:
        WindowCommandsMixin._on_export_logs(window)
    export.assert_called_once_with(terminal, window._set_status)


def test_clearing_without_a_cache_does_nothing():
    window = _window()
    WindowCommandsMixin._on_clear_thumbnail_cache(window)
    window._set_status.assert_not_called()


def test_clearing_the_cache_reports_it():
    cache = Mock()
    window = _window(_thumbnail_cache=cache)
    WindowCommandsMixin._on_clear_thumbnail_cache(window)
    cache.clear.assert_called_once_with()
    assert "Thumbnail cache cleared" in window._set_status.call_args.args[0]


def test_opening_the_folder_reports_the_path_when_it_fails():
    window = _window()
    window._controller.get_output_path.return_value = Path("/tmp/out")
    with patch("youmudow.ui.window_commands.open_output_folder", return_value=False):
        WindowCommandsMixin._on_open_folder(window)
    assert str(Path("/tmp/out")) in window._set_status.call_args.args[0]


def test_opening_the_folder_stays_quiet_when_it_works():
    window = _window()
    with patch("youmudow.ui.window_commands.open_output_folder", return_value=True):
        WindowCommandsMixin._on_open_folder(window)
    window._set_status.assert_not_called()


def test_choosing_an_output_folder_does_nothing_when_cancelled():
    window = _window()
    with patch("youmudow.ui.window_commands.choose_output_folder", return_value=""):
        WindowCommandsMixin._on_set_output(window)
    window._controller.set_output_path.assert_not_called()


def test_choosing_an_output_folder_stores_it():
    window = _window()
    with patch("youmudow.ui.window_commands.choose_output_folder", return_value="/tmp/new"):
        WindowCommandsMixin._on_set_output(window)
    window._controller.set_output_path.assert_called_once_with(Path("/tmp/new"))


def test_the_menu_callbacks_delegate():
    window = _window()
    window._menu = Mock()
    WindowCommandsMixin._on_set_language(window, "es")
    WindowCommandsMixin._on_download_update(window)
    WindowCommandsMixin._on_update_available(window, "info")
    WindowCommandsMixin._check_updates_on_start(window)
    WindowCommandsMixin._update_debug_visibility(window)
    window._menu.set_language.assert_called_once_with("es")
    window._menu.download_update.assert_called_once_with()
    window._menu.update_available.assert_called_once_with("info")
    window._menu.check_updates_on_start.assert_called_once_with()
    window._menu.update_debug_visibility.assert_called_once_with()


def test_the_library_actions_delegate():
    window = _window()
    window._actions = Mock()
    window._actions.scan_folder.return_value = ["a"]
    window._actions.import_files.return_value = 2
    window._actions.check_library.return_value = ["gone"]
    window._actions.requeue_missing.return_value = 1
    window._actions.import_urls_text.return_value = 3

    assert WindowCommandsMixin._on_scan_folder(window) == ["a"]
    assert WindowCommandsMixin._on_import_files(window, ["a"]) == 2
    assert WindowCommandsMixin._on_check_library(window) == ["gone"]
    assert WindowCommandsMixin._on_requeue_missing(window) == 1
    assert WindowCommandsMixin._import_urls_text(window, "text") == 3
    WindowCommandsMixin._on_import_urls(window)
    window._actions.import_urls.assert_called_once_with()


def test_finding_no_duplicates_reports_it():
    window = _window()
    window._controller.find_duplicates.return_value = []

    WindowCommandsMixin._on_find_duplicates(window)

    assert "No duplicates" in window._set_status.call_args.args[0]


def test_declining_the_duplicate_cleanup_changes_nothing():
    window = _window()
    group = Mock(reclaim_bytes=10, extras=[1, 2])
    window._controller.find_duplicates.return_value = [group]

    with patch("youmudow.ui.window_commands.messagebox.askyesno", return_value=False):
        WindowCommandsMixin._on_find_duplicates(window)

    window._controller.delete_duplicates.assert_not_called()


def test_accepting_the_duplicate_cleanup_deletes_and_reports():
    window = _window()
    group = Mock(reclaim_bytes=10, extras=[1, 2])
    window._controller.find_duplicates.return_value = [group]
    window._controller.delete_duplicates.return_value = (2, 4096)

    with patch("youmudow.ui.window_commands.messagebox.askyesno", return_value=True):
        WindowCommandsMixin._on_find_duplicates(window)

    window._controller.delete_duplicates.assert_called_once()
    assert window._controller.delete_duplicates.call_args.args == ([group],)
    assert callable(window._controller.delete_duplicates.call_args.kwargs["on_warning"])
    assert "Deleted 2 file(s)" in window._set_status.call_args.args[0]
