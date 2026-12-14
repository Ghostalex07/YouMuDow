import pytest


@pytest.fixture
def no_library(monkeypatch):
    """Make the CLI believe the library database cannot be opened."""
    from youmudow import bootstrap

    monkeypatch.setattr(bootstrap, "open_library_store", lambda *args, **kwargs: None)
