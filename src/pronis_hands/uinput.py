"""Kernel uinput from the standard library: a virtual keyboard and a virtual pointer.

Input injected here enters below the compositor, so it works on any Wayland
session and is blind to windows — the caller must already know where it is
typing. Needs write access to `/dev/uinput` (group `input` on Ubuntu/Kubuntu).
"""

from __future__ import annotations

import fcntl
import glob
import os
import struct
import time

from pronis_hands.x11 import BackendError

EV_SYN, EV_KEY, EV_REL, EV_ABS = 0x00, 0x01, 0x02, 0x03
REL_WHEEL = 0x08
ABS_X, ABS_Y = 0x00, 0x01
BTN_LEFT, BTN_RIGHT, BTN_MIDDLE = 0x110, 0x111, 0x112
ABS_MAX = 0xFFFF
_KEY_LAST = 248  # KEY_MICMUTE: every key a keyboard has, none of the BTN_* range

_IOC_WRITE, _IOC_READ = 1, 2


def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("U") << 8) | nr


_UI_DEV_CREATE = _ioc(0, 1, 0)
_UI_DEV_DESTROY = _ioc(0, 2, 0)
_UI_DEV_SETUP = _ioc(_IOC_WRITE, 3, 92)
_UI_ABS_SETUP = _ioc(_IOC_WRITE, 4, 28)
_UI_SET_EVBIT = _ioc(_IOC_WRITE, 100, 4)
_UI_SET_KEYBIT = _ioc(_IOC_WRITE, 101, 4)
_UI_SET_RELBIT = _ioc(_IOC_WRITE, 102, 4)
_UI_SET_ABSBIT = _ioc(_IOC_WRITE, 103, 4)
_UI_GET_SYSNAME = _ioc(_IOC_READ, 44, 64)
_EVENT = struct.Struct("llHHi")  # struct input_event: timeval, type, code, value


class UInputDevice:
    """One virtual input device, created on open and destroyed on close."""

    def __init__(
        self,
        name: str,
        *,
        keys: range | tuple[int, ...] = (),
        rel: tuple[int, ...] = (),
        abs_axes: tuple[int, ...] = (),
        settle: float = 0.3,
    ) -> None:
        try:
            self._fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            raise BackendError(f"cannot open /dev/uinput (group 'input' needed): {exc}") from exc
        try:
            for ev, bit_ioctl, codes in (
                (EV_KEY, _UI_SET_KEYBIT, keys),
                (EV_REL, _UI_SET_RELBIT, rel),
                (EV_ABS, _UI_SET_ABSBIT, abs_axes),
            ):
                if codes:
                    fcntl.ioctl(self._fd, _UI_SET_EVBIT, ev)
                    for code in codes:
                        fcntl.ioctl(self._fd, bit_ioctl, code)
            for axis in abs_axes:
                absinfo = struct.pack("<H2x6i", axis, 0, 0, ABS_MAX, 0, 0, 0)
                fcntl.ioctl(self._fd, _UI_ABS_SETUP, absinfo)
            setup = struct.pack("<HHHH80sI", 0x03, 0x1, 0x1, 1, name.encode(), 0)  # BUS_USB
            fcntl.ioctl(self._fd, _UI_DEV_SETUP, setup)
            fcntl.ioctl(self._fd, _UI_DEV_CREATE)
        except OSError as exc:
            os.close(self._fd)
            raise BackendError(f"uinput device setup failed: {exc}") from exc
        # The compositor learns of the new node through udev; events written
        # before it has opened the node are lost, so give it a moment.
        time.sleep(settle)

    def event_node(self, timeout: float = 3.0) -> str | None:
        """The `/dev/input/eventN` node of this device, once udev has made it readable."""
        buf = bytearray(64)
        fcntl.ioctl(self._fd, _UI_GET_SYSNAME, buf)
        sysname = bytes(buf).split(b"\0", 1)[0].decode()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for path in glob.glob(f"/sys/devices/virtual/input/{sysname}/event*"):
                node = "/dev/input/" + os.path.basename(path)
                # udev creates the node root-only, then applies the group a moment later.
                if os.access(node, os.R_OK):
                    return node
            time.sleep(0.02)
        return None

    def emit(self, *events: tuple[int, int, int]) -> None:
        """Write (type, code, value) events followed by one SYN_REPORT."""
        data = b"".join(_EVENT.pack(0, 0, t, c, v) for t, c, v in (*events, (EV_SYN, 0, 0)))
        try:
            os.write(self._fd, data)
        except OSError as exc:
            raise BackendError(f"uinput write failed: {exc}") from exc

    def close(self) -> None:
        try:
            fcntl.ioctl(self._fd, _UI_DEV_DESTROY)
        finally:
            os.close(self._fd)


def keyboard(*, settle: float = 0.3) -> UInputDevice:
    return UInputDevice("hai-hands keyboard", keys=range(1, _KEY_LAST + 1), settle=settle)


def pointer(*, settle: float = 0.3) -> UInputDevice:
    """An absolute pointer, like a VM's tablet: the compositor maps 0..ABS_MAX to the screen."""
    return UInputDevice(
        "hai-hands pointer",
        keys=(BTN_LEFT, BTN_RIGHT, BTN_MIDDLE),
        rel=(REL_WHEEL,),
        abs_axes=(ABS_X, ABS_Y),
        settle=settle,
    )
