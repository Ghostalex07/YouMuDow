"""The menu bar built with the optional variables omitted."""

import tkinter as tk
from unittest.mock import Mock

import pytest

pytest.importorskip("tkinter")

from youmudow.ui.menubar import _language_command, build_menubar

pytestmark = pytest.mark.integration


def test_building_the_menu_without_the_optional_vars_works():
    root = tk.Tk()
    root.withdraw()
    try:
        menubar = tk.Menu(root)
        build_menubar(menubar, Mock(), tk.BooleanVar(master=root))
        assert menubar.index("end") is not None
    finally:
        root.destroy()


def test_the_language_command_applies_the_code():
    callbacks = Mock()
    _language_command(callbacks, "es")()
    callbacks.set_language.assert_called_once_with("es")
