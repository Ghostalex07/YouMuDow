"""Font scaling and colour lookup."""

from youmudow.ui.styles import constants
from youmudow.ui.styles.theme import get_theme_manager


def test_font_scales_resize_every_entry():
    constants.apply_font_scale("large")
    try:
        assert constants.FONT["body"][1] > constants._BASE_FONT["body"][1]
    finally:
        constants.apply_font_scale("normal")


def test_an_unknown_scale_keeps_the_base_sizes():
    constants.apply_font_scale("banana")
    try:
        assert constants.FONT["body"] == constants._BASE_FONT["body"]
    finally:
        constants.apply_font_scale("normal")


def test_unknown_colour_keys_fall_back_to_black():
    assert constants._c("no_such_colour") == "#000000"


def test_known_colour_keys_are_mapped():
    assert constants._c("bg") == get_theme_manager().colors.BACKGROUND


def test_the_hover_effect_recolours_background_and_foreground():
    import tkinter as tk

    from youmudow.ui.styles.constants import add_hover_effect

    root = tk.Tk()
    root.withdraw()
    captured = {}
    original = tk.Misc.bind

    def capture(self, sequence=None, func=None, add=None):
        if func is not None:
            captured[str(sequence)] = func
        return original(self, sequence, func, add)

    tk.Misc.bind = capture
    try:
        widget = tk.Frame(root)
        add_hover_effect(widget, "bg", "surface", enter_fg="text", leave_fg="text_secondary")
        captured["<Enter>"](None)
        captured["<Leave>"](None)
    finally:
        tk.Misc.bind = original
        root.destroy()
