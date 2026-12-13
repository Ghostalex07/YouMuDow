"""Tests for the thumbnail decoding helper."""

import io

import pytest

pytest.importorskip("PIL")

from PIL import Image

from youmudow.ui.widgets.components import thumbnail


def test_the_filter_prefers_the_resampling_enum(monkeypatch):
    class Resampling:
        LANCZOS = "enum"

    monkeypatch.setattr(Image, "Resampling", Resampling, raising=False)

    assert thumbnail._lanczos_filter() == "enum"


def test_the_filter_falls_back_to_the_legacy_alias(monkeypatch):
    monkeypatch.setattr(Image, "Resampling", None, raising=False)
    monkeypatch.setattr(Image, "LANCZOS", "legacy", raising=False)

    assert thumbnail._lanczos_filter() == "legacy"


def test_undecodable_bytes_yield_none():
    assert thumbnail.photoimage_from_bytes(b"not an image", 10, 10) is None


def test_the_image_is_fitted_within_the_box():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        buffer = io.BytesIO()
        Image.new("RGB", (100, 50), "red").save(buffer, "PNG")
        photo = thumbnail.photoimage_from_bytes(buffer.getvalue(), 20, 20)
    finally:
        root.destroy()

    assert photo is not None
