"""Ask KWin about windows over D-Bus: a throwaway KWin script that calls back.

KWin's scripting API is the one place a Wayland client may learn what windows
exist and what their app id is — the class the blocklist needs. The script is
loaded through `org.kde.KWin /Scripting`, runs once, and reports through a
D-Bus method this process exports; nothing appears on screen. Only read-only
queries and activation of one window by id are ever scripted.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from typing import Any

from hands.x11 import BackendError

_UUID_RE = re.compile(r"^\{[0-9a-f-]{36}\}$")
_CALLBACK = "org.pronis.Hands"
_PATH = "/hands"
_XML = (
    f'<node><interface name="{_CALLBACK}"><method name="result">'
    '<arg type="s" direction="in"/></method></interface></node>'
)

# One snapshot of everything the backend asks about, so each call sees one moment.
SNAPSHOT_JS = """
var out = {
  active: workspace.activeWindow ? String(workspace.activeWindow.internalId) : null,
  cursor: [workspace.cursorPos.x, workspace.cursorPos.y],
  screen: [workspace.virtualScreenSize.width, workspace.virtualScreenSize.height],
  scale: workspace.screens.length ? workspace.screens[0].devicePixelRatio : 1,
  windows: workspace.stackingOrder.filter(function (w) { return !w.minimized; }).map(
    function (w) {
      return {
        id: String(w.internalId), resourceClass: String(w.resourceClass),
        desktopFile: String(w.desktopFileName), title: String(w.caption),
        x: w.frameGeometry.x, y: w.frameGeometry.y,
        width: w.frameGeometry.width, height: w.frameGeometry.height
      };
    })
};
"""

_ACTIVATE_JS = """
workspace.stackingOrder.forEach(function (w) {
  if (String(w.internalId) === %s) { workspace.activeWindow = w; }
});
var out = {};
"""


def _dbus():
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError) as exc:
        raise BackendError(f"PyGObject/Gio is needed to talk to KWin: {exc}") from exc
    return Gio, GLib


def keyboard_layout() -> tuple[str, str]:
    """(layout, variant) KWin is typing with right now."""
    Gio, GLib = _dbus()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        args = ("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts")
        index = bus.call_sync(*args, "getLayout", None, GLib.VariantType("(u)"), 0, 5000, None)
        layouts = bus.call_sync(
            *args, "getLayoutsList", None, GLib.VariantType("(a(sss))"), 0, 5000, None
        )
        layout, variant, _ = layouts.unpack()[0][index.unpack()[0]]
    except (GLib.Error, IndexError) as exc:
        raise BackendError(f"cannot read the active keyboard layout from KDE: {exc}") from exc
    return layout, variant


def run_script(body: str, timeout: float = 5.0) -> dict[str, Any]:
    """Run *body* in KWin; it must end with `out` set to a JSON-able object."""
    Gio, GLib = _dbus()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error as exc:
        raise BackendError(f"no session bus: {exc}") from exc
    got: list[str] = []
    loop = GLib.MainLoop()

    def on_call(conn, sender, path, iface, method, params, invocation):
        got.append(params.unpack()[0])
        invocation.return_value(None)
        loop.quit()

    node = Gio.DBusNodeInfo.new_for_xml(_XML)
    reg = bus.register_object(_PATH, node.interfaces[0], on_call, None, None)
    script = (
        f"{body}\ncallDBus({json.dumps(bus.get_unique_name())}, {json.dumps(_PATH)}, "
        f'{json.dumps(_CALLBACK)}, "result", JSON.stringify(out));\n'
    )
    fd, path = tempfile.mkstemp(suffix=".js", prefix="pronis-hands-")
    plugin = f"pronis-hands-{os.getpid()}"
    scripting = ("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(script)
        sid = bus.call_sync(
            *scripting,
            "loadScript",
            GLib.Variant("(ss)", (path, plugin)),
            GLib.VariantType("(i)"),
            0,
            5000,
            None,
        ).unpack()[0]
        bus.call_sync(
            "org.kde.KWin",
            f"/Scripting/Script{sid}",
            "org.kde.kwin.Script",
            "run",
            None,
            None,
            0,
            5000,
            None,
        )
        GLib.timeout_add(int(timeout * 1000), loop.quit)
        loop.run()
    except GLib.Error as exc:
        raise BackendError(f"KWin scripting failed: {exc}") from exc
    finally:
        try:
            bus.call_sync(
                *scripting, "unloadScript", GLib.Variant("(s)", (plugin,)), None, 0, 5000, None
            )
        except GLib.Error:
            pass
        bus.unregister_object(reg)
        os.unlink(path)
    if not got:
        raise BackendError("KWin did not answer the window query")
    return json.loads(got[0])


def snapshot() -> dict[str, Any]:
    return run_script(SNAPSHOT_JS)


def activate(window_uuid: str) -> None:
    if not _UUID_RE.match(window_uuid):
        raise BackendError(f"{window_uuid!r} is not a KWin window id")
    run_script(_ACTIVATE_JS % json.dumps(window_uuid))
