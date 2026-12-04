"""A backend moves the real desktop, so building one is an explicit opt-in."""

import pytest

from pronis_hands.wayland import WaylandBackend
from pronis_hands.x11 import BackendError, X11Backend


@pytest.mark.parametrize("build", [WaylandBackend, X11Backend])
def test_construction_without_the_opt_in_raises(build, monkeypatch):
    monkeypatch.delenv("HAI_HANDS_LIVE", raising=False)
    with pytest.raises(BackendError, match="HAI_HANDS_LIVE"):
        build()


@pytest.mark.parametrize("build", [WaylandBackend, X11Backend])
def test_only_one_opts_in(build, monkeypatch):
    monkeypatch.setenv("HAI_HANDS_LIVE", "true")
    with pytest.raises(BackendError, match="HAI_HANDS_LIVE"):
        build()
