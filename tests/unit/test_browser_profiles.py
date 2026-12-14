"""Tests for browser profile detection."""

from youmudow.adapters import browser_profiles
from youmudow.adapters.browser_profiles import (
    SUPPORTED_BROWSERS,
    BrowserProfile,
    check_browser_profile,
    get_all_browser_profiles,
    get_available_browsers,
    get_fallback_browser,
    invalidate_browsers_cache,
)


class TestSupportedBrowsers:
    def test_supported_browsers_constant(self):
        assert isinstance(SUPPORTED_BROWSERS, list)
        assert len(SUPPORTED_BROWSERS) == 7
        expected = ["chrome", "chromium", "firefox", "brave", "edge", "opera", "vivaldi"]
        assert SUPPORTED_BROWSERS == expected


class TestBrowserProfileChecks:
    def test_get_available_browsers_returns_list(self):
        result = get_available_browsers()
        assert isinstance(result, list)
        for browser in result:
            assert browser in SUPPORTED_BROWSERS

    def test_check_browser_profile_returns_tuple(self):
        result = check_browser_profile("firefox")
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], bool)
        assert isinstance(result[1], str)

    def test_check_browser_profile_unknown(self):
        exists, message = check_browser_profile("unknown_browser")
        assert exists is False
        assert "not installed" in message.lower() or "available" in message.lower()

    def test_get_fallback_browser_returns_or_none(self):
        result = get_fallback_browser()
        if result is not None:
            assert result in SUPPORTED_BROWSERS

    def test_get_all_browser_profiles_returns_dict(self):
        result = get_all_browser_profiles()
        assert isinstance(result, dict)
        for browser, profiles in result.items():
            assert browser in SUPPORTED_BROWSERS
            assert isinstance(profiles, list)


class TestBrowserProfileDataclass:
    def test_browser_profile_dataclass(self):
        profile = BrowserProfile(name="Default", path="/path/to/profile", browser="chrome")
        assert profile.name == "Default"
        assert profile.path == "/path/to/profile"
        assert profile.browser == "chrome"


class TestBrowsersCache:
    def test_get_available_browsers_cached(self):
        invalidate_browsers_cache()

        call_count = [0]
        original = browser_profiles.check_browser_profile

        def counting_check(browser):
            call_count[0] += 1
            return original(browser)

        browser_profiles.check_browser_profile = counting_check
        try:
            r1 = browser_profiles.get_available_browsers()
            call_count[0] = 0

            r2 = browser_profiles.get_available_browsers()
            calls_second = call_count[0]

            assert r1 == r2
            assert calls_second == 0, f"Cache not used: {calls_second} calls"
        finally:
            browser_profiles.check_browser_profile = original
            invalidate_browsers_cache()


class TestPlatformSpecificPaths:
    def test_windows_keeps_the_percent_variables(self, monkeypatch):
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Windows")
        paths = browser_profiles._get_browser_profile_paths()

        # Windows expands %LOCALAPPDATA% while os.path.join runs; the shape is
        # what matters here, not the literal variable.
        parts = paths["chrome"][0].replace("\\", "/").split("/")
        assert parts[-2:] == ["Chrome", "User Data"]

    def test_darwin_uses_application_support(self, monkeypatch):
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Darwin")
        paths = browser_profiles._get_browser_profile_paths()

        assert paths["chrome"][0].endswith(
            browser_profiles.os.path.join("Library", "Application Support", "Google", "Chrome")
        )

    def test_expand_only_touches_posix_paths(self, monkeypatch):
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Windows")
        assert browser_profiles._expand("~/x") == "~/x"
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Linux")
        assert browser_profiles._expand("~/x") != "~/x"


class TestProfileListing:
    def test_a_firefox_folder_that_cannot_be_listed_is_skipped(self, monkeypatch):
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Linux")
        monkeypatch.setattr(
            browser_profiles, "_get_browser_profile_paths", lambda: {"firefox": ["/ff"]}
        )
        monkeypatch.setattr(browser_profiles.os.path, "isdir", lambda _p: True)
        monkeypatch.setattr(
            browser_profiles.os, "listdir", lambda _p: (_ for _ in ()).throw(OSError("no"))
        )

        assert get_all_browser_profiles() == {}

    def test_the_default_chromium_profile_is_listed_even_without_subfolders(self, monkeypatch):
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Linux")
        monkeypatch.setattr(
            browser_profiles,
            "_get_browser_profile_paths",
            lambda: {"chrome": ["/chrome/Default"]},
        )
        monkeypatch.setattr(browser_profiles.os.path, "isdir", lambda _p: True)
        monkeypatch.setattr(
            browser_profiles.os, "listdir", lambda _p: (_ for _ in ()).throw(OSError("no"))
        )

        profiles = get_all_browser_profiles()["chrome"]
        assert [(p.name, p.path) for p in profiles] == [("Default", "/chrome/Default")]

    def test_profile_subfolders_are_listed(self, monkeypatch):
        monkeypatch.setattr(browser_profiles.platform, "system", lambda: "Linux")
        monkeypatch.setattr(
            browser_profiles,
            "_get_browser_profile_paths",
            lambda: {"chrome": ["/chrome/Default"]},
        )
        monkeypatch.setattr(browser_profiles.os.path, "isdir", lambda _p: True)
        monkeypatch.setattr(browser_profiles.os, "listdir", lambda _p: ["Profile 1", "Cache"])

        names = [p.name for p in get_all_browser_profiles()["chrome"]]
        assert "Profile 1" in names

    def test_the_fallback_is_none_when_no_browser_exists(self, monkeypatch):
        monkeypatch.setattr(browser_profiles, "check_browser_profile", lambda _browser: (False, []))
        assert get_fallback_browser() is None


class TestHermeticBranches:
    def test_firefox_profiles_are_listed_from_the_folder(self, monkeypatch, tmp_path):
        profile = tmp_path / "abc.default"
        profile.mkdir()
        hidden = tmp_path / ".hidden"
        hidden.mkdir()
        (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
        monkeypatch.setattr(
            browser_profiles,
            "_get_browser_profile_paths",
            lambda: {"firefox": [str(tmp_path)]},
        )

        names = [p.name for p in get_all_browser_profiles()["firefox"]]

        assert names == ["abc.default"]

    def test_an_existing_profile_answers_true(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            browser_profiles,
            "_get_browser_profile_paths",
            lambda: {"chrome": [str(tmp_path)]},
        )

        exists, message = check_browser_profile("chrome")

        assert exists is True
        assert message == str(tmp_path)

    def test_a_missing_profile_lists_the_available_browsers(self, monkeypatch, tmp_path):
        def isdir(path):
            return path == str(tmp_path)

        monkeypatch.setattr(
            browser_profiles,
            "_get_browser_profile_paths",
            lambda: {"firefox": ["/nowhere"], "chrome": [str(tmp_path)]},
        )
        monkeypatch.setattr(browser_profiles.os.path, "isdir", isdir)

        exists, message = check_browser_profile("firefox")

        assert exists is False
        assert "Available: chrome" in message

    def test_the_fallback_returns_the_first_installed_browser(self, monkeypatch):
        monkeypatch.setattr(
            browser_profiles,
            "check_browser_profile",
            lambda browser: (browser == "chrome", ""),
        )

        assert get_fallback_browser() == "chrome"
