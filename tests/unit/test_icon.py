"""Tests for the generated application icon."""

import zlib
from unittest.mock import Mock

from youmudow.ui import icon


def test_a_png_that_cannot_be_built_yields_no_payload(monkeypatch):
    monkeypatch.setattr(icon, "_create_png_bytes", Mock(side_effect=zlib.error("boom")))

    assert icon._build_icon_data() == ""


def test_a_missing_payload_yields_no_image(monkeypatch):
    monkeypatch.setattr(icon, "ICON_BASE64", "")

    assert icon.get_icon_image() is None


def test_a_payload_that_cannot_be_decoded_yields_no_image(monkeypatch):
    monkeypatch.setattr(icon, "ICON_BASE64", "not base64")
    monkeypatch.setattr(icon.base64, "b64decode", Mock(side_effect=ValueError("bad")))

    assert icon.get_icon_image() is None


def test_the_shipped_payload_is_a_png():
    import base64

    assert base64.b64decode(icon.ICON_BASE64).startswith(b"\x89PNG")
