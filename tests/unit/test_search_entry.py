"""Tests for the SearchEntry component."""

import os
import tkinter as tk

import pytest

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY"):
    pytest.skip("No display server available, skipping Tk tests", allow_module_level=True)

from youmudow.ui.widgets.components.search_entry import SearchEntry


@pytest.fixture
def root():
    # Return-event delivery needs a mapped, focusable window, so this fixture
    # does not withdraw the root the way the other component tests do.
    root = tk.Tk()
    root.geometry("200x100+0+0")
    root.update()
    yield root
    root.destroy()


def test_placeholder_shown_when_empty(root):
    e = SearchEntry(root, placeholder="Search…")
    assert e.get() == ""


def test_return_fires_command(root):
    calls = []
    e = SearchEntry(root, command=lambda: calls.append(1))
    e.pack()
    root.update()
    # `event_generate("<Return>")` is unreliable under headless X (xvfb): it
    # depends on input focus and keysym delivery, which no WM grants there.
    # Invoke the bound handler directly instead — this is exactly what the
    # <Return> binding delegates to, and it is deterministic everywhere.
    assert e._entry.bind("<Return>")  # the Return binding is wired
    e._on_return(None)
    assert calls == [1]


def test_set_and_clear(root):
    e = SearchEntry(root)
    e.set("abc")
    assert e.get() == "abc"
    e.clear()
    assert e.get() == ""


class TestSearchEntryPlaceholder:
    def test_placeholder_never_enters_the_shared_variable(self, root):
        var = tk.StringVar(root)
        SearchEntry(root, placeholder="Search…", textvariable=var)
        assert var.get() == ""

    def test_placeholder_label_hides_with_text_and_returns_on_clear(self, root):
        e = SearchEntry(root, placeholder="Search…")
        e.pack()
        root.update()
        assert e._placeholder_label.winfo_manager() == "place"
        e.set("abc")
        assert e._placeholder_label.winfo_manager() == ""
        e.clear()
        assert e._placeholder_label.winfo_manager() == "place"


class TestSearchEntryHistory:
    def test_history_dropdown_does_not_open_without_history(self, root):
        e = SearchEntry(root, history=[])
        e.open_history()
        assert not e.history_is_open()

    def test_history_dropdown_opens_with_history(self, root):
        e = SearchEntry(root, history=["url1", "url2"])
        e.open_history()
        assert e.history_is_open()

    def test_set_history_updates_dropdown_contents(self, root):
        e = SearchEntry(root, history=["url1"])
        e.open_history()
        e.set_history(["a", "b"])
        assert list(e._history_listbox.get(0, "end")) == ["a", "b"]

    def test_selecting_history_item_sets_field_and_fires_command(self, root):
        calls = []
        e = SearchEntry(root, command=lambda: calls.append(1), history=["url1"])
        e.open_history()
        e._history_listbox.selection_set(0)
        e._on_history_select(None)
        assert e.get() == "url1"
        assert calls == [1]

    def test_close_history_hides_dropdown(self, root):
        e = SearchEntry(root, history=["url1"])
        e.open_history()
        e.close_history()
        assert not e.history_is_open()

    def test_clear_closes_history(self, root):
        e = SearchEntry(root, history=["url1"])
        e.open_history()
        e.clear()
        assert not e.history_is_open()

    def test_focus_out_closes_the_history_dropdown(self, root):
        e = SearchEntry(root, history=["url1"])
        e.open_history()
        assert e.history_is_open()

        e._on_history_focus_out(None)

        assert not e.history_is_open()


class TestSearchEntryKeyboard:
    def test_down_opens_then_moves_the_selection(self, root):
        e = SearchEntry(root, history=["one", "two"])
        e._on_down(None)
        assert e.history_is_open()
        e._on_down(None)
        assert e._history_listbox.curselection() == (0,)
        e._on_down(None)
        assert e._history_listbox.curselection() == (1,)

    def test_down_wraps_back_to_the_first_item(self, root):
        e = SearchEntry(root, history=["one", "two"])
        e.open_history()
        e._move_history_selection(1)
        e._move_history_selection(1)
        e._move_history_selection(1)
        assert e._history_listbox.curselection() == (0,)

    def test_up_moves_the_selection_backwards(self, root):
        e = SearchEntry(root, history=["one", "two"])
        e._move_history_selection(1)
        e._move_history_selection(1)
        e._move_history_selection(-1)
        assert e._history_listbox.curselection() == (0,)

    def test_escape_closes_the_dropdown(self, root):
        e = SearchEntry(root, history=["one"])
        e.open_history()
        e.bind_shortcut("<Escape>", e._on_escape)
        assert e._on_escape(None) == "break"
        assert not e.history_is_open()


class TestSearchEntryClearButton:
    def test_clear_button_appears_only_with_text(self, root):
        e = SearchEntry(root, placeholder="Search…")
        assert e._clear_button.winfo_manager() == ""
        e.set("hello")
        assert e._clear_button.winfo_manager() == "place"
        e.clear()
        assert e._clear_button.winfo_manager() == ""

    def test_clicking_the_clear_button_empties_the_field(self, root):
        e = SearchEntry(root, placeholder="Search…")
        e.set("hello")
        e._on_clear_click(None)
        assert e.get() == ""


class TestSearchEntryShortcutBinding:
    def test_bind_shortcut_binds_on_the_inner_entry(self, root):
        e = SearchEntry(root)
        e.bind_shortcut("<Control-x>", lambda _event: "break")
        assert e._entry.bind("<Control-x>")

    def test_select_all_selects_the_query(self, root):
        e = SearchEntry(root)
        e.set("hello")
        e.select_all()
        assert e._entry.index("sel.first") == 0
        assert e._entry.index("sel.last") == 5


def test_a_missing_placeholder_label_is_tolerated(root):
    e = SearchEntry(root, placeholder="Search…")
    e._placeholder_label = None

    e._update_placeholder()


def test_clicking_the_placeholder_focuses_the_entry(root):
    from unittest.mock import Mock

    e = SearchEntry(root, placeholder="Search…", command=lambda: None)
    e.focus_set = Mock()

    assert e._on_placeholder_click(None) == "break"
    e.focus_set.assert_called_once_with()


def test_return_while_the_history_is_open_selects_from_it(root):
    from unittest.mock import Mock

    e = SearchEntry(root, placeholder="Search…", history=["a", "b"])
    e.open_history()
    e._on_history_select = Mock()

    e._on_return(None)

    e._on_history_select.assert_called_once_with(None)


def test_return_with_a_command_runs_it(root):
    calls = []
    e = SearchEntry(root, placeholder="Search…", command=lambda: calls.append(1))

    e._on_return(None)

    assert calls == [1]


def test_down_opens_the_history_when_it_is_only_stored(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])

    assert e._on_down(None) == "break"
    assert e.history_is_open() is True
    e.close_history()


def test_down_moves_inside_an_open_history(root):
    e = SearchEntry(root, placeholder="Search…", history=["a", "b"])
    e.open_history()

    assert e._on_down(None) == "break"
    e.close_history()


def test_down_without_history_does_nothing(root):
    e = SearchEntry(root, placeholder="Search…")

    assert e._on_down(None) is None


def test_up_with_a_closed_history_does_nothing(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])

    assert e._on_up(None) is None


def test_up_moves_inside_an_open_history(root):
    e = SearchEntry(root, placeholder="Search…", history=["a", "b"])
    e.open_history()

    assert e._on_up(None) == "break"
    e.close_history()


def test_escape_closes_an_open_history(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])
    e.open_history()

    assert e._on_escape(None) == "break"
    assert e.history_is_open() is False


def test_escape_with_a_closed_history_does_nothing(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])

    assert e._on_escape(None) is None


def test_selecting_a_history_row_fills_the_entry_and_searches(root):
    calls = []
    e = SearchEntry(root, placeholder="Search…", command=lambda: calls.append(1), history=["a"])
    e.open_history()
    e._history_listbox.selection_set(0)

    e._on_history_select(None)

    assert e.get() == "a"
    assert calls == [1]


def test_selecting_without_a_row_does_nothing(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])
    e.open_history()

    e._on_history_select(None)

    assert e.get() == ""


def test_selecting_without_a_listbox_does_nothing(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])
    e._history_listbox = None

    e._on_history_select(None)


def test_setting_the_history_refreshes_an_open_dropdown(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])
    e.open_history()

    e.set_history(["b", "c"])

    assert e.history_is_open() is True
    e.close_history()


def test_focus_changes_recolour_the_entry(root):
    e = SearchEntry(root, placeholder="Search…")

    e._on_focus_in(None)
    assert e._has_focus is True

    e._on_focus_out(None)
    assert e._has_focus is False


def test_moving_through_an_empty_history_does_nothing(root):
    e = SearchEntry(root, placeholder="Search…")

    e._move_history_selection(1)
    e.close_history()


def test_history_selection_without_a_command_still_fills_the_entry(root):
    e = SearchEntry(root, placeholder="Search…", history=["a"])
    e.open_history()
    e._history_listbox.selection_set(0)

    e._on_history_select(None)

    assert e.get() == "a"
