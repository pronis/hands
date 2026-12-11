import pytest


@pytest.fixture(autouse=True)
def _live_opt_in(monkeypatch):
    # Backends refuse to be built without it; every test here hands them fakes or stubs.
    monkeypatch.setenv("PRONIS_HANDS_LIVE", "1")
