"""Tests for HistoryService."""

import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from youmudow.domain.models import Video
from youmudow.services.history_service import HistoryService


@pytest.fixture
def temp_history_file():
    with tempfile.TemporaryDirectory() as tmp:
        history_path = Path(tmp) / "history.json"
        with patch("youmudow.services.history_service.HISTORY_FILE", history_path):
            yield history_path


def make_video(title="Test", url="https://example.com/video"):
    return Video(title=title, url=url, uploader="Uploader", duration=120)


class TestHistoryService:
    def test_add_and_get(self, temp_history_file):
        hs = HistoryService()
        video = make_video()
        hs.add(video, "/tmp/test.mp3", "mp3", 1024)
        entries = hs.get_all()
        assert len(entries) == 1
        assert entries[0].title == "Test"
        assert entries[0].file_size_bytes == 1024

    def test_dedup_by_url(self, temp_history_file):
        hs = HistoryService()
        video = make_video(url="https://example.com/dup")
        hs.add(video, "/tmp/a.mp3", "mp3")
        hs.add(video, "/tmp/b.mp3", "mp3")
        entries = hs.get_all()
        assert len(entries) == 1

    def test_remove(self, temp_history_file):
        hs = HistoryService()
        video = make_video()
        hs.add(video, "/tmp/test.mp3", "mp3")
        entries = hs.get_all()
        hs.remove(entries[0])
        assert len(hs.get_all()) == 0

    def test_clear(self, temp_history_file):
        hs = HistoryService()
        hs.add(make_video(title="A"), "/tmp/a.mp3", "mp3")
        hs.add(make_video(title="B"), "/tmp/b.mp3", "mp3")
        hs.clear()
        assert len(hs.get_all()) == 0

    def test_search(self, temp_history_file):
        hs = HistoryService()
        hs.add(make_video(title="Song One", url="https://example.com/1"), "/tmp/1.mp3", "mp3")
        hs.add(make_video(title="Another Track", url="https://example.com/2"), "/tmp/2.mp3", "mp3")
        results = hs.search("Song")
        assert len(results) == 1
        assert results[0].title == "Song One"

    def test_persistence_across_instances(self, temp_history_file):
        hs1 = HistoryService()
        hs1.add(make_video(url="https://example.com/persist"), "/tmp/p.mp3", "mp3")
        hs2 = HistoryService()
        entries = hs2.get_all()
        assert len(entries) == 1
        assert entries[0].url == "https://example.com/persist"

    def test_corrupted_json_fallback(self, temp_history_file):
        temp_history_file.write_text("corrupted json", encoding="utf-8")
        hs = HistoryService()
        assert len(hs.get_all()) == 0

    def test_corrupted_history_is_preserved_as_backup(self, temp_history_file):
        raw = b'[{"title": "Truncated'
        temp_history_file.write_bytes(raw)
        hs = HistoryService()
        assert len(hs.get_all()) == 0
        backup = temp_history_file.with_suffix(".json.corrupt")
        assert backup.exists()
        assert backup.read_bytes() == raw
        assert not temp_history_file.exists()

    def test_non_list_history_root_is_preserved_as_backup(self, temp_history_file):
        temp_history_file.write_text('{"title": "not a list"}', encoding="utf-8")
        hs = HistoryService()
        assert len(hs.get_all()) == 0
        assert temp_history_file.with_suffix(".json.corrupt").exists()

    def test_save_is_atomic_and_leaves_no_tmp_file(self, temp_history_file):
        hs = HistoryService()
        hs.add(make_video(), "/tmp/test.mp3", "mp3")
        assert list(temp_history_file.parent.glob("*.tmp")) == []
        assert list(temp_history_file.parent.iterdir()) == [temp_history_file]

    def test_failed_save_keeps_previous_history_and_no_tmp_file(self, temp_history_file):
        hs = HistoryService()
        hs.add(make_video(url="https://example.com/keep"), "/tmp/keep.mp3", "mp3")
        before = temp_history_file.read_text(encoding="utf-8")
        with patch("youmudow.services.persistence.os.replace", side_effect=OSError("boom")):
            hs.add(make_video(url="https://example.com/new"), "/tmp/new.mp3", "mp3")
        assert list(temp_history_file.parent.glob("*.tmp")) == []
        assert temp_history_file.read_text(encoding="utf-8") == before


def test_add_dedups_beyond_the_first_fifty_entries(tmp_path, monkeypatch):
    from youmudow.services import history_service as hs

    monkeypatch.setattr(hs, "HISTORY_FILE", tmp_path / "history.json")
    service = HistoryService()
    for i in range(60):
        service.add(
            Video(title=str(i), url=f"https://x.test/{i}"), output_path="x", file_format="mp3"
        )
    service.add(Video(title="again", url="https://x.test/0"), output_path="x", file_format="mp3")
    assert sum(1 for e in service.get_all() if e.url == "https://x.test/0") == 1


def test_an_unreadable_history_file_starts_empty(tmp_path, monkeypatch, caplog):
    from youmudow.services import history_service as hs

    # A directory exists but cannot be read, so the failure is deterministic
    # even on a clean machine with no history file.
    unreadable = tmp_path / "history.json"
    unreadable.mkdir()
    monkeypatch.setattr(hs, "HISTORY_FILE", unreadable)

    with caplog.at_level("WARNING", logger="youmudow.services.history_service"):
        service = HistoryService()

    assert service.get_all() == []
    assert "Failed to load download history" in caplog.text


def test_the_history_is_trimmed_to_its_limit(monkeypatch, tmp_path):
    from youmudow.services import history_service as hs

    monkeypatch.setattr(hs, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(hs, "MAX_HISTORY", 2)
    service = HistoryService()
    for index in range(3):
        service.add(
            Video(title=str(index), url=f"https://x.test/{index}"),
            output_path="x",
            file_format="mp3",
        )

    assert len(service.get_all()) == 2


def test_removing_an_entry_that_is_not_there_is_tolerated():
    from youmudow.domain.models import HistoryEntry

    service = HistoryService()
    entry = HistoryEntry(
        title="x",
        url="https://x.test/x",
        uploader="",
        file_format="mp3",
        output_path="",
        downloaded_at="2026-01-01T00:00:00",
    )

    service.remove(entry)
