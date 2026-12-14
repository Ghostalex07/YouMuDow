def test_flat_playlist_args_can_start_at_an_offset():
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.adapters.ytdlp_args import build_flat_playlist_args

    args = build_flat_playlist_args(YtdlpConfig(), "https://x.test/list", playlist_end=50)
    assert "--playlist-start" not in args
    offset = build_flat_playlist_args(
        YtdlpConfig(), "https://x.test/list", playlist_end=50, playlist_start=51
    )
    assert offset[offset.index("--playlist-start") + 1] == "51"


def test_cookies_requested_without_a_source_add_no_flags():
    """use_cookies with neither a browser nor a file must not crash or guess."""
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.adapters.ytdlp_args import build_base_args
    from youmudow.domain.models import DownloadOptions, Video

    video = Video(
        title="T",
        url="https://x.test/v",
        options=DownloadOptions(use_cookies=True),
    )

    args = build_base_args(YtdlpConfig(), video)

    assert "--cookies" not in args
    assert "--cookies-from-browser" not in args


def test_a_per_video_proxy_is_forwarded():
    from youmudow.adapters.ytdlp_adapter import YtdlpConfig
    from youmudow.adapters.ytdlp_args import build_download_args
    from youmudow.domain.models import DownloadOptions, Video

    video = Video(
        title="T",
        url="https://x.test/v",
        options=DownloadOptions(proxy="http://127.0.0.1:8080"),
    )

    args = build_download_args(YtdlpConfig(), video)

    assert args[args.index("--proxy") + 1] == "http://127.0.0.1:8080"
    assert args[-1] == "https://x.test/v"
