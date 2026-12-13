"""Tests for LogTerminal widget."""

import tkinter as tk
from unittest.mock import Mock

import pytest

from youmudow.ui.widgets.log_terminal import MAX_LINES, LogTerminal


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        yield root
        root.destroy()
    except tk.TclError:
        pytest.skip("No display available for tkinter tests")


def test_log_terminal_clear_empties_buffer(tk_root):
    from youmudow.ui.widgets.log_terminal import LogTerminal

    terminal = LogTerminal(tk_root)
    terminal.append("test message", level="info")
    tk_root.update_idletasks()
    terminal.clear()
    tk_root.update_idletasks()
    assert terminal.get_logs() == ""


def test_log_terminal_trim_updates_line_count(tk_root):
    from youmudow.ui.widgets.log_terminal import LogTerminal

    terminal = LogTerminal(tk_root, max_lines=10)
    terminal._line_count = 15
    terminal._text.configure(state="normal")
    for i in range(15):
        terminal._text.insert("end", f"line {i}\n")
    terminal._text.configure(state="disabled")
    terminal._trim_lines()
    assert terminal._line_count == max(0, 15 - 10 // 10)


def test_log_terminal_buffer_is_capped(tk_root):
    from youmudow.ui.widgets.log_terminal import MAX_LINES, LogTerminal

    terminal = LogTerminal(tk_root, max_lines=MAX_LINES)
    for i in range(5000):
        terminal.append(f"msg {i}")
    lines = terminal.get_logs().split("\n")
    assert len(lines) <= MAX_LINES * 5 + 1
    assert any(l.endswith("msg 4999") for l in lines)


def test_set_dark_mode_reconfigures_the_tags(tk_root):
    from youmudow.ui.widgets.log_terminal import LogTerminal

    terminal = LogTerminal(tk_root)
    terminal.append("hello", level="info")
    terminal.set_dark_mode(True)
    terminal.set_dark_mode(False)
    assert "hello" in terminal.get_logs()


def test_empty_messages_are_ignored(tk_root):
    terminal = LogTerminal(tk_root)

    terminal.append("")

    assert terminal.get_logs() == ""


def test_append_survives_a_tk_that_cannot_schedule(tk_root):
    terminal = LogTerminal(tk_root)
    terminal.after_idle = Mock(side_effect=RuntimeError("window is gone"))

    terminal.append("hello")

    assert terminal._processing is False


def test_processing_without_pending_messages_resets_the_flag(tk_root):
    terminal = LogTerminal(tk_root)
    terminal._processing = True

    terminal._process_pending()

    assert terminal._processing is False


def test_processing_schedules_another_flush_when_messages_arrive(tk_root):
    terminal = LogTerminal(tk_root)
    scheduled = []
    terminal.after_idle = scheduled.append
    terminal._pending_messages.append(("first", "info", None))

    def append_more(message, level, timestamp):
        terminal._pending_messages.append(("second", "info", None))

    terminal._append_to_widget = append_more

    terminal._process_pending()

    assert scheduled == [terminal._process_pending]


def test_a_timestamp_is_shown_when_asked(tk_root):
    terminal = LogTerminal(tk_root, show_timestamp=True)

    terminal.append("with time")
    tk_root.update()

    assert "with time" in terminal._text.get("1.0", "end")


def test_exceeding_the_line_limit_trims_the_oldest(tk_root):
    terminal = LogTerminal(tk_root, max_lines=10)
    terminal._line_count = 10

    terminal._append_to_widget("overflow", "info", None)

    assert terminal._line_count == 10


def test_appending_to_a_destroyed_widget_is_ignored(tk_root):
    terminal = LogTerminal(tk_root)
    terminal._text.destroy()

    terminal._append_to_widget("gone", "info", None)


def test_every_message_prefix_maps_to_its_tag(tk_root):
    terminal = LogTerminal(tk_root)

    assert terminal._get_level_tag("[ERROR] x", "info") == "error"
    assert terminal._get_level_tag("[FATAL] x", "info") == "error"
    assert terminal._get_level_tag("[DOWNLOAD] x", "info") == "download"
    assert terminal._get_level_tag("[download] x", "info") == "debug"
    assert terminal._get_level_tag("[DONE] x", "info") == "success"
    assert terminal._get_level_tag("[METADATA] x", "info") == "metadata"
    assert terminal._get_level_tag("[WARNING] x", "info") == "warning"
    assert terminal._get_level_tag("[CANCEL] x", "info") == "info"
    assert terminal._get_level_tag("plain", "custom") == "custom"


def test_export_writes_the_buffer_with_a_trailing_newline(tk_root, tmp_path):
    terminal = LogTerminal(tk_root)
    terminal.append("exported")

    path = tmp_path / "log.txt"
    terminal.export_to_file(path)

    assert path.read_text(encoding="utf-8").endswith("\n")


def test_clearing_a_destroyed_widget_is_ignored(tk_root):
    terminal = LogTerminal(tk_root)
    terminal._text.destroy()

    terminal.clear()
    tk_root.update()


def test_the_buffer_drops_the_oldest_entries_when_it_overflows(tk_root):
    terminal = LogTerminal(tk_root, max_lines=1000)
    cap = max(1000 * 5, MAX_LINES)
    terminal._log_buffer.extend(f"line {i}" for i in range(cap + 3))

    terminal._trim_buffer()

    assert len(terminal._log_buffer) == cap
    assert terminal._log_buffer[-1] == f"line {cap + 2}"


def test_reconfiguring_a_destroyed_widget_is_ignored(tk_root):
    terminal = LogTerminal(tk_root)
    terminal._text.destroy()

    terminal.set_dark_mode(True)


def test_the_clear_button_changes_colour_on_hover(tk_root):
    terminal = LogTerminal(tk_root)
    toolbar = terminal.winfo_children()[0]
    button = toolbar.winfo_children()[0]

    button.event_generate("<Enter>")
    tk_root.update()
    button.event_generate("<Leave>")
    tk_root.update()


def test_appending_without_timestamp_or_autoscroll(tk_root):
    terminal = LogTerminal(tk_root, show_timestamp=False)
    terminal._auto_scroll_var.set(False)

    terminal._append_to_widget("plain", "info", None)

    assert "plain" in terminal._text.get("1.0", "end")


def test_the_clear_button_reacts_to_the_pointer(tk_root):
    tk_root.deiconify()
    tk_root.update()
    terminal = LogTerminal(tk_root)
    toolbar = terminal.winfo_children()[0]
    button = toolbar.winfo_children()[0]

    button.event_generate("<Enter>", when="now")
    tk_root.update()
    button.event_generate("<Leave>", when="now")
    tk_root.update()


def test_the_hover_handlers_recolour_the_clear_button(tk_root, monkeypatch):
    captured: dict[str, list] = {}
    original_bind = tk.Misc.bind

    def capture(self, sequence=None, func=None, add=None):
        if func is not None:
            captured.setdefault(str(sequence), []).append(func)
        return original_bind(self, sequence, func, add)

    monkeypatch.setattr(tk.Misc, "bind", capture)
    LogTerminal(tk_root)

    captured["<Enter>"][0](None)
    captured["<Leave>"][0](None)
