"""What the backend actually puts on the command line, and how it reads answers back.

The Xvfb suite proves the effect on a real display; this one pins the argv and the
parsing without one, so a wrong flag fails here rather than on someone's desktop.
"""

from __future__ import annotations

import json
import os
import pathlib

import pytest
from Xlib import error as xlib_error

from pronis_hands.x11 import BackendError, X11Backend, xlib_display


class FakeXConnection:
    """Enough of a python-xlib Display to record what the warp asked for."""

    def __init__(self, name):
        self.name = name
        self.log: list[tuple] = []

    def screen(self):
        return self

    @property
    def root(self):
        return self

    def warp_pointer(self, x, y):
        self.log.append(("warp_pointer", x, y))

    def sync(self):
        self.log.append(("sync",))

    def close(self):
        self.log.append(("close",))

STUB = '''#!/usr/bin/env python3
"""Stands in for xdotool/xprop/xwininfo: logs its argv, answers from a table."""
import json, os, pathlib, sys

argv = [pathlib.Path(sys.argv[0]).name, *sys.argv[1:]]
pathlib.Path(os.environ["HANDS_STUB_LOG"]).open("a").write(json.dumps(argv) + "\\n")
line = " ".join(argv)
for match, rc, out in json.loads(os.environ["HANDS_STUB"]):
    if match in line:
        sys.stdout.write(out)
        sys.exit(rc)
sys.stderr.write(f"stub has no answer for {line}\\n")
sys.exit(1)
'''


@pytest.fixture
def stubs(tmp_path, monkeypatch):
    """Installs stub X tools on PATH; the test declares what they answer."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "argv.log"
    monkeypatch.setenv("PATH", str(bindir), prepend=os.pathsep)
    monkeypatch.setenv("HANDS_STUB_LOG", str(log))
    monkeypatch.setenv("HANDS_STUB", "[]")

    def install(*answers: tuple[str, int, str]) -> pathlib.Path:
        for tool in ("xdotool", "xprop", "xwininfo", "import"):
            path = bindir / tool
            path.write_text(STUB)
            path.chmod(0o755)
        monkeypatch.setenv("HANDS_STUB", json.dumps([list(a) for a in answers]))
        return log

    install.log = log  # type: ignore[attr-defined]
    return install


def argv_lines(log: pathlib.Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_window_class_reads_both_wm_class_fields(stubs):
    stubs(("xprop -id 42 WM_CLASS", 0, 'WM_CLASS(STRING) = "xterm", "XTerm"\n'))
    assert X11Backend(display=":99").window_class(42) == ("xterm", "XTerm")


def test_window_without_wm_class_reads_as_no_class(stubs):
    stubs(("xprop", 0, "WM_CLASS:  not found.\n"))
    assert X11Backend(display=":99").window_class(7) == ()


def test_window_class_survives_xprop_failing(stubs):
    stubs(("nothing matches", 0, ""))
    assert X11Backend(display=":99").window_class(7) == ()


def test_active_window_falls_back_to_plain_x_focus(stubs):
    log = stubs(
        ("getactivewindow", 1, ""),
        ("getwindowfocus", 0, "12345\n"),
    )
    assert X11Backend(display=":99").active_window() == 12345
    assert ["xdotool", "getactivewindow"] in argv_lines(log)


def test_no_active_window_is_an_error_not_a_guess(stubs):
    stubs(("nothing matches", 0, ""))
    with pytest.raises(BackendError):
        X11Backend(display=":99").active_window()


def test_pointer_location_parses_the_shell_form(stubs):
    stubs(("getmouselocation", 0, "X=13\nY=27\nSCREEN=0\nWINDOW=88\n"))
    assert X11Backend(display=":99").pointer_location() == (13, 27)


def test_window_under_pointer_walks_up_to_the_window_with_a_class(stubs):
    stubs(
        ("getmouselocation", 0, "X=1\nY=2\nSCREEN=0\nWINDOW=300\n"),
        ("xprop -id 300", 0, "WM_CLASS:  not found.\n"),
        ("xwininfo -id 300", 0, "   Parent window id: 0x64 (has no name)\n"),
        ("xprop -id 100", 0, 'WM_CLASS(STRING) = "firefox", "Firefox"\n'),
    )
    assert X11Backend(display=":99").window_under_pointer() == 100


def test_window_under_pointer_gives_up_rather_than_guessing(stubs):
    stubs(
        ("getmouselocation", 0, "X=1\nY=2\nSCREEN=0\nWINDOW=300\n"),
        ("xprop", 0, "WM_CLASS:  not found.\n"),
        ("xwininfo", 0, "   Parent window id: 0x0 (the root window)\n"),
    )
    assert X11Backend(display=":99").window_under_pointer() is None


def test_typed_text_is_passed_as_data_not_as_options(stubs):
    log = stubs(("xdotool type", 0, ""))
    X11Backend(display=":99").type_text("--window 5 rm")
    typed = argv_lines(log)[-1]
    assert typed[-2:] == ["--", "--window 5 rm"]


def test_keystrokes_outside_xdotool_syntax_are_refused(stubs):
    log = stubs(("xdotool key", 0, ""))
    backend = X11Backend(display=":99")
    for bad in ("ctrl+s; rm -rf ~", "--window", "$(id)"):
        with pytest.raises(BackendError):
            backend.press_keys(bad)
    assert not log.exists()
    backend.press_keys("ctrl+s Return")
    assert argv_lines(log)[-1] == ["xdotool", "key", "--clearmodifiers", "ctrl+s", "Return"]


def test_pointer_move_warps_through_core_x_not_xdotool(stubs, monkeypatch):
    """Xvfb ignores xdotool's XTEST fake motion; XWarpPointer it obeys.

    The connection is opened once and never closed: closing it re-centres the
    pointer under Xvfb, and reconnecting per move is waste on a real display.
    """
    log = stubs(("xdotool", 0, ""))
    opened = []

    def fake_display(name):
        opened.append(FakeXConnection(name))
        return opened[-1]

    monkeypatch.setattr(xlib_display, "Display", fake_display)
    backend = X11Backend(display=":99")
    backend.move_pointer(4, 5)
    backend.move_pointer(6, 7)
    assert [c.name for c in opened] == [":99"]
    assert opened[0].log == [
        ("warp_pointer", 4, 5),
        ("sync",),
        ("warp_pointer", 6, 7),
        ("sync",),
    ]
    assert not log.exists(), "no X tool should be spawned to move the pointer"


def test_pointer_move_reports_a_display_it_cannot_open(monkeypatch):
    def refuse(name):
        raise xlib_error.DisplayConnectionError(name, "refused")

    monkeypatch.setattr(xlib_display, "Display", refuse)
    with pytest.raises(BackendError, match="cannot open display"):
        X11Backend(display=":99").move_pointer(4, 5)


def test_click_at_a_point_warps_first_then_clicks(stubs, monkeypatch):
    log = stubs(("xdotool click", 0, ""))
    conn = FakeXConnection(":99")
    monkeypatch.setattr(xlib_display, "Display", lambda name: conn)
    X11Backend(display=":99").click(1, 30, 40)
    assert conn.log[0] == ("warp_pointer", 30, 40)
    assert argv_lines(log)[-1] == ["xdotool", "click", "--clearmodifiers", "1"]


def test_click_rejects_a_button_that_is_not_a_button(stubs):
    stubs(("xdotool click", 0, ""))
    with pytest.raises(BackendError):
        X11Backend(display=":99").click(9)


def test_screenshot_rejects_output_that_is_not_a_png(stubs):
    stubs(("import", 0, "not an image"))
    with pytest.raises(BackendError):
        X11Backend(display=":99").screenshot()


def test_a_missing_tool_is_reported_not_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(BackendError, match="not installed"):
        X11Backend(display=":99").press_keys("Return")


def test_the_display_is_the_one_it_was_given(stubs):
    stubs(("xdotool getmouselocation", 0, "X=0\nY=0\nSCREEN=0\nWINDOW=1\n"))
    backend = X11Backend(display="127.0.0.1:77")
    assert backend._env()["DISPLAY"] == "127.0.0.1:77"
