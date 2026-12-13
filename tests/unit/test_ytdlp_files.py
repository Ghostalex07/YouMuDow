"""Tests for resolving the file a download produced."""

from pathlib import Path

from youmudow.adapters.ytdlp_files import (
    existing_files,
    resolve_destination,
    resolve_output_file,
)


def _touch(folder: Path, name: str, mtime: float) -> Path:
    path = folder / name
    path.write_bytes(b"x")
    path.touch()
    import os

    os.utime(path, (mtime, mtime))
    return path


def test_existing_files_tolerates_an_unreadable_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "glob", lambda self, pattern: (_ for _ in ()).throw(OSError("no")))

    assert existing_files(tmp_path) == set()


def test_resolving_a_file_tolerates_an_unreadable_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "glob", lambda self, pattern: (_ for _ in ()).throw(OSError("no")))

    assert resolve_output_file(tmp_path, "song", set()) is None


def test_the_newest_title_match_wins(tmp_path):
    older = _touch(tmp_path, "song.mp3", 1000)
    _touch(tmp_path, "other.mp3", 2000)
    newest = _touch(tmp_path, "song.flac", 3000)

    assert resolve_output_file(tmp_path, "song", set()) == newest
    assert older.exists()


def test_without_a_title_match_the_newest_new_file_wins(tmp_path):
    preexisting = _touch(tmp_path, "pre.mp3", 5000)
    newer = _touch(tmp_path, "newer.mp3", 2000)
    _touch(tmp_path, "older.mp3", 1000)

    assert resolve_output_file(tmp_path, "song", {preexisting}) == newer


def test_an_empty_folder_resolves_to_nothing(tmp_path):
    assert resolve_output_file(tmp_path, "song", set()) is None


def test_a_reported_destination_wins_over_the_glob(tmp_path):
    reported = _touch(tmp_path, "reported.mp3", 1000)
    _touch(tmp_path, "newer.mp3", 2000)

    assert resolve_destination([str(reported)], tmp_path, "song", set()) == reported


def test_a_preexisting_destination_is_ignored(tmp_path):
    old = _touch(tmp_path, "old.mp3", 1000)

    assert resolve_destination([str(old)], tmp_path, "song", {old}) is None


def test_an_already_downloaded_file_is_accepted(tmp_path):
    old = _touch(tmp_path, "old.mp3", 1000)

    assert resolve_destination([], tmp_path, "song", {old}, already_downloaded=[str(old)]) == old


def test_a_captured_file_is_used_before_the_glob(tmp_path):
    captured = _touch(tmp_path, "captured.mp3", 1000)
    _touch(tmp_path, "newer.mp3", 2000)

    result = resolve_destination([], tmp_path, "song", set(), captured=captured)

    assert result == captured


def test_the_last_resort_globs_the_folder(tmp_path):
    fresh = _touch(tmp_path, "fresh.mp3", 1000)

    assert resolve_destination([], tmp_path, "fresh", set()) == fresh
