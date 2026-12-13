"""Tests for the theme manager."""

from youmudow.ui.styles.theme import ThemeManager, get_theme_manager


def test_the_current_theme_is_returned():
    manager = ThemeManager("dark")

    assert manager.current.name == "dark"


def test_switching_to_a_known_theme_notifies_every_listener():
    manager = ThemeManager()
    seen = []
    manager.on_change(seen.append)

    manager.set_theme("dark")

    assert manager.current.name == "dark"
    assert seen == [manager.current]


def test_an_unknown_theme_keeps_the_current_one():
    manager = ThemeManager()

    manager.set_theme("banana")  # type: ignore[arg-type]

    assert manager.current.name == "light"


def test_high_contrast_is_idempotent_and_brightens_the_palette():
    manager = ThemeManager()

    manager.set_high_contrast(True)
    manager.set_high_contrast(True)

    assert manager.high_contrast is True
    assert manager.colors.TEXT == manager.HIGH_CONTRAST_TEXT["light"]
    assert manager.colors.DISABLED == manager.current.colors.TEXT_SECONDARY


def test_the_shared_manager_is_a_singleton():
    assert get_theme_manager() is get_theme_manager()
