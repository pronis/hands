# Wayland — documented, not built

X11 is the built path (`xdotool`). On Wayland there is no equivalent of XTEST:
a client cannot synthesize input into another client's surface, by design.

The path, when a Wayland session needs this hand:

- **Input**: `ydotool`, which writes to `/dev/uinput` through `ydotoold` — it
  injects at the kernel, below the compositor, so it works on any session and
  is blind to windows. That blindness is the problem: the window-class
  blocklist this server enforces has nothing to read, because `ydotool` cannot
  say what it is typing into. A Wayland build must get the focused window's
  class from the compositor first (`swaymsg -t get_tree` on sway, the
  `org.gnome.Shell.Introspect` D-Bus interface on GNOME, `kdotool` on KDE) and
  refuse when no compositor can answer — the same fail-closed rule as
  `window_class()` returning empty here.
- **Screen**: the `org.freedesktop.portal.Screenshot` XDG portal, or
  `grim` on wlroots compositors. The portal prompts the owner once per session;
  that prompt is a feature, not an obstacle to route around.
- **Permissions**: `ydotool` needs the user in a group with `/dev/uinput`
  write access (a udev rule), which is a one-time install step for the owner,
  never something a task grants itself.

Nothing above is implemented. `X11Backend` is the only backend; on a Wayland
session it drives XWayland windows only, and refuses the rest by failing to
resolve their class.
