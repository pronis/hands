"""AT-SPI on a private Xvfb and session bus — never the real desktop or bus.

AT-SPI needs a D-Bus *session* bus, and bus service activation does not work
in this environment, so the bus is started explicitly: `dbus-run-session`
spawns a fresh `dbus-daemon` and kills it the moment its own command exits,
so the wrapped command has to outlive the test — it writes its address to a
file then sleeps, and this process borrows that address for its own AT-SPI
calls and for the `at-spi2-registryd` and GTK app it launches into the same
bus. Everything here is skipped, never faked, when a piece of that chain is
missing — see `tests/test_x11_xvfb.py` for the same policy on the X half.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import time

import pytest
from test_x11_xvfb import _display_env, display  # noqa: F401 - reused fixture

from pronis_hands import a11y
from pronis_hands.server import HandsServer
from pronis_hands.x11 import X11Backend

GTK_APP = """
import sys
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

win = Gtk.Window(title="HaiHandsA11y")
win.set_default_size(300, 100)
box = Gtk.Box()
entry = Gtk.Entry()
entry.get_accessible().set_name("plain-field")
password = Gtk.Entry(visibility=False)
password.get_accessible().set_name("password-field")
box.add(entry)
box.add(password)
win.add(box)
win.show_all()
(password if sys.argv[1] == "password" else entry).grab_focus()
Gtk.main()
"""


@pytest.fixture(scope="module")
def dbus_session(tmp_path_factory):
    if shutil.which("dbus-run-session") is None:
        pytest.skip("dbus-run-session is not installed")
    addr_file = tmp_path_factory.mktemp("hai-hands-a11y") / "bus.addr"
    proc = subprocess.Popen(
        [
            "dbus-run-session",
            "--",
            "sh",
            "-c",
            f"echo $DBUS_SESSION_BUS_ADDRESS > {addr_file}; exec sleep 3600",
        ]
    )
    deadline = time.time() + 10
    while time.time() < deadline and not addr_file.exists():
        time.sleep(0.1)
    address = addr_file.read_text().strip() if addr_file.exists() else ""
    addr_file.unlink(missing_ok=True)
    if not address:
        proc.kill()
        proc.wait(timeout=10)
        pytest.skip("dbus-run-session never reported a bus address")
    yield address
    proc.kill()
    proc.wait(timeout=10)


def _bus_name_owned(dbus_session: str, name: str) -> bool:
    check = subprocess.run(
        [
            "dbus-send",
            "--session",
            "--print-reply",
            "--dest=org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus.NameHasOwner",
            f"string:{name}",
        ],
        env=dict(os.environ, DBUS_SESSION_BUS_ADDRESS=dbus_session),
        capture_output=True,
        text=True,
    )
    return "boolean true" in check.stdout


@pytest.fixture(scope="module")
def bus_launcher(dbus_session):
    """`at-spi2-registryd` connects to the *accessibility* bus, whose address is
    published under the well-known name `org.a11y.Bus` on the session bus by
    `at-spi-bus-launcher`. Without this, registryd finds no a11y bus and quits
    silently within a second — this fixture is what registryd depends on.
    """
    binary = shutil.which("at-spi-bus-launcher") or "/usr/libexec/at-spi-bus-launcher"
    if not pathlib.Path(binary).exists():
        pytest.skip("at-spi-bus-launcher is not installed")
    env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS=dbus_session)
    proc = subprocess.Popen(
        [binary, "--launch-immediately"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 10
    owned = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        if _bus_name_owned(dbus_session, "org.a11y.Bus"):
            owned = True
            break
        time.sleep(0.2)
    if not owned:
        proc.terminate()
        proc.wait(timeout=10)
        pytest.skip("at-spi-bus-launcher never published org.a11y.Bus")
    yield
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def registryd(dbus_session, bus_launcher):
    binary = shutil.which("at-spi2-registryd") or "/usr/libexec/at-spi2-registryd"
    if not pathlib.Path(binary).exists():
        pytest.skip("at-spi2-registryd is not installed")
    env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS=dbus_session)
    proc = subprocess.Popen([binary], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    if proc.poll() is not None:
        pytest.skip("at-spi2-registryd exited immediately")
    yield
    proc.terminate()
    proc.wait(timeout=10)


def _gtk_app(display, dbus_session, registryd, tmp_path, which: str):  # noqa: F811
    script = tmp_path / "app.py"
    script.write_text(GTK_APP)
    env = dict(os.environ)
    env["DISPLAY"] = display
    # GTK prefers Wayland and, with WAYLAND_DISPLAY unset, libwayland falls back
    # to wayland-0: the owner's desktop. Pin it to the Xvfb.
    env["GDK_BACKEND"] = "x11"
    env.pop("WAYLAND_DISPLAY", None)
    env["DBUS_SESSION_BUS_ADDRESS"] = dbus_session
    env["GTK_MODULES"] = "gail:atk-bridge"
    env["GTK_A11Y"] = "atspi"
    proc = subprocess.Popen(["python3", str(script), which], env=env)
    window = None
    deadline = time.time() + 20
    while time.time() < deadline and proc.poll() is None:
        found = subprocess.run(
            ["xdotool", "search", "--name", "HaiHandsA11y"],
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
        pytest.skip("the GTK test app never mapped a window on the Xvfb")
    subprocess.run(
        ["xdotool", "windowfocus", "--sync", str(window)],
        env=_display_env(display),
        check=False,
    )
    return proc, window


@pytest.fixture
def gtk_app_password_focused(display, dbus_session, registryd, tmp_path):  # noqa: F811
    proc, window = _gtk_app(display, dbus_session, registryd, tmp_path, "password")
    try:
        yield window
    finally:
        proc.kill()
        proc.wait(timeout=10)


@pytest.fixture
def gtk_app_plain_focused(display, dbus_session, registryd, tmp_path):  # noqa: F811
    proc, window = _gtk_app(display, dbus_session, registryd, tmp_path, "plain")
    try:
        yield window
    finally:
        proc.kill()
        proc.wait(timeout=10)


def _live_tree(dbus_session):
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = dbus_session
    return a11y.accessible_tree()


def _wait_for_tree_with(dbus_session, name: str):
    nodes: list[a11y.AccessibleNode] = []
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            nodes = _live_tree(dbus_session)
        except a11y.A11yError as exc:
            pytest.skip(f"accessibility bus unreachable: {exc}")
        if any(n.name == name for n in nodes):
            return nodes
        time.sleep(0.5)
    pytest.skip(
        f"AT-SPI never exposed {name!r} under Xvfb in this environment "
        f"(tree carried: {sorted({n.name for n in nodes})!r}) — reporting, not faking, the gap"
    )


def test_the_live_tree_names_the_gtk_apps_password_entry(gtk_app_plain_focused, dbus_session):
    nodes = _wait_for_tree_with(dbus_session, "password-field")
    password = next(n for n in nodes if n.name == "password-field")
    assert password.role == a11y.PASSWORD_ROLE
    plain = next(n for n in nodes if n.name == "plain-field")
    assert plain.role != a11y.PASSWORD_ROLE


def test_key_type_is_refused_into_a_focused_password_entry(
    gtk_app_password_focused, dbus_session, display  # noqa: F811
):
    _wait_for_tree_with(dbus_session, "password-field")
    backend = X11Backend(display=display)
    server = HandsServer(backend, accessible_tree=lambda: _live_tree(dbus_session))
    result = server.call_tool("key_type", {"text": "hunter2", "window": gtk_app_password_focused})
    assert result["isError"] is True
    assert "password" in result["content"][0]["text"]


def test_key_type_reaches_a_focused_ordinary_entry(
    gtk_app_plain_focused, dbus_session, display  # noqa: F811
):
    _wait_for_tree_with(dbus_session, "plain-field")
    backend = X11Backend(display=display)
    server = HandsServer(backend, accessible_tree=lambda: _live_tree(dbus_session))
    result = server.call_tool("key_type", {"text": "hai", "window": gtk_app_plain_focused})
    assert result["isError"] is False, result
