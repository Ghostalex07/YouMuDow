def test_title_containing_a_pipe_is_not_corrupted():
    from youmudow.adapters.ytdlp_parsing import parse_flat_results

    stdout = "https://x.test/1 | Update 1 | Teaser | Channel Name | 61"
    videos = parse_flat_results(stdout)
    assert videos[0].title == "Update 1 | Teaser"
    assert videos[0].uploader == "Channel Name"
    assert videos[0].duration == 61


def test_whitespace_only_output_has_no_json():
    from youmudow.adapters.ytdlp_parsing import parse_json_output

    assert parse_json_output("   \n\t ") is None


def test_json_is_found_when_a_log_line_carries_a_stray_brace():
    """The first ``{`` may sit inside a log line; the real JSON is on another."""
    from youmudow.adapters.ytdlp_parsing import parse_json_output

    stdout = 'WARNING: {not really json\n{"title": "Song", "duration": 12}'

    assert parse_json_output(stdout) == {"title": "Song", "duration": 12}
