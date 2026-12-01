from youmudow.ui.styles.constants import apply_font_scale


def test_contrast_toggle_persists_and_applies(stack):
    stack.window._on_toggle_contrast()
    assert stack.config.get("high_contrast") is True
    assert stack.window._theme_manager.high_contrast is True

    stack.window._on_toggle_contrast()
    assert stack.config.get("high_contrast") is False
    assert stack.window._theme_manager.high_contrast is False


def test_text_size_cycles_through_the_three_steps(stack):
    try:
        stack.window._on_toggle_font_scale()
        assert stack.config.get("font_scale") == "large"
        stack.window._on_toggle_font_scale()
        assert stack.config.get("font_scale") == "huge"
        stack.window._on_toggle_font_scale()
        assert stack.config.get("font_scale") == "normal"
    finally:
        apply_font_scale("normal")
