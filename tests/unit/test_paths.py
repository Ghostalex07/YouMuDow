"""Tests for filesystem path helpers."""

from pathlib import Path

from youmudow import paths
from youmudow.paths import cache_dir


def test_cache_dir_honors_xdg(monkeypatch, tmp_path):
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert cache_dir() == tmp_path / "youmudow"


def test_cache_dir_defaults_to_dot_cache(monkeypatch):
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    assert cache_dir() == Path.home() / ".cache" / "youmudow"


def test_cache_dir_windows(monkeypatch, tmp_path):
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert cache_dir() == tmp_path / "YouMuDow" / "cache"


def test_portable_mode_moves_every_path_next_to_the_executable(monkeypatch, tmp_path):
    import sys

    from youmudow import paths

    monkeypatch.setattr(sys, "executable", str(tmp_path / "YouMuDow"))
    monkeypatch.setenv(paths.PORTABLE_ENV, "1")

    root = tmp_path / "data"
    assert paths.config_dir() == root / "config"
    assert paths.database_file() == root / "config" / "youmudow.db"
    assert paths.queue_file() == root / "config" / "queue.json"
    assert paths.cache_dir() == root / "cache"


def test_the_marker_file_enables_portable_mode(monkeypatch, tmp_path):
    import sys

    from youmudow import paths

    monkeypatch.delenv(paths.PORTABLE_ENV, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "YouMuDow"))
    (tmp_path / paths.PORTABLE_MARKER).write_text("", encoding="utf-8")

    assert paths.config_dir() == tmp_path / "data" / "config"


def test_a_portable_flag_moves_everything_next_to_the_executable(tmp_path, monkeypatch):
    monkeypatch.setenv("YMD_PORTABLE", "yes")
    monkeypatch.setattr("sys.executable", str(tmp_path / "youmudow.exe"))

    assert paths.portable_root() == tmp_path / "data"
    assert paths.config_dir() == tmp_path / "data" / "config"
    assert paths.cache_dir() == tmp_path / "data" / "cache"


def test_a_marker_file_enables_portable_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("YMD_PORTABLE", raising=False)
    monkeypatch.setattr("sys.executable", str(tmp_path / "youmudow.exe"))
    (tmp_path / paths.PORTABLE_MARKER).write_text("", encoding="utf-8")

    assert paths.portable_root() == tmp_path / "data"


def test_a_flag_that_is_off_leaves_portable_mode_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("YMD_PORTABLE", "0")
    monkeypatch.setattr("sys.executable", str(tmp_path / "youmudow.exe"))
    monkeypatch.setattr("platform.system", lambda: "Linux")

    assert paths.portable_root() is None


def test_windows_uses_the_local_appdata_folders(tmp_path, monkeypatch):
    monkeypatch.delenv("YMD_PORTABLE", raising=False)
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)

    assert paths.config_dir() == tmp_path / "AppData" / "Local" / "YouMuDow"
    assert paths.cache_dir() == tmp_path / "local" / "YouMuDow" / "cache"


def test_windows_cache_falls_back_to_the_home_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)

    assert paths.cache_dir() == tmp_path / "AppData" / "Local" / "YouMuDow" / "cache"
