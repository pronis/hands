"""The KDE Wayland hand: KWin scripting for windows, spectacle for the screen, uinput for input.

Wayland gives a client no way to see or drive another client's surface, so each
capability goes through something the session already trusts: KWin tells us what
windows exist and their app ids (the class the blocklist reads), spectacle's
background mode captures the screen without a window or a prompt, and the
kernel's uinput injects keys and pointer motion below the compositor. See
`docs/wayland.md`.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pronis_hands import kwin, uinput, xkb
from pronis_hands.x11 import _KEYSPEC_RE, BackendError, Window, require_live

_BUTTONS = {1: uinput.BTN_LEFT, 2: uinput.BTN_MIDDLE, 3: uinput.BTN_RIGHT}
_WHEEL = {4: 1, 5: -1}
_NO_CLASS = {"", "undefined", "null"}


@dataclass
class WaylandBackend:
    """Drives the running KDE Plasma Wayland session.

    The KWin, keyboard-layout and device hooks are injectable so the suite can
    run without a compositor; the defaults are the real ones. Devices are
    created on first use and live until the process exits.
    """

    timeout: float = 20.0
    type_delay_ms: int = 12
    snapshot: Callable[[], dict[str, Any]] = kwin.snapshot
    activate: Callable[[str], None] = kwin.activate
    layout: Callable[[], tuple[str, str]] = kwin.keyboard_layout
    make_keyboard: Callable[[], uinput.UInputDevice] = uinput.keyboard
    make_pointer: Callable[[], uinput.UInputDevice] = uinput.pointer
    _ids: dict[str, int] = field(default_factory=dict, repr=False)
    _keymaps: dict[tuple[str, str], xkb.Keymap] = field(default_factory=dict, repr=False)
    _keyboard: uinput.UInputDevice | None = field(default=None, repr=False)
    _pointer: uinput.UInputDevice | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        require_live()

    # -- reading the session -------------------------------------------------

    def _id(self, uuid: str) -> int:
        """KWin names windows by UUID; the tools speak integers, so hand out stable ones."""
        return self._ids.setdefault(uuid, len(self._ids) + 1)

    def _uuid(self, window_id: int) -> str:
        for uuid, wid in self._ids.items():
            if wid == window_id:
                return uuid
        raise BackendError(f"window {window_id} is unknown to this session")

    def _window(self, raw: dict[str, Any]) -> Window:
        # Both names are checked by the blocklist; either one being unresolved
        # must not hide the other, and neither resolved leaves the class empty.
        names = dict.fromkeys(
            n for n in (raw["resourceClass"], raw["desktopFile"]) if n not in _NO_CLASS
        )
        return Window(self._id(raw["id"]), tuple(names), raw["title"])

    def _windows(self) -> tuple[dict[str, Any], list[Window]]:
        snap = self.snapshot()
        return snap, [self._window(raw) for raw in snap["windows"]]

    def active_window(self) -> int:
        active = self.snapshot()["active"]
        if not active:
            raise BackendError("no active window on this session")
        return self._id(active)

    def _find(self, window_id: int) -> Window | None:
        return next((w for w in self._windows()[1] if w.id == window_id), None)

    def window_class(self, window_id: int) -> tuple[str, ...]:
        """App ids from the compositor; empty when the window is gone or unnamed."""
        win = self._find(window_id)
        return win.wm_class if win else ()

    def window_title(self, window_id: int) -> str:
        win = self._find(window_id)
        return win.title if win else ""

    def list_windows(self) -> list[Window]:
        return self._windows()[1]

    def window_under_pointer(self) -> int | None:
        """The topmost window whose frame holds the cursor; ``None`` when none does."""
        snap = self.snapshot()
        cx, cy = snap["cursor"]
        for raw in reversed(snap["windows"]):  # stacking order runs bottom to top
            if (
                raw["x"] <= cx < raw["x"] + raw["width"]
                and raw["y"] <= cy < raw["y"] + raw["height"]
            ):
                return self._window(raw).id
        return None

    def screenshot(self) -> bytes:
        """All outputs as PNG bytes, from spectacle's background mode.

        `-b -n` shows no window or notification, and `-o` keeps the image off the
        clipboard.
        """
        with tempfile.TemporaryDirectory(prefix="hai-hands-") as tmp:
            out = Path(tmp) / "shot.png"
            try:
                proc = subprocess.run(  # noqa: S603 - fixed argv
                    ["spectacle", "-b", "-n", "-f", "-o", str(out)],
                    capture_output=True,
                    timeout=self.timeout,
                )
            except FileNotFoundError as exc:
                raise BackendError("spectacle is not installed") from exc
            except subprocess.TimeoutExpired as exc:
                raise BackendError(f"spectacle timed out after {self.timeout}s") from exc
            png = out.read_bytes() if out.exists() else b""
        if not png.startswith(b"\x89PNG"):
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise BackendError(f"spectacle did not produce a PNG: {err or proc.returncode}")
        return png

    # -- driving the session -------------------------------------------------

    def focus(self, window_id: int) -> None:
        """Activate the window and confirm KWin really moved focus to it.

        KWin may decline (focus-stealing prevention), and uinput types into
        whatever holds focus, not into the window the blocklist judged — so an
        activation that did not take is an error, never a shrug.
        """
        uuid = self._uuid(window_id)
        self.activate(uuid)
        if self.snapshot()["active"] != uuid:
            raise BackendError(f"KWin did not give focus to window {window_id}")

    def _pointer_dev(self) -> uinput.UInputDevice:
        if self._pointer is None:
            self._pointer = self.make_pointer()
        return self._pointer

    def _keyboard_dev(self) -> uinput.UInputDevice:
        if self._keyboard is None:
            self._keyboard = self.make_keyboard()
        return self._keyboard

    def move_pointer(self, x: int, y: int) -> None:
        # ponytail: absolute device mapped over KWin's whole virtual screen, the
        # way a VM tablet is; unverified on a multi-monitor layout with unequal
        # scales. Upgrade: read the outputs and bind the device to one.
        # Callers read x and y off a screenshot, which is in device pixels; KWin's
        # screen size is logical, so bring it to the screenshot's space first.
        snap = self.snapshot()
        width, height = (round(side * snap.get("scale", 1)) for side in snap["screen"])
        x, y = min(max(x, 0), width - 1), min(max(y, 0), height - 1)
        scale = uinput.ABS_MAX + 1
        self._pointer_dev().emit(
            (uinput.EV_ABS, uinput.ABS_X, int((x + 0.5) * scale / width)),
            (uinput.EV_ABS, uinput.ABS_Y, int((y + 0.5) * scale / height)),
        )

    def click(self, button: int, x: int | None = None, y: int | None = None) -> None:
        if button not in (1, 2, 3, 4, 5):
            raise BackendError(f"button {button} is not 1-5")
        if x is not None and y is not None:
            self.move_pointer(x, y)
        dev = self._pointer_dev()
        if button in _WHEEL:
            dev.emit((uinput.EV_REL, uinput.REL_WHEEL, _WHEEL[button]))
            return
        dev.emit((uinput.EV_KEY, _BUTTONS[button], 1))
        time.sleep(0.02)
        dev.emit((uinput.EV_KEY, _BUTTONS[button], 0))

    def _keymap(self) -> xkb.Keymap:
        key = self.layout()
        if key not in self._keymaps:
            self._keymaps[key] = xkb.Keymap(*key)
        return self._keymaps[key]

    def _tap(self, chord: xkb.Chord) -> None:
        """Modifiers down, key down and up, modifiers up: one event frame each."""
        dev = self._keyboard_dev()
        for mod in chord.modifiers:
            dev.emit((uinput.EV_KEY, mod, 1))
        dev.emit((uinput.EV_KEY, chord.key, 1))
        dev.emit((uinput.EV_KEY, chord.key, 0))
        for mod in reversed(chord.modifiers):
            dev.emit((uinput.EV_KEY, mod, 0))

    def type_text(self, text: str) -> None:
        # ponytail: characters must exist on the active layout (any level up to
        # AltGr+Shift); others, emoji included, are refused before anything is
        # typed. Dead keys are not composed. Upgrade: wl-copy plus a paste chord.
        keymap = self._keymap()
        chords = [
            keymap.chord_for_name({"\n": "Return", "\t": "Tab"}[c])
            if c in "\n\t"
            else keymap.chord_for_char(c)
            for c in text
        ]
        for chord in chords:
            self._tap(chord)
            time.sleep(self.type_delay_ms / 1000)

    def press_keys(self, keys: str) -> None:
        strokes = keys.split()
        if not strokes:
            raise BackendError("no keys given")
        for stroke in strokes:
            if not _KEYSPEC_RE.match(stroke):
                raise BackendError(f"{stroke!r} is not a keystroke like 'ctrl+s' or 'Return'")
        keymap = self._keymap()
        chords = []
        for stroke in strokes:
            *mods, name = stroke.split("+")
            if not name or "" in mods:
                raise BackendError(f"{stroke!r} is not a keystroke like 'ctrl+s' or 'Return'")
            held = tuple(
                xkb.MODIFIER_WORDS[m.lower()]
                if m.lower() in xkb.MODIFIER_WORDS
                else keymap.chord_for_name(m).key
                for m in mods
            )
            chord = keymap.chord_for_name(name)
            extra = tuple(m for m in chord.modifiers if m not in held)
            chords.append(xkb.Chord(chord.key, held + extra))
        for chord in chords:
            self._tap(chord)
