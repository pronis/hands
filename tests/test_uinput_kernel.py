"""The real kernel uinput path, with the compositor kept out of it.

Each virtual device's own event node is grabbed (EVIOCGRAB) before anything is
emitted, so no other reader, the desktop's compositor included, ever sees an
event; the events are read back from the grabbed node. Skips when /dev/uinput
is not writable or the node cannot be read.
"""

import fcntl
import os
import struct
import time

import pytest

from pronis_hands import uinput
from pronis_hands.wayland import WaylandBackend

EVIOCGRAB = 0x40044590
_EVENT = struct.Struct("llHHi")

pytestmark = pytest.mark.skipif(
    not os.access("/dev/uinput", os.W_OK), reason="/dev/uinput is not writable"
)


@pytest.fixture
def grabbed():
    """Make devices whose events only this test can read."""
    opened = []

    def make(factory):
        dev = factory(settle=0)
        opened.append(dev)
        node = dev.event_node()
        if node is None or not os.access(node, os.R_OK):
            pytest.skip("event node not readable")
        fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
        opened.append(fd)
        fcntl.ioctl(fd, EVIOCGRAB, 1)
        return dev, fd

    yield make
    for item in opened:
        if isinstance(item, int):
            os.close(item)
        else:
            item.close()


def _read(fd, count):
    """(type, code, value) events, SYN_REPORTs dropped, once *count* have arrived."""
    out = []
    deadline = time.monotonic() + 2
    while len(out) < count and time.monotonic() < deadline:
        try:
            chunk = os.read(fd, _EVENT.size * 64)
        except BlockingIOError:
            time.sleep(0.01)
            continue
        for off in range(0, len(chunk), _EVENT.size):
            _, _, t, c, v = _EVENT.unpack_from(chunk, off)
            if t != uinput.EV_SYN:
                out.append((t, c, v))
    return out


def _backend(kbd, ptr):
    return WaylandBackend(
        type_delay_ms=0,
        snapshot=lambda: {"screen": [1536, 960]},
        layout=lambda: ("be", ""),
        make_keyboard=lambda: kbd,
        make_pointer=lambda: ptr,
    )


def test_keys_reach_the_kernel_as_azerty_positions(grabbed):
    kbd, kfd = grabbed(uinput.keyboard)
    ptr, _ = grabbed(uinput.pointer)
    backend = _backend(kbd, ptr)
    backend.type_text("aq")
    backend.press_keys("ctrl+s")
    key = uinput.EV_KEY
    assert _read(kfd, 8) == [
        (key, 16, 1), (key, 16, 0),  # a -> the Q position
        (key, 30, 1), (key, 30, 0),  # q -> the A position
        (key, 29, 1), (key, 31, 1), (key, 31, 0), (key, 29, 0),  # ctrl+s
    ]  # fmt: skip


def test_pointer_events_reach_the_kernel(grabbed):
    kbd, _ = grabbed(uinput.keyboard)
    ptr, pfd = grabbed(uinput.pointer)
    backend = _backend(kbd, ptr)
    backend.move_pointer(768, 480)
    backend.click(1)
    events = _read(pfd, 4)
    assert events[0][:2] == (uinput.EV_ABS, uinput.ABS_X)
    assert abs(events[0][2] - 32768) < 50
    assert events[2:] == [
        (uinput.EV_KEY, uinput.BTN_LEFT, 1),
        (uinput.EV_KEY, uinput.BTN_LEFT, 0),
    ]
