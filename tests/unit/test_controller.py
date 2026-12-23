"""Tests for AppController."""

import copy
import threading
import time
from pathlib import Path
from unittest.mock import ANY, Mock, patch

import pytest

from youmudow.app.config import AppConfig
from youmudow.app.controller import AppController
from youmudow.app.state import AppMode, AppState
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import HistoryEntry, Video
from youmudow.services.thumbnail_service import ThumbnailService


class TestAppController:
    @pytest.fixture
    def controller(self):
        svc = Mock()
        svc.search.return_value = []
        svc.get_metadata.return_value = None
        svc.get_playlist.return_value = []
        dl = Mock()
        dl.queued_videos.return_value = []
        dl.get_queue.return_value = []
        dl.queue_size = 0
        dl.is_running = False
        ts = Mock()
        ts.get_thumbnail_url.return_value = ""
        sm = Mock()
        sm.state = AppState.IDLE
        sm.mode = AppMode.NORMAL
        sm.get_search_results.return_value = []
        sm.get_queue.return_value = []
        sm.get_snapshot = Mock()
        c = AppController(
            search_service=svc,
            download_service=dl,
            thumbnail_service=ts,
            state_manager=sm,
        )
        c._search_complete_callback = Mock()
        c._download_complete_callback = Mock()
        return c

    def test_initial_state(self, controller):
        assert controller.state is not None

    def test_set_output_path(self, controller):
        p = Path("/tmp/test")
        controller.set_output_path(p)
        controller._download_service.set_output_path.assert_called_once_with(p)

    def test_get_output_path(self, controller):
        controller._download_service.get_output_path.return_value = Path("/tmp")
        assert controller.get_output_path() == Path("/tmp")

    def test_search_calls_service(self, controller):
        controller.search("test query")
        controller._search_service.search.assert_called_once()

    def test_search_empty_query_does_nothing(self, controller):
        controller.search("")
        controller._search_service.search.assert_not_called()

    def test_search_url_calls_get_metadata(self, controller):
        url = "https://youtube.com/watch?v=test"
        controller.search_url(url)
        _wait_until(lambda: controller._search_service.get_metadata.called)

    def test_enqueue(self, controller):
        v = Video(title="Test", url="url")
        controller.enqueue(v)
        controller._state_manager.add_to_queue.assert_called_once_with(v)

    def test_enqueue_multiple(self, controller):
        v1 = Video(title="A", url="a")
        v2 = Video(title="B", url="b")
        controller.enqueue_multiple([v1, v2])
        assert controller._state_manager.add_to_queue.call_count == 2

    def test_start_downloads(self, controller):
        v = Video(title="Test", url="url")
        controller._state_manager.get_queue.return_value = [v]
        controller.start_downloads()
        controller._download_service.add_multiple.assert_called_once_with([v])
        controller._download_service.start.assert_called_once()

    def test_stop_downloads(self, controller):
        controller.stop_downloads()
        controller._download_service.stop.assert_called_once()

    def test_stop_downloads_resyncs_the_requeued_videos(self, controller):
        requeued = Video(title="v", url="https://x.test/v")
        controller._download_service.queued_videos.return_value = [requeued]

        controller.stop_downloads()

        controller._state_manager.requeue_interrupted.assert_called_once_with([requeued])

    def test_clear_queue(self, controller):
        controller.clear_queue()
        controller._state_manager.clear_queue.assert_called_once()

    def test_remove_from_queue(self, controller):
        v = Video(title="Test", url="url")
        controller.remove_from_queue(v)
        controller._state_manager.remove_from_queue.assert_called_once_with(v)

    def test_remove_from_queue_signals_service(self, controller):
        dl = controller._download_service
        dl.cancel_video = Mock()
        v = Video(title="Active", url="u")
        sm = controller._state_manager
        sm.remove_from_queue = Mock()
        controller.remove_from_queue(v)
        sm.remove_from_queue.assert_called_once_with(v)
        dl.cancel_video.assert_called_once_with(v)
        sm.cancel_download.assert_not_called()

    def test_set_debug_mode(self, controller):
        controller.set_debug_mode(True)
        assert controller._debug_mode is True

    def test_cancel_search(self, controller):
        controller.cancel_search()
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)

    def test_search_playlist(self, controller):
        controller._search_service.get_playlist.return_value = [
            Video(title="A", url="a"),
        ]
        result = controller.search_playlist("https://youtube.com/playlist?list=test")
        assert len(result) == 1


class TestControllerSearchFlows:
    """Async search and metadata flow tests."""

    @pytest.fixture
    def controller(self):
        svc = Mock()
        svc.search.return_value = []
        svc.get_metadata.return_value = None
        svc.get_playlist.return_value = []
        dl = Mock()
        dl.queued_videos.return_value = []
        ts = Mock()
        sm = Mock()
        hist = Mock()
        c = AppController(
            search_service=svc,
            download_service=dl,
            thumbnail_service=ts,
            state_manager=sm,
            history_service=hist,
        )
        c._search_complete_callback = Mock()
        c._download_complete_callback = Mock()
        return c

    def test_perform_search_enriches_thumbnail(self, controller):
        v = Video(title="T", url="https://youtube.com/watch?v=abc", thumbnail="")
        controller._search_service.search.return_value = [v]
        controller._thumbnail_service.get_thumbnail_url.return_value = "thumb"
        controller._perform_search("query", 0)
        assert v.thumbnail == "thumb"
        controller._state_manager.set_search_results.assert_called_once_with([v])
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)
        controller._search_complete_callback.assert_called_once_with([v])

    def test_perform_search_keeps_existing_thumbnail(self, controller):
        v = Video(title="T", url="https://youtube.com/watch?v=abc", thumbnail="existing")
        controller._search_service.search.return_value = [v]
        controller._perform_search("query", 0)
        controller._thumbnail_service.get_thumbnail_url.assert_not_called()

    def test_perform_search_non_youtube_no_thumbnail(self, controller):
        v = Video(title="T", url="https://soundcloud.com/track/x", thumbnail="")
        controller._search_service.search.return_value = [v]
        controller._perform_search("query", 0)
        controller._thumbnail_service.get_thumbnail_url.assert_not_called()
        controller._search_complete_callback.assert_called_once_with([v])

    def test_perform_search_error(self, controller):
        controller._search_service.search.side_effect = Exception("boom")
        controller._perform_search("query", 0)
        controller._state_manager.set_error.assert_called_once()

    def test_perform_search_stale_epoch_ignores_results(self, controller):
        v = Video(title="T", url="https://youtube.com/watch?v=abc")
        controller._search_service.search.return_value = [v]
        controller._search_epoch = 5
        controller._perform_search("query", 3)
        controller._state_manager.set_search_results.assert_not_called()
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)
        controller._search_complete_callback.assert_not_called()

    def test_perform_search_stale_epoch_error_ignored(self, controller):
        controller._search_service.search.side_effect = Exception("boom")
        controller._search_epoch = 5
        controller._perform_search("query", 3)
        controller._state_manager.set_error.assert_not_called()
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)

    def test_perform_search_url_success(self, controller):
        v = Video(title="T", url="https://youtube.com/watch?v=abc")
        controller._search_service.get_metadata.return_value = v
        controller._thumbnail_service.get_thumbnail_url.return_value = "th"
        controller._perform_search_url("https://youtube.com/watch?v=abc&x=1", 0)
        controller._search_complete_callback.assert_called_once_with([v])
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)

    def test_perform_search_url_stale_epoch(self, controller):
        controller._search_epoch = 5
        controller._perform_search_url("https://youtube.com/watch?v=abc", 3)
        controller._search_service.get_metadata.assert_not_called()

    def test_perform_search_url_error(self, controller):
        controller._search_service.get_metadata.side_effect = Exception("boom")
        controller._perform_search_url("https://youtube.com/watch?v=abc", 0)
        controller._state_manager.set_error.assert_called_once()
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)

    def test_perform_search_url_error_ignored_when_stale(self, controller):
        controller._search_epoch = 5
        controller._search_service.get_metadata.side_effect = Exception("boom")
        controller._perform_search_url("https://youtube.com/watch?v=abc", 3)
        controller._state_manager.set_error.assert_not_called()
        controller._state_manager.set_state.assert_called_with(AppState.IDLE)

    def test_perform_search_url_keeps_full_url(self, controller):
        url = "https://youtube.com/watch?v=abc&list=PL123&x=1"
        controller._search_service.get_metadata.return_value = Video(title="T", url=url)
        controller._perform_search_url(url, 0)
        controller._search_service.get_metadata.assert_called_once_with(url)

    def test_search_playlist_empty_url(self, controller):
        assert controller.search_playlist("") == []

    def test_search_playlist_enriches_thumbnail(self, controller):
        v = Video(title="T", url="https://youtube.com/watch?v=abc", thumbnail="")
        controller._search_service.get_playlist.return_value = [v]
        controller._thumbnail_service.get_thumbnail_url.return_value = "th"
        result = controller.search_playlist("https://youtube.com/playlist?list=x")
        assert result == [v]
        assert v.thumbnail == "th"

    def test_search_playlist_error(self, controller):
        controller._search_service.get_playlist.side_effect = Exception("boom")
        assert controller.search_playlist("https://youtube.com/playlist?list=x") == []
        controller._state_manager.set_error.assert_called_once()

    def test_start_downloads_empty_queue(self, controller):
        controller._state_manager.get_queue.return_value = []
        controller.start_downloads()
        controller._download_service.add_multiple.assert_not_called()

    def test_start_downloads_does_not_preactivate_queue(self, controller):
        """Activation must come from the service's STARTED event, not eagerly."""
        v = Video(title="T", url="u")
        controller._state_manager.get_queue.return_value = [v]
        controller.start_downloads()
        controller._download_service.add_multiple.assert_called_once_with([v])
        controller._download_service.start.assert_called_once_with()
        controller._state_manager.start_download.assert_not_called()

    def test_enqueue_while_running_forwards_to_service(self, controller):
        controller._download_service.is_running = True
        v = Video(title="T", url="u")
        controller.enqueue(v)
        controller._state_manager.add_to_queue.assert_called_once_with(v)
        controller._download_service.add_to_queue.assert_called_once_with(v)

    def test_enqueue_while_idle_does_not_start_service(self, controller):
        controller._download_service.is_running = False
        v = Video(title="T", url="u")
        controller.enqueue(v)
        controller._state_manager.add_to_queue.assert_called_once_with(v)
        controller._download_service.add_to_queue.assert_not_called()
        controller._download_service.start.assert_not_called()

    def test_remove_from_queue_cancels(self, controller):
        v = Video(title="T", url="u")
        controller.remove_from_queue(v)
        controller._download_service.cancel_video.assert_called_once_with(v)

    def test_stop_downloads_sets_idle(self, controller):
        controller.stop_downloads()
        controller._state_manager.stop_all.assert_called_once()

    def test_download_now(self, controller):
        v = Video(title="T", url="u")
        controller._download_service.download_now.return_value = v
        result = controller.download_now(v)
        assert result is v
        controller._state_manager.start_download.assert_called_once_with(v)

    def test_cancel_download(self, controller):
        v = Video(title="T", url="u")
        controller.cancel_download(v)
        controller._state_manager.remove_from_queue.assert_called_once_with(v)
        controller._download_service.cancel_video.assert_called_once_with(v)

    def test_cancel_download_matching_snapshot_copy(self, controller):
        v = Video(title="T", url="u")
        controller.cancel_download(copy.deepcopy(v))
        controller._download_service.cancel_video.assert_called_once()

    def test_set_debug_mode_false(self, controller):
        controller.set_debug_mode(False)
        controller._state_manager.set_mode.assert_called_with(AppMode.NORMAL)

    def test_resolve_history_path_existing(self, controller, tmp_path):
        f = tmp_path / "song.mp3"
        f.write_text("x")
        v = Video(title="Song", url="u", path=f)
        assert controller._resolve_history_path(v, "mp3") == f

    def test_resolve_history_path_output_dir(self, controller, tmp_path):
        controller._download_service.get_output_path.return_value = tmp_path
        v = Video(title="Song", url="u")
        assert controller._resolve_history_path(v, "mp3") == tmp_path / "Song.mp3"

    def test_reset(self, controller):
        from youmudow.services.download_service import DownloadService

        controller.reset()
        assert controller._search_thread is None
        assert isinstance(controller._download_service, DownloadService)
        controller._state_manager.reset.assert_called_once()

    def test_reset_preserves_max_concurrent_from_config(self):
        config = Mock()
        config.get.return_value = 3
        c = AppController(
            search_service=Mock(),
            download_service=Mock(),
            thumbnail_service=Mock(),
            state_manager=Mock(),
            history_service=Mock(),
            config=config,
        )
        c.reset()
        assert c._download_service.max_concurrent == 3

    def test_set_max_concurrent_reaches_the_download_service(self):
        dl = Mock()
        dl.queued_videos.return_value = []
        c = AppController(
            search_service=Mock(),
            download_service=dl,
            thumbnail_service=Mock(),
            state_manager=Mock(),
            history_service=Mock(),
        )
        c.set_max_concurrent(4)
        dl.set_max_concurrent.assert_called_once_with(4)

    def test_reset_preserves_output_path(self):
        dl = Mock()
        dl.queued_videos.return_value = []
        dl.get_output_path.return_value = Path("/preserved/output")
        c = AppController(
            search_service=Mock(),
            download_service=dl,
            thumbnail_service=Mock(),
            state_manager=Mock(),
            history_service=Mock(),
        )
        c.reset()
        assert c._download_service._output_path == Path("/preserved/output")

    def test_reset_reattaches_log_callback(self):
        search = Mock()
        c = AppController(
            search_service=search,
            download_service=Mock(),
            thumbnail_service=Mock(),
            state_manager=Mock(),
            history_service=Mock(),
        )
        before = search.set_log_callback.call_count
        c.reset()
        assert search.set_log_callback.call_count > before


class TestControllerCallbacks:
    """Download and log callbacks registered by the controller."""

    @pytest.fixture
    def controller(self):
        svc = Mock()
        dl = Mock()
        dl.queued_videos.return_value = []
        ts = Mock()
        sm = Mock()
        hist = Mock()
        c = AppController(
            search_service=svc,
            download_service=dl,
            thumbnail_service=ts,
            state_manager=sm,
            history_service=hist,
        )
        c._download_complete_callback = Mock()
        return c

    def _callback(self, controller, method):
        return getattr(controller._download_service, method).call_args[0][0]

    def test_on_complete(self, controller):
        from youmudow.domain.enums import DownloadStatus
        from youmudow.domain.models import DownloadOptions

        v = Video(
            title="Song",
            url="u",
            status=DownloadStatus.DONE,
            options=DownloadOptions(file_format="mp3"),
        )
        cb = self._callback(controller, "on_complete")
        with (
            patch("youmudow.services.notification_service.notify") as notify,
            patch.object(controller, "_resolve_history_path", return_value=Path("/out/song.mp3")),
        ):
            cb(v)
        controller._state_manager.finish_download.assert_called_once_with(v)
        notify.assert_called_once()
        controller._history.add.assert_called_once()
        controller._download_complete_callback.assert_called_once_with(v)

    def test_on_error(self, controller):
        from youmudow.domain.enums import DownloadStatus

        v = Video(title="Song", url="u", status=DownloadStatus.ERROR, error_message="boom")
        cb = self._callback(controller, "on_error")
        cb(v)
        controller._state_manager.finish_download.assert_called_once_with(v)
        controller._download_complete_callback.assert_called_once_with(v)

    def test_on_cancelled(self, controller):
        from youmudow.domain.enums import DownloadStatus

        v = Video(title="Song", url="u", status=DownloadStatus.DOWNLOADING)
        cb = controller._download_service.on_cancelled.call_args[0][0]
        cb(v)
        controller._state_manager.cancel_download.assert_called_once_with(v)
        controller._download_complete_callback.assert_not_called()

    def test_on_progress(self, controller):
        from youmudow.services.download_service import DownloadProgress

        v = Video(title="Song", url="u")
        progress = DownloadProgress(video=v, progress=42.0, speed="1MiB/s", eta="00:10")
        cb = self._callback(controller, "on_progress")
        cb(progress)
        controller._state_manager.update_progress.assert_called_once()

    def test_on_progress_no_video(self, controller):
        from youmudow.services.download_service import DownloadProgress

        cb = self._callback(controller, "on_progress")
        cb(DownloadProgress(progress=10.0))
        controller._state_manager.update_progress.assert_not_called()

    def test_on_progress_debug_log(self, controller):
        from youmudow.services.download_service import DownloadProgress

        controller.set_debug_mode(True)
        v = Video(title="Song", url="u")
        cb = self._callback(controller, "on_progress")
        with patch("youmudow.app.controller.emit_log") as emit:
            cb(DownloadProgress(video=v, progress=50.0, speed="", eta=""))
        emit.assert_called()

    def test_on_started_event(self, controller):
        from youmudow.services.download_service import DownloadEvent, DownloadEventType

        v = Video(title="Song", url="u")
        cb = self._callback(controller, "on_event")
        cb(DownloadEvent(type=DownloadEventType.STARTED, video=v))
        controller._state_manager.start_download.assert_called_once_with(v)

    def test_on_started_ignores_non_started_events(self, controller):
        from youmudow.services.download_service import DownloadEvent, DownloadEventType

        v = Video(title="Song", url="u")
        cb = self._callback(controller, "on_event")
        cb(DownloadEvent(type=DownloadEventType.QUEUED, video=v))
        controller._state_manager.start_download.assert_not_called()

    def test_log_callback_levels(self, controller):
        cb = controller._search_service.set_log_callback.call_args[0][0]
        with patch("youmudow.app.controller.emit_log") as emit:
            cb("[ERROR] something")
            cb("[WARNING] x")
            cb("[DONE] y")
            cb("[download] z")
            cb("plain")
        levels = [call.args[1] for call in emit.call_args_list]
        assert levels == ["error", "warning", "success", "info", "info"]


class TestApplyThumbnail:
    """The shared _apply_thumbnail helper (deduped thumbnail loops)."""

    @pytest.fixture
    def controller(self):
        svc = Mock()
        svc.search.return_value = []
        svc.get_metadata.return_value = None
        svc.get_playlist.return_value = []
        return AppController(
            search_service=svc,
            download_service=Mock(),
            thumbnail_service=ThumbnailService(),
            state_manager=Mock(),
            history_service=Mock(),
        )

    def test_apply_thumbnail_sets_youtube_thumbnail(self, controller):
        v = Video(title="t", url="https://youtu.be/abc12345678")
        controller._apply_thumbnail(v)
        assert v.thumbnail == "https://img.youtube.com/vi/abc12345678/hqdefault.jpg"

    def test_apply_thumbnail_skips_non_youtube(self, controller):
        v = Video(title="t", url="https://soundcloud.com/x/y")
        controller._apply_thumbnail(v)
        assert v.thumbnail == ""


def test_search_playlist_uses_the_configured_limit():
    config = Mock()
    config.playlist_limit = 120
    search = Mock()
    search.get_playlist.return_value = []
    controller = AppController(search_service=search, download_service=Mock(), config=config)

    controller.search_playlist("https://youtube.com/@x")

    search.get_playlist.assert_called_once_with("https://youtube.com/@x", 120, 1, cancel_event=ANY)


def _wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out waiting for the background lookup")


def test_controller_reports_the_estimate_for_the_requested_options():
    from youmudow.domain.formats import FormatInfo
    from youmudow.domain.models import DownloadOptions

    service = Mock()
    service.get_formats.return_value = [FormatInfo("251", "m4a", 0, 256.0, 0.0, 0)]
    controller = AppController(search_service=service, download_service=Mock())

    got = []
    controller.on_formats_ready(lambda video, size: got.append((video, size)))
    video = Video(
        title="T",
        url="u",
        duration=60,
        options=DownloadOptions(file_format="mp3", quality="best"),
    )
    controller.load_formats(video)

    _wait_until(lambda: got)
    assert got[0][0] is video
    assert got[0][1] == 60 * 256_000 // 8


def test_controller_reports_no_estimate_when_the_lookup_raises():
    service = Mock()
    service.get_formats.side_effect = RuntimeError("network down")
    controller = AppController(search_service=service, download_service=Mock())

    got = []
    controller.on_formats_ready(lambda video, size: got.append(size))
    controller.load_formats(Video(title="T", url="u", duration=60))

    _wait_until(lambda: got)
    assert got == [None]


def test_search_playlist_reads_the_clamping_property():
    config = Mock()
    config.get.return_value = 5000
    config.playlist_limit = 500
    search = Mock()
    search.get_playlist.return_value = []
    controller = AppController(search_service=search, download_service=Mock(), config=config)

    controller.search_playlist("https://youtube.com/@x")

    search.get_playlist.assert_called_once_with("https://youtube.com/@x", 500, 1, cancel_event=ANY)


def test_controller_uses_the_configured_retry_count():
    config = AppConfig()
    config.set("max_retries", 4)
    controller = AppController(search_service=Mock(), config=config)
    assert controller._download_service.max_retries == 4


def test_controller_passes_the_queue_file_to_the_service(tmp_path):
    queue = tmp_path / "queue.json"
    controller = AppController(search_service=Mock(), config=AppConfig(), queue_file=queue)
    assert controller._download_service._queue_file == queue


def test_search_playlist_forwards_the_start_offset():
    service = Mock()
    service.get_playlist.return_value = []
    controller = AppController(search_service=service, config=None)
    controller.search_playlist("https://x.test/list", limit=3, start=7)
    assert service.get_playlist.call_args.args[:3] == ("https://x.test/list", 3, 7)


def test_controller_uses_the_library_store_for_history(tmp_path):
    from youmudow.domain.models import Video
    from youmudow.services.library_store import LibraryStore

    store = LibraryStore(tmp_path / "lib.db")
    controller = AppController(search_service=Mock(), config=None, library_store=store)
    controller.history.add(Video(title="Song", url="https://x.test/1"), "/m/a.mp3", "mp3")
    assert len(store.history()) == 1
    store.close()


def test_requeue_failed_moves_every_failure_back_to_the_queue():
    failures = [
        Video(title="a", url="https://x.test/a"),
        Video(title="b", url="https://x.test/b"),
    ]
    for video in failures:
        video.status = DownloadStatus.ERROR
        video.error_message = "Private video"
    state = Mock()
    state.get_failed_downloads.return_value = failures
    controller = AppController(search_service=Mock(), state_manager=state, config=None)

    assert controller.requeue_failed() == 2
    assert state.remove_from_queue.call_count == 2
    assert [call.args[0] for call in state.add_to_queue.call_args_list] == failures
    assert all(video.status is DownloadStatus.READY for video in failures)


def test_enqueue_new_skips_urls_already_in_the_library():
    store = Mock()
    store.has_url.side_effect = lambda url: url.endswith("/old")
    controller = AppController(search_service=Mock(), library_store=store)

    queued, skipped = controller.enqueue_new(
        [
            Video(title="Old", url="https://x.test/old"),
            Video(title="New", url="https://x.test/new"),
        ]
    )

    assert (queued, skipped) == (1, 1)
    assert [v.url for v in controller.state.get_queue()] == ["https://x.test/new"]


def test_enqueue_new_without_a_library_queues_everything():
    controller = AppController(search_service=Mock())
    queued, skipped = controller.enqueue_new([Video(title="A", url="https://x.test/a")])
    assert (queued, skipped) == (1, 0)


def test_auto_shutdown_needs_an_armed_flag_and_an_empty_queue():
    downloads = Mock()
    downloads.queue_size = 0
    downloads.active_count = 0
    state = Mock()
    state.get_failed_downloads.return_value = []
    controller = AppController(
        search_service=Mock(), download_service=downloads, state_manager=state, config=None
    )

    assert controller.should_auto_shutdown() is False
    controller.arm_shutdown()
    assert controller.should_auto_shutdown() is True

    downloads.queue_size = 1
    assert controller.should_auto_shutdown() is False
    downloads.queue_size = 0
    state.get_failed_downloads.return_value = [Mock()]
    assert controller.should_auto_shutdown() is False


def test_disarming_cancels_the_pending_shutdown():
    state = Mock()
    state.get_failed_downloads.return_value = []
    controller = AppController(search_service=Mock(), state_manager=state, config=None)
    controller.arm_shutdown()
    controller.disarm_shutdown()
    assert controller.should_auto_shutdown() is False


def test_a_failed_download_notifies_with_a_retry_action(monkeypatch):
    downloads = Mock()
    controller = AppController(search_service=Mock(), download_service=downloads, config=None)
    on_error = downloads.on_error.call_args.args[0]
    calls = []
    monkeypatch.setattr(
        "youmudow.services.notification_service.notify",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    on_error(Video(title="Song", url="https://x.test/1", status=DownloadStatus.ERROR))

    assert calls
    on_click = calls[0][1]["on_click"]
    assert callable(on_click)
    requeue = Mock()
    controller.requeue_failed = requeue
    on_click()
    requeue.assert_called_once_with()


def test_reset_preserves_the_library_store(tmp_path):
    from youmudow.services.library_store import LibraryStore

    store = LibraryStore(tmp_path / "lib.db")
    controller = AppController(search_service=Mock(), config=Mock(), library_store=store)
    controller.reset()
    assert controller._download_service._library_store is store
    store.close()


def test_close_takes_down_remaining_child_processes(monkeypatch):
    controller = AppController(
        search_service=Mock(),
        download_service=Mock(),
        thumbnail_service=Mock(),
        state_manager=Mock(),
    )
    calls = []
    monkeypatch.setattr("youmudow.app.controller.shutdown_all", lambda: calls.append(1))

    controller.close()

    assert calls == [1]


def _bare_controller(fake_playlist):
    service = Mock()
    service.get_playlist.side_effect = fake_playlist
    controller = AppController(
        search_service=service,
        download_service=Mock(),
        thumbnail_service=Mock(),
        state_manager=Mock(),
    )
    return controller, service


def test_search_playlist_passes_a_cancel_event():
    controller, service = _bare_controller(lambda url, limit, start, cancel_event=None: [])

    controller.search_playlist("https://x.test/list", limit=5, start=1)

    assert isinstance(service.get_playlist.call_args.kwargs["cancel_event"], threading.Event)


def test_cancel_search_kills_the_playlist_fetch_in_flight():
    started = threading.Event()

    def fake(url, limit, start, cancel_event=None):
        started.set()
        cancel_event.wait(5)
        return []

    controller, _service = _bare_controller(fake)
    thread = threading.Thread(target=controller.search_playlist, args=("https://x.test/list", 5, 1))
    thread.start()
    assert started.wait(2)

    controller.cancel_search()
    thread.join(2)

    assert not thread.is_alive()


def _mocked_controller(**extras):
    service = extras.pop("search_service", Mock())
    downloads = extras.pop("download_service", Mock())
    state = extras.pop("state_manager", Mock())
    controller = AppController(
        search_service=service,
        download_service=downloads,
        thumbnail_service=Mock(),
        state_manager=state,
        **extras,
    )
    return controller, service, downloads, state


def test_a_failed_format_lookup_still_reports_no_estimate():
    controller, service, _downloads, _state = _mocked_controller()
    service.get_formats.side_effect = RuntimeError("no formats")
    video = Video(title="v", url="https://x.test/v")
    seen = []
    controller._formats_ready_callback = lambda video, size: seen.append((video, size))

    controller._load_formats_worker(video)

    assert seen == [(video, None)]


def test_a_failing_formats_callback_is_swallowed():
    controller, service, _downloads, _state = _mocked_controller()
    service.get_formats.return_value = []

    def explode(_video, _size):
        raise RuntimeError("callback")

    controller._formats_ready_callback = explode
    controller._load_formats_worker(Video(title="v", url="https://x.test/v"))


def test_a_failed_search_sets_the_error_state():
    controller, service, _downloads, state = _mocked_controller()
    service.search.side_effect = RuntimeError("boom")

    controller.search("query")
    controller._search_thread.join(3)

    assert "search failed" in state.set_error.call_args.args[0].lower()


def test_a_failed_url_search_sets_the_error_state():
    controller, service, _downloads, state = _mocked_controller()
    service.get_metadata.side_effect = RuntimeError("boom")

    controller.search_url("https://x.test/v")
    controller._url_search_thread.join(3)

    assert "failed to fetch" in state.set_error.call_args.args[0].lower()


def test_a_url_search_superseded_before_the_fetch_is_dropped():
    controller, service, _downloads, state = _mocked_controller()

    def bump(_url):
        controller._search_epoch += 1
        return Video(title="late", url="https://x.test/v")

    service.get_metadata.side_effect = bump
    controller.search_url("https://x.test/v")
    controller._url_search_thread.join(3)

    state.set_error.assert_not_called()


def test_enqueue_new_skips_urls_the_library_knows():
    store = Mock()
    store.has_url.return_value = True
    controller, _service, _downloads, _state = _mocked_controller(library_store=store)

    assert controller.enqueue_new([Video(title="a", url="https://x.test/a")]) == (0, 1)


def test_enqueue_new_skips_videos_that_were_not_queued():
    controller, _service, _downloads, state = _mocked_controller()
    state.get_queue.return_value = []

    assert controller.enqueue_new([Video(title="a", url="https://x.test/a")]) == (0, 1)


def test_enqueue_urls_skips_ones_already_waiting():
    controller, _service, _downloads, state = _mocked_controller()
    state.get_queue.return_value = [Video(title="a", url="https://x.test/a")]

    assert controller.enqueue_urls(["https://x.test/a"]) == 0


def test_restoring_the_queue_mirrors_it_into_the_state():
    controller, _service, downloads, state = _mocked_controller()
    video = Video(title="a", url="https://x.test/a")
    downloads.restore_queue.return_value = 1
    downloads.queued_videos.return_value = [video]

    assert controller.restore_queue() == 1
    state.add_to_queue.assert_called_once_with(video)


def test_library_helpers_are_empty_without_a_store():
    controller, _service, _downloads, _state = _mocked_controller()

    assert controller.scan_library_folder() == []
    assert controller.import_scanned_files([]) == 0
    assert controller.search_library("x") == []
    assert controller.find_duplicates() == []
    assert controller.library_stats()["count"] == 0


def test_a_queue_move_that_did_not_happen_is_not_forwarded():
    controller, _service, downloads, state = _mocked_controller()
    state.move_in_queue.return_value = False

    assert controller.move_in_queue(Video(title="a", url="https://x.test/a"), 0) is False
    downloads.move_in_queue.assert_not_called()


def test_auto_shutdown_waits_for_pending_work_and_new_failures():
    controller, _service, downloads, state = _mocked_controller()
    state.get_failed_downloads.return_value = []
    downloads.queue_size = 0
    downloads.active_count = 0
    controller.arm_shutdown()

    downloads.queue_size = 1
    assert controller.should_auto_shutdown() is False

    downloads.queue_size = 0
    assert controller.should_auto_shutdown() is True

    state.get_failed_downloads.return_value = [Video(title="f", url="https://x.test/f")]
    assert controller.should_auto_shutdown() is False


def test_unremovable_duplicates_are_skipped(tmp_path):
    from youmudow.domain.duplicates import DuplicateGroup

    controller, _service, _downloads, _state = _mocked_controller()
    entry = HistoryEntry(
        title="a",
        url="https://x.test/a",
        uploader="",
        file_format="mp3",
        output_path=str(tmp_path),
        downloaded_at="2026-01-01T00:00:00",
    )
    group = DuplicateGroup(keep=entry, extras=(entry,))

    assert controller.delete_duplicates([group]) == (0, 0)


def test_a_search_superseded_while_thumbnails_load_is_dropped():
    """A newer search started mid-enrichment must win; the older result is dropped."""
    controller, service, _downloads, state = _mocked_controller()
    service.search.return_value = [Video(title="a", url="https://x.test/a")]

    def bump(_video):
        controller._search_epoch += 1

    controller._apply_thumbnail = bump

    controller._perform_search("query", 0)

    state.set_search_results.assert_not_called()
    assert state.set_state.call_args.args[0] is AppState.IDLE


def test_an_empty_url_search_does_nothing():
    controller, service, _downloads, state = _mocked_controller()

    controller.search_url("")

    service.get_metadata.assert_not_called()
    state.set_state.assert_not_called()


def test_a_url_search_that_fails_after_being_superseded_is_dropped():
    controller, service, _downloads, state = _mocked_controller()

    def bump_then_fail(_url):
        controller._search_epoch += 1
        raise RuntimeError("boom")

    service.get_metadata.side_effect = bump_then_fail

    controller._perform_search_url("https://x.test/v", 0)

    state.set_error.assert_not_called()


def test_search_library_returns_the_matching_history_entries():
    entries = [
        HistoryEntry(
            title="Song",
            url="https://x.test/a",
            uploader="U",
            file_format="mp3",
            output_path="/out/a.mp3",
            downloaded_at="2026-01-01T00:00:00",
        )
    ]
    store = Mock()
    store.search_history.return_value = entries
    controller, *_ = _mocked_controller(library_store=store)

    assert controller.search_library("Song") == entries
    store.search_history.assert_called_once_with("Song")


def _history_entry(tmp_path, name, size, duration=180, stamp="2026-01-01T00:00:00"):
    return HistoryEntry(
        title=name,
        url=f"https://x.test/{name}",
        uploader="U",
        file_format="mp3",
        output_path=str(tmp_path / f"{name}.mp3"),
        downloaded_at=stamp,
        duration=duration,
        file_size_bytes=size,
    )


def test_find_duplicates_groups_the_history_by_size_and_duration(tmp_path):
    store = Mock()
    store.history.return_value = [
        _history_entry(tmp_path, "a", 500, stamp="2026-01-02T00:00:00"),
        _history_entry(tmp_path, "b", 500),
        _history_entry(tmp_path, "c", 900),
    ]
    controller, *_ = _mocked_controller(library_store=store)

    groups = controller.find_duplicates()

    assert [group.keep.title for group in groups] == ["a"]
    assert [extra.title for extra in groups[0].extras] == ["b"]


def test_deleting_a_duplicate_removes_the_file_and_the_history_row(tmp_path):
    from youmudow.domain.duplicates import DuplicateGroup

    keep = _history_entry(tmp_path, "keep", 500, stamp="2026-01-02T00:00:00")
    extra = _history_entry(tmp_path, "extra", 500)
    Path(keep.output_path).write_bytes(b"12345")
    Path(extra.output_path).write_bytes(b"12345")
    store = Mock()
    controller, *_ = _mocked_controller(library_store=store)

    deleted, freed = controller.delete_duplicates([DuplicateGroup(keep=keep, extras=(extra,))])

    assert (deleted, freed) == (1, 500)
    assert not Path(extra.output_path).exists()
    store.remove_history.assert_called_once_with(extra)


class _VanishingFile:
    """A path that claims to exist but cannot be measured."""

    def is_file(self) -> bool:
        return True

    def stat(self):
        raise OSError("the file was removed while the download finished")

    def __str__(self) -> str:
        return "/out/gone.mp3"


def test_a_file_that_vanishes_before_the_history_write_records_zero_bytes():
    from youmudow.domain.models import DownloadOptions

    history = Mock()
    controller, _svc, _dl, _state = _mocked_controller(history_service=history)
    video = Video(
        title="Song",
        url="u",
        status=DownloadStatus.DONE,
        options=DownloadOptions(file_format="mp3"),
    )
    on_complete = controller._download_service.on_complete.call_args.args[0]

    with (
        patch("youmudow.services.notification_service.notify"),
        patch.object(controller, "_resolve_history_path", return_value=_VanishingFile()),
    ):
        on_complete(video)

    assert history.add.call_args.kwargs["file_size_bytes"] == 0
    assert history.add.call_args.kwargs["output_path"] == "/out/gone.mp3"


def test_history_path_matches_the_real_extracted_audio_file(tmp_path):
    from youmudow.adapters.ytdlp_adapter import YtdlpAdapter
    from youmudow.domain.models import DownloadOptions

    adapter = YtdlpAdapter()
    audio = tmp_path / "Song [abc123].mp3"

    def fake_run(args, output_path, video, cancel_event, progress_callback):
        audio.write_bytes(b"ID3 extracted audio")
        return (0, [], [str(audio)], [])

    video = Video(
        title="Song",
        url="https://example.com/watch?v=abc123",
        options=DownloadOptions(file_format="mp3"),
    )
    with patch.object(adapter, "_run_process", side_effect=fake_run):
        result = adapter.download(video, tmp_path)

    assert result.status == DownloadStatus.DONE
    assert result.path == audio

    dl = Mock()
    dl.get_output_path.return_value = tmp_path
    dl.on_progress = Mock()
    dl.on_complete = Mock()
    hist = Mock()
    AppController(
        search_service=Mock(),
        download_service=dl,
        thumbnail_service=Mock(),
        state_manager=Mock(),
        history_service=hist,
    )
    with patch("youmudow.services.notification_service.notify"):
        dl.on_complete.call_args[0][0](result)

    assert hist.add.call_args.kwargs["output_path"] == str(audio)
    assert hist.add.call_args.kwargs["file_size_bytes"] == len(b"ID3 extracted audio")
    assert audio.is_file()
