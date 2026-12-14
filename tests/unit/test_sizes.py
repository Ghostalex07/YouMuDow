"""Tests for the byte-size formatter."""

from youmudow.domain.sizes import format_size


def test_zero_and_negative_render_empty():
    assert format_size(0) == ""
    assert format_size(-5) == ""


def test_each_unit_and_the_terabyte_overflow():
    assert format_size(512) == "512.0 B"
    assert format_size(1024) == "1.0 KB"
    assert format_size(1024**2) == "1.0 MB"
    assert format_size(1024**3) == "1.0 GB"
    assert format_size(1024**4) == "1.0 TB"
