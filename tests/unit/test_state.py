"""Tests for StateManager."""

import copy

from youmudow.app.state import AppMode, AppState, AppStateData, StateManager
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import Video


class TestStateManager:
    def test_initial_state(self):
        sm = StateManager()
        assert sm.state == AppState.IDLE
        assert sm.mode == AppMode.NORMAL
        assert sm.get_snapshot().error_message == ""

    def test_set_state(self):
        sm = StateManager()
        sm.set_state(AppState.SEARCHING)
        assert sm.state == AppState.SEARCHING

    def test_set_mode(self):
        sm = StateManager()
        sm.set_mode(AppMode.DEBUG)
        assert sm.mode == AppMode.DEBUG

    def test_set_error(self):
        sm = StateManager()
        sm.set_error("test error")
        assert sm.state == AppState.ERROR
        assert sm.get_snapshot().error_message == "test error"

    def test_clear_error(self):
        sm = StateManager()
        sm.set_error("test")
        sm.clear_error()
        assert sm.state == AppState.IDLE

    def test_search_results(self):
        sm = StateManager()
        results = [Video(title="A", url="url1"), Video(title="B", url="url2")]
        sm.set_search_results(results)
        assert sm.get_search_results() == results

    def test_add_to_queue(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        assert v in sm.get_queue()
        assert v.status == DownloadStatus.QUEUED

    def test_add_to_queue_duplicate_url_ignored(self):
        """Mirrors DownloadService: a URL already queued is not re-added."""
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        dup = Video(title="Copy", url="url")
        sm.add_to_queue(dup)
        assert len(sm.get_queue()) == 1
        assert sm.get_queue()[0] is v
        assert dup.status != DownloadStatus.QUEUED

    def test_add_to_queue_duplicate_active_ignored(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        dup = Video(title="Copy", url="url")
        sm.add_to_queue(dup)
        assert len(sm.get_queue()) == 0
        assert len(sm.get_snapshot().active_downloads) == 1

    def test_add_to_queue_same_url_allowed_after_finish(self):
        """A finished download may be queued again for retry."""
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.finish_download(v)
        again = Video(title="Retry", url="url")
        sm.add_to_queue(again)
        assert len(sm.get_queue()) == 1

    def test_add_to_queue_same_object_allowed_after_clear(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.clear_queue()
        sm.add_to_queue(v)
        assert len(sm.get_queue()) == 1

    def test_remove_from_queue(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.remove_from_queue(v)
        assert v not in sm.get_queue()

    def test_clear_queue(self):
        sm = StateManager()
        sm.add_to_queue(Video(title="A", url="a"))
        sm.add_to_queue(Video(title="B", url="b"))
        sm.clear_queue()
        assert sm.get_queue() == []

    def test_start_download(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        assert v not in sm.get_queue()
        assert v in sm.get_snapshot().active_downloads
        assert v.status == DownloadStatus.DOWNLOADING
        assert sm.state == AppState.DOWNLOADING

    def test_start_download_idempotent_active(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.start_download(v)
        assert sm.get_snapshot().active_downloads == [v]
        assert v not in sm.get_queue()

    def test_start_download_already_active_keeps_single_entry(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.start_download(Video(title="Copy", url=v.url))
        assert len(sm.get_snapshot().active_downloads) == 1

    def test_finish_download(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        v.status = DownloadStatus.DONE
        sm.finish_download(v)
        assert v not in sm.get_snapshot().active_downloads
        assert v in sm.get_completed_downloads()
        assert sm.state == AppState.IDLE

    def test_finish_download_error_not_completed(self):
        """A failed download must not be recorded as a completed one."""
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        v.status = DownloadStatus.ERROR
        v.error_message = "Authentication required"
        sm.finish_download(v)
        assert v not in sm.get_completed_downloads()
        assert v in sm.get_failed_downloads()
        assert v in sm.get_snapshot().failed_downloads

    def test_finish_download_bounded(self):
        sm = StateManager()
        for i in range(StateManager._MAX_FINISHED + 20):
            v = Video(title=f"T{i}", url=f"url{i}")
            sm.add_to_queue(v)
            sm.start_download(v)
            v.status = DownloadStatus.DONE
            sm.finish_download(v)
        completed = sm.get_completed_downloads()
        assert len(completed) == StateManager._MAX_FINISHED
        assert completed[-1].url == f"url{StateManager._MAX_FINISHED + 19}"

    def test_cancel_download_kept_as_failed_entry(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.cancel_download(v)
        assert v in sm.get_failed_downloads()
        assert v.status == DownloadStatus.CANCELLED

    def test_queue_ids_are_unique_and_survive_requeue(self):
        sm = StateManager()
        first = Video(title="Test", url="url")
        sm.add_to_queue(first)
        sm.start_download(first)
        first.status = DownloadStatus.DONE
        sm.finish_download(first)
        again = Video(title="Test", url="url")
        sm.add_to_queue(again)
        snap = sm.get_snapshot()
        ids = [
            v.queue_id
            for v in list(snap.queue) + list(snap.active_downloads) + list(snap.completed_downloads)
        ]
        assert all(ids)
        assert len(set(ids)) == len(ids)

    def test_remove_from_queue_removes_completed_entry(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        v.status = DownloadStatus.DONE
        sm.finish_download(v)
        sm.remove_from_queue(v)
        assert sm.get_completed_downloads() == []

    def test_remove_from_queue_targets_the_right_duplicate(self):
        """Removing the finished row must not drop the re-queued row."""
        sm = StateManager()
        first = Video(title="Test", url="url")
        sm.add_to_queue(first)
        sm.start_download(first)
        first.status = DownloadStatus.DONE
        sm.finish_download(first)
        again = Video(title="Test", url="url")
        sm.add_to_queue(again)
        sm.remove_from_queue(first)
        assert sm.get_completed_downloads() == []
        assert [v.url for v in sm.get_queue()] == ["url"]

    def test_update_progress(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.update_progress(v, 50.0)
        assert v.progress == 50.0

    def test_cancel_download(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.cancel_download(v)
        snap = sm.get_snapshot()
        assert v not in snap.active_downloads
        assert v not in sm.get_queue()
        assert v.status == DownloadStatus.CANCELLED
        assert snap.state == AppState.IDLE

    def test_cancel_download_idempotent(self):
        sm = StateManager()
        v = Video(title="A", url="a")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.cancel_download(v)
        sm.cancel_download(v)
        assert sm.get_snapshot().active_downloads == []
        assert v not in sm.get_queue()

    def test_stop_all_clears_active(self):
        sm = StateManager()
        v1 = Video(title="A", url="a")
        v2 = Video(title="B", url="b")
        sm.add_to_queue(v1)
        sm.add_to_queue(v2)
        sm.start_download(v1)
        sm.start_download(v2)
        assert len(sm.get_snapshot().active_downloads) == 2
        assert sm.state == AppState.DOWNLOADING

        sm.stop_all()
        snap = sm.get_snapshot()
        assert snap.active_downloads == []
        assert snap.state == AppState.IDLE
        assert v1.status == DownloadStatus.CANCELLED
        assert v2.status == DownloadStatus.CANCELLED

    def test_stop_all_idempotent(self):
        sm = StateManager()
        sm.stop_all()
        sm.stop_all()
        assert sm.state == AppState.IDLE
        assert sm.get_snapshot().active_downloads == []

    def test_stop_all_notifies(self):
        sm = StateManager()
        calls = []
        sm.on_change(lambda s: calls.append(1))
        v = Video(title="A", url="a")
        sm.add_to_queue(v)
        sm.start_download(v)
        calls.clear()
        sm.stop_all()
        assert len(calls) == 1

    def test_snapshot(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        snap = sm.get_snapshot()
        assert isinstance(snap, AppStateData)
        assert v in snap.queue

    def test_snapshot_is_deep_copy(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        snap = sm.get_snapshot()
        snap.queue[0].title = "HACKED"
        snap.queue[0].progress = 99.0
        assert sm.get_queue()[0].title == "Test"
        assert sm.get_queue()[0].progress == 0.0

    def test_snapshot_mutation_of_nested_options_isolated(self):
        from youmudow.domain.models import DownloadOptions

        sm = StateManager()
        v = Video(
            title="Test",
            url="url",
            options=DownloadOptions(file_format="mp3", quality="192kbps"),
        )
        sm.add_to_queue(v)
        snap = sm.get_snapshot()
        snap.queue[0].options.file_format = "mp4"
        assert sm.get_queue()[0].options.file_format == "mp3"

    def test_mutation_tolerant_matching(self):
        sm = StateManager()
        v = Video(title="Test", url="url")
        sm.add_to_queue(v)
        sm.start_download(v)
        sm.update_progress(v, 50.0, "1MB/s", "10s")
        snapshot_copy = copy.deepcopy(v)
        sm.cancel_download(snapshot_copy)
        assert v not in sm.get_snapshot().active_downloads
        assert v.status == DownloadStatus.CANCELLED

    def test_on_change_callback(self):
        sm = StateManager()
        calls = []
        sm.on_change(lambda s: calls.append(1))
        sm.set_state(AppState.SEARCHING)
        assert len(calls) == 1

    def test_reset(self):
        sm = StateManager()
        sm.add_to_queue(Video(title="A", url="a"))
        sm.set_state(AppState.SEARCHING)
        sm.reset()
        assert sm.state == AppState.IDLE
        assert sm.get_queue() == []

    def test_update_progress_throttled(self):
        import time

        sm = StateManager()
        calls = []
        sm.on_change(lambda s: calls.append(time.monotonic()))
        v = Video(title="T", url="u")
        sm.add_to_queue(v)
        calls.clear()

        for i in range(20):
            sm.update_progress(v, float(i), "1MB/s", "10s")

        assert len(calls) <= 3, f"Too many callbacks: {len(calls)}"

    def test_snapshot_video_independence(self):
        sm = StateManager()
        v = Video(title="T", url="u")
        sm.add_to_queue(v)
        snap = sm.get_snapshot()
        snap_video = snap.queue[0]
        snap_video.title = "MUTATED"
        snap_video.status = DownloadStatus.DONE
        assert sm.get_queue()[0].title == "T"
        assert sm.get_queue()[0].status == DownloadStatus.QUEUED

    def test_snapshot_options_independence(self):
        from youmudow.domain.models import DownloadOptions

        opts = DownloadOptions(quality="720p")
        v = Video(title="T", url="u", options=opts)
        sm = StateManager()
        sm.add_to_queue(v)
        snap = sm.get_snapshot()
        snap_opts = snap.queue[0].options
        snap_opts.quality = "MUTATED"
        orig = sm.get_queue()[0].options
        assert orig is not None
        assert orig.quality == "720p"

    def test_snapshot_newly_returned_is_independent(self):
        sm = StateManager()
        v = Video(title="T", url="u")
        sm.add_to_queue(v)
        snap = sm.get_snapshot()
        v.title = "CHANGED"
        assert snap.queue[0].title == "T"


class TestAppStateData:
    def test_defaults(self):
        d = AppStateData(
            search_results=[],
            queue=[],
            active_downloads=[],
            completed_downloads=[],
            failed_downloads=[],
            state=AppState.IDLE,
            mode=AppMode.NORMAL,
            error_message="",
        )
        assert d.state == AppState.IDLE
        assert d.mode == AppMode.NORMAL


def test_move_in_queue_notifies_observers():
    sm = StateManager()
    a = Video(title="a", url="a")
    b = Video(title="b", url="b")
    sm.add_to_queue(a)
    sm.add_to_queue(b)
    calls = []
    sm.on_change(lambda s: calls.append(1))
    assert sm.move_in_queue(b, 0) is True
    assert calls


def test_finish_download_is_idempotent():
    sm = StateManager()
    v = Video(title="v", url="u")
    v.status = DownloadStatus.DONE
    sm.start_download(v)
    sm.finish_download(v)
    first = len(sm.get_snapshot().completed_downloads)
    sm.finish_download(v)  # already removed: must not add a second row
    assert len(sm.get_snapshot().completed_downloads) == first


def test_stop_all_keeps_cancelled_rows_visible():
    sm = StateManager()
    v = Video(title="v", url="u")
    sm.start_download(v)
    sm.stop_all()
    snap = sm.get_snapshot()
    assert snap.active_downloads == []
    assert any(e.url == "u" for e in snap.failed_downloads)


def test_requeue_interrupted_moves_the_row_back_to_the_queue():
    sm = StateManager()
    v = Video(title="v", url="https://x.test/v")
    sm.start_download(v)
    sm.stop_all()
    assert any(e.url == v.url for e in sm.get_snapshot().failed_downloads)

    v.status = DownloadStatus.READY
    sm.requeue_interrupted([v])

    snap = sm.get_snapshot()
    assert [e.url for e in snap.queue] == ["https://x.test/v"]
    assert not [e for e in snap.failed_downloads if e.url == v.url]
    assert v.status is DownloadStatus.QUEUED


def test_requeue_interrupted_does_not_duplicate_an_already_queued_url():
    sm = StateManager()
    v = Video(title="v", url="https://x.test/v")
    sm.add_to_queue(v)
    sm.requeue_interrupted([v])
    assert len(sm.get_snapshot().queue) == 1
