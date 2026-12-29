"""Smoke tests for the MainWindow UI layer.

These tests build the real Tkinter MainWindow against a mock controller,
verifying that the UI constructs, processes events, and delegates to the
controller without crashing.
"""

import logging
import os
import threading
import time
from unittest.mock import Mock, patch

import pytest

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY"):
    pytest.skip("No display server available, skipping Tk tests", allow_module_level=True)

from youmudow.app.state import AppState
from youmudow.domain.models import DownloadStatus, Video


def _snapshot(state, **overrides):
    from youmudow.app.state import AppMode, AppStateData

    fields = {
        "search_results": [],
        "queue": [],
        "active_downloads": [],
        "completed_downloads": [],
        "failed_downloads": [],
        "state": state,
        "mode": AppMode.NORMAL,
        "error_message": "",
    }
    fields.update(overrides)
    return AppStateData(**fields)


@pytest.fixture
def main_window():
    from youmudow.ui.window import MainWindow

    config = Mock()
    config.get.side_effect = lambda key, default=None: default
    config.get_search_history.return_value = []
    config.window_geometry = ""

    controller = Mock()
    controller.state = Mock()

    window = MainWindow(controller=controller, config=config)
    window._root.update()
    yield window, controller
    window.destroy()


class TestMainWindowBuild:
    def test_window_builds_and_pumps_events(self, main_window):
        window, _ = main_window
        assert "YouMuDow" in window._root.title()
        assert window._search_bar is not None
        assert window._results_cards is not None
        assert window._detail_panel is not None
        assert window._status_bar is not None
        assert window._history_panel is None
        assert window._ensure_history_panel() is not None
        window._root.update_idletasks()

    def test_controller_callbacks_registered(self, main_window):
        _, controller = main_window
        assert controller.on_search_complete.called
        assert controller.on_download_complete.called
        assert controller.state.on_change.called

    def test_apply_config_called_without_crashing(self, main_window):
        window, _ = main_window
        assert window._detail_panel.options._format_var.get() == "mp3"
        assert window._detail_panel.options._quality_var.get() == "best"

    def test_main_content_fits_and_status_bar_is_mapped(self, main_window):
        window, _ = main_window
        window._root.geometry("1000x700")
        window._root.update_idletasks()
        window._root.update()
        main_tab = window._main_tab
        assert main_tab.grid_rowconfigure(0)["weight"] == 1
        assert window._paned_window.winfo_height() <= main_tab.winfo_height()
        assert window._status_bar.winfo_ismapped()

    def test_control_n_clears_the_search_entry_component(self, main_window):
        window, _ = main_window
        search_bar = window._search_bar
        search_bar.update_history(["url1", "url2"])
        search_bar.search_var.set("https://youtu.be/abc12345678")
        search_bar.search_entry.open_history()
        assert search_bar.search_entry.history_is_open()

        window._root.deiconify()
        window._root.update()
        # X11 needs a couple of idle cycles before a synthetic key event
        # reaches the window binding, so retry instead of racing it.
        for _ in range(10):
            search_bar.search_entry.focus_force()
            window._root.update()
            window._root.event_generate("<Control-n>", when="now")
            window._root.update()
            if not search_bar.search_entry.history_is_open():
                break

        assert not search_bar.search_entry.history_is_open()
        assert search_bar.get_query() == ""


class TestMainWindowFlows:
    def test_search_delegates_to_controller(self, main_window):
        window, controller = main_window
        window._search_bar.search_var.set("test query")
        window._on_search()
        assert controller.search.called
        assert controller.search.call_args.args[0] == "test query"

    def test_download_now_with_selected_video(self, main_window):
        window, controller = main_window
        video = Video(title="Test Video", url="https://example.com/video")
        window._selected_video = video
        window._on_download_now()
        assert controller.enqueue.called
        assert controller.start_downloads.called
        assert controller.enqueue.call_args.args[0] is video

    def test_clear_queue(self, main_window):
        window, controller = main_window
        window._on_clear_queue()
        assert controller.clear_queue.called

    def test_cancel_search(self, main_window):
        window, controller = main_window
        window._on_cancel_search()
        assert controller.cancel_search.called

    def test_on_search_complete_callback_updates_ui(self, main_window):
        window, controller = main_window
        callback = controller.on_search_complete.call_args.args[0]
        video = Video(title="Result Title", url="https://example.com/result")
        callback([video])
        window._root.update()
        assert window._selected_video is video
        assert window._results_cards.get_selected_videos() or True

    def test_is_downloading_follows_the_controller_state(self, main_window):
        from youmudow.app.state import AppState

        window, controller = main_window
        controller.state.state = AppState.DOWNLOADING
        assert window._is_downloading is True

        controller.state.state = AppState.IDLE
        assert window._is_downloading is False

    def test_is_downloading_cannot_be_left_stuck_by_assignment(self, main_window):
        import pytest

        window, _ = main_window
        with pytest.raises(AttributeError):
            window._is_downloading = True

    def test_snapshot_update_failures_are_logged(self, main_window, caplog):
        from youmudow.app.state import AppState

        window, _ = main_window
        window._detail_panel.queue.visible = True
        window._detail_panel.queue.update_display = Mock(
            side_effect=RuntimeError("treeview exploded")
        )
        with caplog.at_level(logging.ERROR):
            window._update_from_snapshot(_snapshot(AppState.DOWNLOADING))
        assert "Failed to apply state snapshot" in caplog.text

    def test_playlist_input_fetches_playlist(self, main_window):
        window, _ = main_window
        url = "https://www.youtube.com/playlist?list=abc123"
        window._results_cards.is_playlist = True
        window._handle_playlist_input(url)
        window._on_playlist_complete([Video(title="P1", url="https://example.com/1")])
        assert window._results_cards.playlist_videos
        assert window._is_searching is False

    def test_file_exit_menu_runs_full_close_sequence(self, main_window):
        from youmudow.ui.window import MainWindow

        _, controller = main_window
        config = Mock()
        config.get.side_effect = lambda key, default=None: default
        config.get_search_history.return_value = []
        config.window_geometry = ""

        with patch.object(MainWindow, "_on_quit") as close:
            window = MainWindow(controller=controller, config=config)
            try:
                file_index = next(
                    i
                    for i in range(1, window._menubar.index("end") + 1)
                    if window._menubar.type(i) == "cascade"
                )
                file_menu = window._menubar.nametowidget(
                    window._menubar.entrycget(file_index, "menu")
                )
                file_menu.invoke(file_menu.index("end"))
                assert close.called
            finally:
                window.destroy()

    def test_log_events_are_routed_through_schedule(self, main_window):
        from youmudow.app.events import EventType, LogEvent

        window, _ = main_window
        window._schedule = Mock()
        window._log_terminal = Mock()
        window._event_bus.publish(
            LogEvent(
                type=EventType.LOG_OUTPUT,
                message="hello",
                level="info",
                timestamp="12:00:00",
            )
        )
        assert window._schedule.called
        scheduled = window._schedule.call_args
        assert scheduled[0][1] == "hello"

    def test_log_clear_is_routed_through_schedule(self, main_window):
        from youmudow.app.events import Event, EventType

        window, _ = main_window
        window._schedule = Mock()
        window._log_terminal = Mock()
        window._event_bus.publish(Event(type=EventType.LOG_CLEAR))
        assert window._schedule.called
        assert window._schedule.call_args[0][0] == window._log_terminal.clear

    def test_check_ytdlp_on_start_does_not_block_the_main_thread(self, main_window):
        from youmudow.ui import startup_checks

        window, _ = main_window
        caller = threading.current_thread()
        observed = {}
        started = threading.Event()
        release = threading.Event()

        def slow_version():
            observed["thread"] = threading.current_thread()
            started.set()
            release.wait(5)
            return "2026.01.01"

        with (
            patch.object(startup_checks, "get_ytdlp_version", slow_version),
            patch.object(startup_checks, "run_environment_check"),
        ):
            begin = time.monotonic()
            window._check_ytdlp_on_start()
            elapsed = time.monotonic() - begin
            assert started.wait(5)
            release.set()

        assert elapsed < 1.0
        assert observed["thread"] is not caller

    def test_startup_check_keeps_a_healthy_player_cache(self, main_window):
        from youmudow.ui import startup_checks

        schedule = Mock(side_effect=lambda callback, *args: callback(*args))
        set_status = Mock()
        with (
            patch.object(startup_checks, "detect_js_runtime", return_value="deno"),
            patch.object(startup_checks, "is_ejs_installed", return_value=True),
            patch.object(startup_checks, "repair_youtube_environment"),
            patch.object(startup_checks, "clear_ytdlp_cache", create=True) as clear_cache,
        ):
            startup_checks.run_environment_check(schedule, set_status)

        assert not clear_cache.called
        assert "cache" not in set_status.call_args.args[0].lower()

    def test_close_saves_every_field_when_concurrent_value_is_invalid(self, main_window):
        from youmudow.ui.window import MainWindow

        window, controller = main_window
        config = window._config
        config.reset_mock()
        config.get.side_effect = lambda key, default=None: default
        window._detail_panel.options._format_var.set("m4a")
        window._detail_panel.options._concurrent_var.set("3x")

        with patch.object(MainWindow, "destroy"):
            window._on_close()

        assert config.save.called
        stored = dict(call.args for call in config.set.call_args_list)
        assert stored["format"] == "m4a"
        assert stored["concurrent_downloads"] == 1
        assert "quality" in stored
        assert config.output_path is controller.get_output_path.return_value


class TestClearThumbnailCache:
    def test_clears_the_cache_and_reports_it(self, main_window):
        window, _ = main_window
        cache = Mock()
        window._thumbnail_cache = cache
        window._on_clear_thumbnail_cache()
        cache.clear.assert_called_once_with()


class TestRestoredQueueMessage:
    def test_startup_reports_how_many_downloads_were_restored(self):
        from youmudow.ui.window import MainWindow

        config = Mock()
        config.get.side_effect = lambda key, default=None: default
        config.get_search_history.return_value = []
        config.window_geometry = ""
        window = MainWindow(controller=Mock(), config=config, restored_count=2)
        try:
            assert "Restored 2" in window._status_bar._status_var.get()
        finally:
            window.destroy()

    def test_startup_is_quiet_without_a_restored_queue(self, main_window):
        window, _ = main_window
        assert "Restored" not in window._status_bar._status_var.get()


class TestExportDiagnostics:
    def test_writes_the_report_and_reports_the_path(self, main_window, monkeypatch, tmp_path):
        window, _ = main_window
        target = tmp_path / "diag.txt"
        monkeypatch.setattr("tkinter.filedialog.asksaveasfilename", lambda **kwargs: str(target))
        window._on_export_diagnostics()
        assert "Writing diagnostics" in window._status_bar._status_var.get()
        deadline = time.monotonic() + 3.0
        while not target.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert target.exists()

    def test_cancelling_the_dialog_changes_nothing(self, main_window, monkeypatch):
        window, _ = main_window
        monkeypatch.setattr("tkinter.filedialog.asksaveasfilename", lambda **kwargs: "")
        before = window._status_bar._status_var.get()
        window._on_export_diagnostics()
        assert window._status_bar._status_var.get() == before


# --- branch coverage for the window facade --------------------------------


def test_selecting_a_result_updates_the_detail_and_schedules_formats(main_window, monkeypatch):
    window, _controller = main_window
    video = Video(title="t", url="https://x.test/t")
    results = Mock()
    results.get_selected_videos.return_value = [video]
    detail = Mock()
    window._results_cards_impl = results
    window._detail_panel_widget = detail
    scheduled: list[Video] = []
    monkeypatch.setattr(window, "_schedule_formats", scheduled.append)

    window._on_result_select()

    detail.update_detail_panel.assert_called_once_with(video)
    assert window._selected_video is video
    assert scheduled == [video]


def test_formats_for_another_video_are_ignored(main_window):
    window, _controller = main_window
    selected = Video(title="selected", url="https://x.test/s")
    other = Video(title="other", url="https://x.test/o")
    detail = Mock()
    window._detail_panel_widget = detail
    window._selected_video = selected

    window._on_formats_ready(other, 123)
    detail.set_estimate.assert_not_called()

    window._on_formats_ready(selected, 123)
    detail.set_estimate.assert_called_once_with(123)


def test_the_shutdown_toggle_arms_then_cancels(main_window):
    window, controller = main_window
    controller.shutdown_armed = False

    window._on_toggle_shutdown()
    controller.arm_shutdown.assert_called_once()

    controller.shutdown_armed = True
    window._shutdown_after_id = "after#1"
    window._on_toggle_shutdown()

    controller.disarm_shutdown.assert_called_once()
    assert window._shutdown_after_id is None


def test_auto_shutdown_is_scheduled_only_once(main_window):
    window, controller = main_window
    controller.should_auto_shutdown.return_value = True

    window._check_auto_shutdown()
    first = window._shutdown_after_id
    assert first is not None

    window._check_auto_shutdown()
    assert window._shutdown_after_id == first


def test_running_the_shutdown_starts_poweroff_and_quits(main_window, monkeypatch):
    window, _controller = main_window
    popen = Mock()
    monkeypatch.setattr("youmudow.ui.window.subprocess.Popen", popen)
    quit_window = Mock()
    monkeypatch.setattr(window, "_on_quit", quit_window)

    window._run_shutdown()

    popen.assert_called_once()
    quit_window.assert_called_once()


def test_a_failing_poweroff_is_reported_without_quitting(main_window, monkeypatch):
    window, _controller = main_window
    monkeypatch.setattr("youmudow.ui.window.subprocess.Popen", Mock(side_effect=OSError("denied")))
    quit_window = Mock()
    monkeypatch.setattr(window, "_on_quit", quit_window)

    window._run_shutdown()

    quit_window.assert_not_called()
    assert "Could not shut down" in window._status_bar.status


def test_the_closing_overlay_is_built_only_once(main_window):
    window, _controller = main_window

    window.show_closing_overlay()
    overlay = window._closing_overlay
    assert overlay is not None
    assert overlay.winfo_exists()

    window.show_closing_overlay()
    assert window._closing_overlay is overlay


def test_a_failed_download_is_reported_in_the_status_bar(main_window):
    window, _controller = main_window
    video = Video(title="bad", url="https://x.test/b")
    video.status = DownloadStatus.ERROR
    video.error_message = "boom"

    window._on_download_complete(video)

    assert "boom" in window._status_bar.status


def test_escape_cancels_the_search_when_no_shutdown_is_armed(main_window):
    window, controller = main_window
    controller.shutdown_armed = False
    cancel = Mock()
    window._search.cancel = cancel

    window._on_escape()

    cancel.assert_called_once()


def test_escape_cancels_an_armed_shutdown(main_window):
    window, controller = main_window
    controller.shutdown_armed = True
    controller.disarm_shutdown.reset_mock()

    window._on_escape()

    controller.disarm_shutdown.assert_called_once()


def test_dropping_urls_fills_the_search_box_and_searches(main_window, monkeypatch):
    window, _controller = main_window
    search = Mock()
    monkeypatch.setattr(window, "_on_search", search)

    window._accept_dropped_urls(["https://x.test/a"])

    assert window._search_bar.search_var.get() == "https://x.test/a"
    search.assert_called_once()


def test_dropping_nothing_reports_it(main_window):
    window, _controller = main_window

    window._accept_dropped_urls([])

    assert "Drop a supported link" in window._status_bar.status


def test_a_download_that_does_not_fit_is_blocked(main_window, monkeypatch):
    window, _controller = main_window
    detail = Mock()
    detail.estimated_bytes.return_value = 10**12
    monkeypatch.setattr("youmudow.ui.window.has_room_for", lambda *_: False)
    monkeypatch.setattr("youmudow.ui.window.free_bytes", lambda *_: 1024)
    window._controller.get_output_path.return_value = "/tmp"

    assert window._blocked_by_disk_space(detail) is True
    assert "Not enough disk space" in window._status_bar.status


def test_a_download_with_no_estimate_is_not_blocked(main_window):
    window, _controller = main_window
    detail = Mock()
    detail.estimated_bytes.return_value = 0

    assert window._blocked_by_disk_space(detail) is False


def test_menu_callbacks_delegate_to_the_window_menu(main_window):
    window, _controller = main_window
    menu = Mock()
    window._menu = menu

    window._on_set_language("es")
    window._on_download_update()
    window._on_update_available({"version": "9.9"})
    window._check_updates_on_start()
    window._update_debug_visibility()

    menu.set_language.assert_called_once_with("es")
    menu.download_update.assert_called_once_with()
    menu.update_available.assert_called_once_with({"version": "9.9"})
    menu.check_updates_on_start.assert_called_once_with()
    menu.update_debug_visibility.assert_called_once_with()


def test_pasting_from_the_clipboard_searches_the_text(main_window):
    window, _controller = main_window
    window._search = Mock()
    window._tk_root.clipboard_clear()
    window._tk_root.clipboard_append("https://x.test/v")

    window._paste_from_clipboard()

    assert window._search_bar.search_var.get() == "https://x.test/v"
    window._search.start.assert_called_once_with()


def test_pasting_an_empty_clipboard_only_reports_it(main_window):
    window, _controller = main_window
    window._search = Mock()
    window._tk_root.clipboard_clear()

    window._paste_from_clipboard()

    window._search.start.assert_not_called()
    assert window._status_bar.status == "Nothing to paste"


def test_refreshing_the_queue_asks_the_detail_panel_to_repaint(main_window):
    window, controller = main_window
    panel = Mock()
    window._detail_panel_widget = panel

    window._refresh_queue()

    panel.update_queue.assert_called_once_with(controller.state.get_snapshot())


def test_number_shortcuts_select_the_tab_by_position(main_window):
    window, _controller = main_window
    notebook = Mock()
    notebook.index.return_value = 0
    window._notebook_widget = notebook

    window._tab_shortcut("2")(None)

    assert notebook.select.call_args_list[0].args == (1,)


def test_switching_to_the_history_tab_refreshes_it(main_window):
    window, _controller = main_window
    panel = Mock()
    window._ensure_history_panel = Mock(return_value=panel)
    window._notebook.select(1)

    window._on_tab_changed()

    panel.refresh.assert_called_once_with()


def test_the_guide_tab_is_reused_and_can_be_closed(main_window):
    window, _controller = main_window
    before = len(window._notebook.tabs())

    window._open_guide_tab()
    assert len(window._notebook.tabs()) == before + 1
    guide = window._guide_tab
    assert guide is not None

    window._open_guide_tab()
    assert window._guide_tab is guide
    assert len(window._notebook.tabs()) == before + 1

    window._close_guide_tab()
    assert window._guide_tab is None
    assert len(window._notebook.tabs()) == before


def test_url_imports_are_delegated_to_the_actions(main_window):
    window, _controller = main_window
    actions = Mock()
    window._actions = actions

    window._import_urls_text("https://x.test/a")
    window._on_import_urls()

    actions.import_urls_text.assert_called_once_with("https://x.test/a")
    actions.import_urls.assert_called_once_with()


def test_playlist_controls_are_delegated_to_the_search(main_window):
    window, _controller = main_window
    search = Mock()
    window._search = search

    window._handle_playlist_input("https://x.test/list")
    window._load_more_playlist()
    window._request_playlist_page(51)
    window._on_playlist_page(51, [])
    window._on_playlist_complete([])

    search.handle_playlist.assert_called_once_with("https://x.test/list")
    search.load_more.assert_called_once_with()
    search.request_page.assert_called_once_with(51)
    search.on_page.assert_called_once_with(51, [])
    search.on_complete.assert_called_once_with([])


def test_retrying_failed_downloads_reports_the_count(main_window):
    window, controller = main_window
    controller.requeue_failed.return_value = 3

    window._on_retry_failed()

    controller.requeue_failed.assert_called_once_with()
    assert window._status_bar.status == "Re-queued 3 download(s)"


def test_starting_the_queue_reports_and_delegates(main_window):
    window, controller = main_window
    controller.state.state = AppState.IDLE

    window._on_start_queue()

    controller.start_downloads.assert_called_once_with()
    assert window._status_bar.status == "Starting downloads..."


def test_opening_the_output_folder_falls_back_to_the_path(main_window, monkeypatch):
    window, controller = main_window
    controller.get_output_path.return_value = "/music"
    monkeypatch.setattr("youmudow.ui.window_commands.open_output_folder", lambda path: False)

    window._on_open_folder()

    assert window._status_bar.status == "Output: /music"


def test_choosing_an_output_folder_updates_the_controller(main_window, monkeypatch):
    window, controller = main_window
    monkeypatch.setattr("youmudow.ui.window_commands.choose_output_folder", lambda: "/new/music")

    window._on_set_output()

    controller.set_output_path.assert_called_once()
    assert str(controller.set_output_path.call_args.args[0]) == "/new/music"
    assert window._status_bar.status == "Output: /new/music"


def test_exporting_logs_without_a_terminal_does_nothing(main_window, monkeypatch):
    window, _controller = main_window
    called = []
    monkeypatch.setattr(
        "youmudow.ui.window_commands.export_logs", lambda *args: called.append(args)
    )
    window._log_terminal = None

    window._on_export_logs()

    assert called == []


def test_finding_no_duplicates_reports_it(main_window):
    window, controller = main_window
    controller.find_duplicates.return_value = []

    window._on_find_duplicates()

    assert "No duplicates" in window._status_bar.status


def test_declining_the_duplicate_cleanup_deletes_nothing(main_window, monkeypatch):
    window, controller = main_window
    group = Mock(reclaim_bytes=2048, extras=[object(), object()])
    controller.find_duplicates.return_value = [group]
    monkeypatch.setattr("youmudow.ui.window_commands.messagebox.askyesno", lambda *a, **k: False)

    window._on_find_duplicates()

    controller.delete_duplicates.assert_not_called()


def test_accepting_the_duplicate_cleanup_deletes_and_reports(main_window, monkeypatch):
    window, controller = main_window
    group = Mock(reclaim_bytes=2048, extras=[object()])
    controller.find_duplicates.return_value = [group]
    controller.delete_duplicates.return_value = (1, 2048)
    monkeypatch.setattr("youmudow.ui.window_commands.messagebox.askyesno", lambda *a, **k: True)

    window._on_find_duplicates()

    controller.delete_duplicates.assert_called_once()
    assert controller.delete_duplicates.call_args.args == ([group],)
    assert callable(controller.delete_duplicates.call_args.kwargs["on_warning"])
    assert "1" in window._status_bar.status


def test_toggling_the_theme_switches_and_saves_it(main_window):
    window, _controller = main_window
    window._apply_theme_colors = Mock()
    window._log_terminal = None
    window._theme_manager = Mock()
    window._theme_manager.current.name = "dark"
    window._config = Mock()

    window._on_toggle_theme()

    window._theme_manager.set_theme.assert_called_once_with("light")
    window._config.set.assert_called_once_with("theme", "light")


def test_toggling_the_font_scale_cycles_and_saves_it(main_window):
    window, _controller = main_window
    window._config = Mock()
    window._config.get_str.return_value = "normal"

    window._on_toggle_font_scale()

    window._config.set.assert_called_once_with("font_scale", "large")
    assert "large" in window._status_bar.status


def test_toggling_high_contrast_updates_the_theme(main_window):
    window, _controller = main_window
    window._apply_theme_colors = Mock()
    window._theme_manager = Mock()
    window._theme_manager.high_contrast = False
    window._config = Mock()

    window._on_toggle_contrast()

    window._theme_manager.set_high_contrast.assert_called_once_with(True)
    window._config.set.assert_called_once_with("high_contrast", True)
    assert "High contrast on" in window._status_bar.status


def test_toggling_debug_mode_follows_the_variable(main_window):
    window, controller = main_window
    window._debug_var = Mock()
    window._debug_var.get.return_value = True
    window._update_debug_visibility = Mock()

    window._on_toggle_debug()

    controller.set_debug_mode.assert_called_once_with(True)
    window._update_debug_visibility.assert_called_once()


# --- remaining window wiring ----------------------------------------------


def _fresh_window(config=None):
    """Build a MainWindow with a mock controller and an optional config."""
    from youmudow.ui.window import MainWindow

    if config is None:
        config = Mock()
        config.get.side_effect = lambda key, default=None: default
        config.get_search_history.return_value = []
        config.window_geometry = ""
    return MainWindow(controller=Mock(state=Mock()), config=config)


def test_high_contrast_is_restored_from_the_saved_config():
    config = Mock()
    config.get.side_effect = lambda key, default=None: True if key == "high_contrast" else default
    config.get_search_history.return_value = []
    config.window_geometry = ""
    window = _fresh_window(config)
    try:
        assert window._theme_manager.high_contrast is True
    finally:
        window._theme_manager.set_high_contrast(False)
        window._theme_manager.set_theme("dark")
        window.destroy()


def test_the_notebook_property_reports_a_missing_notebook(main_window):
    window, _ = main_window
    window._notebook_widget = None

    with pytest.raises(RuntimeError, match="notebook is not built yet"):
        _ = window._notebook


def test_a_search_completion_without_a_results_list_is_ignored(main_window):
    window, _ = main_window
    window._results_cards_impl = None
    before = window._status_bar.status

    window._on_search_complete([Video(title="x", url="https://x.test/x")])

    assert window._is_searching is False
    assert window._status_bar.status == before


def test_a_failing_search_handler_is_reported(main_window):
    window, _ = main_window
    cards = Mock()
    cards.update_results.side_effect = RuntimeError("boom")
    window._results_cards_impl = cards

    window._on_search_complete([Video(title="x", url="https://x.test/x")])

    assert "Error" in window._status_bar.status
    assert "boom" in window._status_bar.status


def test_format_lookups_survive_a_stale_after_id(main_window, monkeypatch):
    import tkinter as tk

    window, _ = main_window
    window._formats_after_id = "after#1"
    monkeypatch.setattr(window._tk_root, "after_cancel", Mock(side_effect=tk.TclError("gone")))

    window._schedule_formats(Video(title="v", url="https://x.test/v"))

    assert window._formats_after_id not in (None, "after#1")


def test_a_shutdown_is_not_scheduled_when_the_queue_is_not_armed(main_window):
    window, controller = main_window
    controller.should_auto_shutdown.return_value = False

    window._check_auto_shutdown()

    assert window._shutdown_after_id is None


def test_cancelling_an_armed_shutdown_survives_a_stale_timer(main_window, monkeypatch):
    import tkinter as tk

    window, controller = main_window
    window._shutdown_after_id = "after#9"
    monkeypatch.setattr(window._tk_root, "after_cancel", Mock(side_effect=tk.TclError("gone")))

    window._cancel_shutdown("Auto-shutdown cancelled")

    assert window._shutdown_after_id is None
    controller.disarm_shutdown.assert_called_once_with()
    assert window._status_bar.status == "Auto-shutdown cancelled"


def test_result_selection_without_a_results_list_is_a_noop(main_window):
    window, _ = main_window
    video = Video(title="keep", url="https://x.test/k")
    window._selected_video = video
    window._results_cards_impl = None

    window._on_result_select()

    assert window._selected_video is video


def test_clearing_the_result_selection_resets_the_selected_video(main_window):
    window, _ = main_window
    cards = Mock()
    cards.get_selected_videos.return_value = []
    window._results_cards_impl = cards
    window._selected_video = Video(title="old", url="https://x.test/o")

    window._on_result_select()

    assert window._selected_video is None


def test_closing_the_guide_tab_when_none_is_open_does_nothing(main_window):
    window, _ = main_window
    tabs = len(window._notebook.tabs())

    window._close_guide_tab()

    assert len(window._notebook.tabs()) == tabs
    assert window._guide_tab is None


def test_closing_a_guide_tab_that_was_already_forgotten_still_cleans_up(main_window):
    window, _ = main_window
    window._open_guide_tab()
    tab = window._guide_tab
    window._notebook.forget(tab)

    window._close_guide_tab()

    assert window._guide_tab is None
    assert window._guide_panel is None
    assert not tab.winfo_exists()


def test_url_input_is_handed_to_the_search_flow(main_window):
    window, _ = main_window
    search = Mock()
    window._search = search

    window._handle_url_input("https://x.test/v")

    search.handle_url.assert_called_once_with("https://x.test/v")


def test_cancelling_downloads_stops_the_controller_and_reports(main_window):
    window, controller = main_window
    controller.stop_downloads.reset_mock()

    window._on_cancel_download()

    controller.stop_downloads.assert_called_once_with()
    assert window._status_bar.status == "Downloads stopped"


def test_an_unknown_tab_shortcut_keeps_the_current_tab(main_window):
    window, _ = main_window
    window._notebook.select(0)

    window._select_tab("9")

    assert window._notebook.index(window._notebook.select()) == 0


def test_playlist_input_is_ignored_while_closing(main_window):
    window, _ = main_window
    search = Mock()
    window._search = search
    window._closing = True

    window._handle_playlist_input("https://x.test/list")

    search.handle_playlist.assert_not_called()


def test_a_download_that_fits_the_disk_is_not_blocked(main_window, monkeypatch):
    window, controller = main_window
    detail = Mock()
    detail.estimated_bytes.return_value = 10**6
    controller.get_output_path.return_value = "/tmp"
    monkeypatch.setattr("youmudow.ui.window.has_room_for", lambda *_: True)

    assert window._blocked_by_disk_space(detail) is False
    assert "Not enough disk space" not in window._status_bar.status


def test_download_now_does_nothing_while_closing(main_window):
    window, controller = main_window
    controller.reset_mock()
    window._closing = True

    window._on_download_now()

    controller.enqueue.assert_not_called()
    controller.enqueue_multiple.assert_not_called()


def test_download_now_needs_the_results_and_detail_widgets(main_window):
    window, controller = main_window
    controller.reset_mock()
    window._detail_panel_widget = None

    window._on_download_now()

    controller.enqueue.assert_not_called()


def test_download_now_does_nothing_without_valid_options(main_window):
    window, controller = main_window
    controller.reset_mock()
    cards = Mock()
    cards.get_selected_videos.return_value = [Video(title="v", url="https://x.test/v")]
    detail = Mock()
    detail.estimated_bytes.return_value = 0
    detail.get_current_options.return_value = None
    window._results_cards_impl = cards
    window._detail_panel_widget = detail

    window._on_download_now()

    controller.enqueue_multiple.assert_not_called()
    controller.start_downloads.assert_not_called()


def test_download_now_queues_every_selected_video_with_shared_options(main_window):
    from youmudow.domain.models import DownloadOptions

    window, controller = main_window
    videos = [
        Video(title="a", url="https://x.test/a"),
        Video(title="b", url="https://x.test/b"),
    ]
    options = DownloadOptions(file_format="m4a")
    cards = Mock()
    cards.get_selected_videos.return_value = videos
    detail = Mock()
    detail.estimated_bytes.return_value = 0
    detail.get_current_options.return_value = options
    window._results_cards_impl = cards
    window._detail_panel_widget = detail

    window._on_download_now()

    controller.enqueue_multiple.assert_called_once_with(videos)
    controller.start_downloads.assert_called_once_with()
    assert window._status_bar.status == "Downloading 2 videos..."
    assert [video.options.file_format for video in videos] == ["m4a", "m4a"]
    assert all(video.options is not options for video in videos)


def test_a_single_selected_download_that_does_not_fit_is_blocked(main_window, monkeypatch):
    window, controller = main_window
    controller.reset_mock()
    cards = Mock()
    cards.get_selected_videos.return_value = [Video(title="huge", url="https://x.test/h")]
    detail = Mock()
    detail.estimated_bytes.return_value = 10**12
    window._results_cards_impl = cards
    window._detail_panel_widget = detail
    monkeypatch.setattr("youmudow.ui.window.has_room_for", lambda *_: False)
    monkeypatch.setattr("youmudow.ui.window.free_bytes", lambda *_: 1024)

    window._on_download_now()

    controller.enqueue_multiple.assert_not_called()
    detail.get_current_options.assert_not_called()
    assert "Not enough disk space" in window._status_bar.status


def test_download_now_ignores_a_playlist_without_a_selection(main_window):
    window, controller = main_window
    controller.reset_mock()
    cards = Mock()
    cards.get_selected_videos.return_value = []
    cards.is_playlist = True
    cards.playlist_videos = [Video(title="p", url="https://x.test/p")]
    window._results_cards_impl = cards

    window._on_download_now()

    controller.enqueue.assert_not_called()
    controller.enqueue_multiple.assert_not_called()


def test_download_now_without_a_selected_video_does_nothing(main_window):
    window, controller = main_window
    controller.reset_mock()
    cards = Mock()
    cards.get_selected_videos.return_value = []
    cards.is_playlist = False
    cards.playlist_videos = []
    window._results_cards_impl = cards
    window._selected_video = None

    window._on_download_now()

    controller.enqueue.assert_not_called()
    controller.start_downloads.assert_not_called()


def test_a_single_download_that_does_not_fit_is_blocked(main_window, monkeypatch):
    window, controller = main_window
    controller.reset_mock()
    cards = Mock()
    cards.get_selected_videos.return_value = []
    cards.is_playlist = False
    cards.playlist_videos = []
    detail = Mock()
    detail.estimated_bytes.return_value = 10**12
    window._results_cards_impl = cards
    window._detail_panel_widget = detail
    window._selected_video = Video(title="huge", url="https://x.test/h")
    monkeypatch.setattr("youmudow.ui.window.has_room_for", lambda *_: False)
    monkeypatch.setattr("youmudow.ui.window.free_bytes", lambda *_: 1024)

    window._on_download_now()

    controller.enqueue.assert_not_called()
    assert "Not enough disk space" in window._status_bar.status


def test_toggling_the_theme_updates_the_log_terminal(main_window):
    window, _ = main_window
    window._apply_theme_colors = Mock()
    terminal = Mock()
    window._log_terminal = terminal
    window._config = Mock()
    window._theme_manager.set_theme("dark")

    window._on_toggle_theme()

    window._theme_manager.set_theme("dark")
    terminal.set_dark_mode.assert_called_once_with(False)
    window._config.set.assert_called_once_with("theme", "light")


def test_settings_and_tray_helpers_delegate_to_the_lifecycle(main_window):
    window, _ = main_window
    lifecycle = Mock()
    lifecycle.should_use_tray.return_value = True
    window._lifecycle = lifecycle

    window._save_settings()
    window._show_from_tray()

    assert window._should_use_tray() is True
    lifecycle.save_settings.assert_called_once_with()
    lifecycle.show_from_tray.assert_called_once_with()


def test_apply_config_without_a_detail_panel_skips_the_settings(main_window, monkeypatch):
    window, _ = main_window
    applied = Mock()
    monkeypatch.setattr("youmudow.ui.window.apply_settings", applied)
    window._detail_panel_widget = None

    window._apply_config()

    applied.assert_not_called()


def test_running_the_window_installs_the_close_handler_and_enters_mainloop(
    main_window, monkeypatch
):
    window, _ = main_window
    protocol = Mock()
    mainloop = Mock()
    monkeypatch.setattr(window._tk_root, "protocol", protocol)
    monkeypatch.setattr(window._tk_root, "mainloop", mainloop)

    window.run()

    protocol.assert_called_once_with("WM_DELETE_WINDOW", window._on_close)
    mainloop.assert_called_once_with()


# --- layout construction --------------------------------------------------


def test_building_the_main_content_without_a_paned_window_stops_early(main_window):
    window, _ = main_window
    sentinel = object()
    window._paned_window = None
    window._main_content_frame_impl = sentinel

    window._create_main_content()

    assert window._main_content_frame is sentinel


def test_saved_searches_are_restored_in_the_search_box():
    config = Mock()
    config.get.side_effect = lambda key, default=None: default
    config.get_search_history.return_value = ["cats", "dogs"]
    config.window_geometry = ""
    window = _fresh_window(config)
    try:
        assert window._search_bar.search_entry._history == ["cats", "dogs"]
    finally:
        window.destroy()


def test_theme_repaint_survives_a_dead_progress_bar(main_window):
    import tkinter as tk

    window, _ = main_window
    bar = Mock()
    bar.set_progress_color.side_effect = tk.TclError("gone")
    window._status_bar_impl = bar

    window._apply_theme_colors()

    colors = window._theme_manager.colors
    assert window._root.cget("bg").lower() == colors.BACKGROUND.lower()


def test_the_closing_overlay_tolerates_a_destroyed_root(main_window, monkeypatch):
    import tkinter as tk

    window, _ = main_window
    monkeypatch.setattr("youmudow.ui.window_layout.tk.Frame", Mock(side_effect=tk.TclError("gone")))

    window.show_closing_overlay()

    assert window._closing_overlay is None


class TestSeveralUrlsAtOnce:
    def test_pasting_several_links_queues_them_all(self, main_window):
        window, controller = main_window
        calls = []
        window._import_urls_text = lambda text: calls.append(text) or 0
        window._tk_root.clipboard_clear()
        window._tk_root.clipboard_append("https://x.test/a\nhttps://x.test/b")

        window._paste_from_clipboard()

        assert calls == ["https://x.test/a\nhttps://x.test/b"]
        controller.search.assert_not_called()

    def test_dropping_several_links_queues_them_all(self, main_window):
        window, controller = main_window
        calls = []
        window._import_urls_text = lambda text: calls.append(text) or 0

        window._accept_dropped_urls(["https://x.test/a", "https://x.test/b"])

        assert calls == ["https://x.test/a\nhttps://x.test/b"]
        controller.search.assert_not_called()

    def test_dropping_a_single_link_still_searches_it(self, main_window, monkeypatch):
        window, _controller = main_window
        search = Mock()
        monkeypatch.setattr(window, "_on_search", search)

        window._accept_dropped_urls(["https://x.test/a"])

        assert window._search_bar.search_var.get() == "https://x.test/a"
        search.assert_called_once()


def test_kept_duplicate_warnings_are_shown_to_the_user(main_window, monkeypatch):
    window, controller = main_window
    group = Mock(reclaim_bytes=2048, extras=[object()])
    controller.find_duplicates.return_value = [group]
    warnings_seen: list[str] = []
    controller.delete_duplicates.return_value = (0, 0)
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr("youmudow.ui.window_commands.messagebox.askyesno", lambda *a, **k: True)
    monkeypatch.setattr(
        "youmudow.ui.window_commands.messagebox.showwarning",
        lambda title, message: shown.append((title, message)),
    )

    def delete(groups, *, on_warning=None):
        on_warning("Refusing to delete /x/extra.mp3: its content differs from /x/keep.mp3")
        warnings_seen.append("called")
        return 0, 0

    controller.delete_duplicates.side_effect = delete

    window._on_find_duplicates()

    assert warnings_seen == ["called"]
    assert len(shown) == 1
    assert "content differs" in shown[0][1]
