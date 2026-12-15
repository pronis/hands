"""The two variables this package reads are `PRONIS_X`; the old `HAI_X` opens nothing (F7b)."""

import pytest

from hands.__main__ import session_backend
from hands.x11 import BackendError, require_live


def test_the_backend_reads_the_new_name_only():
    assert session_backend({"PRONIS_HANDS_BACKEND": "wayland"}) == "wayland"
    both = {"PRONIS_HANDS_BACKEND": "wayland", "HAI_HANDS_BACKEND": "x11"}
    assert session_backend(both) == "wayland"
    assert session_backend({"HAI_HANDS_BACKEND": "wayland"}) == "x11"
    with pytest.raises(ValueError, match="mir"):
        session_backend({"PRONIS_HANDS_BACKEND": "mir"})


def test_the_live_gate_reads_the_new_name(monkeypatch):
    monkeypatch.delenv("PRONIS_HANDS_LIVE")
    monkeypatch.setenv("HAI_HANDS_LIVE", "1")
    with pytest.raises(BackendError):
        require_live()
    monkeypatch.setenv("PRONIS_HANDS_LIVE", "1")
    require_live()
    monkeypatch.setenv("PRONIS_HANDS_LIVE", "true")
    with pytest.raises(BackendError):
        require_live()
