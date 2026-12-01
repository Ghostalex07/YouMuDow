"""Tests for the text-size and high-contrast settings."""

from youmudow.ui.styles import constants as constants_module
from youmudow.ui.styles import theme as theme_module


def test_font_scale_enlarges_without_mutating_the_identity():
    original = dict(constants_module.FONT)
    try:
        constants_module.apply_font_scale("large")
        assert constants_module.FONT["body"][1] > original["body"][1]
        constants_module.apply_font_scale("normal")
        assert constants_module.FONT["body"] == original["body"]
    finally:
        constants_module.FONT.update(original)


def test_unknown_scale_falls_back_to_normal():
    constants_module.apply_font_scale("gigantic")
    assert constants_module.FONT["body"][1] == 11


def test_high_contrast_brightens_the_secondary_text():
    manager = theme_module.get_theme_manager()
    manager.set_theme("dark")
    normal = manager.colors.TEXT_SECONDARY
    manager.set_high_contrast(True)
    try:
        assert manager.colors.TEXT_SECONDARY != normal
        assert manager.colors.TEXT == "#FFFFFF"
    finally:
        manager.set_high_contrast(False)
    assert manager.colors.TEXT_SECONDARY == normal
