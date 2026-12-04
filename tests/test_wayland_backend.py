"""WaylandBackend against a canned KWin and recording devices: nothing reaches a compositor."""

import ctypes.util

import pytest

from pronis_hands import a11y, kwin, uinput
from pronis_hands.server import HandsServer
from pronis_hands.wayland import WaylandBackend
from pronis_hands.x11 import BackendError

pytestmark = pytest.mark.skipif(
    ctypes.util.find_library("xkbcommon") is None, reason="libxkbcommon not installed"
)

FIREFOX, KONSOLE, BARE, PANEL = (f"{{aaaaaaaa-0000-0000-0000-00000000000{i}}}" for i in range(1, 5))


def _win(uuid, cls, desktop, x=0, y=0, width=100, height=100, title="t"):
    return {
        "id": uuid, "resourceClass": cls, "desktopFile": desktop, "title": title,
        "x": x, "y": y, "width": width, "height": height,
    }  # fmt: skip


class Recorder:
    def __init__(self):
        self.events = []

    def emit(self, *events):
        self.events.extend(events)


class World:
    """A fake KWin: windows bottom to top, one active, one cursor."""

    def __init__(self):
        self.windows = [
            _win(PANEL, "plasmashell", "", 0, 0, 1000, 20),
            _win(FIREFOX, "brave-browser", "brave-browser", 0, 20, 1000, 500),
            _win(KONSOLE, "org.kde.konsole", "org.kde.konsole", 500, 20, 500, 500),
            _win(BARE, "", "", 900, 400, 100, 100),
        ]
        self.active = FIREFOX
        self.cursor = [10, 100]
        self.honours_activation = True

    def snapshot(self):
        return {
            "active": self.active, "cursor": self.cursor,
            "screen": [1000, 500], "windows": self.windows,
        }  # fmt: skip

    def activate(self, uuid):
        if self.honours_activation:
            self.active = uuid


@pytest.fixture
def world():
    return World()


@pytest.fixture
def devices():
    return Recorder(), Recorder()


@pytest.fixture
def backend(world, devices):
    keyboard, pointer = devices
    return WaylandBackend(
        type_delay_ms=0,
        snapshot=world.snapshot,
        activate=world.activate,
        layout=lambda: ("be", ""),
        make_keyboard=lambda: keyboard,
        make_pointer=lambda: pointer,
    )


def _keys(recorder):
    return [(code, value) for _, code, value in recorder.events]


# -- windows ---------------------------------------------------------------


def test_class_comes_from_the_compositor(backend):
    ids = {w.wm_class: w.id for w in backend.list_windows()}
    assert ("org.kde.konsole",) in ids and ("brave-browser",) in ids


def test_unresolvable_class_stays_empty(backend):
    bare = next(w for w in backend.list_windows() if w.title == "t" and not w.wm_class)
    assert backend.window_class(bare.id) == ()
    assert backend.window_class(9999) == ()


def test_window_ids_are_stable_integers(backend):
    first = {w.id: w.wm_class for w in backend.list_windows()}
    assert first == {w.id: w.wm_class for w in backend.list_windows()}
    assert all(isinstance(i, int) for i in first)


def test_under_pointer_is_the_topmost_frame(backend, world):
    world.cursor = [600, 100]  # over both brave and konsole; konsole is above
    assert backend.window_class(backend.window_under_pointer()) == ("org.kde.konsole",)
    world.cursor = [10, 100]
    assert backend.window_class(backend.window_under_pointer()) == ("brave-browser",)
    world.cursor = [2000, 2000]
    assert backend.window_under_pointer() is None


def test_focus_that_did_not_take_is_an_error(backend, world):
    target = next(w.id for w in backend.list_windows() if w.wm_class == ("org.kde.konsole",))
    world.honours_activation = False
    with pytest.raises(BackendError, match="did not give focus"):
        backend.focus(target)
    world.honours_activation = True
    backend.focus(target)
    assert backend.active_window() == target


def test_activate_rejects_anything_but_a_window_uuid():
    with pytest.raises(BackendError):
        kwin.activate('"); callDBus("x')


# -- through the server: the blocklist and the password guard hold ---------


def _server(backend):
    def tree():
        return [a11y.AccessibleNode("password text", "pw", 0, 0, 1, 1, focused=True)]

    return HandsServer(backend, accessible_tree=tree)


def test_terminal_app_id_is_refused_and_nothing_is_typed(backend, devices):
    konsole = next(w.id for w in backend.list_windows() if w.wm_class == ("org.kde.konsole",))
    result = _server(backend).call_tool("key_type", {"text": "rm", "window": konsole})
    assert result["isError"] and "terminal" in result["content"][0]["text"]
    assert devices[0].events == []


def test_unresolved_window_is_refused(backend, devices):
    bare = next(w.id for w in backend.list_windows() if not w.wm_class and w.title == "t")
    result = _server(backend).call_tool("key_press", {"keys": "Return", "window": bare})
    assert result["isError"] and "could not be resolved" in result["content"][0]["text"]
    assert devices[0].events == []


def test_password_guard_runs_on_this_backend_too(backend, devices):
    result = _server(backend).call_tool("key_type", {"text": "hunter2"})
    assert result["isError"] and "password entry" in result["content"][0]["text"]
    assert devices[0].events == []


def test_click_is_judged_by_the_window_under_the_pointer(backend, world, devices):
    world.cursor = [600, 100]
    result = _server(backend).call_tool("pointer_click", {})
    assert result["isError"] and "terminal" in result["content"][0]["text"]
    assert devices[1].events == []


# -- keys: the be layout ----------------------------------------------------

Q, A, S, KEY_2, KEY_1, RIGHTALT, SHIFT, CTRL = 16, 30, 31, 3, 2, 100, 42, 29


def test_typing_follows_the_layout_not_us_positions(backend, devices):
    backend.type_text("a")  # azerty: the key US keyboards call Q
    assert _keys(devices[0]) == [(Q, 1), (Q, 0)]


def test_typing_uses_shift_and_altgr_levels(backend, devices):
    backend.type_text("1@")
    assert _keys(devices[0]) == [
        (SHIFT, 1), (KEY_1, 1), (KEY_1, 0), (SHIFT, 0),
        (RIGHTALT, 1), (KEY_2, 1), (KEY_2, 0), (RIGHTALT, 0),
    ]  # fmt: skip


def test_untypable_text_is_refused_before_any_key(backend, devices):
    with pytest.raises(BackendError, match="not on the active keyboard layout"):
        backend.type_text("ok \U0001f600")
    assert devices[0].events == []


def test_newline_types_return(backend, devices):
    backend.type_text("\n")
    assert _keys(devices[0]) == [(28, 1), (28, 0)]


def test_chord_keeps_xdotool_vocabulary(backend, devices):
    backend.press_keys("ctrl+s Return")
    assert _keys(devices[0]) == [
        (CTRL, 1), (S, 1), (S, 0), (CTRL, 0),
        (28, 1), (28, 0),
    ]  # fmt: skip


def test_chord_letter_is_layout_positioned(backend, devices):
    backend.press_keys("ctrl+a")
    assert (Q, 1) in _keys(devices[0]) and (A, 1) not in _keys(devices[0])


@pytest.mark.parametrize("spec", ["", "ctrl+", "+a", "ctrl+;rm", "nosuchkeysym"])
def test_bad_keystrokes_are_refused(backend, devices, spec):
    with pytest.raises(BackendError):
        backend.press_keys(spec)
    assert devices[0].events == []


# -- pointer -----------------------------------------------------------------


def test_move_scales_to_the_whole_screen(backend, devices):
    backend.move_pointer(500, 250)  # centre of the fake 1000x500 screen
    (_, ax, vx), (_, ay, vy) = devices[1].events
    assert (ax, ay) == (uinput.ABS_X, uinput.ABS_Y)
    assert abs(vx - 32768) < 70 and abs(vy - 32768) < 70


def test_move_takes_screenshot_pixels_on_a_scaled_screen(backend, world, devices):
    logical = world.snapshot()
    world.snapshot = lambda: {**logical, "scale": 1.875}
    backend.snapshot = world.snapshot
    backend.move_pointer(937, 468)  # centre of the 1875x938 screenshot of a 1000x500 screen
    (_, _, vx), (_, _, vy) = devices[1].events
    assert abs(vx - 32768) < 70 and abs(vy - 32768) < 70


def test_move_clamps_to_the_screen(backend, devices):
    backend.move_pointer(-50, 99999)
    (_, _, vx), (_, _, vy) = devices[1].events
    assert vx < 70 and vy > uinput.ABS_MAX - 140


def test_click_presses_and_releases_and_wheel_scrolls(backend, devices):
    backend.click(3)
    backend.click(5)
    assert devices[1].events == [
        (uinput.EV_KEY, uinput.BTN_RIGHT, 1),
        (uinput.EV_KEY, uinput.BTN_RIGHT, 0),
        (uinput.EV_REL, uinput.REL_WHEEL, -1),
    ]
    with pytest.raises(BackendError):
        backend.click(9)
