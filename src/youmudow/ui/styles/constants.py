"""UI constants, color resolution, and shared helpers."""

import platform
import tkinter as tk

from youmudow.ui.styles.theme import get_theme_manager
from youmudow.ui.typed import FontSpec, configure_widget

_SYSTEM = platform.system()

if _SYSTEM == "Windows":
    _SANS = "Segoe UI"
    _MONO = "Cascadia Code"
elif _SYSTEM == "Darwin":
    _SANS = "SF Pro Text"
    _MONO = "Menlo"
else:
    _SANS = "Ubuntu"
    _MONO = "Ubuntu Mono"

SPACING = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
    "2xl": 32,
}

_BASE_FONT: dict[str, FontSpec] = {
    "display": (_SANS, 18, "bold"),
    "h1": (_SANS, 15, "bold"),
    "h2": (_SANS, 13, "bold"),
    "h3": (_SANS, 12, "bold"),
    "body": (_SANS, 11),
    "small": (_SANS, 10),
    "label": (_SANS, 10, "bold"),
    "mono": (_MONO, 10),
}

FONT: dict[str, FontSpec] = dict(_BASE_FONT)
FONT_SCALES = {"normal": 1.0, "large": 1.15, "huge": 1.3}


def apply_font_scale(name: str) -> None:
    """Rescale every font in place, so imported references keep working."""
    factor = FONT_SCALES.get(name, 1.0)
    FONT.clear()
    for key, spec in _BASE_FONT.items():
        size = max(8, round(spec[1] * factor))
        FONT[key] = (spec[0], size, spec[2]) if len(spec) == 3 else (spec[0], size)


_COLOR_MAP = {
    "bg": "BACKGROUND",
    "surface": "SURFACE",
    "primary": "PRIMARY",
    "secondary": "SECONDARY",
    "accent": "ACCENT",
    "text": "TEXT",
    "text_secondary": "TEXT_SECONDARY",
    "border": "BORDER",
    "success": "SUCCESS",
    "warning": "WARNING",
    "error": "ERROR",
    "info": "DOWNLOADING",
    "hover": "HOVER",
    "selection": "SELECTION",
    "input_bg": "SURFACE",
}


def _c(key: str) -> str:
    colors = get_theme_manager().colors
    return getattr(colors, _COLOR_MAP.get(key, key.upper()), "#000000")


def add_hover_effect(
    widget: tk.Widget,
    enter_key: str,
    leave_key: str,
    enter_fg: str | None = None,
    leave_fg: str | None = None,
) -> None:
    def on_enter(e: tk.Event) -> None:
        configure_widget(widget, bg=_c(enter_key))
        if enter_fg:
            configure_widget(widget, fg=enter_fg)

    def on_leave(e: tk.Event) -> None:
        configure_widget(widget, bg=_c(leave_key))
        if leave_fg:
            configure_widget(widget, fg=leave_fg)

    widget.bind("<Enter>", on_enter)
    widget.bind("<Leave>", on_leave)
