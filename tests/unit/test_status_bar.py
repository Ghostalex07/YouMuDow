"""Unit tests for the status bar's progress drawing."""

import os
import tkinter as tk

import pytest

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY"):
    pytest.skip("No display server available", allow_module_level=True)

from youmudow.ui.widgets.status_bar import StatusBar


@pytest.fixture
def status_bar():
    root = tk.Tk()
    root.withdraw()
    bar = StatusBar(root, None)  # type: ignore[arg-type]
    yield bar
    root.destroy()


def test_a_destroyed_bar_ignores_progress_updates(status_bar):
    def boom():
        raise tk.TclError("gone")

    status_bar._progress_bar.winfo_width = boom  # type: ignore[method-assign]

    status_bar.update_progress_bar()


def test_a_destroyed_bar_ignores_colour_changes(status_bar):
    def boom(*_args, **_kwargs):
        raise tk.TclError("gone")

    status_bar._progress_bar.itemconfig = boom  # type: ignore[method-assign]

    status_bar.set_progress_color("#ff0000")


def test_the_progress_is_drawn_from_the_variable(status_bar):
    status_bar.progress_var.set(50.0)

    status_bar.update_progress_bar()

    coords = status_bar._progress_bar.coords(status_bar._progress_rect)
    assert coords[2] > 0


def test_the_status_text_round_trips(status_bar):
    status_bar.set_status("hello")

    assert status_bar.status == "hello"
