"""Tests for AppConfig."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from youmudow.app.config import AppConfig
from youmudow.app.settings import DEFAULT_SETTINGS
from youmudow.domain.models import DownloadOptions


@pytest.fixture(autouse=True)
def _isolated_config_file(tmp_path):
    """Keep every AppConfig() in this module off the real user config file.

    Without this, tests that only assert defaults silently read
    ~/.config/youmudow/config.json and fail depending on its contents.
    """
    with (
        patch("youmudow.app.config.CONFIG_DIR", tmp_path),
        patch("youmudow.app.config.CONFIG_FILE", tmp_path / "config.json"),
    ):
        yield


class TestAppConfig:
    def test_default_values(self):
        cfg = AppConfig()
        assert cfg.get("format") == "mp3"
        assert cfg.get("quality") == "best"
        assert cfg.get("debug_mode") is False

    def test_set_and_get(self):
        cfg = AppConfig()
        cfg.set("format", "mp4")
        assert cfg.get("format") == "mp4"

    def test_window_geometry_property(self):
        cfg = AppConfig()
        cfg.window_geometry = "800x600+100+100"
        assert cfg.window_geometry == "800x600+100+100"

    def test_output_path_property(self):
        cfg = AppConfig()
        cfg.output_path = "/tmp/test"
        assert Path(cfg.output_path) == Path("/tmp/test")

    def test_to_download_options(self):
        cfg = AppConfig()
        opts = cfg.to_download_options()
        assert isinstance(opts, DownloadOptions)
        assert opts.file_format == "mp3"

    def test_from_download_options(self):
        cfg = AppConfig()
        opts = DownloadOptions(file_format="mp4", quality="1080p")
        cfg.from_download_options(opts)
        assert cfg.get("format") == "mp4"
        assert cfg.get("quality") == "1080p"

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig()
            cfg.set("format", "flac")
            with (
                patch("youmudow.app.config.CONFIG_DIR", Path(tmp)),
                patch("youmudow.app.config.CONFIG_FILE", Path(tmp) / "config.json"),
            ):
                cfg.save()
                assert (Path(tmp) / "config.json").exists()

    def test_corrupted_config_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "config.json"
            config_file.write_text("invalid json{{{")
            with patch("youmudow.app.config.CONFIG_FILE", config_file):
                cfg = AppConfig()
                assert cfg.get("format") == "mp3"

    def test_corrupted_config_is_preserved_as_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "config.json"
            config_file.write_text("invalid json{{{", encoding="utf-8")
            with patch("youmudow.app.config.CONFIG_FILE", config_file):
                cfg = AppConfig()
            assert cfg.get("format") == "mp3"
            backup = config_file.with_suffix(".json.corrupt")
            assert backup.exists()
            assert backup.read_text(encoding="utf-8") == "invalid json{{{"
            assert not config_file.exists()

    def test_non_dict_json_root_falls_back_to_defaults(self):
        for payload in ("[]", '"x"', "5"):
            with tempfile.TemporaryDirectory() as tmp:
                config_file = Path(tmp) / "config.json"
                config_file.write_text(payload, encoding="utf-8")
                with patch("youmudow.app.config.CONFIG_FILE", config_file):
                    cfg = AppConfig()
                assert cfg.get("format") == "mp3"
                assert cfg.get("quality") == "best"
                assert config_file.with_suffix(".json.corrupt").exists()

    def test_non_utf8_config_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "config.json"
            config_file.write_bytes(b'{"format": "mp4", "output_path": "\xff\xfe"}')
            with patch("youmudow.app.config.CONFIG_FILE", config_file):
                cfg = AppConfig()
                assert cfg.get("format") == "mp3"
            backup = config_file.with_suffix(".json.corrupt")
            assert backup.exists()
            assert backup.read_bytes() == b'{"format": "mp4", "output_path": "\xff\xfe"}'

    def test_save_is_atomic_and_leaves_no_tmp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "config.json"
            with (
                patch("youmudow.app.config.CONFIG_DIR", Path(tmp)),
                patch("youmudow.app.config.CONFIG_FILE", config_file),
            ):
                cfg = AppConfig()
                cfg.set("format", "flac")
                cfg.save()
            assert list(Path(tmp).glob("*.tmp")) == []
            assert list(Path(tmp).iterdir()) == [config_file]

    def test_failed_save_leaves_no_tmp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "config.json"
            original = json.dumps({"format": "mp3"}, indent=2)
            config_file.write_text(original, encoding="utf-8")
            with (
                patch("youmudow.app.config.CONFIG_DIR", Path(tmp)),
                patch("youmudow.app.config.CONFIG_FILE", config_file),
                patch(
                    "youmudow.services.persistence.os.replace",
                    side_effect=OSError("no space"),
                ),
            ):
                cfg = AppConfig()
                cfg.set("format", "flac")
                cfg.save()
            assert list(Path(tmp).glob("*.tmp")) == []
            assert config_file.read_text(encoding="utf-8") == original

    def test_load_oserror_falls_back_to_defaults(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(tmp)),
        ):
            cfg = AppConfig()
            assert cfg.get("format") == "mp3"

    def test_save_oserror_is_swallowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocking = Path(tmp) / "blocking"
            blocking.write_text("not a directory")
            with patch("youmudow.app.config.CONFIG_DIR", blocking):
                cfg = AppConfig()
                cfg.set("format", "mp4")
                cfg.save()  # should not raise

    def test_get_str_returns_default_when_value_is_none(self):
        cfg = AppConfig()
        cfg.set("format", None)
        assert cfg.get_str("format", "mp3") == "mp3"

    def test_get_str_missing_key_returns_default(self):
        assert AppConfig().get_str("missing", "fallback") == "fallback"

    def test_instances_do_not_share_the_default_search_history(self):
        with (
            tempfile.TemporaryDirectory() as first_tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(first_tmp) / "config.json"),
        ):
            first = AppConfig()
            first.add_search("leak")

        with (
            tempfile.TemporaryDirectory() as second_tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(second_tmp) / "config.json"),
        ):
            second = AppConfig()

        assert second.get_search_history() == []

    def test_add_search_prepends_and_dedups(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(tmp) / "config.json"),
        ):
            cfg = AppConfig()
            cfg.add_search("second")
            cfg.add_search("first")
            cfg.add_search("second")
            assert cfg.get_search_history() == ["second", "first"]

    def test_add_search_truncates_to_ten(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(tmp) / "config.json"),
        ):
            cfg = AppConfig()
            for i in range(12):
                cfg.add_search(f"query-{i}")
            assert len(cfg.get_search_history()) == 10
            assert cfg.get_search_history()[0] == "query-11"

    def test_get_search_history_returns_empty_for_non_list(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(tmp) / "config.json"),
        ):
            cfg = AppConfig()
            cfg.set("search_history", "not-a-list")
            assert cfg.get_search_history() == []

    def test_search_history_entries_coerced_to_string(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("youmudow.app.config.CONFIG_FILE", Path(tmp) / "config.json"),
        ):
            cfg = AppConfig()
            cfg.set("search_history", [123, 456])
            assert cfg.get_search_history() == ["123", "456"]


def test_playlist_limit_defaults_to_50():
    assert AppConfig().playlist_limit == 50


def test_playlist_limit_is_clamped():
    config = AppConfig()
    config.playlist_limit = 0
    assert config.playlist_limit == 1
    config.playlist_limit = 10_000
    assert config.playlist_limit == 500
    config.playlist_limit = 200
    assert config.playlist_limit == 200


def test_a_corrupt_config_is_moved_aside_and_defaults_are_used(tmp_path, caplog):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    with caplog.at_level("WARNING", logger="youmudow.app.config"):
        config = AppConfig(path)
    assert config.get("max_retries") == DEFAULT_SETTINGS["max_retries"]
    assert path.with_suffix(".json.corrupt").exists()
    assert "Corrupted config file" in caplog.text


def test_a_json_document_that_is_not_an_object_is_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    config = AppConfig(path)
    assert config.get("format") == "mp3"


def test_an_unreadable_config_only_warns(tmp_path, monkeypatch, caplog):
    import builtins

    path = tmp_path / "config.json"
    path.write_text("{}", encoding="utf-8")

    def explode(*_args, **_kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(builtins, "open", explode)
    with caplog.at_level("WARNING", logger="youmudow.app.config"):
        config = AppConfig(path)
    assert config.get("format") == "mp3"
    assert "Failed to load config" in caplog.text


def test_a_save_that_fails_only_warns(tmp_path, monkeypatch, caplog):
    path = tmp_path / "config.json"
    config = AppConfig(path)

    def explode(*_args, **_kwargs):
        raise OSError("read-only")

    monkeypatch.setattr("youmudow.app.config.write_atomic", explode)
    with caplog.at_level("WARNING", logger="youmudow.app.config"):
        config.save()
    assert "Failed to save config" in caplog.text


def test_get_str_falls_back_when_the_value_is_null(tmp_path):
    config = AppConfig(tmp_path / "config.json")
    config.set("theme", None)
    assert config.get_str("theme", "dark") == "dark"


def test_the_playlist_limit_is_clamped_and_tolerates_junk(tmp_path):
    config = AppConfig(tmp_path / "config.json")
    config.set("playlist_limit", "junk")
    assert config.playlist_limit == 50
    config.set("playlist_limit", 9999)
    assert config.playlist_limit == 500
    config._data["playlist_limit"] = object()
    assert config.playlist_limit == 50


def test_the_playlist_limit_setter_keeps_it_inside_the_range(tmp_path):
    config = AppConfig(tmp_path / "config.json")
    config.playlist_limit = 0
    assert config.playlist_limit == 1
    config.playlist_limit = "junk"
    assert config.playlist_limit == 50


def test_search_history_moves_repeats_to_the_front_and_caps_the_list(tmp_path):
    config = AppConfig(tmp_path / "config.json")
    for name in [f"q{i}" for i in range(12)]:
        config.add_search(name)
    config.add_search("q3")
    history = config.get_search_history()
    assert history[0] == "q3"
    assert len(history) == 10


def test_a_search_history_of_the_wrong_type_is_ignored(tmp_path):
    config = AppConfig(tmp_path / "config.json")
    config._data["search_history"] = "nope"
    assert config.get_search_history() == []


def test_playlist_limit_tolerates_junk_in_both_directions():
    config = AppConfig(path=Path("/tmp/unused-test-config.json"))
    config._data["playlist_limit"] = "junk"
    assert config.playlist_limit == 50

    config._data["playlist_limit"] = "700"
    assert config.playlist_limit == 500

    config.playlist_limit = "junk"
    assert config.playlist_limit == 50
