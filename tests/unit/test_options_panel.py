"""Tests for the OptionsPanel data-driven form builder."""

import os
import tkinter as tk
from unittest.mock import Mock, patch

import pytest

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY"):
    pytest.skip("No display server available, skipping Tk tests", allow_module_level=True)


@pytest.fixture
def root():
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture(autouse=True)
def browser_catalog():
    """Pin browser discovery so construction does not depend on the host."""
    with (
        patch(
            "youmudow.ui.widgets.options_panel.get_available_browsers",
            return_value=["chrome", "firefox"],
        ),
        patch(
            "youmudow.ui.widgets.options_panel.get_all_browser_profiles",
            return_value={},
        ),
    ):
        yield


def test_options_rows_built_from_specs(root):
    from youmudow.ui.widgets.options_panel import OptionsPanel

    main_window = Mock()
    panel = OptionsPanel(root, main_window)

    assert panel._rows_count >= 6
    # The rows are real widgets parented to the options frame.
    assert len(panel._rows) == panel._rows_count
    assert panel._options_frame.winfo_manager() == ""


@pytest.fixture
def preset_panel(root):
    from youmudow.ui.widgets.options_panel import OptionsPanel

    return OptionsPanel(root, Mock())


def test_applying_a_preset_updates_the_controls(preset_panel):
    preset_panel.apply_preset("Video 1080")
    assert preset_panel._format_var.get() == "mp4"
    assert preset_panel._quality_var.get() == "1080p"
    assert preset_panel._preset_var.get() == "Video 1080"


def test_applying_a_preset_keeps_cookie_settings(preset_panel):
    preset_panel._use_cookies_var.set(True)
    preset_panel.apply_preset("Archive FLAC")
    assert preset_panel._use_cookies_var.get() is True


def test_preset_row_offers_custom_first(preset_panel):
    assert preset_panel._preset_values[0] == "Custom"
    assert preset_panel._preset_values[1:] == ["Music 320", "Video 1080", "Archive FLAC"]


def test_a_manual_format_change_returns_to_custom(preset_panel):
    preset_panel.apply_preset("Music 320")
    preset_panel._on_manual_option_change()
    assert preset_panel._preset_var.get() == "Custom"


def test_unknown_preset_falls_back_to_custom(preset_panel):
    preset_panel.apply_preset("Video 1080")
    preset_panel.apply_preset("nope")
    assert preset_panel._preset_var.get() == "Custom"
    assert preset_panel._format_var.get() == "mp4"


def _panel(root, **attrs):
    from youmudow.ui.widgets.options_panel import OptionsPanel

    main_window = Mock()
    main_window._selected_video = None
    for key, value in attrs.items():
        setattr(main_window, key, value)
    return OptionsPanel(root, main_window), main_window


def test_a_spinbox_can_carry_a_command(root):
    panel, _mw = _panel(root)
    var = tk.IntVar(value=1)

    spin = panel._spinbox(root, var, from_=1, to=5, command=lambda: None)

    assert spin.cget("command")


def test_an_invalid_rate_limit_is_reported_and_rejected(root):
    panel, mw = _panel(root)
    panel._rate_limit_var.set("fast")

    assert panel.get_options() is None
    assert "Invalid rate limit" in mw._set_status.call_args.args[0]


def test_cookies_can_come_from_a_file(root):
    panel, _mw = _panel(root)
    panel._use_cookies_var.set(True)
    panel._cookies_source_var.set("file")
    panel._cookies_file_var.set("/tmp/cookies.txt")

    options = panel.get_options()

    assert options.cookies_file == "/tmp/cookies.txt"
    assert options.cookies_from_browser is None


def test_cookies_can_come_from_a_browser_profile(root):
    panel, _mw = _panel(root)
    panel._use_cookies_var.set(True)
    panel._cookies_source_var.set("browser")
    panel._browser_var.set("firefox")
    panel._profile_var.set("Work")

    options = panel.get_options()

    assert options.cookies_from_browser == "firefox"
    assert options.cookies_profile == "Work"


def test_the_default_browser_profile_is_left_unset(root):
    panel, _mw = _panel(root)
    panel._use_cookies_var.set(True)
    panel._cookies_source_var.set("browser")
    panel._profile_var.set("Default")

    assert panel.get_options().cookies_profile is None


def test_applying_a_failed_video_shows_the_retry_button(root):
    from youmudow.domain.enums import DownloadStatus
    from youmudow.domain.models import Video

    panel, _mw = _panel(root)
    video = Video(title="a", url="https://x.test/a")
    video.status = DownloadStatus.ERROR

    panel.update_for_video(video)

    assert panel._retry_btn.winfo_manager() == "pack"


def test_applying_a_healthy_video_hides_the_retry_button(root):
    from youmudow.domain.models import Video

    panel, _mw = _panel(root)
    panel._retry_btn.pack()
    panel._retry_btn.winfo_ismapped = Mock(return_value=True)
    video = Video(title="a", url="https://x.test/a")

    panel.update_for_video(video)

    assert panel._retry_btn.winfo_manager() == ""


def test_applying_a_video_with_a_cookies_file_selects_the_file_source(root):
    from youmudow.domain.models import DownloadOptions, Video

    panel, _mw = _panel(root)
    video = Video(
        title="a",
        url="https://x.test/a",
        options=DownloadOptions(use_cookies=True, cookies_file="/tmp/c.txt"),
    )

    panel.update_for_video(video)

    assert panel._cookies_source_var.get() == "file"
    assert panel._cookies_file_var.get() == "/tmp/c.txt"


def test_loading_settings_falls_back_to_the_first_available_profile(root):
    from types import SimpleNamespace

    panel, _mw = _panel(root)
    panel._browser_profiles = Mock(
        return_value={
            "chrome": [SimpleNamespace(name="Profile 1"), SimpleNamespace(name="Profile 2")]
        }
    )
    config = Mock()
    config.get.side_effect = lambda key, default=None: "Missing" if key == "profile" else default

    panel.load_settings(config)

    assert panel._profile_var.get() == "Profile 1"


def test_loading_settings_keeps_the_saved_profile(root):
    from types import SimpleNamespace

    panel, _mw = _panel(root)
    panel._browser_profiles = Mock(
        return_value={"chrome": [SimpleNamespace(name="Work"), SimpleNamespace(name="Home")]}
    )
    config = Mock()
    config.get.side_effect = lambda key, default=None: "Work" if key == "profile" else default

    panel.load_settings(config)

    assert panel._profile_var.get() == "Work"


def test_toggling_expands_and_collapses_the_options(root):
    panel, _mw = _panel(root)
    panel._options_frame.winfo_ismapped = Mock(return_value=True)

    panel.toggle()
    assert panel._options_frame.winfo_manager() == ""

    panel._options_frame.winfo_ismapped = Mock(return_value=False)
    panel.toggle()
    assert panel._options_frame.winfo_manager() == "pack"


def test_retrying_without_a_selection_does_nothing(root):
    panel, mw = _panel(root)

    panel._on_retry_download()

    mw._controller.enqueue.assert_not_called()


def test_retrying_a_failed_video_requeues_and_starts_it(root):
    from youmudow.domain.enums import DownloadStatus
    from youmudow.domain.models import Video

    video = Video(title="a", url="https://x.test/a")
    video.status = DownloadStatus.ERROR
    panel, mw = _panel(root, _selected_video=video)

    panel._on_retry_download()

    assert video.status is DownloadStatus.READY
    mw._controller.enqueue.assert_called_once_with(video)
    mw._controller.start_downloads.assert_called_once()
    assert "Retrying" in mw._set_status.call_args.args[0]


def test_a_broken_concurrency_value_is_ignored(root):
    panel, mw = _panel(root)
    panel._concurrent_var = Mock()
    panel._concurrent_var.get.side_effect = tk.TclError("gone")

    panel._on_concurrent_change()

    mw._controller.set_max_concurrent.assert_not_called()


def test_the_concurrency_change_reaches_the_service(root):
    panel, mw = _panel(root)
    panel._concurrent_var.set(3)

    panel._on_concurrent_change()

    mw._controller.set_max_concurrent.assert_called_once_with(3)


def test_cookies_without_any_browser_fall_back_to_chrome(root):
    panel, _mw = _panel(root)

    with patch(
        "youmudow.ui.widgets.options_panel.get_available_browsers",
        return_value=[],
    ):
        panel._on_cookies_toggle()

    assert panel._browser_var.get() == "chrome"


def test_choosing_a_cookies_file_updates_the_fields(root):
    panel, _mw = _panel(root)

    with patch(
        "youmudow.ui.widgets.options_panel.filedialog.askopenfilename",
        return_value="/tmp/picked.txt",
    ):
        panel._on_select_cookies_file()

    assert panel._use_cookies_var.get() is True
    assert panel._cookies_source_var.get() == "file"
    assert panel._cookies_file_var.get() == "/tmp/picked.txt"


def test_cancelling_the_cookies_dialog_changes_nothing(root):
    panel, _mw = _panel(root)
    panel._cookies_file_var.set("")

    with patch(
        "youmudow.ui.widgets.options_panel.filedialog.askopenfilename",
        return_value="",
    ):
        panel._on_select_cookies_file()

    assert panel._cookies_file_var.get() == ""


def test_the_retry_button_stays_enabled(root):
    panel, _mw = _panel(root)

    panel.update_button_states(is_searching=True, is_downloading=True)

    assert panel._retry_btn.cget("state") == "normal"


def test_a_spinbox_without_a_command_just_packs(root):
    panel, _mw = _panel(root)

    spin = panel._spinbox(root, tk.IntVar(value=1), from_=1, to=5)

    assert spin.winfo_manager() == "pack"


def test_browser_profiles_are_cached_after_the_first_lookup(root):
    panel, _mw = _panel(root)
    panel._browser_profiles_cache = {"chrome": []}

    assert panel._browser_profiles() == {"chrome": []}


def test_a_notified_change_calls_the_listener(root):
    panel, _mw = _panel(root)
    panel._on_change = Mock()

    panel._notify_change()

    panel._on_change.assert_called_once()


def test_applying_a_video_with_an_invalid_rate_limit_changes_nothing(root):
    from youmudow.domain.models import Video

    panel, _mw = _panel(root)
    panel._rate_limit_var.set("fast")
    video = Video(title="a", url="https://x.test/a")
    original = video.options

    panel.apply_to_video(video)

    assert video.options is original


def test_an_unknown_saved_profile_falls_back_to_the_first(root):
    from types import SimpleNamespace

    from youmudow.domain.models import DownloadOptions, Video

    panel, _mw = _panel(root)
    panel._browser_profiles = Mock(return_value={"chrome": [SimpleNamespace(name="Work")]})
    video = Video(
        title="a",
        url="https://x.test/a",
        options=DownloadOptions(
            use_cookies=True, cookies_from_browser="chrome", cookies_profile="Gone"
        ),
    )

    panel.update_for_video(video)

    assert panel._profile_var.get() == "Work"


def test_no_browser_profiles_at_all_falls_back_to_default(root):
    from youmudow.domain.models import DownloadOptions, Video

    panel, _mw = _panel(root)
    panel._profile_combo["values"] = ()
    video = Video(
        title="a",
        url="https://x.test/a",
        options=DownloadOptions(
            use_cookies=True, cookies_from_browser="chrome", cookies_profile="Gone"
        ),
    )

    panel.update_for_video(video)

    assert panel._profile_var.get() == "Default"


def test_loading_settings_without_browsers_falls_back_to_chrome(root):
    panel, _mw = _panel(root)
    config = Mock()
    config.get.side_effect = lambda key, default=None: default

    with patch(
        "youmudow.ui.widgets.options_panel.get_available_browsers",
        return_value=[],
    ):
        panel.load_settings(config)

    assert panel._browser_var.get() == "chrome"


def test_loading_settings_reopens_the_options_panel(root):
    panel, _mw = _panel(root)
    config = Mock()
    config.get.side_effect = lambda key, default=None: (
        True if key == "options_panel_open" else default
    )

    panel.load_settings(config)

    assert panel._options_frame.winfo_manager() == "pack"


def test_saving_settings_writes_every_field(root):
    panel, _mw = _panel(root)
    config = Mock()

    panel.save_settings(config)

    keys = {call.args[0] for call in config.set.call_args_list}
    assert {"format", "quality", "browser", "profile", "concurrent_downloads"} <= keys


def test_saving_settings_drops_an_invalid_rate_limit(root):
    panel, _mw = _panel(root)
    panel._rate_limit_var.set("fast")
    config = Mock()

    panel.save_settings(config)

    stored = {call.args[0]: call.args[1] for call in config.set.call_args_list}
    assert stored["rate_limit"] == ""


def test_saving_settings_keeps_the_saved_concurrency_when_unreadable(root):
    panel, _mw = _panel(root)
    panel._concurrent_var = Mock()
    panel._concurrent_var.get.side_effect = tk.TclError("gone")
    config = Mock()
    config.get.side_effect = lambda key, default=None: (
        4 if key == "concurrent_downloads" else default
    )

    panel.save_settings(config)

    stored = {call.args[0]: call.args[1] for call in config.set.call_args_list}
    assert stored["concurrent_downloads"] == 4


def test_saving_settings_survives_an_unreadable_rate_limit(root):
    panel, _mw = _panel(root)
    panel._rate_limit_var = Mock()
    panel._rate_limit_var.get.side_effect = tk.TclError("gone")
    config = Mock()

    panel.save_settings(config)

    stored = {call.args[0]: call.args[1] for call in config.set.call_args_list}
    assert stored["rate_limit"] == ""


def test_saving_settings_survives_a_field_the_config_rejects(root):
    panel, _mw = _panel(root)
    config = Mock()
    config.set.side_effect = tk.TclError("read only")

    panel.save_settings(config)

    assert config.set.called
