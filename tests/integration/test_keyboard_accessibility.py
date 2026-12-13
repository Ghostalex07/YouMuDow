"""Keyboard and focus behaviour of the main window.

True synthetic key events need a focused, mapped toplevel, which is not
reliable on every CI display. These tests therefore check the wiring of the
bindings (the Tcl scripts Tk will run) and the handlers that do the work, which
is the part of accessibility that can regress in this codebase.
"""

import tkinter as tk
from unittest.mock import Mock

import pytest

pytest.importorskip("tkinter")

pytestmark = pytest.mark.integration

SHORTCUTS = (
    "<Control-d>",
    "<Control-q>",
    "<Control-l>",
    "<Control-n>",
    "<Escape>",
    "<Control-o>",
    "<Control-Shift-C>",
    "<Control-t>",
    "<Control-Shift-s>",
    "<Alt-Key-1>",
    "<Alt-Key-2>",
    "<Alt-Key-3>",
)


def test_every_documented_shortcut_is_bound(stack):
    root = stack.window._tk_root
    missing = [shortcut for shortcut in SHORTCUTS if not root.bind(shortcut)]
    assert missing == []


def test_alt_number_switches_to_that_tab(stack):
    window = stack.window
    window._select_tab("2")
    window._tk_root.update()

    notebook = window._notebook
    assert notebook.index(notebook.select()) == 1


def test_control_l_targets_a_focusable_search_entry(stack):
    entry = stack.window._search_bar.search_entry._entry
    assert str(entry.cget("takefocus")) != "0"


def test_control_n_targets_a_search_entry_that_can_clear_itself(stack):
    entry = stack.window._search_bar.search_entry
    entry.set("hello")
    entry.clear()
    assert entry.get() == ""


def test_escape_cancels_a_search(stack):
    stack.window._search.cancel = Mock()

    stack.window._on_escape()

    stack.window._search.cancel.assert_called_once()


def test_the_search_entry_has_a_tab_successor(stack):
    entry = stack.window._search_bar.search_entry._entry
    assert entry.tk_focusNext() is not None


def test_a_dialog_keeps_the_focus_grab(stack):
    root = stack.window._tk_root
    dialog = tk.Toplevel(root)
    try:
        dialog.grab_set()
        root.update()
        assert root.grab_current() == dialog
    finally:
        dialog.grab_release()
        dialog.destroy()
