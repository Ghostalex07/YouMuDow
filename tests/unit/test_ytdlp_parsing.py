def test_title_containing_a_pipe_is_not_corrupted():
    from youmudow.adapters.ytdlp_parsing import parse_flat_results

    stdout = "https://x.test/1 | Update 1 | Teaser | Channel Name | 61"
    videos = parse_flat_results(stdout)
    assert videos[0].title == "Update 1 | Teaser"
    assert videos[0].uploader == "Channel Name"
    assert videos[0].duration == 61
