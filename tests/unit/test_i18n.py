"""Tests for the translation layer."""

import pytest

from youmudow.i18n import (
    available_languages,
    detect_system_language,
    get_language,
    resolve_language,
    set_language,
    t,
)


@pytest.fixture(autouse=True)
def _reset_language():
    set_language("en")
    yield
    set_language("en")


def test_english_is_the_source_language():
    assert get_language() == "en"
    assert t("Ready") == "Ready"


def test_spanish_translates_known_strings():
    set_language("es")
    assert t("Ready") == "Listo"
    assert t("Searching...") == "Buscando..."


def test_unknown_strings_fall_back_to_english():
    set_language("es")
    assert t("Some string nobody translated") == "Some string nobody translated"


def test_placeholders_are_filled():
    set_language("es")
    assert t("Downloaded: {title}", title="Song") == "Descargado: Song"


def test_missing_placeholder_returns_the_template_instead_of_raising():
    set_language("es")
    assert t("Downloaded: {title}") == "Descargado: {title}"


def test_unknown_language_falls_back_to_english():
    assert set_language("xx") == "en"


def test_resolve_language_honours_explicit_settings(monkeypatch):
    monkeypatch.setenv("LANG", "es_ES.UTF-8")
    assert resolve_language("en") == "en"
    assert resolve_language("es") == "es"
    assert resolve_language("auto") == "es"


def test_auto_detection_uses_the_locale(monkeypatch):
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    monkeypatch.setenv("LANG", "es_ES.UTF-8")
    assert detect_system_language() == "es"

    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert detect_system_language() == "en"


def test_available_languages_lists_english_first():
    languages = available_languages()
    assert next(iter(languages)) == "en"
    assert "es" in languages


def test_history_and_about_strings_are_translated():
    from youmudow.i18n_catalog import _ES

    for key in (
        "FORMAT",
        "Delete all download history?",
        "About YouMuDow",
        "Music & Video Downloader",
        "not found",
    ):
        assert key in _ES, f"{key!r} is shown in the UI but has no Spanish translation"


def test_every_key_used_with_t_exists_in_the_catalog():
    """Guard against strings that silently fall back to English."""
    import ast
    import pathlib

    from youmudow import i18n_catalog

    missing: list[str] = []
    root = pathlib.Path(__file__).resolve().parents[2] / "src" / "youmudow"
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id != "t":
                continue
            if not node.args:
                continue
            first = node.args[0]
            if (
                isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and first.value not in i18n_catalog._ES
            ):
                missing.append(f"{path.relative_to(root)}: {first.value!r}")

    assert missing == []


def test_available_languages_keeps_english_first():
    languages = available_languages()
    assert next(iter(languages)) == "en"
    assert languages["es"] == "Español"


def test_detection_reads_the_locale_and_falls_back_to_english(monkeypatch):
    monkeypatch.setenv("LC_ALL", "es_ES.UTF-8")
    assert detect_system_language() == "es"

    monkeypatch.setenv("LC_ALL", "fr_FR.UTF-8")
    assert detect_system_language() == "en"


def test_detection_uses_lang_when_lc_all_is_unset(monkeypatch):
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    monkeypatch.setenv("LANG", "es_ES.UTF-8")
    assert detect_system_language() == "es"


def test_detection_survives_a_broken_locale(monkeypatch):
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)

    def broken():
        raise ValueError("no locale")

    monkeypatch.setattr("locale.getlocale", lambda *args, **kwargs: broken())
    assert detect_system_language() == "en"


def test_resolve_language_understands_codes_and_auto(monkeypatch):
    assert resolve_language("es") == "es"
    monkeypatch.setenv("LC_ALL", "es_ES.UTF-8")
    assert resolve_language("auto") == "es"


def test_a_bad_format_spec_returns_the_template():
    assert t("Ready {n:d}", n="x") == "Ready {n:d}"
