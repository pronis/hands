"""The X11 hand: xdotool for keys and buttons, core X for the pointer, ImageMagick
for the screen.

The Wayland path is `wayland.py` — see `docs/wayland.md`. Nothing
here touches a display it was not given: the display name is passed in, and the
tests pass an Xvfb.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

from Xlib import display as xlib_display
from Xlib import error as xlib_error

_CLASS_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
# A keystroke spec is xdotool's own vocabulary ("ctrl+s", "Return"); anything
# outside it would be a way to smuggle arguments into the command line.
_KEYSPEC_RE = re.compile(r"^[A-Za-z0-9_+]+$")


class BackendError(RuntimeError):
    """The display refused the operation, or the tool is not installed."""


def require_live() -> None:
    """Refuse to build a backend unless the process was started as the server.

    A backend moves the owner's real pointer and keyboard; an import, a probe or
    a stray test must not be able to construct one. Read per call, not at import.
    """
    if os.environ.get("PRONIS_HANDS_LIVE", os.environ.get("HAI_HANDS_LIVE")) != "1":
        raise BackendError("refusing to drive the desktop: PRONIS_HANDS_LIVE=1 is not set")


@dataclass(frozen=True)
class Window:
    """A window as the hand sees it: an id, its classes, its title."""

    id: int
    wm_class: tuple[str, ...] = ()
    title: str = ""


@dataclass
class X11Backend:
    """Drives one X display through xdotool.

    `display` is the display name (``:0``, ``127.0.0.1:77``); ``None`` takes it
    from the environment.
    """

    display: str | None = None
    timeout: float = 10.0
    type_delay_ms: int = 12
    capture_argv: tuple[str, ...] = field(default=("import", "-window", "root", "png:-"))

    def __post_init__(self) -> None:
        require_live()

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        if self.display is not None:
            env["DISPLAY"] = self.display
        return env

    def _run(self, argv: list[str], *, binary: bool = False) -> bytes | str:
        if shutil.which(argv[0]) is None:
            raise BackendError(f"{argv[0]} is not installed")
        try:
            proc = subprocess.run(  # noqa: S603 - argv is built here, never from a string
                argv,
                env=self._env(),
                capture_output=True,
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise BackendError(f"{argv[0]} timed out after {self.timeout}s") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise BackendError(f"{' '.join(argv)} failed: {err or proc.returncode}")
        return proc.stdout if binary else proc.stdout.decode("utf-8", "replace")

    # -- reading the display -------------------------------------------------

    def active_window(self) -> int:
        """The window that has the keyboard.

        ``getactivewindow`` needs an EWMH window manager; ``getwindowfocus`` is
        the plain-X fallback, which is also what a bare Xvfb can answer.
        """
        for cmd in ("getactivewindow", "getwindowfocus"):
            try:
                out = self._run(["xdotool", cmd])
            except BackendError:
                continue
            text = out.strip().splitlines()
            if text and text[0].strip().isdigit():
                return int(text[0].strip())
        raise BackendError("no active window on this display")

    def window_class(self, window_id: int) -> tuple[str, ...]:
        """WM_CLASS as (instance, class); empty when the window has none."""
        try:
            out = self._run(["xprop", "-id", str(window_id), "WM_CLASS"])
        except BackendError:
            return ()
        if "not found" in out or "no such" in out.lower():
            return ()
        return tuple(m.group(1) for m in _CLASS_RE.finditer(out))

    def window_title(self, window_id: int) -> str:
        try:
            return self._run(["xdotool", "getwindowname", str(window_id)]).strip()
        except BackendError:
            return ""

    def window(self, window_id: int) -> Window:
        return Window(window_id, self.window_class(window_id), self.window_title(window_id))

    def list_windows(self) -> list[Window]:
        try:
            out = self._run(["xdotool", "search", "--onlyvisible", "--class", "."])
        except BackendError:
            return []
        ids = [int(line) for line in out.split() if line.strip().isdigit()]
        return [self.window(i) for i in ids]

    def window_under_pointer(self) -> int | None:
        """The toplevel under the pointer — the window a click would land in.

        The pointer usually sits over a child window, which carries no WM_CLASS,
        so walk up until one does. No class anywhere up the tree returns
        ``None``, and the caller refuses: an unidentified window is the case the
        blocklist exists for.
        """
        out = self._run(["xdotool", "getmouselocation", "--shell"])
        pos = dict(
            line.split("=", 1) for line in out.splitlines() if "=" in line  # type: ignore[misc]
        )
        window = int(pos.get("WINDOW", 0))
        for _ in range(16):
            if not window:
                return None
            if self.window_class(window):
                return window
            window = self._parent(window)
        return None

    def _parent(self, window_id: int) -> int:
        try:
            out = self._run(["xwininfo", "-id", str(window_id), "-children"])
        except BackendError:
            return 0
        match = re.search(r"Parent window id:\s*(0x[0-9a-fA-F]+|\d+)", out)
        if match is None:
            return 0
        text = match.group(1)
        return int(text, 16) if text.startswith("0x") else int(text)

    def screenshot(self) -> bytes:
        """The root window as PNG bytes."""
        png = self._run(list(self.capture_argv), binary=True)
        assert isinstance(png, bytes)
        if not png.startswith(b"\x89PNG"):
            raise BackendError(f"{self.capture_argv[0]} did not return a PNG")
        return png

    # -- driving the display -------------------------------------------------

    def focus(self, window_id: int) -> None:
        self._run(["xdotool", "windowfocus", "--sync", str(window_id)])

    def _xconn(self):
        """The X connection for the pointer, opened once and kept open.

        Closing it after each warp undoes the warp under Xvfb: measured
        2026-09-04, `close()` right after a synced warp puts the pointer back at
        the screen centre, whatever is done before it. A real X server keeps the
        warp regardless of client lifetime, so that re-centring is an Xvfb
        artefact — but one long-lived connection is the right shape on a real
        desktop too, where a round of connect/disconnect per pointer move is
        pure cost.
        """
        conn = getattr(self, "_xdisplay", None)
        if conn is None:
            try:
                conn = xlib_display.Display(self.display)
            except (xlib_error.DisplayError, OSError, ValueError) as exc:
                raise BackendError(
                    f"cannot open display {self.display or '$DISPLAY'}: {exc}"
                ) from exc
            self._xdisplay = conn
        return conn

    def move_pointer(self, x: int, y: int) -> None:
        """Put the pointer at (x, y) with the core X `XWarpPointer` request.

        `xdotool mousemove` does this on a real X11 desktop, but it warps through
        XTEST fake motion, which Xvfb ignores: measured 2026-09-04, every
        mousemove form left the pointer at the centre of a headless 1024x768
        screen, while XWarpPointer moved it to the exact coordinates. XWarpPointer
        teleports the cursor without emitting XTEST motion events — enough for
        pointer_move and for aiming a click, which is all of Spec 3b. Buttons and
        keys stay on xdotool: XTEST *does* deliver those under Xvfb.
        """
        conn = self._xconn()
        try:
            conn.screen().root.warp_pointer(x, y)
            conn.sync()
        except xlib_error.XError as exc:  # pragma: no cover - a broken X connection
            raise BackendError(f"warp_pointer to ({x}, {y}) failed: {exc}") from exc

    def pointer_location(self) -> tuple[int, int]:
        out = self._run(["xdotool", "getmouselocation", "--shell"])
        pos = dict(
            line.split("=", 1) for line in out.splitlines() if "=" in line  # type: ignore[misc]
        )
        return int(pos["X"]), int(pos["Y"])

    def click(self, button: int, x: int | None = None, y: int | None = None) -> None:
        if button not in (1, 2, 3, 4, 5):
            raise BackendError(f"button {button} is not 1-5")
        if x is not None and y is not None:
            self.move_pointer(x, y)
        self._run(["xdotool", "click", "--clearmodifiers", str(button)])

    def type_text(self, text: str) -> None:
        self._run(
            ["xdotool", "type", "--clearmodifiers", "--delay", str(self.type_delay_ms), "--", text]
        )

    def press_keys(self, keys: str) -> None:
        strokes = keys.split()
        if not strokes:
            raise BackendError("no keys given")
        for stroke in strokes:
            if not _KEYSPEC_RE.match(stroke):
                raise BackendError(f"{stroke!r} is not a keystroke like 'ctrl+s' or 'Return'")
        self._run(["xdotool", "key", "--clearmodifiers", *strokes])
