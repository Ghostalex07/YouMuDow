"""The settings file has one schema, and every value is coerced to it on load."""

from youmudow.app.settings import DEFAULT_SETTINGS, coerce_setting, normalize_settings


def test_defaults_cover_the_keys_the_app_reads():
    for key in (
        "output_path",
        "format",
        "quality",
        "max_retries",
        "playlist_limit",
        "concurrent_downloads",
        "search_history",
        "language",
    ):
        assert key in DEFAULT_SETTINGS


def test_stored_values_are_coerced_to_their_declared_type():
    data = normalize_settings(
        {
            "concurrent_downloads": "3",
            "debug_mode": "false",
            "playlist_limit": "abc",
            "search_history": "oops",
        }
    )
    assert data["concurrent_downloads"] == 3
    assert data["debug_mode"] is False
    assert data["playlist_limit"] == 50
    assert data["search_history"] == []


def test_boolean_spellings_are_understood():
    assert normalize_settings({"check_for_updates": "true"})["check_for_updates"] is True
    assert normalize_settings({"check_for_updates": "no"})["check_for_updates"] is False
    assert normalize_settings({"check_for_updates": 0})["check_for_updates"] is False


def test_unknown_keys_survive_a_round_trip():
    assert normalize_settings({"future_flag": 1})["future_flag"] == 1


def test_history_entries_are_trimmed_and_blanks_dropped():
    history = normalize_settings({"search_history": ["a", "", " b "]})["search_history"]
    assert history == ["a", "b"]


def test_coerce_setting_passes_unknown_keys_through():
    marker = object()
    assert coerce_setting("future_flag", marker) is marker


def test_unknown_keys_are_returned_untouched():
    assert coerce_setting("not_a_setting", 7) == 7


def test_booleans_accept_the_usual_spellings():
    assert coerce_setting("subtitles", " YES ") is True
    assert coerce_setting("subtitles", "off") is False
    assert coerce_setting("subtitles", 0) is False
    assert coerce_setting("subtitles", object()) is False


def test_integers_reject_booleans_and_junk():
    assert coerce_setting("max_retries", True) == DEFAULT_SETTINGS["max_retries"]
    assert coerce_setting("max_retries", "junk") == DEFAULT_SETTINGS["max_retries"]
    assert coerce_setting("max_retries", "4") == 4


def test_history_drops_blanks_and_non_strings_are_stringified():
    assert coerce_setting("search_history", "nope") == []
    assert coerce_setting("search_history", [None, " a ", "", 3]) == ["a", "3"]


def test_normalize_preserves_unknown_keys_from_newer_versions():
    normalized = normalize_settings({"max_retries": "3", "future_key": "kept"})
    assert normalized["max_retries"] == 3
    assert normalized["future_key"] == "kept"


def test_unrecognised_boolean_text_falls_back_to_the_default():
    assert coerce_setting("subtitles", "maybe") is False
