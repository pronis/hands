"""Backend selection from the session, with one override."""

import pytest

from hands.__main__ import session_backend


@pytest.mark.parametrize(
    ("env", "override", "expected"),
    [
        ({"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}, None, "wayland"),  # XWayland sets both
        ({"XDG_SESSION_TYPE": "x11", "WAYLAND_DISPLAY": "wayland-0"}, None, "x11"),
        ({"WAYLAND_DISPLAY": "wayland-0"}, None, "wayland"),
        ({"DISPLAY": ":0"}, None, "x11"),
        ({}, None, "x11"),
        ({"XDG_SESSION_TYPE": "tty"}, None, "x11"),
        ({"XDG_SESSION_TYPE": "wayland", "PRONIS_HANDS_BACKEND": "x11"}, None, "x11"),
        ({"XDG_SESSION_TYPE": "x11", "PRONIS_HANDS_BACKEND": "x11"}, "wayland", "wayland"),
    ],
)
def test_backend_choice(env, override, expected):
    assert session_backend(env, override) == expected


def test_unknown_override_is_an_error():
    with pytest.raises(ValueError):
        session_backend({"PRONIS_HANDS_BACKEND": "mir"})
