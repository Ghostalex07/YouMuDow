"""Tests for scanning the output folder."""

from pathlib import Path

from youmudow.services.folder_scan import ScannedFile, find_orphans, media_files


def _touch(path: Path, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_finds_media_files_and_ignores_the_rest(tmp_path):
    _touch(tmp_path / "song.mp3")
    _touch(tmp_path / "clip.MP4")
    _touch(tmp_path / "notes.txt")
    found = media_files(tmp_path)
    assert {item.path.name for item in found} == {"song.mp3", "clip.MP4"}


def test_scans_subfolders(tmp_path):
    _touch(tmp_path / "Channel" / "song.flac")
    assert [item.path.name for item in media_files(tmp_path)] == ["song.flac"]


def test_missing_folder_is_empty(tmp_path):
    assert media_files(tmp_path / "nope") == []


def test_orphans_exclude_known_paths(tmp_path):
    known = _touch(tmp_path / "known.mp3")
    orphan = _touch(tmp_path / "orphan.mp3")
    files = media_files(tmp_path)
    assert [item.path.name for item in find_orphans(files, [str(known)])] == [orphan.name]


def test_size_is_recorded(tmp_path):
    _touch(tmp_path / "song.mp3", b"12345")
    assert media_files(tmp_path)[0] == ScannedFile(path=tmp_path / "song.mp3", size=5)


def test_a_file_that_cannot_be_stat_ed_is_skipped(tmp_path):
    (tmp_path / "broken.mp3").symlink_to(tmp_path / "missing.mp3")

    assert media_files(tmp_path) == []


def test_a_file_that_vanishes_between_the_check_and_the_stat_is_skipped(tmp_path, monkeypatch):
    """``is_file()`` may pass and the file be gone by the time its size is read."""
    (tmp_path / "gone.mp3").write_bytes(b"x")
    (tmp_path / "kept.mp3").write_bytes(b"y")
    real_stat = Path.stat
    seen = {"gone.mp3": 0}

    def flaky_stat(self, *args, **kwargs):
        if self.name in seen:
            seen[self.name] += 1
            if seen[self.name] > 1:  # the first call is the is_file() check
                raise FileNotFoundError(2, "No such file or directory", str(self))
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", flaky_stat)

    assert [item.path.name for item in media_files(tmp_path)] == ["kept.mp3"]
    assert seen["gone.mp3"] == 2


def test_files_are_returned_newest_first(tmp_path):
    import os

    old = _touch(tmp_path / "old.mp3")
    new = _touch(tmp_path / "new.mp3")
    os.utime(old, (1_000_000, 1_000_000))
    os.utime(new, (2_000_000, 2_000_000))

    assert [item.path.name for item in media_files(tmp_path)] == ["new.mp3", "old.mp3"]
