"""Guards for the frozen build: a missing import only shows up at packaging time."""

import importlib
import pkgutil
from pathlib import Path

import youmudow

SPEC = Path(__file__).resolve().parents[2] / "YouMuDow.spec"


def test_every_package_module_imports_cleanly():
    failures = []
    for module in pkgutil.walk_packages(youmudow.__path__, prefix="youmudow."):
        try:
            importlib.import_module(module.name)
        except Exception as error:  # noqa: BLE001 - report every module that breaks
            failures.append(f"{module.name}: {error}")
    assert not failures, failures


def test_spec_declares_the_optional_runtime_dependencies():
    text = SPEC.read_text(encoding="utf-8")
    for needle in ("pystray", "tkinterdnd2", "PIL.ImageTk"):
        assert needle in text, needle
