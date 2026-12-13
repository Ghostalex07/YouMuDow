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
