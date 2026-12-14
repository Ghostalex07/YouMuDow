"""Tests for the Spinner canvas component."""

import os
import tkinter as tk
from unittest.mock import Mock

import pytest

pytest.importorskip("tkinter")
if not os.environ.get("DISPLAY"):
    pytest.skip("No display server available, skipping Tk tests", allow_module_level=True)

from youmudow.ui.styles.constants import _c
from youmudow.ui.widgets.components.spinner import Spinner


@pytest.fixture
def root():
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


def test_spinner_starts_stopped(root):
    s = Spinner(root)
    assert s.is_running() is False


def test_spinner_start_stop(root):
    s = Spinner(root)
    s.start()
    assert s.is_running() is True
    s.stop()
    assert s.is_running() is False


def test_spinner_start_is_idempotent(root):
    s = Spinner(root)
    s.start()
    s.start()
    s.stop()
    assert s.is_running() is False


def test_spinner_default_color_is_primary(root):
    s = Spinner(root)
    assert s._resolve_color() == _c("primary")


def test_spinner_explicit_color_key(root):
    s = Spinner(root, color="error")
    assert s._resolve_color() == _c("error")


def test_a_tick_after_stop_does_nothing(root):
    s = Spinner(root)
    before = s._angle

    s._tick()

    assert s._angle == before


def test_a_running_tick_advances_and_reschedules(root):
    s = Spinner(root)
    s._running = True
    before = s._angle

    s._tick()
    assert s._angle != before
    s.stop()


def test_stopping_tolerates_a_token_that_tk_rejects(root):
    import tkinter as tk

    s = Spinner(root)
    s.start()
    s.after_cancel = Mock(side_effect=tk.TclError("gone"))

    s.stop()

    assert s.is_running() is False
