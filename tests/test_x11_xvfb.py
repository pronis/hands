"""End to end on a real X server — an Xvfb of our own, never the real display.

Spawn a known client, drive it through the MCP server, assert the effect landed;
then block that client's class and assert the same call sends nothing.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import struct
import subprocess
import time

import pytest

from pronis_hands import a11y
from pronis_hands.server import HandsServer
from pronis_hands.x11 import X11Backend

WIDTH, HEIGHT = 1024, 768
PAD_CLASS = "HaiHandsPad"  # not a blocked class; the same window starts out as XTerm


def _display_env(display: str) -> dict[str, str]:
    env = dict(os.environ)
    env["DISPLAY"] = display
    return env


def _display_is_up(display: str) -> bool:
    return (
        subprocess.run(
            ["xdotool", "getdisplaygeometry"],
            env=_display_env(display),
            capture_output=True,
        ).returncode
        == 0
    )


@pytest.fixture(scope="module")
def display():
    """A private Xvfb; skipped, never fallen back to the real display."""
    for tool in ("Xvfb", "xdotool", "xprop", "xwininfo"):
        if shutil.which(tool) is None:
            pytest.skip(f"{tool} is not installed")
    for number in range(90, 93):
        if pathlib.Path(f"/tmp/.X{number}-lock").exists():
            continue
        name = f":{number}"
        server = subprocess.Popen(
            ["Xvfb", name, "-screen", "0", f"{WIDTH}x{HEIGHT}x24"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 10
        while time.time() < deadline and server.poll() is None:
            if _display_is_up(name):
                yield name
                server.terminate()
                server.wait(timeout=10)
                return
            time.sleep(0.2)
        server.kill()
    pytest.skip("could not start an Xvfb")


@pytest.fixture
def backend(display):
    return X11Backend(display=display)


def _no_accessibility() -> list[a11y.AccessibleNode]:
    """This module drives raw X11 only; AT-SPI here would read stray focus
    state left over by whichever test ran before it (see test_a11y_xvfb.py),
    not this test's own window."""
    raise a11y.A11yUnavailable("accessibility not exercised by the X11 backend tests")


@pytest.fixture
def server(backend):
    return HandsServer(backend, accessible_tree=_no_accessibility)


@pytest.fixture
def pad(display, tmp_path):
    """An xterm whose keystrokes land in a file, relabelled to an allowed class.

    A terminal is the one stock X client that writes what it is typed; the class
    it is *labelled* with is what the blocklist reads, so the test relabels the
    window rather than trusting the binary's name.
    """
    if shutil.which("xterm") is None:
        pytest.skip("xterm is not installed")
    typed = tmp_path / "typed.txt"
    proc = subprocess.Popen(
        ["xterm", "-e", "sh", "-c", f"cat > {typed}"],
        env=_display_env(display),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    window = None
    deadline = time.time() + 20
    while time.time() < deadline and proc.poll() is None:
        found = subprocess.run(
            # --classname matches WM_CLASS's instance field, which is the
            # literal "xterm" argv[0] — no case guessing about "XTerm".
            ["xdotool", "search", "--onlyvisible", "--classname", "xterm"],
            env=_display_env(display),
            capture_output=True,
            text=True,
        )
        ids = [int(i) for i in found.stdout.split() if i.strip().isdigit()]
        if ids:
            window = ids[-1]
            break
        time.sleep(0.2)
    if window is None:
        proc.kill()
        pytest.skip("xterm never mapped a window on the Xvfb")
    try:
        yield window, typed
    finally:
        proc.kill()
        proc.wait(timeout=10)


def _relabel(display: str, window: int, wm_class: str) -> None:
    subprocess.run(
        ["xdotool", "set_window", "--class", wm_class, "--classname", wm_class.lower()]
        + [str(window)],
        env=_display_env(display),
        check=True,
        capture_output=True,
    )


def _wait_for(path: pathlib.Path, text: str, seconds: float = 15.0) -> str:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if path.exists() and text in path.read_text(errors="replace"):
            return path.read_text(errors="replace")
        time.sleep(0.2)
    return path.read_text(errors="replace") if path.exists() else ""


def test_pointer_move_moves_the_real_pointer(server, backend):
    assert server.call_tool("pointer_move", {"x": 321, "y": 234})["isError"] is False
    assert backend.pointer_location() == (321, 234)


def test_screen_capture_returns_a_png_of_the_display(server, backend):
    if shutil.which(backend.capture_argv[0]) is None:
        pytest.skip(f"{backend.capture_argv[0]} is not installed")
    result = server.call_tool("screen_capture", {})
    assert result["isError"] is False, result
    assert result["_meta"]["taint"] == "EXTERNAL"
    import base64

    png = base64.b64decode(result["content"][0]["data"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", png[16:24])
    assert (width, height) == (WIDTH, HEIGHT)


def test_a_blocked_class_gets_nothing_and_an_allowed_one_gets_the_keys(server, display, pad):
    window, typed = pad

    # As spawned it is class XTerm: the server refuses before any event is sent.
    refusal = server.call_tool("key_type", {"text": "blocked\n", "window": window})
    assert refusal["isError"] is True
    assert "terminal" in refusal["content"][0]["text"]
    time.sleep(1.0)
    assert not typed.exists() or typed.read_text() == ""

    # Same window, allowed class: the keystrokes reach it for real.
    _relabel(display, window, PAD_CLASS)
    typing = server.call_tool("key_type", {"text": "hai hands\n", "window": window})
    assert typing["isError"] is False, typing
    assert "hai hands" in _wait_for(typed, "hai hands")


def test_window_list_reports_the_class_and_the_refusal(server, pad):
    window, _ = pad
    text = server.call_tool("window_list", {})["content"][0]["text"]
    assert str(window) in text
    assert "input=refused" in text
