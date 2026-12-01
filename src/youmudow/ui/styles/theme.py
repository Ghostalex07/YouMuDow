"""Theme management for YouMuDow."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import ClassVar, Literal

from youmudow.ui.styles.colors import DARK_COLORS, LIGHT_COLORS, Colors

ThemeName = Literal["light", "dark"]


@dataclass
class Theme:
    """Theme definition."""

    name: ThemeName
    colors: Colors


class ThemeManager:
    """Manages application themes."""

    _themes: ClassVar[dict[str, Theme]] = {
        "light": Theme(name="light", colors=LIGHT_COLORS),
        "dark": Theme(name="dark", colors=DARK_COLORS),
    }

    HIGH_CONTRAST_TEXT: ClassVar[dict[str, str]] = {"dark": "#FFFFFF", "light": "#0A0A0C"}

    def __init__(self, theme_name: ThemeName = "light") -> None:
        self._current_theme = self._themes[theme_name]
        self._high_contrast = False
        self._change_callbacks: list[Callable[[Theme], None]] = []

    @property
    def current(self) -> Theme:
        return self._current_theme

    @property
    def colors(self) -> Colors:
        colors = self._current_theme.colors
        if not self._high_contrast:
            return colors
        text = self.HIGH_CONTRAST_TEXT.get(self._current_theme.name, "#FFFFFF")
        return replace(
            colors,
            TEXT=text,
            TEXT_SECONDARY=text,
            BORDER=text,
            DISABLED=colors.TEXT_SECONDARY,
        )

    @property
    def high_contrast(self) -> bool:
        return self._high_contrast

    def set_high_contrast(self, enabled: bool) -> None:
        if enabled == self._high_contrast:
            return
        self._high_contrast = enabled
        self._notify_change()

    def set_theme(self, theme_name: ThemeName) -> None:
        if theme_name in self._themes:
            self._current_theme = self._themes[theme_name]
        self._notify_change()

    def on_change(self, callback: Callable[[Theme], None]) -> None:
        self._change_callbacks.append(callback)

    def _notify_change(self) -> None:
        for callback in self._change_callbacks:
            callback(self._current_theme)


_default_theme_manager: ThemeManager | None = None


def get_theme_manager() -> ThemeManager:
    global _default_theme_manager
    if _default_theme_manager is None:
        _default_theme_manager = ThemeManager()
    return _default_theme_manager
