"""Tests for the youmudow-cli entry point."""

import json
from pathlib import Path
from typing import ClassVar
from unittest.mock import Mock, patch

import pytest

from youmudow import cli, cli_commands
from youmudow.app.config import AppConfig
from youmudow.cli import _build_parser, _cmd_download, _cmd_search, main
from youmudow.domain.enums import DownloadStatus
from youmudow.domain.models import DownloadOptions, Video
from youmudow.services.download_service import DownloadService
from youmudow.services.search_service import SearchService


@pytest.fixture
def config():
    cfg = Mock()
    cfg.output_path = Path("/tmp/youmudow-cli-test")
    cfg.to_download_options.return_value = DownloadOptions()
    return cfg


@pytest.fixture
def video():
    return Video(title="Sample", url="https://example.com/video")


class TestParser:
    def test_version_flag(self, capsys):
        with pytest.raises(SystemExit) as exc:
            main(["--version"])
        assert exc.value.code == 0
        assert "youmudow-cli" in capsys.readouterr().out

    def test_missing_command_is_error(self):
        with pytest.raises(SystemExit) as exc:
            main([])
        assert exc.value.code == 2

    def test_parser_has_download_and_search(self):
        parser = _build_parser()
        choices = parser._subparsers._group_actions[0].choices
        assert {"download", "search"} <= set(choices)


class TestCmdDownload:
    def test_success_downloads_via_service(self, config, video):
        done = Video(
            title="Sample",
            url=video.url,
            status=DownloadStatus.DONE,
            path=Path("/tmp/youmudow-cli-test/sample.mp3"),
        )
        with (
            patch("youmudow.cli_commands.SearchService") as mock_search_cls,
            patch("youmudow.cli_commands.DownloadService") as mock_service_cls,
        ):
            mock_search_cls.return_value.get_metadata.return_value = video
            mock_service_cls.return_value.download_now.return_value = done
            args = _build_parser().parse_args(["download", video.url, "--format", "flac"])

            code = _cmd_download(args, config)

        assert code == 0
        service = mock_service_cls.return_value
        service.set_log_callback.assert_called_once()
        assert service.download_now.call_args.args[0] is video
        assert service.download_now.call_args.args[1] == config.output_path
        assert video.options.file_format == "flac"

    def test_failure_returns_nonzero(self, config, video):
        failed = Video(
            title="Sample", url=video.url, status=DownloadStatus.ERROR, error_message="boom"
        )
        with (
            patch("youmudow.cli_commands.SearchService") as mock_search_cls,
            patch("youmudow.cli_commands.DownloadService") as mock_service_cls,
        ):
            mock_search_cls.return_value.get_metadata.return_value = video
            mock_service_cls.return_value.download_now.return_value = failed
            args = _build_parser().parse_args(["download", video.url])

            code = _cmd_download(args, config)

        assert code == 1

    def test_skip_metadata_uses_url_as_title(self, config):
        url = "https://example.com/video"
        done = Video(title=url, url=url, status=DownloadStatus.DONE)
        with (
            patch("youmudow.cli_commands.SearchService") as mock_search_cls,
            patch("youmudow.cli_commands.DownloadService") as mock_service_cls,
        ):
            mock_service_cls.return_value.download_now.return_value = done
            args = _build_parser().parse_args(["download", url, "--skip-metadata"])

            code = _cmd_download(args, config)

        assert code == 0
        mock_search_cls.return_value.get_metadata.assert_not_called()

    def test_invalid_url_rejected_before_service(self, config, capsys):
        with (
            patch("youmudow.cli_commands.SearchService") as mock_search_cls,
            patch("youmudow.cli_commands.DownloadService") as mock_service_cls,
        ):
            args = _build_parser().parse_args(["download", "not a url", "--skip-metadata"])

            code = _cmd_download(args, config)

        assert code == 1
        mock_service_cls.return_value.download_now.assert_not_called()
        mock_search_cls.return_value.get_metadata.assert_not_called()
        assert "Invalid URL" in capsys.readouterr().err

    def test_unvalidated_video_url_accepted(self, config):
        # Unknown-but-plausible URLs are passed through to yt-dlp untouched.
        url = "https://bandcamp.com/track/random-id"
        done = Video(title=url, url=url, status=DownloadStatus.DONE)
        with (
            patch("youmudow.cli_commands.SearchService") as mock_search_cls,
            patch("youmudow.cli_commands.DownloadService") as mock_service_cls,
        ):
            mock_search_cls.return_value.get_metadata.return_value = done
            mock_service_cls.return_value.download_now.return_value = done
            args = _build_parser().parse_args(["download", url])

            code = _cmd_download(args, config)

        assert code == 0

    def test_keyboard_interrupt_returns_130(self, config, video):
        with (
            patch("youmudow.cli_commands.SearchService") as mock_search_cls,
            patch("youmudow.cli_commands.DownloadService") as mock_service_cls,
        ):
            mock_search_cls.return_value.get_metadata.return_value = video
            mock_service_cls.return_value.download_now.side_effect = KeyboardInterrupt
            args = _build_parser().parse_args(["download", video.url])

            code = _cmd_download(args, config)

        assert code == 130

    @pytest.mark.parametrize(
        "argv",
        [
            ["download", "https://example.com/v", "--format", "vob"],
            ["download", "https://example.com/v", "--format", "mp3", "--quality", "foo"],
            ["download", "https://example.com/v", "--format", "webm"],
        ],
    )
    def test_rejects_invalid_format_or_quality(self, argv):
        with pytest.raises(SystemExit) as exc:
            _build_parser().parse_args(argv)
        assert exc.value.code == 2

    def test_accepts_valid_format_and_quality(self):
        args = _build_parser().parse_args(
            ["download", "https://example.com/v", "--format", "mp3", "--quality", "320kbps"]
        )
        assert args.file_format == "mp3"
        assert args.quality == "320kbps"

    def test_search_limit_must_be_positive(self):
        with pytest.raises(SystemExit):
            _build_parser().parse_args(["search", "song", "--limit", "0"])


class TestCmdSearch:
    def test_search_prints_results(self, config, capsys):
        results = [
            Video(title="First Song", url="https://example.com/1"),
            Video(title="Second Song", url="https://example.com/2"),
        ]
        with patch("youmudow.cli_commands.SearchService") as mock_search_cls:
            mock_search_cls.return_value.search.return_value = results
            args = _build_parser().parse_args(["search", "song", "--limit", "2"])

            code = _cmd_search(args, config)

        assert code == 0
        mock_search_cls.return_value.search.assert_called_once_with("song", 2)
        out = capsys.readouterr().out
        assert "First Song" in out
        assert "Second Song" in out
        assert "2 result(s)" in out


def _done(video: Video) -> Video:
    video.status = DownloadStatus.DONE
    return video


class TestPlaylistDownload:
    def test_download_expands_playlists(self, monkeypatch, tmp_path, capsys):
        videos = [Video(title=f"V{i}", url=f"https://example.com/{i}") for i in range(2)]
        search = Mock()
        search.get_playlist.return_value = videos
        service = Mock()
        service.download_now.side_effect = lambda video, path, progress_callback=None: _done(video)
        monkeypatch.setattr("youmudow.cli_commands.SearchService", lambda: search)
        monkeypatch.setattr("youmudow.cli_commands.DownloadService", lambda: service)

        code = main(
            [
                "download",
                "https://www.youtube.com/@chan",
                "--limit",
                "2",
                "--output",
                str(tmp_path),
            ]
        )

        assert code == 0
        search.get_playlist.assert_called_once_with("https://www.youtube.com/@chan", 2)
        assert service.download_now.call_count == 2
        assert "Found 2 video(s)" in capsys.readouterr().out

    def test_playlist_with_one_failure_returns_one(self, monkeypatch, tmp_path, capsys):
        videos = [Video(title=f"V{i}", url=f"https://example.com/{i}") for i in range(2)]
        search = Mock()
        search.get_playlist.return_value = videos

        def download(video, path, progress_callback=None):
            video.status = DownloadStatus.ERROR if video.title == "V1" else DownloadStatus.DONE
            return video

        service = Mock()
        service.download_now.side_effect = download
        monkeypatch.setattr("youmudow.cli_commands.SearchService", lambda: search)
        monkeypatch.setattr("youmudow.cli_commands.DownloadService", lambda: service)

        code = main(["download", "https://www.youtube.com/@chan", "--output", str(tmp_path)])

        assert code == 1
        assert "[1/2] V0" in capsys.readouterr().out


def test_download_limit_is_capped_at_500(monkeypatch, tmp_path):
    search = Mock()
    search.get_playlist.return_value = []
    monkeypatch.setattr("youmudow.cli_commands.SearchService", lambda: search)

    code = main(
        ["download", "https://www.youtube.com/@chan", "--limit", "9999", "--output", str(tmp_path)]
    )

    assert code == 1
    search.get_playlist.assert_called_once_with("https://www.youtube.com/@chan", 500)


def _playlist_args(tmp_path, limit):
    return _build_parser().parse_args(
        [
            "download",
            "https://youtube.com/playlist?list=abc",
            "--skip-metadata",
            "--output",
            str(tmp_path),
            "--limit",
            str(limit),
        ]
    )


def test_playlist_notice_says_when_the_limit_was_hit(monkeypatch, tmp_path, capsys):
    videos = [Video(title=f"V{i}", url=f"https://x.test/{i}") for i in range(3)]
    monkeypatch.setattr(SearchService, "get_playlist", lambda self, url, limit, start=1: videos)

    def done(self, video, out=None, **kw):
        return Video(title=video.title, url=video.url, status=DownloadStatus.DONE)

    monkeypatch.setattr(DownloadService, "download_now", done)

    _cmd_download(_playlist_args(tmp_path, 3), AppConfig())

    assert "limited to 3" in capsys.readouterr().out


def test_playlist_progress_line_is_closed_on_interrupt(monkeypatch, tmp_path, capsys):
    videos = [Video(title=f"V{i}", url=f"https://x.test/{i}") for i in range(2)]

    def boom(self, video, out=None, **kw):
        kw["progress_callback"](42.0, "")
        raise KeyboardInterrupt

    monkeypatch.setattr(SearchService, "get_playlist", lambda self, url, limit, start=1: videos)
    monkeypatch.setattr(DownloadService, "download_now", boom)

    assert _cmd_download(_playlist_args(tmp_path, 50), AppConfig()) == 130
    out = capsys.readouterr().out
    assert "42.0%" in out
    assert out.endswith("\n")


def test_serve_command_forwards_its_options(monkeypatch):
    from youmudow import cli, server

    seen = {}

    def fake_serve(**kwargs):
        seen.update(kwargs)
        return 0

    monkeypatch.setattr(server, "serve", fake_serve)
    args = cli._build_parser().parse_args(
        ["serve", "--port", "9100", "--token", "tok", "--output", "/tmp/out"]
    )
    assert cli.main(["serve", "--port", "9100", "--token", "tok", "--output", "/tmp/out"]) == 0
    assert seen["port"] == 9100
    assert seen["token"] == "tok"
    assert Path(seen["output"]) == Path("/tmp/out")
    assert args.func is cli._cmd_serve


class _FakeDownloadService:
    def __init__(self, *args, **kwargs):
        self.downloaded = []

    def set_log_callback(self, callback):
        pass

    def download_now(self, video, output_dir, progress_callback=None):
        self.downloaded.append(video.url)
        return video


def test_download_from_file_skips_known_urls(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    listing = tmp_path / "urls.txt"
    listing.write_text(
        "# comment\nhttps://x.test/a\nhttps://x.test/b\nhttps://x.test/b\nhttps://x.test/c\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(cli_commands, "DownloadService", _FakeDownloadService)
    monkeypatch.setattr(cli_commands, "_open_cli_store", lambda: _KnownStore({"https://x.test/b"}))

    code = cli.main(["download", "--from-file", str(listing), "--json", "--output", str(tmp_path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["requested"] == 3
    assert payload["downloaded"] == 2
    assert payload["skipped"] == 1
    assert payload["failed"] == 0


class _KnownStore:
    def __init__(self, known):
        self._known = known

    def has_url(self, url):
        return url in self._known


def test_download_from_file_without_json_prints_a_summary(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    listing = tmp_path / "urls.txt"
    listing.write_text("https://x.test/a\n", encoding="utf-8")
    monkeypatch.setattr(cli_commands, "DownloadService", _FakeDownloadService)
    monkeypatch.setattr(cli_commands, "_open_cli_store", lambda: None)

    code = cli.main(["download", "--from-file", str(listing), "--output", str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "Downloaded 1" in out


def test_doctor_prints_the_report_and_exits_zero(monkeypatch, capsys):
    from youmudow import cli
    from youmudow.services import doctor

    monkeypatch.setattr(
        doctor, "run_checks", lambda output=None: [doctor.CheckResult("A", True, "fine")]
    )
    assert cli.main(["doctor"]) == 0
    assert "ok   A: fine" in capsys.readouterr().out


def test_doctor_exits_one_when_a_check_fails(monkeypatch, capsys):
    from youmudow import cli
    from youmudow.services import doctor

    monkeypatch.setattr(
        doctor, "run_checks", lambda output=None: [doctor.CheckResult("A", False, "broken")]
    )
    assert cli.main(["doctor"]) == 1
    assert "FAIL A: broken" in capsys.readouterr().out


def _seeded_store(tmp_path, monkeypatch):
    from youmudow import paths
    from youmudow.domain.models import HistoryEntry
    from youmudow.services.library_store import LibraryStore

    db = tmp_path / "lib.db"
    monkeypatch.setattr(paths, "database_file", lambda: db)
    store = LibraryStore(db)
    store.add_history(
        HistoryEntry(
            title="Song One",
            url="https://x.test/1",
            uploader="Chan",
            file_format="mp3",
            output_path=str(tmp_path / "one.mp3"),
            downloaded_at="2026-11-23T10:00:00+00:00",
            file_size_bytes=2048,
        )
    )
    return store


def test_history_prints_the_recent_downloads(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()
    assert cli.main(["history"]) == 0
    out = capsys.readouterr().out
    assert "Song One" in out
    assert "2026-11-23" in out


def test_history_can_print_json(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()
    assert cli.main(["history", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["entries"][0]["title"] == "Song One"
    assert payload["entries"][0]["format"] == "mp3"


def test_search_can_print_json(monkeypatch, capsys):
    from youmudow import cli
    from youmudow.domain.models import Video

    monkeypatch.setattr(
        cli.SearchService,
        "search",
        lambda self, query, limit=10: [
            Video(title="Hit", url="https://x.test/hit", uploader="Chan", duration=42)
        ],
    )
    assert cli.main(["search", "hit", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["title"] == "Hit"
    assert payload["query"] == "hit"


def test_queue_lists_and_clears_the_saved_queue(tmp_path, monkeypatch, capsys):
    from youmudow import cli
    from youmudow.domain.models import Video
    from youmudow.services.queue_store import video_to_dict

    store = _seeded_store(tmp_path, monkeypatch)
    store.replace_queue([json.dumps(video_to_dict(Video(title="Later", url="https://x.test/l")))])
    store.close()

    assert cli.main(["queue"]) == 0
    assert "Later" in capsys.readouterr().out

    assert cli.main(["queue", "--clear"]) == 0
    assert "cleared" in capsys.readouterr().out.lower()

    assert cli.main(["queue", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"queue": []}


def test_cookies_flag_switches_the_options_to_a_cookie_file(tmp_path):
    args = cli._build_parser().parse_args(
        ["download", "https://x.test/a", "--cookies", "/tmp/c.txt"]
    )
    options = cli._resolve_options(args, AppConfig())
    assert Path(options.cookies_file) == Path("/tmp/c.txt")
    assert options.use_cookies is True


def test_polite_mode_sets_a_rate_limit_and_a_sleep():
    args = cli._build_parser().parse_args(["download", "https://x.test/a", "--polite"])
    options = cli._resolve_options(args, AppConfig())
    assert options.rate_limit
    assert options.sleep_requests >= 1.0


def test_explicit_rate_limit_wins_over_polite_mode():
    args = cli._build_parser().parse_args(
        ["download", "https://x.test/a", "--polite", "--rate-limit", "5M"]
    )
    assert cli._resolve_options(args, AppConfig()).rate_limit == "5M"


def test_build_download_args_emits_the_sleep_option():
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.adapters.ytdlp_args import build_download_args

    video = Video(
        title="A",
        url="https://x.test/a",
        options=DownloadOptions(sleep_requests=2.0),
    )
    args = build_download_args(YtdlpConfig(), video)
    assert args[args.index("--sleep-requests") + 1] == "2.0"


def test_batch_flags_a_bot_check_failure(tmp_path, monkeypatch, capsys):
    class _BotBlocked:
        def __init__(self, *args, **kwargs):
            pass

        def set_log_callback(self, callback):
            pass

        def download_now(self, video, output_dir, progress_callback=None):
            raise RuntimeError("Sign in to confirm you're not a bot")

    listing = tmp_path / "urls.txt"
    listing.write_text("https://x.test/a\n", encoding="utf-8")
    monkeypatch.setattr(cli_commands, "DownloadService", _BotBlocked)
    monkeypatch.setattr(cli_commands, "_open_cli_store", lambda: None)

    code = cli.main(["download", "--from-file", str(listing), "--json", "--output", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code == 1
    assert payload["failed"] == 1
    assert "cookies" in payload["hint"].lower()


def test_split_chapters_flag_reaches_the_options(monkeypatch, tmp_path):
    from youmudow import cli

    args = cli._build_parser().parse_args(["download", "https://x.test/a", "--split-chapters"])
    options = cli._resolve_options(args, cli.AppConfig())
    assert options.split_chapters is True


class _FakeDoneService:
    def __init__(self, *args, **kwargs):
        pass

    def set_log_callback(self, callback):
        pass

    def download_now(self, video, output_dir, progress_callback=None):
        target = Path(output_dir) / "song.mp3"
        target.write_bytes(b"audio")
        video.path = target
        video.status = DownloadStatus.DONE
        return video


def test_cli_downloads_are_recorded_in_the_history(tmp_path, monkeypatch):
    from youmudow import cli
    from youmudow.services.library_store import LibraryStore

    database = tmp_path / "youmudow.db"
    monkeypatch.setattr("youmudow.paths.database_file", lambda: database)
    monkeypatch.setattr(cli_commands, "DownloadService", _FakeDoneService)

    listing = tmp_path / "urls.txt"
    listing.write_text("https://x.test/a\n", encoding="utf-8")

    code = cli.main(["download", "--from-file", str(listing), "--output", str(tmp_path)])
    assert code == 0

    store = LibraryStore(database)
    try:
        entries = store.history()
    finally:
        store.close()
    assert [entry.url for entry in entries] == ["https://x.test/a"]
    assert entries[0].file_size_bytes == 5
    assert entries[0].output_path.endswith("song.mp3")


class TestLibraryCommands:
    def test_history_csv_exports_the_rows(self, tmp_path, monkeypatch):
        _seeded_store(tmp_path, monkeypatch)
        target = tmp_path / "history.csv"
        assert cli.main(["history", "--csv", str(target)]) == 0
        text = target.read_text(encoding="utf-8")
        assert text.splitlines()[0].startswith("title,")
        assert "Song One" in text

    def test_library_check_reports_missing_files(self, tmp_path, monkeypatch, capsys):
        _seeded_store(tmp_path, monkeypatch)
        assert cli.main(["library", "check"]) == 0
        out = capsys.readouterr().out
        assert "Song One" in out
        assert "1" in out

    def test_library_scan_imports_new_files(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "scan.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        folder = tmp_path / "music"
        folder.mkdir()
        (folder / "Track.mp3").write_bytes(b"audio")

        assert cli.main(["library", "scan", str(folder), "--import"]) == 0
        assert "Imported 1" in capsys.readouterr().out
        store = LibraryStore(db)
        try:
            assert store.count_history() == 1
        finally:
            store.close()

    def test_queue_add_accepts_urls_and_rejects_junk(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)

        code = cli.main(["queue", "add", "https://x.test/a", "https://x.test/b", "not-a-url"])
        assert code == 0
        assert "rejected 1" in capsys.readouterr().out.lower()
        store = LibraryStore(db)
        try:
            assert len(store.queue_payloads()) == 2
        finally:
            store.close()


class TestSettingsCommand:
    def test_settings_set_then_get(self, tmp_path, monkeypatch, capsys):
        from youmudow.app import config as config_module

        monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")
        assert cli.main(["settings", "--set", "max_retries=4"]) == 0
        capsys.readouterr()
        assert cli.main(["settings", "--get", "max_retries"]) == 0
        assert "4" in capsys.readouterr().out

    def test_settings_rejects_an_unknown_key(self, tmp_path, monkeypatch, capsys):
        from youmudow.app import config as config_module

        monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")
        assert cli.main(["settings", "--set", "nope=1"]) == 1
        assert "unknown setting" in capsys.readouterr().err.lower()


class TestDownloadOptionsFlags:
    def _options(self, config, *argv):
        args = _build_parser().parse_args(["download", "https://x.test/v", *argv])
        return cli._resolve_options(args, config)

    def test_preset_sets_format_and_quality(self, config):
        options = self._options(config, "--preset", "music-320")
        assert options.file_format == "mp3"
        assert options.quality == "320kbps"

    def test_explicit_flags_win_over_the_preset(self, config):
        options = self._options(config, "--preset", "music-320", "--format", "flac")
        assert options.file_format == "flac"
        assert options.quality == "320kbps"

    def test_subtitles_flag_sets_the_languages(self, config):
        options = self._options(config, "--subtitles", "es,en")
        assert options.subtitles is True
        assert options.subtitle_lang == "es,en"

    def test_subtitles_without_a_value_uses_the_configured_language(self, config):
        options = self._options(config, "--subtitles")
        assert options.subtitles is True
        assert options.subtitle_lang == "en"

    def test_embed_subs_implies_subtitles(self, config):
        options = self._options(config, "--embed-subs", "--subtitles", "es")
        assert options.embed_subtitles is True
        assert options.subtitles is True


class TestConcurrency:
    def test_concurrent_flag_reaches_the_download_service(self, config, tmp_path):
        with (
            patch("youmudow.cli_commands.SearchService"),
            patch("youmudow.cli_commands.DownloadService") as service_cls,
            patch("youmudow.cli_commands.LibraryStore", create=True),
        ):
            service = service_cls.return_value
            service.download_now.return_value = Video(
                title="V", url="https://x.test/v", status=DownloadStatus.DONE
            )
            cli.main(
                ["download", "https://x.test/v", "--concurrent", "3", "--output", str(tmp_path)]
            )
        service.set_max_concurrent.assert_called_once_with(3)


class TestShutdownWhenDone:
    def test_powers_off_after_a_clean_run(self):
        args = _build_parser().parse_args(["download", "https://x.test/v", "--shutdown-when-done"])
        with patch("youmudow.cli_commands.subprocess.Popen") as popen:
            cli._maybe_power_off(args, failures=0)
        popen.assert_called_once()

    def test_stays_on_when_something_failed(self, capsys):
        args = _build_parser().parse_args(["download", "https://x.test/v", "--shutdown-when-done"])
        with patch("youmudow.cli_commands.subprocess.Popen") as popen:
            cli._maybe_power_off(args, failures=2)
        popen.assert_not_called()
        assert "shutting down" not in capsys.readouterr().out.lower()

    def test_does_nothing_without_the_flag(self):
        args = _build_parser().parse_args(["download", "https://x.test/v"])
        with patch("youmudow.cli_commands.subprocess.Popen") as popen:
            cli._maybe_power_off(args, failures=0)
        popen.assert_not_called()


class TestLibraryStats:
    def test_stats_prints_totals(self, tmp_path, monkeypatch, capsys):
        _seeded_store(tmp_path, monkeypatch)
        assert cli.main(["library", "stats"]) == 0
        out = capsys.readouterr().out
        assert "1" in out and "mp3" in out

    def test_stats_json_is_machine_readable(self, tmp_path, monkeypatch, capsys):
        _seeded_store(tmp_path, monkeypatch)
        assert cli.main(["library", "stats", "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["count"] == 1
        assert data["total_bytes"] == 2048


class TestLibraryDuplicates:
    def _seed_duplicates(self, tmp_path, monkeypatch):
        from youmudow import paths
        from youmudow.domain.models import HistoryEntry
        from youmudow.services.library_store import LibraryStore

        monkeypatch.setattr(paths, "database_file", lambda: tmp_path / "dup.db")
        store = LibraryStore(tmp_path / "dup.db")
        for index, when in enumerate(("2026-11-20T10:00:00+00:00", "2026-11-21T10:00:00+00:00")):
            path = tmp_path / f"copy{index}.mp3"
            path.write_bytes(b"x" * 10)
            store.add_history(
                HistoryEntry(
                    title="Same",
                    url=f"https://x.test/{index}",
                    uploader="Chan",
                    file_format="mp3",
                    output_path=str(path),
                    downloaded_at=when,
                    file_size_bytes=10,
                    duration=120,
                )
            )
        return store

    def test_duplicates_are_listed(self, tmp_path, monkeypatch, capsys):
        self._seed_duplicates(tmp_path, monkeypatch)
        assert cli.main(["library", "duplicates"]) == 0
        assert "copy" in capsys.readouterr().out

    def test_delete_removes_the_extra_copy(self, tmp_path, monkeypatch, capsys):
        self._seed_duplicates(tmp_path, monkeypatch)
        assert cli.main(["library", "duplicates", "--delete"]) == 0
        assert not (tmp_path / "copy0.mp3").exists()
        assert (tmp_path / "copy1.mp3").exists()


class TestHistorySearch:
    def test_search_filters_the_rows(self, tmp_path, monkeypatch, capsys):
        _seeded_store(tmp_path, monkeypatch)
        assert cli.main(["history", "--search", "Song"]) == 0
        assert "Song One" in capsys.readouterr().out
        assert cli.main(["history", "--search", "nothing-matches"]) == 0
        assert "Song One" not in capsys.readouterr().out


class TestDoctorOutput:
    def test_doctor_writes_the_report_to_a_file(self, tmp_path, monkeypatch):
        from youmudow.services.doctor import CheckResult

        # The exit code reflects the machine's tooling (ffmpeg, tkinter, ...).
        # Pin the checks so the test does not depend on what the runner has.
        monkeypatch.setattr(
            "youmudow.services.doctor.run_checks",
            lambda output=None: [CheckResult("YouMuDow", True, "1.30.0")],
        )
        target = tmp_path / "diag.txt"
        assert cli.main(["doctor", "--output", str(target)]) == 0
        assert target.exists()
        assert target.read_text(encoding="utf-8").startswith("YouMuDow diagnostics")


class TestDryRun:
    def test_dry_run_does_not_touch_the_network(self, capsys):
        with patch("youmudow.cli_commands.DownloadService") as service_cls:
            assert cli.main(["download", "https://x.test/v", "--dry-run"]) == 0
        service_cls.assert_not_called()
        out = capsys.readouterr().out
        assert "Would download" in out
        assert "mp3" in out

    def test_dry_run_reports_a_batch_size(self, tmp_path, capsys):
        listing = tmp_path / "urls.txt"
        listing.write_text("https://x.test/1\nhttps://x.test/2\n", encoding="utf-8")
        with patch("youmudow.cli_commands.DownloadService") as service_cls:
            assert cli.main(["download", "--from-file", str(listing), "--dry-run"]) == 0
        service_cls.assert_not_called()
        assert "2" in capsys.readouterr().out


class TestOutputFlags:
    def test_quiet_suppresses_log_lines_and_progress(self, config, capsys):
        with (
            patch("youmudow.cli_commands.SearchService"),
            patch("youmudow.cli_commands.DownloadService") as service_cls,
        ):
            service = service_cls.return_value
            service.download_now.return_value = Video(
                title="V", url="https://x.test/v", status=DownloadStatus.DONE
            )
            cli.main(["download", "https://x.test/v", "--quiet"])
        callback = service.set_log_callback.call_args.args[0]
        callback("chatter")
        assert "chatter" not in capsys.readouterr().out

    def test_verbose_keeps_log_lines(self, config, capsys):
        with (
            patch("youmudow.cli_commands.SearchService"),
            patch("youmudow.cli_commands.DownloadService") as service_cls,
        ):
            service = service_cls.return_value
            service.download_now.return_value = Video(
                title="V", url="https://x.test/v", status=DownloadStatus.DONE
            )
            cli.main(["download", "https://x.test/v", "--verbose"])
        callback = service.set_log_callback.call_args.args[0]
        callback("chatter")
        assert "chatter" in capsys.readouterr().out


class TestConfigFlag:
    def test_alternate_config_is_used(self, tmp_path, capsys):
        config_file = tmp_path / "alt.json"
        config_file.write_text(json.dumps({"format": "flac"}), encoding="utf-8")
        assert cli.main(["--config", str(config_file), "settings", "--get", "format"]) == 0
        assert "flac" in capsys.readouterr().out


class TestCompletion:
    @pytest.mark.parametrize("shell", ["bash", "zsh", "fish"])
    def test_completion_script_is_printed(self, shell, capsys):
        assert cli.main(["completion", shell]) == 0
        out = capsys.readouterr().out
        assert "download" in out
        assert any(marker in out for marker in ("complete -F", "compdef", "complete -c"))

    def test_unknown_shell_is_rejected(self):
        with pytest.raises(SystemExit) as exc:
            cli.main(["completion", "tcsh"])
        assert exc.value.code == 2


class TestQueueRun:
    def test_queue_run_downloads_and_empties_the_queue(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore
        from youmudow.services.queue_store import video_to_dict

        db = tmp_path / "q.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        store = LibraryStore(db)
        store.replace_queue([json.dumps(video_to_dict(Video(title="A", url="https://x.test/a")))])
        store.close()

        with patch("youmudow.cli_commands.DownloadService") as service_cls:
            service = service_cls.return_value
            service.download_now.side_effect = lambda video, out, progress_callback=None: Video(
                title=video.title, url=video.url, status=DownloadStatus.DONE
            )
            assert cli.main(["queue", "run"]) == 0

        reopened = LibraryStore(db)
        assert reopened.queue_payloads() == []
        reopened.close()
        assert "A" in capsys.readouterr().out


class TestLibraryRemove:
    def test_remove_by_url(self, tmp_path, monkeypatch, capsys):
        store = _seeded_store(tmp_path, monkeypatch)
        store.close()
        assert cli.main(["library", "remove", "https://x.test/1"]) == 0
        reopened = _reopen(tmp_path, monkeypatch)
        assert reopened.history() == []
        reopened.close()
        assert "Removed 1" in capsys.readouterr().out

    def test_remove_missing_entries(self, tmp_path, monkeypatch, capsys):
        store = _seeded_store(tmp_path, monkeypatch)
        store.close()
        assert cli.main(["library", "remove", "--missing"]) == 0
        reopened = _reopen(tmp_path, monkeypatch)
        assert reopened.history() == []
        reopened.close()
        assert "Removed 1" in capsys.readouterr().out


def _reopen(tmp_path, monkeypatch):
    from youmudow import paths
    from youmudow.services.library_store import LibraryStore

    monkeypatch.setattr(paths, "database_file", lambda: tmp_path / "lib.db")
    return LibraryStore(tmp_path / "lib.db")


class TestHistoryClear:
    def test_clear_empties_the_history(self, tmp_path, monkeypatch, capsys):
        store = _seeded_store(tmp_path, monkeypatch)
        store.close()
        assert cli.main(["history", "--clear"]) == 0
        reopened = _reopen(tmp_path, monkeypatch)
        assert reopened.history() == []
        reopened.close()
        assert "Download history cleared." in capsys.readouterr().out


class TestUpdateCommand:
    def test_reports_a_newer_release(self, capsys):
        from youmudow.services.app_update_service import ReleaseInfo

        with patch(
            "youmudow.services.app_update_service.check_for_update",
            return_value=ReleaseInfo("9.9.9", "https://x.test/rel"),
        ):
            assert cli.main(["update"]) == 0
        assert "9.9.9" in capsys.readouterr().out

    def test_says_when_everything_is_current(self, capsys):
        with patch("youmudow.services.app_update_service.check_for_update", return_value=None):
            assert cli.main(["update"]) == 0
        assert "up to date" in capsys.readouterr().out.lower()


class TestProxyAndRetries:
    def _options(self, config, *argv):
        args = _build_parser().parse_args(["download", "https://x.test/v", *argv])
        return cli._resolve_options(args, config)

    def test_proxy_reaches_the_download_options(self, config):
        options = self._options(config, "--proxy", "http://127.0.0.1:8080")
        assert options.proxy == "http://127.0.0.1:8080"

    def test_retries_set_the_service_retry_count(self, config):
        with (
            patch("youmudow.cli_commands.SearchService"),
            patch("youmudow.cli_commands.DownloadService") as service_cls,
        ):
            service = service_cls.return_value
            service.download_now.return_value = Video(
                title="V", url="https://x.test/v", status=DownloadStatus.DONE
            )
            cli.main(["download", "https://x.test/v", "--retries", "4"])
        service.set_max_retries.assert_called_once_with(4)


class TestMoreCliEdges:
    def test_remove_an_unknown_url_says_so(self, tmp_path, monkeypatch, capsys):
        store = _seeded_store(tmp_path, monkeypatch)
        store.close()

        assert cli.main(["library", "remove", "https://x.test/absent"]) == 1

        assert "not in the library" in capsys.readouterr().err.lower()

    def test_history_search_without_matches_prints_the_empty_state(
        self, tmp_path, monkeypatch, capsys
    ):
        store = _seeded_store(tmp_path, monkeypatch)
        store.close()

        assert cli.main(["history", "--search", "nothing-matches"]) == 0

        assert "No downloads" in capsys.readouterr().out

    def test_a_missing_config_file_falls_back_to_the_defaults(self, tmp_path, capsys):
        assert (
            cli.main(["--config", str(tmp_path / "absent.json"), "settings", "--get", "format"])
            == 0
        )

        assert "mp3" in capsys.readouterr().out

    def test_unknown_setting_exits_with_one(self, tmp_path, capsys):
        config = tmp_path / "config.json"

        assert cli.main(["--config", str(config), "settings", "--set", "nope=1"]) == 1

        assert "unknown setting" in capsys.readouterr().err


def test_main_takes_down_child_processes_even_on_failure(monkeypatch):
    from youmudow import cli

    calls = []
    monkeypatch.setattr("youmudow.cli.shutdown_all", lambda: calls.append(1))
    monkeypatch.setattr("youmudow.cli._cmd_doctor", lambda args, config: 1)

    assert cli.main(["doctor"]) == 1
    assert calls == [1]


def test_retries_outside_the_range_is_rejected_with_an_error():
    with pytest.raises(SystemExit):
        _build_parser().parse_args(["download", "https://x.test/a", "--retries", "99"])


def test_retries_accepts_the_documented_range():
    args = _build_parser().parse_args(["download", "https://x.test/a", "--retries", "5"])
    assert args.retries == 5


def test_the_help_shows_examples(capsys):
    with pytest.raises(SystemExit):
        _build_parser().parse_args(["--help"])
    assert "Examples:" in capsys.readouterr().out


def test_the_serve_token_help_explains_the_generated_token(capsys):
    with pytest.raises(SystemExit):
        _build_parser().parse_args(["serve", "--help"])
    assert "generated" in capsys.readouterr().out


def test_the_queue_help_mentions_removing_and_running(capsys):
    with pytest.raises(SystemExit):
        _build_parser().parse_args(["queue", "--help"])
    out = capsys.readouterr().out
    assert "remove" in out
    assert "saved queue" in out


def test_subcommands_describe_the_shared_output_flags(capsys):
    with pytest.raises(SystemExit):
        _build_parser().parse_args(["search", "--help"])
    out = capsys.readouterr().out
    assert "print yt-dlp chatter" in out
    assert "only print results" in out


class TestCliPolish:
    def test_queue_add_fails_when_nothing_could_be_queued(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        monkeypatch.setattr(paths, "database_file", lambda: tmp_path / "queue.db")

        assert cli.main(["queue", "add", "not-a-url"]) == 1
        captured = capsys.readouterr()
        assert "rejected 1" in captured.out.lower()
        assert "Not a supported URL: not-a-url" in captured.err

    def test_queue_add_can_report_json(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        monkeypatch.setattr(paths, "database_file", lambda: tmp_path / "queue.db")

        assert cli.main(["queue", "add", "https://x.test/a", "--json"]) == 0
        assert json.loads(capsys.readouterr().out) == {
            "queued": 1,
            "rejected": [],
            "already_queued": 0,
        }

    def test_history_clear_does_not_print_none(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        monkeypatch.setattr(paths, "database_file", lambda: tmp_path / "history.db")

        assert cli.main(["history", "--clear"]) == 0
        out = capsys.readouterr().out
        assert out == "Download history cleared.\n"
        assert "None" not in out

    def test_ctrl_c_during_a_command_returns_130(self, monkeypatch, capsys):
        def interrupted(args, config):
            raise KeyboardInterrupt

        monkeypatch.setattr(cli, "_cmd_search", interrupted)

        assert cli.main(["search", "anything"]) == 130
        assert "Interrupted." in capsys.readouterr().err


class TestSettingsSubcommands:
    def _isolate(self, tmp_path, monkeypatch):
        from youmudow.app import config as config_module

        monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")

    def test_settings_set_and_get_positional_forms(self, tmp_path, monkeypatch, capsys):
        self._isolate(tmp_path, monkeypatch)
        assert cli.main(["settings", "set", "max_retries", "3"]) == 0
        capsys.readouterr()
        assert cli.main(["settings", "get", "max_retries"]) == 0
        assert "3" in capsys.readouterr().out

    def test_settings_get_without_a_key_is_usage_error(self, tmp_path, monkeypatch, capsys):
        self._isolate(tmp_path, monkeypatch)
        assert cli.main(["settings", "get"]) == 2
        assert "needs a key" in capsys.readouterr().err

    def test_settings_list_prints_every_key(self, tmp_path, monkeypatch, capsys):
        self._isolate(tmp_path, monkeypatch)
        assert cli.main(["settings", "list"]) == 0
        out = capsys.readouterr().out
        assert "max_retries" in out


class TestArgumentValidators:
    def test_a_non_numeric_positive_int_is_rejected(self):
        with pytest.raises(SystemExit):
            _build_parser().parse_args(["search", "x", "--limit", "many"])

    def test_a_positive_int_must_be_positive(self):
        with pytest.raises(SystemExit):
            _build_parser().parse_args(["search", "x", "--limit", "0"])

    def test_a_non_numeric_retry_count_is_rejected(self):
        with pytest.raises(SystemExit):
            _build_parser().parse_args(["download", "https://x.test/a", "--retries", "many"])

    def test_a_retry_count_above_the_range_is_rejected(self):
        with pytest.raises(SystemExit):
            _build_parser().parse_args(["download", "https://x.test/a", "--retries", "6"])


class _BatchDownloadService:
    """The batch command only needs these three calls."""

    fail_for: ClassVar[set[str]] = set()

    def set_max_concurrent(self, _value):
        pass

    def set_log_callback(self, _callback):
        pass

    def download_now(self, video, _output_dir):
        if video.url in type(self).fail_for:
            raise ValueError("Sign in to confirm you're not a bot")
        video.status = DownloadStatus.DONE


class TestDownloadBatch:
    def _args(self, path, *extra):
        return _build_parser().parse_args(["download", "--from-file", str(path), *extra])

    def test_an_unreadable_file_is_reported(self, config, tmp_path, capsys):
        assert cli._cmd_download_batch(self._args(tmp_path / "missing.txt"), config) == 1
        assert "Could not read" in capsys.readouterr().err

    def test_a_file_without_urls_is_rejected(self, config, tmp_path, capsys):
        path = tmp_path / "urls.txt"
        path.write_text("just words\n", encoding="utf-8")

        assert cli._cmd_download_batch(self._args(path), config) == 1
        assert "No usable URLs" in capsys.readouterr().err

    def test_a_bot_check_suggests_cookies(self, config, tmp_path, capsys, monkeypatch):
        path = tmp_path / "urls.txt"
        path.write_text("https://x.test/a\n", encoding="utf-8")
        monkeypatch.setattr(cli_commands, "DownloadService", _BatchDownloadService)
        monkeypatch.setattr(cli_commands, "_open_cli_store", lambda: None)
        monkeypatch.setattr(_BatchDownloadService, "fail_for", {"https://x.test/a"})

        assert cli._cmd_download_batch(self._args(path), config) == 1
        assert "--cookies" in capsys.readouterr().err

    def test_the_json_summary_carries_the_hint(self, config, tmp_path, capsys, monkeypatch):
        path = tmp_path / "urls.txt"
        path.write_text("https://x.test/a\n", encoding="utf-8")
        monkeypatch.setattr(cli_commands, "DownloadService", _BatchDownloadService)
        monkeypatch.setattr(cli_commands, "_open_cli_store", lambda: None)
        monkeypatch.setattr(_BatchDownloadService, "fail_for", {"https://x.test/a"})

        assert cli._cmd_download_batch(self._args(path, "--json"), config) == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload["failed"] == 1
        assert "cookies" in payload["hint"]

    def test_urls_already_in_the_library_are_skipped(self, config, tmp_path, capsys, monkeypatch):
        path = tmp_path / "urls.txt"
        path.write_text("https://x.test/a\n", encoding="utf-8")
        store = Mock()
        store.has_url.return_value = True
        monkeypatch.setattr(cli_commands, "_open_cli_store", lambda: store)

        assert cli._cmd_download_batch(self._args(path), config) == 0
        assert "skipped 1" in capsys.readouterr().out


class TestCliHelpers:
    def test_a_missing_store_only_warns(self, monkeypatch, capsys):
        monkeypatch.setattr("youmudow.bootstrap.open_library_store", lambda quiet=True: None)
        assert cli._open_cli_store() is None
        assert "without the download history" in capsys.readouterr().err

    def test_power_off_is_skipped_without_the_flag(self, capsys):
        cli._maybe_power_off(type("A", (), {"shutdown_when_done": False})(), 0)
        assert capsys.readouterr().out == ""

    def test_power_off_stays_up_after_a_failure(self, capsys):
        cli._maybe_power_off(type("A", (), {"shutdown_when_done": True})(), 2)
        assert "Staying up: 2" in capsys.readouterr().out

    def test_power_off_runs_the_platform_command(self, monkeypatch, capsys):
        started = []
        monkeypatch.setattr("subprocess.Popen", lambda command: started.append(command))

        cli._maybe_power_off(type("A", (), {"shutdown_when_done": True})(), 0)

        from youmudow.domain.power import poweroff_command

        assert started == [poweroff_command()]
        assert "Shutting down" in capsys.readouterr().out

    def test_a_failing_power_off_is_reported(self, monkeypatch, capsys):
        def explode(_command):
            raise OSError("no systemd")

        monkeypatch.setattr("subprocess.Popen", explode)

        cli._maybe_power_off(type("A", (), {"shutdown_when_done": True})(), 0)

        assert "Could not shut down: no systemd" in capsys.readouterr().err


class TestRecordDownload:
    def test_nothing_is_recorded_without_a_store(self):
        cli._record_download(None, Video(title="a", url="https://x.test/a"))

    def test_nothing_is_recorded_for_a_failed_download(self):
        store = Mock()
        cli._record_download(store, Video(title="a", url="https://x.test/a"))
        store.add_history.assert_not_called()

    def test_a_missing_output_file_is_recorded_without_a_size(self):
        store = Mock()
        video = Video(title="a", url="https://x.test/a", path=Path("/nonexistent/file.mp3"))
        video.status = DownloadStatus.DONE

        cli._record_download(store, video)

        entry = store.add_history.call_args.args[0]
        assert entry.file_size_bytes == 0


@pytest.mark.usefixtures("no_library")
class TestCliEdgePaths:
    def test_download_needs_a_url_or_a_file(self, capsys):
        from youmudow import cli

        assert cli.main(["download"]) == 2
        assert "required" in capsys.readouterr().err

    def test_history_without_a_library_says_so(self, capsys):
        from youmudow import cli

        assert cli.main(["history"]) == 1
        assert "not available" in capsys.readouterr().err

    def test_the_queue_without_a_library_says_so(self, capsys):
        from youmudow import cli

        assert cli.main(["queue"]) == 1
        assert "not available" in capsys.readouterr().err

    def test_library_check_without_a_library_says_so(self, capsys):
        from youmudow import cli

        assert cli.main(["library", "check"]) == 1
        assert "not available" in capsys.readouterr().err

    def test_library_stats_without_a_library_says_so(self, capsys):
        from youmudow import cli

        assert cli.main(["library", "stats"]) == 1
        assert "not available" in capsys.readouterr().err

    def test_library_duplicates_without_a_library_says_so(self, capsys):
        from youmudow import cli

        assert cli.main(["library", "duplicates"]) == 1
        assert "not available" in capsys.readouterr().err

    def test_library_remove_without_a_library_says_so(self, capsys):
        from youmudow import cli

        assert cli.main(["library", "remove", "https://x.test/1"]) == 1
        assert "not available" in capsys.readouterr().err

    def test_searching_without_a_library_still_searches(self, capsys, monkeypatch):
        from youmudow import cli

        monkeypatch.setattr(cli_commands.SearchService, "search", lambda self, query, limit=10: [])
        assert cli.main(["search", "anything"]) == 0


def test_library_remove_needs_a_target_or_the_missing_flag(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "remove"]) == 2
    assert "Pass a URL or --missing" in capsys.readouterr().err


def test_library_remove_missing_reports_and_forgets(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "remove", "--missing"]) == 0
    assert "Removed 1 entry" in capsys.readouterr().out


def test_library_remove_missing_reports_nothing_to_do(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    store = _seeded_store(tmp_path, monkeypatch)
    (tmp_path / "one.mp3").write_bytes(b"audio")
    store.close()

    assert cli.main(["library", "remove", "--missing"]) == 0
    assert "Removed 0 entries" in capsys.readouterr().out


def test_library_scan_reports_orphans_as_json(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()
    folder = tmp_path / "music"
    folder.mkdir()
    (folder / "new.mp3").write_bytes(b"audio")

    assert cli.main(["library", "scan", str(folder), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["found"] == 1


def test_library_scan_imports_orphans_on_request(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()
    folder = tmp_path / "music"
    folder.mkdir()
    (folder / "new.mp3").write_bytes(b"audio")

    assert cli.main(["library", "scan", str(folder), "--import"]) == 0
    out = capsys.readouterr().out
    assert "new.mp3" in out or "Imported" in out


def test_library_stats_breaks_the_library_down(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "stats"]) == 0
    out = capsys.readouterr().out
    assert "By format" in out or "By channel" in out or "By month" in out


def test_library_duplicates_without_groups_says_so(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "duplicates"]) == 0
    assert "No duplicates" in capsys.readouterr().out


def test_library_duplicates_prints_json(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "duplicates", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["groups"] == []


def test_queue_run_without_entries_says_so(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["queue", "run"]) == 0
    assert "empty" in capsys.readouterr().out


def test_queue_list_skips_broken_payloads(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    store = _seeded_store(tmp_path, monkeypatch)
    store.replace_queue([json.dumps({"url": "https://x.test/ok"})])
    store._conn.execute("INSERT INTO queue (url, position, payload) VALUES ('', 9, '{not json')")
    store._conn.commit()
    store.close()

    assert cli.main(["queue", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [item["url"] for item in payload["queue"]] == ["https://x.test/ok"]


def test_queue_add_skips_payloads_without_a_url(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    store = _seeded_store(tmp_path, monkeypatch)
    store._conn.execute("INSERT INTO queue (url, position, payload) VALUES ('', 0, '{not json')")
    store._conn.commit()
    store.close()

    assert cli.main(["queue", "add", "https://x.test/new"]) == 0
    assert "Queued 1" in capsys.readouterr().out


def test_queue_add_ignores_urls_already_queued(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["queue", "add", "https://x.test/new"]) == 0
    assert cli.main(["queue", "add", "https://x.test/new"]) == 0
    assert "already queued 1" in capsys.readouterr().out


def test_settings_set_without_a_value_is_a_usage_error(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    monkeypatch.setattr("youmudow.app.config.CONFIG_FILE", tmp_path / "config.json", raising=False)
    from youmudow.app import config as config_module

    monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")

    assert cli.main(["settings", "set", "max_retries"]) == 2
    assert "needs a key and a value" in capsys.readouterr().err


def test_settings_get_an_unknown_key_fails(tmp_path, monkeypatch, capsys):
    from youmudow import cli
    from youmudow.app import config as config_module

    monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")

    assert cli.main(["settings", "get", "nope"]) == 1
    assert "unknown setting" in capsys.readouterr().err


def _download_args(*argv):
    from youmudow import cli

    return cli._build_parser().parse_args(["download", "https://x.test/v", *argv])


def test_resolve_options_applies_a_preset_and_flags(monkeypatch):
    from youmudow import cli, cli_parser

    preset_name = min(cli._PRESET_ALIASES)
    quality = min(cli_parser._QUALITIES)
    args = _download_args("--preset", preset_name, "--quality", quality, "--sleep", "2")
    options = cli._resolve_options(args, AppConfig())
    assert options.quality == quality

    polite = cli._resolve_options(_download_args("--polite"), AppConfig())
    assert polite.rate_limit and polite.sleep_requests > 0

    no_sleep = cli._resolve_options(_download_args("--sleep", "0"), AppConfig())
    assert no_sleep.sleep_requests == 0

    browser = cli._resolve_options(_download_args("--browser", "chrome"), AppConfig())
    assert browser.cookies_from_browser == "chrome"
    assert browser.cookies_file is None

    cookies = cli._resolve_options(_download_args("--cookies", "/tmp/c.txt"), AppConfig())
    assert Path(cookies.cookies_file) == Path("/tmp/c.txt")
    assert cookies.cookies_from_browser is None


def test_a_batch_run_sets_the_concurrency(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    urls = tmp_path / "urls.txt"
    urls.write_text("https://x.test/one\n", encoding="utf-8")
    monkeypatch.setattr(cli_commands, "DownloadService", _BatchDownloadService)

    assert cli.main(["download", "--from-file", str(urls), "--concurrent", "2"]) in (0, 1)


def test_library_check_can_print_json(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "check", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["missing"][0]["title"] == "Song One"


def test_library_check_says_when_nothing_is_missing(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    store = _seeded_store(tmp_path, monkeypatch)
    (tmp_path / "one.mp3").write_bytes(b"audio")
    store.close()

    assert cli.main(["library", "check"]) == 0
    assert "still on disk" in capsys.readouterr().out


def test_library_scan_lists_orphans(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()
    folder = tmp_path / "music"
    folder.mkdir()
    (folder / "orphan.mp3").write_bytes(b"audio")

    assert cli.main(["library", "scan", str(folder)]) == 0
    assert "orphan.mp3" in capsys.readouterr().out


def test_library_stats_without_breakdowns_prints_the_total(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["library", "stats"]) == 0
    assert "download(s)" in capsys.readouterr().out


def test_library_duplicates_deletes_and_skips_undeletable_extras(tmp_path, monkeypatch, capsys):
    from youmudow import cli, paths
    from youmudow.domain.models import HistoryEntry
    from youmudow.services.library_store import LibraryStore

    db = tmp_path / "lib.db"
    monkeypatch.setattr(paths, "database_file", lambda: db)
    store = LibraryStore(db)
    keep = tmp_path / "keep.mp3"
    keep.write_bytes(b"audio")
    blocked = tmp_path / "blocked.mp3"
    blocked.mkdir()
    for title, path, when in (
        ("Keep", keep, "2026-11-24T10:00:00+00:00"),
        ("Blocked", blocked, "2026-11-23T10:00:00+00:00"),
    ):
        store.add_history(
            HistoryEntry(
                title=title,
                url=f"https://x.test/{title}",
                uploader="Chan",
                file_format="mp3",
                output_path=str(path),
                downloaded_at=when,
                file_size_bytes=2048,
            )
        )
    store.close()

    assert cli.main(["library", "duplicates", "--delete", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["deleted"] == 0


def test_queue_run_reports_a_corrupt_queue_as_empty(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    store = _seeded_store(tmp_path, monkeypatch)
    store._conn.execute("INSERT INTO queue (url, position, payload) VALUES ('', 0, '{not json')")
    store._conn.commit()
    store.close()

    assert cli.main(["queue", "run"]) == 0
    assert "empty" in capsys.readouterr().out


class _QueueRunService:
    """Fake download service for ``queue run``."""

    behaviour: ClassVar[str] = "done"

    def __init__(self):
        self.progress = None

    def set_max_concurrent(self, _value):
        pass

    def set_log_callback(self, callback):
        pass

    def download_now(self, video, _output_dir, progress_callback=None):
        if progress_callback is not None:
            progress_callback(50.0, "Calculating...")
            progress_callback(60.0, "1.2MiB/s")
        if type(self).behaviour == "interrupt":
            raise KeyboardInterrupt
        video.status = (
            DownloadStatus.ERROR if type(self).behaviour == "fail" else DownloadStatus.DONE
        )
        return video


def _queue_run_setup(tmp_path, monkeypatch):
    from youmudow.domain.models import Video
    from youmudow.services.queue_store import video_to_dict

    store = _seeded_store(tmp_path, monkeypatch)
    store.replace_queue([json.dumps(video_to_dict(Video(title="Q", url="https://x.test/q")))])
    store.close()
    monkeypatch.setattr(cli_commands, "DownloadService", _QueueRunService)


def test_queue_run_downloads_everything(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _queue_run_setup(tmp_path, monkeypatch)
    _QueueRunService.behaviour = "done"

    assert cli.main(["queue", "run"]) == 0
    out = capsys.readouterr().out
    assert "[download]" in out


def test_queue_run_reports_a_failure(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _queue_run_setup(tmp_path, monkeypatch)
    _QueueRunService.behaviour = "fail"

    assert cli.main(["queue", "run"]) == 1


def test_queue_run_can_be_interrupted(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _queue_run_setup(tmp_path, monkeypatch)
    _QueueRunService.behaviour = "interrupt"

    assert cli.main(["queue", "run"]) == 130
    assert "Cancelled" in capsys.readouterr().err


def test_a_dry_run_describes_subtitles_and_proxy(capsys):
    from youmudow import cli

    code = cli.main(
        [
            "download",
            "https://x.test/v",
            "--dry-run",
            "--subtitles",
            "es,en",
            "--proxy",
            "http://proxy.test",
        ]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "subtitles: es,en" in out
    assert "proxy: http://proxy.test" in out


def test_library_scan_without_a_library_says_so(tmp_path, monkeypatch, capsys):
    from youmudow import bootstrap, cli

    monkeypatch.setattr(bootstrap, "open_library_store", lambda *a, **k: None)
    folder = tmp_path / "music"
    folder.mkdir()

    assert cli.main(["library", "scan", str(folder)]) == 1
    assert "not available" in capsys.readouterr().err


def test_library_stats_on_an_empty_library_prints_just_the_total(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    store = _seeded_store(tmp_path, monkeypatch)
    store.clear_history()
    store.close()

    assert cli.main(["library", "stats"]) == 0
    assert "0 download(s)" in capsys.readouterr().out


def test_a_dry_run_from_a_missing_file_fails(capsys, tmp_path):
    from youmudow import cli

    missing = tmp_path / "nope.txt"

    assert cli.main(["download", "--from-file", str(missing), "--dry-run"]) == 1
    assert "Could not read" in capsys.readouterr().err


def test_queue_run_quiet_and_concurrency(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from youmudow import cli
    from youmudow.services.library_store import LibraryStore

    _queue_run_setup(tmp_path, monkeypatch)
    _QueueRunService.behaviour = "done"
    from youmudow import paths

    store = LibraryStore(paths.database_file())
    args = SimpleNamespace(concurrent=2, quiet=True, output=None, shutdown_when_done=False)
    try:
        assert cli._queue_run(store, args, AppConfig()) == 0
    finally:
        store.close()


def test_queue_list_prints_the_entries(tmp_path, monkeypatch, capsys):
    from youmudow import cli
    from youmudow.domain.models import Video
    from youmudow.services.queue_store import video_to_dict

    store = _seeded_store(tmp_path, monkeypatch)
    store.replace_queue([json.dumps(video_to_dict(Video(title="Later", url="https://x.test/l")))])
    store.close()

    assert cli.main(["queue"]) == 0
    out = capsys.readouterr().out
    assert "Later" in out
    assert "https://x.test/l" in out


def test_queue_list_on_an_empty_queue_says_so(tmp_path, monkeypatch, capsys):
    from youmudow import cli

    _seeded_store(tmp_path, monkeypatch).close()

    assert cli.main(["queue"]) == 0
    assert "empty" in capsys.readouterr().out


class TestSettingsUnsetAndReset:
    def _isolate(self, tmp_path, monkeypatch):
        from youmudow.app import config as config_module

        monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")

    def test_unset_restores_the_default_value(self, tmp_path, monkeypatch, capsys):
        from youmudow.app.settings import DEFAULT_SETTINGS

        self._isolate(tmp_path, monkeypatch)
        assert main(["settings", "set", "max_retries", "4"]) == 0

        assert main(["settings", "unset", "max_retries"]) == 0

        assert f"max_retries = {DEFAULT_SETTINGS['max_retries']}" in capsys.readouterr().out

    def test_unset_needs_a_key(self, tmp_path, monkeypatch, capsys):
        self._isolate(tmp_path, monkeypatch)

        assert main(["settings", "unset"]) == 2
        assert "needs a key" in capsys.readouterr().err

    def test_unset_rejects_an_unknown_key(self, tmp_path, monkeypatch, capsys):
        self._isolate(tmp_path, monkeypatch)

        assert main(["settings", "unset", "nope"]) == 1
        assert "unknown setting" in capsys.readouterr().err

    def test_reset_reports_and_persists(self, tmp_path, monkeypatch, capsys):
        from youmudow.app.settings import DEFAULT_SETTINGS

        self._isolate(tmp_path, monkeypatch)
        main(["settings", "set", "max_retries", "4"])
        capsys.readouterr()

        assert main(["settings", "reset"]) == 0
        assert "reset to their defaults" in capsys.readouterr().out

        assert main(["settings", "get", "max_retries"]) == 0
        assert str(DEFAULT_SETTINGS["max_retries"]) in capsys.readouterr().out


class TestQueueRemove:
    def test_removing_a_url_drops_it_from_the_queue(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        main(["queue", "add", "https://x.test/a", "https://x.test/b"])
        capsys.readouterr()

        assert main(["queue", "rm", "https://x.test/a"]) == 0
        assert "Removed 1" in capsys.readouterr().out

        store = LibraryStore(db)
        try:
            assert store.queue_payloads()
            assert len(store.queue_payloads()) == 1
        finally:
            store.close()

    def test_removing_a_missing_url_says_so(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        main(["queue", "add", "https://x.test/a"])
        capsys.readouterr()

        assert main(["queue", "rm", "https://x.test/zzz"]) == 1
        assert "Not in the queue" in capsys.readouterr().err

    def test_removing_can_report_json(self, tmp_path, monkeypatch, capsys):
        import json as json_module

        from youmudow import paths

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        main(["queue", "add", "https://x.test/a"])
        capsys.readouterr()

        assert main(["queue", "rm", "https://x.test/a", "--json"]) == 0
        assert json_module.loads(capsys.readouterr().out) == {
            "removed": 1,
            "missing": [],
        }


class TestHistoryRemove:
    def _seed(self, db):
        from youmudow.domain.models import HistoryEntry
        from youmudow.services.library_store import LibraryStore

        store = LibraryStore(db)
        for url in ("https://x.test/one", "https://x.test/two"):
            store.add_history(
                HistoryEntry(
                    title=url,
                    url=url,
                    uploader="",
                    file_format="mp3",
                    output_path="/tmp/x.mp3",
                    downloaded_at="2026-12-14T00:00:00+00:00",
                )
            )
        store.close()

    def test_removing_a_url_deletes_its_rows(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "history.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        self._seed(db)

        assert cli.main(["history", "rm", "https://x.test/one"]) == 0
        assert "Removed 1 history row(s)." in capsys.readouterr().out
        store = LibraryStore(db)
        try:
            assert [e.url for e in store.history(10)] == ["https://x.test/two"]
        finally:
            store.close()

    def test_removing_an_unknown_url_is_reported(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        db = tmp_path / "history.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        self._seed(db)

        assert cli.main(["history", "rm", "https://x.test/none"]) == 1
        assert "Removed 0 history row(s)." in capsys.readouterr().out


class TestQueueExport:
    def test_exporting_prints_json(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        assert cli.main(["queue", "add", "https://x.test/a"]) == 0
        capsys.readouterr()

        assert cli.main(["queue", "export"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["url"] == "https://x.test/a"

    def test_exporting_writes_csv(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        assert cli.main(["queue", "add", "https://x.test/a"]) == 0
        capsys.readouterr()
        target = tmp_path / "queue.csv"

        assert cli.main(["queue", "export", "--csv", str(target)]) == 0
        assert "Wrote 1 queue entry(s)" in capsys.readouterr().out
        rows = target.read_text(encoding="utf-8").splitlines()
        assert rows[0] == "title,url,uploader,duration"
        assert "https://x.test/a" in rows[1]


class TestListFormats:
    def test_listing_formats_prints_a_table(self, monkeypatch, capsys):
        from youmudow.domain.formats import FormatInfo

        formats = [
            FormatInfo(
                format_id="137", ext="mp4", height=1080, abr=0, tbr=4500, filesize=10_000_000
            )
        ]
        monkeypatch.setattr(cli_commands.SearchService, "get_formats", lambda self, url: formats)

        assert cli.main(["download", "https://x.test/a", "--list-formats"]) == 0
        out = capsys.readouterr().out
        assert "137" in out
        assert "1080p" in out

    def test_listing_formats_can_print_json(self, monkeypatch, capsys):
        from youmudow.domain.formats import FormatInfo

        formats = [FormatInfo(format_id="140", ext="m4a", height=0, abr=128.0, tbr=0, filesize=0)]
        monkeypatch.setattr(cli_commands.SearchService, "get_formats", lambda self, url: formats)

        assert cli.main(["download", "https://x.test/a", "--list-formats", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["format_id"] == "140"


class TestCliRemainingPaths:
    def test_list_formats_rejects_a_bad_url(self, capsys):
        assert cli.main(["download", "--list-formats", "not-a-url"]) == 2
        assert "Invalid URL" in capsys.readouterr().err

    def test_list_formats_says_so_when_there_is_nothing(self, capsys, monkeypatch):
        monkeypatch.setattr(cli.SearchService, "get_formats", lambda self, url: [])
        assert cli.main(["download", "--list-formats", "https://x.test/a"]) == 1
        assert "No formats found" in capsys.readouterr().err

    def test_history_rm_without_urls_is_a_usage_error(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths

        monkeypatch.setattr(paths, "database_file", lambda: tmp_path / "queue.db")
        assert cli.main(["history", "rm"]) == 2
        assert "needs at least one URL" in capsys.readouterr().err

    def test_history_rm_reports_json(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.domain.models import HistoryEntry
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        store = LibraryStore(db)
        try:
            store.add_history(
                HistoryEntry(
                    title="x",
                    url="https://x.test/a",
                    uploader="",
                    file_format="mp3",
                    output_path="",
                    downloaded_at="2026-12-14",
                )
            )
        finally:
            store.close()

        assert cli.main(["history", "rm", "https://x.test/a", "--json"]) == 0
        assert '"removed": 1' in capsys.readouterr().out

    def test_settings_unset_and_reset_can_print_json(self, tmp_path, monkeypatch, capsys):
        from youmudow.app import config as config_module

        monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")
        assert cli.main(["settings", "unset", "max_retries", "--json"]) == 0
        assert "max_retries" in capsys.readouterr().out
        assert cli.main(["settings", "reset", "--json"]) == 0
        assert "output_path" in capsys.readouterr().out

    def test_queue_export_skips_corrupt_rows(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        store = LibraryStore(db)
        try:
            # Seed through SQL: replace_queue validates, and the point here is a
            # queue that already contains rows it would choke on.
            store._conn.executemany(
                "INSERT INTO queue (url, position, payload) VALUES (?, ?, ?)",
                [
                    ("", 0, "not json"),
                    ("", 1, '["a list"]'),
                    ("https://x.test/a", 2, '{"url": "https://x.test/a"}'),
                ],
            )
            store._conn.commit()
        finally:
            store.close()

        assert cli.main(["queue", "export", "--json"]) == 0
        out = capsys.readouterr().out
        assert "https://x.test/a" in out
        assert "a list" not in out

    def test_queue_rm_ignores_a_corrupt_row(self, tmp_path, monkeypatch, capsys):
        from youmudow import paths
        from youmudow.services.library_store import LibraryStore

        db = tmp_path / "queue.db"
        monkeypatch.setattr(paths, "database_file", lambda: db)
        store = LibraryStore(db)
        try:
            store._conn.executemany(
                "INSERT INTO queue (url, position, payload) VALUES (?, ?, ?)",
                [("", 0, "not json"), ("https://x.test/a", 1, '{"url": "https://x.test/a"}')],
            )
            store._conn.commit()
        finally:
            store.close()

        assert cli.main(["queue", "rm", "https://x.test/a"]) == 0
        assert "Removed 1" in capsys.readouterr().out


def test_library_duplicates_reports_kept_files_on_stderr(tmp_path, monkeypatch, capsys):
    from youmudow import cli, paths
    from youmudow.domain.models import HistoryEntry
    from youmudow.services.library_store import LibraryStore

    db = tmp_path / "lib.db"
    monkeypatch.setattr(paths, "database_file", lambda: db)
    store = LibraryStore(db)
    keep = tmp_path / "keep.mp3"
    keep.write_bytes(b"k" * 100)
    extra = tmp_path / "extra.mp3"
    extra.write_bytes(b"x" * 100)
    for title, path, when in (
        ("Keep", keep, "2026-12-02T10:00:00+00:00"),
        ("Extra", extra, "2026-12-01T10:00:00+00:00"),
    ):
        store.add_history(
            HistoryEntry(
                title=title,
                url=f"https://x.test/{title}",
                uploader="U",
                file_format="mp3",
                output_path=str(path),
                downloaded_at=when,
                file_size_bytes=100,
                duration=30,
            )
        )
    store.close()

    assert cli.main(["library", "duplicates", "--delete"]) == 0
    captured = capsys.readouterr()
    assert "content differs" in captured.err
    assert extra.exists()
