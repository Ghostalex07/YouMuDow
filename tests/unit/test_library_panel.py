"""Unit tests for the library tab's search and maintenance actions."""

import os
from unittest.mock import Mock

import pytest

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY"):
    pytest.skip("No display server available", allow_module_level=True)

from youmudow.domain.models import HistoryEntry
from youmudow.ui.widgets.library_panel import LibraryPanel


@pytest.fixture
def tk_root():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


def _stats():
    return {
        "count": 0,
        "total_bytes": 0,
        "by_month": [],
        "by_format": [],
        "by_uploader": [],
        "missing_files": [],
    }


def _panel(tk_root, **callbacks):
    defaults = {
        "stats_provider": _stats,
        "on_check": list,
        "on_requeue": lambda: 0,
        "on_open_folder": lambda: None,
    }
    defaults.update(callbacks)
    return LibraryPanel(tk_root, **defaults)


def _entry(title="Song"):
    return HistoryEntry(
        title=title,
        url=f"https://x.test/{title.lower()}",
        uploader="Channel",
        file_format="mp3",
        output_path="/tmp/song.mp3",
        downloaded_at="2026-01-01T00:00:00",
        file_size_bytes=2048,
    )


def test_searching_without_a_term_refreshes(tk_root):
    panel = _panel(tk_root, stats_provider=lambda: {**_stats(), "count": 3})

    panel._search_var.set("   ")
    panel._search()

    assert "3" in panel._summary.cget("text")


def test_searching_without_a_handler_refreshes(tk_root):
    panel = _panel(tk_root, stats_provider=lambda: {**_stats(), "count": 2})

    panel._search_var.set("song")
    panel._search()

    assert "2" in panel._summary.cget("text")


def test_searching_with_results_renders_them(tk_root):
    panel = _panel(tk_root, on_search=lambda term: [_entry("One"), _entry("Two")])

    panel._search_var.set("one")
    panel._search()

    assert "2 match" in panel._summary.cget("text")
    assert "One" in panel._body.get("1.0", "end")


def test_searching_without_matches_says_so(tk_root):
    panel = _panel(tk_root, on_search=lambda term: [])

    panel._search_var.set("zzz")
    panel._search()

    assert "Nothing downloaded yet" in panel._body.get("1.0", "end")


def test_the_dedup_button_delegates(tk_root):
    dedup = Mock()
    panel = _panel(tk_root, on_dedup=dedup)

    panel._dedup()

    dedup.assert_called_once_with()


def test_the_dedup_button_without_a_handler_does_nothing(tk_root):
    panel = _panel(tk_root)

    panel._dedup()


def test_importing_without_scan_results_does_nothing(tk_root):
    on_import = Mock()
    panel = _panel(tk_root, on_import=on_import)

    panel._import_files()

    on_import.assert_not_called()


def test_importing_recorded_files_refreshes(tk_root):
    on_import = Mock(return_value=1)
    panel = _panel(tk_root, on_import=on_import, stats_provider=lambda: {**_stats(), "count": 1})
    scanned = [_entry()]
    panel._scanned = scanned

    panel._import_files()

    on_import.assert_called_once_with(scanned)
    assert "1" in panel._summary.cget("text")


def test_requeueing_missing_files_delegates_and_refreshes(tk_root):
    on_requeue = Mock(return_value=1)
    panel = _panel(tk_root, on_requeue=on_requeue)
    panel._missing = ["one"]

    panel._requeue()

    on_requeue.assert_called_once_with()
    assert panel._missing == []


def test_scanning_without_a_handler_leaves_nothing(tk_root):
    panel = _panel(tk_root)

    panel._scan()

    assert panel._scanned == []


def test_scanning_records_the_files_and_lists_them(tk_root):
    from pathlib import Path

    from youmudow.services.folder_scan import ScannedFile

    files = [ScannedFile(path=Path("/tmp/one.mp3"), size=1)]
    panel = _panel(tk_root, on_scan=lambda: files)

    panel._scan()

    body = panel._body.get("1.0", "end")
    assert panel._scanned == files
    assert "not in the library" in body


def test_the_summary_breaks_down_formats_channels_and_months(tk_root):
    panel = _panel(
        tk_root,
        stats_provider=lambda: {
            "count": 4,
            "total_bytes": 4096,
            "by_month": [("2026-01", 2, 2048)],
            "by_format": [("mp3", 3, 3072), ("", 1, 1024)],
            "by_uploader": [("Channel", 4, 4096)],
            "missing_files": [],
        },
    )

    panel.refresh()

    body = panel._body.get("1.0", "end")
    assert "mp3" in body
    assert "Channel" in body
    assert "2026-01" in body
    assert "-" in body


def test_checking_the_library_lists_the_missing_files(tk_root):
    panel = _panel(tk_root, on_check=lambda: [f"file{i}.mp3" for i in range(12)])

    panel._check()

    body = panel._body.get("1.0", "end")
    assert "Missing files: 12" in body
    assert "file9.mp3" in body
    assert "file10.mp3" not in body


def test_refreshing_an_empty_library_says_so(tk_root):
    panel = _panel(tk_root)

    panel.refresh()

    assert "Nothing downloaded yet" in panel._body.get("1.0", "end")
