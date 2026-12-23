"""Deleting duplicate copies must never remove the only surviving file."""

import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from youmudow.domain.duplicates import DuplicateGroup
from youmudow.domain.models import HistoryEntry
from youmudow.services.duplicate_cleanup import _file_identity, delete_duplicate_files
from youmudow.services.library_store import LibraryStore


def _entry(url: str, path: Path, when: str, size: int = 5) -> HistoryEntry:
    return HistoryEntry(
        title=path.stem,
        url=url,
        uploader="U",
        file_format="mp3",
        output_path=str(path),
        downloaded_at=when,
        duration=10,
        file_size_bytes=size,
    )


def _store(tmp_path: Path, *entries: HistoryEntry) -> LibraryStore:
    store = LibraryStore(tmp_path / "library.db")
    for entry in entries:
        store.add_history(entry)
    return store


def test_the_same_path_only_loses_the_extra_history_row(tmp_path):
    path = tmp_path / "song.mp3"
    path.write_bytes(b"same")
    keep = _entry("https://x.test/keep", path, "2026-02-01T00:00:00", size=4)
    extra = _entry("https://x.test/extra", path, "2026-01-01T00:00:00", size=4)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert path.exists()
    assert [entry.url for entry in store.history()] == ["https://x.test/keep"]
    store.close()


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks needs extra privileges")
def test_a_symlink_to_the_kept_file_is_not_deleted(tmp_path):
    target = tmp_path / "song.mp3"
    target.write_bytes(b"same")
    link = tmp_path / "link.mp3"
    link.symlink_to(target)
    keep = _entry("https://x.test/keep", target, "2026-02-01T00:00:00", size=4)
    extra = _entry("https://x.test/extra", link, "2026-01-01T00:00:00", size=4)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert target.exists()
    assert link.is_symlink()
    assert [entry.url for entry in store.history()] == ["https://x.test/keep"]
    store.close()


def test_the_same_size_with_different_content_is_kept(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    extra_path = tmp_path / "extra.mp3"
    keep_path.write_bytes(b"12345")
    extra_path.write_bytes(b"abcde")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)
    warnings: list[str] = []

    deleted, freed = delete_duplicate_files(
        [DuplicateGroup(keep=keep, extras=(extra,))], store, on_warning=warnings.append
    )

    assert (deleted, freed) == (0, 0)
    assert keep_path.exists() and extra_path.exists()
    assert len(store.history()) == 2
    assert warnings
    store.close()


def test_a_missing_kept_copy_protects_its_extras(tmp_path):
    keep_path = tmp_path / "gone.mp3"
    extra_path = tmp_path / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert extra_path.exists()
    assert len(store.history()) == 2
    store.close()


def test_identical_content_at_different_paths_is_deleted(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    extra_path = tmp_path / "extra.mp3"
    keep_path.write_bytes(b"12345")
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (1, 5)
    assert keep_path.exists()
    assert not extra_path.exists()
    assert [entry.url for entry in store.history()] == ["https://x.test/keep"]
    store.close()


def test_a_missing_extra_only_drops_its_stale_row(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"12345")
    missing = tmp_path / "missing.mp3"
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", missing, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert [entry.url for entry in store.history()] == ["https://x.test/keep"]
    store.close()


def test_an_unreadable_kept_file_stops_the_group(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.mkdir()
    extra_path = tmp_path / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert extra_path.exists()
    assert len(store.history()) == 2
    store.close()


def test_an_unreadable_extra_is_kept(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = tmp_path / "extra.mp3"
    extra_path.mkdir()
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert extra_path.exists()
    assert len(store.history()) == 2
    store.close()


def test_a_file_that_cannot_be_unlinked_keeps_its_row(tmp_path, monkeypatch):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = tmp_path / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)
    original_unlink = Path.unlink

    def deny(self, *args, **kwargs):
        if self == extra_path:
            raise PermissionError("read-only folder")
        return original_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", deny)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (0, 0)
    assert extra_path.exists()
    assert len(store.history()) == 2
    store.close()


def test_the_output_folder_restriction_is_optional(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = tmp_path / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], store)

    assert (deleted, freed) == (1, 5)
    assert not extra_path.exists()
    store.close()


def test_a_missing_output_root_refuses_to_delete(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = tmp_path / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files(
        [DuplicateGroup(keep=keep, extras=(extra,))],
        store,
        restrict_to_output_root=True,
    )

    assert (deleted, freed) == (0, 0)
    assert extra_path.exists()
    assert len(store.history()) == 2
    store.close()


def test_a_file_outside_the_output_root_is_kept(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    keep_path = root / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = tmp_path / "outside.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files(
        [DuplicateGroup(keep=keep, extras=(extra,))],
        store,
        output_root=root.resolve(),
        restrict_to_output_root=True,
    )

    assert (deleted, freed) == (0, 0)
    assert extra_path.exists()
    assert len(store.history()) == 2
    store.close()


def test_a_file_inside_the_output_root_is_deleted(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    keep_path = root / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = root / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)
    store = _store(tmp_path, keep, extra)

    deleted, freed = delete_duplicate_files(
        [DuplicateGroup(keep=keep, extras=(extra,))],
        store,
        output_root=root.resolve(),
        restrict_to_output_root=True,
    )

    assert (deleted, freed) == (1, 5)
    assert not extra_path.exists()
    store.close()


def test_without_a_store_the_files_are_still_deleted(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"12345")
    extra_path = tmp_path / "extra.mp3"
    extra_path.write_bytes(b"12345")
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00", size=5)
    extra = _entry("https://x.test/extra", extra_path, "2026-01-01T00:00:00", size=5)

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))])

    assert (deleted, freed) == (1, 5)
    assert not extra_path.exists()


def test_the_same_path_without_a_store_does_nothing(tmp_path):
    path = tmp_path / "song.mp3"
    path.write_bytes(b"same")
    keep = _entry("https://x.test/keep", path, "2026-02-01T00:00:00", size=4)
    extra = _entry("https://x.test/extra", path, "2026-01-01T00:00:00", size=4)
    store = Mock()

    deleted, freed = delete_duplicate_files([DuplicateGroup(keep=keep, extras=(extra,))], None)

    assert (deleted, freed) == (0, 0)
    assert path.exists()
    assert not store.remove_history.called


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks needs extra privileges")
def test_two_symlinks_to_the_same_file_are_removed_and_counted_once(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"same")
    target = tmp_path / "target.mp3"
    target.write_bytes(b"same")
    first = tmp_path / "first.mp3"
    second = tmp_path / "second.mp3"
    first.symlink_to(target)
    second.symlink_to(target)
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00")
    extra_a = _entry("https://x.test/a", first, "2026-01-01T00:00:00", size=4)
    extra_b = _entry("https://x.test/b", second, "2026-01-02T00:00:00", size=4)
    store = _store(tmp_path, keep, extra_a, extra_b)

    deleted, freed = delete_duplicate_files(
        [DuplicateGroup(keep=keep, extras=(extra_a, extra_b))], store
    )

    assert (deleted, freed) == (1, 4)
    assert target.exists()
    assert not first.is_symlink()
    assert not second.is_symlink()
    assert [entry.url for entry in store.history()] == ["https://x.test/keep"]
    store.close()


@pytest.mark.skipif(os.name == "nt", reason="hard links need extra privileges")
def test_two_hard_links_to_the_same_file_are_removed_and_counted_once(tmp_path):
    keep_path = tmp_path / "keep.mp3"
    keep_path.write_bytes(b"same")
    first = tmp_path / "first.mp3"
    first.write_bytes(b"same")
    second = tmp_path / "second.mp3"
    os.link(first, second)
    keep = _entry("https://x.test/keep", keep_path, "2026-02-01T00:00:00")
    extra_a = _entry("https://x.test/a", first, "2026-01-01T00:00:00", size=4)
    extra_b = _entry("https://x.test/b", second, "2026-01-02T00:00:00", size=4)
    store = _store(tmp_path, keep, extra_a, extra_b)

    deleted, freed = delete_duplicate_files(
        [DuplicateGroup(keep=keep, extras=(extra_a, extra_b))], store
    )

    assert (deleted, freed) == (1, 4)
    assert not first.exists()
    assert not second.exists()
    assert [entry.url for entry in store.history()] == ["https://x.test/keep"]
    store.close()


def test_an_unreadable_file_has_no_identity(tmp_path):
    assert _file_identity(tmp_path / "missing.mp3") is None
