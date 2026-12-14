import pytest

from youmudow.domain.formats import FormatInfo, estimate_size, parse_formats
from youmudow.domain.models import DownloadOptions
from youmudow.domain.sizes import format_size


def test_parse_formats_reads_sizes_and_falls_back_to_approx():
    payload = {
        "formats": [
            {"format_id": "251", "ext": "webm", "abr": 160.0, "filesize": 1000},
            {"format_id": "140", "ext": "m4a", "abr": 128.0, "filesize_approx": 2000},
            {"ext": "mp4", "vcodec": "none"},
        ]
    }
    result = parse_formats(payload)
    assert [f.format_id for f in result] == ["251", "140"]
    assert result[1].filesize == 2000


def test_parse_formats_tolerates_garbage():
    assert parse_formats({}) == []
    assert parse_formats({"formats": "nope"}) == []


def test_audio_estimate_uses_the_requested_bitrate():
    options = DownloadOptions(file_format="mp3", quality="320kbps")
    assert estimate_size([], options, duration=60) == 60 * 320_000 // 8


def test_audio_estimate_best_uses_the_highest_bitrate():
    options = DownloadOptions(file_format="mp3", quality="best")
    formats = [FormatInfo("1", "m4a", 0, 128.0, 0.0, 0), FormatInfo("2", "m4a", 0, 256.0, 0.0, 0)]
    assert estimate_size(formats, options, 60) == 60 * 256_000 // 8


def test_video_estimate_picks_the_best_format_at_or_below_the_target():
    options = DownloadOptions(file_format="mp4", quality="720p")
    formats = [
        FormatInfo("137", "mp4", 1080, 0.0, 0.0, 50_000_000),
        FormatInfo("136", "mp4", 720, 0.0, 0.0, 20_000_000),
        FormatInfo("135", "mp4", 480, 0.0, 0.0, 8_000_000),
    ]
    assert estimate_size(formats, options, 60) == 20_000_000


def test_video_estimate_says_nothing_when_only_larger_formats_exist():
    options = DownloadOptions(file_format="mp4", quality="360p")
    formats = [FormatInfo("313", "mp4", 2160, 0.0, 0.0, 900_000_000)]
    assert estimate_size(formats, options, 60) is None


def test_estimate_is_none_without_duration_or_formats():
    assert estimate_size([], DownloadOptions(), 0) is None
    assert estimate_size([], DownloadOptions(file_format="mp4", quality="720p"), 60) is None


@pytest.mark.parametrize(
    "value,expected", [(0, ""), (999, "999.0 B"), (1024, "1.0 KB"), (5 * 1024**2, "5.0 MB")]
)
def test_format_size(value, expected):
    assert format_size(value) == expected


def test_storyboards_are_not_offered_as_candidates():
    # Real payloads carry sprite sheets: height 45..90, vcodec "none".
    payload = {
        "formats": [
            {"format_id": "313", "ext": "webm", "height": 2160, "vcodec": "vp9", "filesize": 900},
            {"format_id": "sb0", "ext": "mhtml", "height": 90, "vcodec": "none", "filesize": 10},
            {"format_id": "sb1", "ext": "mhtml", "height": 45, "vcodec": "none", "filesize": 5},
        ]
    }
    options = DownloadOptions(file_format="mp4", quality="360p")
    assert estimate_size(parse_formats(payload), options, 60) is None


def test_video_estimate_adds_the_downloaded_audio_stream():
    options = DownloadOptions(file_format="mp4", quality="720p")
    formats = [
        FormatInfo("136", "mp4", 720, 0.0, 0.0, 45_000_000, vcodec="avc1"),
        FormatInfo("140", "m4a", 0, 128.0, 0.0, 12_000_000, vcodec="none", acodec="mp4a"),
    ]
    assert estimate_size(formats, options, 600) == 57_000_000


def test_video_estimate_best_uses_the_tallest_available_stream():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [
        FormatInfo("313", "webm", 2160, 0.0, 0.0, 900_000_000, vcodec="vp9"),
        FormatInfo("136", "mp4", 720, 0.0, 0.0, 20_000_000, vcodec="avc1"),
    ]
    assert estimate_size(formats, options, 60) == 900_000_000


def test_lossless_containers_have_no_bitrate_estimate():
    options = DownloadOptions(file_format="flac", quality="best")
    formats = [FormatInfo("251", "webm", 0, 160.0, 0.0, 0, acodec="opus")]
    assert estimate_size(formats, options, 240) is None


def test_none_duration_is_omitted():
    options = DownloadOptions(file_format="mp3", quality="320kbps")
    assert estimate_size([], options, None) is None


def _format(**overrides):
    values = {
        "format_id": "1",
        "ext": "mp4",
        "height": 0,
        "abr": 0.0,
        "tbr": 0.0,
        "filesize": 0,
    }
    values.update(overrides)
    return FormatInfo(**values)


def test_parse_formats_skips_junk_entries():
    payload = {
        "formats": [
            "not a dict",
            {"format_id": ""},
            {"format_id": 7},
            {"format_id": "a", "filesize": "junk", "filesize_approx": "2048"},
        ]
    }
    parsed = parse_formats(payload)
    assert [f.format_id for f in parsed] == ["a"]
    assert parsed[0].filesize == 2048


def test_parse_formats_returns_an_empty_list_without_a_list():
    assert parse_formats({}) == []
    assert parse_formats({"formats": "nope"}) == []


def test_estimate_size_needs_a_duration():
    options = DownloadOptions(file_format="mp3", quality="best")
    assert estimate_size([_format(abr=128.0, acodec="mp3")], options, None) is None
    assert estimate_size([_format(abr=128.0, acodec="mp3")], options, 0) is None


def test_lossless_audio_is_not_estimated():
    options = DownloadOptions(file_format="flac", quality="best")
    formats = [_format(abr=1411.0, acodec="flac")]
    assert estimate_size(formats, options, 60) is None


def test_audio_quality_in_kbps_sets_the_bitrate():
    options = DownloadOptions(file_format="mp3", quality="192kbps")
    formats = [_format(abr=128.0, acodec="mp3")]
    assert estimate_size(formats, options, 10) == 10 * 192 * 1000 // 8


def test_audio_without_a_bitrate_is_not_estimated():
    options = DownloadOptions(file_format="mp3", quality="best")
    assert estimate_size([_format(acodec="mp3")], options, 60) is None


def test_video_best_uses_the_largest_sized_stream():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [
        _format(height=360, filesize=1000, vcodec="avc1"),
        _format(height=1080, filesize=5000, vcodec="avc1"),
        _format(height=720, filesize=3000, vcodec="avc1"),
    ]
    assert estimate_size(formats, options, 60) == 5000


def test_video_falls_back_to_the_bitrate():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [_format(height=720, tbr=2000.0, vcodec="avc1")]
    assert estimate_size(formats, options, 10) == int(2000.0 * 1000 / 8 * 10)


def test_video_without_size_or_bitrate_is_not_estimated():
    options = DownloadOptions(file_format="mp4", quality="best")
    assert estimate_size([_format(height=720, vcodec="avc1")], options, 30) is None


def test_an_unknown_quality_has_no_target_height():
    options = DownloadOptions(file_format="mp4", quality="banana")
    assert estimate_size([_format(height=720, filesize=10, vcodec="avc1")], options, 30) is None


def test_a_target_below_every_stream_is_not_estimated():
    options = DownloadOptions(file_format="mp4", quality="480p")
    assert estimate_size([_format(height=720, filesize=10, vcodec="avc1")], options, 30) is None


def test_storyboards_are_not_candidates_in_the_matcher():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [_format(height=90, filesize=5, vcodec="none")]
    assert estimate_size(formats, options, 30) is None


def test_the_audio_stream_is_added_to_the_video_size():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [
        _format(height=720, filesize=1000, vcodec="avc1"),
        _format(filesize=200, acodec="mp4a", abr=128.0),
    ]
    assert estimate_size(formats, options, 60) == 1200


def test_the_audio_stream_can_be_estimated_from_its_bitrate():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [
        _format(height=720, filesize=1000, vcodec="avc1"),
        _format(tbr=128.0, acodec="mp4a", abr=128.0),
    ]
    assert estimate_size(formats, options, 10) == 1000 + int(128.0 * 1000 / 8 * 10)


def test_a_video_without_audio_adds_nothing():
    options = DownloadOptions(file_format="mp4", quality="best")
    formats = [_format(height=720, filesize=1000, vcodec="avc1")]
    assert estimate_size(formats, options, 10) == 1000
