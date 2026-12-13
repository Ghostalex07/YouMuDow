"""The package version falls back to ``dev`` outside an installed build."""

import importlib
from importlib.metadata import PackageNotFoundError

import youmudow


def test_a_missing_distribution_falls_back_to_dev(monkeypatch):
    def missing(_name: str) -> str:
        raise PackageNotFoundError("youmudow")

    monkeypatch.setattr("importlib.metadata.version", missing)
    reloaded = importlib.reload(youmudow)
    try:
        assert reloaded.__version__ == "dev"
    finally:
        monkeypatch.undo()
        importlib.reload(youmudow)
