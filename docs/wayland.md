# Wayland (KDE Plasma)

`WaylandBackend` (`src/hai_hands/wayland.py`) drives a KDE Plasma Wayland
session. A Wayland client cannot see or synthesize input into another client's
surface, so each capability goes through something the session already trusts.

| capability | mechanism | why |
| --- | --- | --- |
| windows: active, list, class, title, frame, focus | a throwaway KWin script loaded through `org.kde.KWin /Scripting`, answering over a D-Bus method this process exports (`kwin.py`) | the compositor is the only source of a window's app id; nothing is drawn |
| screen | `spectacle -b -n -f -o <tmpfile>` | background mode: no window, no notification, and `-o` keeps the image off the clipboard. Checked live: no notification, no audio stream, clipboard unchanged |
| pointer and keys | kernel uinput written from the standard library (`uinput.py`): a virtual keyboard and a virtual absolute pointer | works below the compositor, needs no package and no root |
| key and text mapping | libxkbcommon through `ctypes` (`xkb.py`), built from the layout KDE reports over `org.kde.keyboard` | uinput sends physical keys; on a Belgian azerty layout `a` is the key a US board calls `q` |

Backend choice is made at startup: `--backend x11|wayland`, else
`HAI_HANDS_BACKEND`, else `XDG_SESSION_TYPE`, else `wayland` when only
`WAYLAND_DISPLAY` is set, else `x11`. `--display` implies X11.

## What still holds

- **Fail closed.** The class of a window is the app id KWin reports
  (`resourceClass` and `desktopFileName`, both checked). A window KWin gives no
  name, or one that vanished, has no class and is refused, exactly as on X11.
  `blocklist.py` carries the Wayland spellings (`org.kde.konsole`,
  `org.keepassxc.KeePassXC`, `kwalletd6`, `kscreenlocker_greet` and others).
- **Focus is confirmed.** uinput types into whatever holds focus, not into the
  window the blocklist judged, so `focus()` re-reads KWin afterwards and errors
  if the window did not really become active (focus-stealing prevention).
- **The password guard is the same code**: the server asks AT-SPI what holds
  focus before both `key_type` and `key_press`, whichever backend is in use.
- **Keystrokes use xdotool's vocabulary** (`ctrl+s Return`), resolved through
  the active layout. Text is typed key by key, never through the clipboard.

## One-time set-up

- **uinput access**: `/dev/uinput` must be writable by the user. On Kubuntu it
  is `root:input`, mode 0660, so the account needs the `input` group. If
  `id` does not list it: `sudo usermod -aG input "$USER"`, then log in again.
  This is an owner step; nothing here grants it.
- **spectacle** (ships with Plasma) and **libxkbcommon** (a Plasma dependency)
  must be installed. ImageMagick and xdotool are not used on this backend.
- The password guard needs PyGObject and AT-SPI, as on X11; without them it is
  skipped with a note.

## Limits

- **KWin only.** GNOME and wlroots compositors have no equivalent scripting
  hook wired here; on them the window calls fail and every tool refuses.
- **Coordinates are screenshot pixels.** KWin counts in logical pixels and a
  screenshot is at device resolution (1536x960 against 2880x1800 measured, a
  scale of 1.875), so `pointer_move` and `pointer_click` scale KWin's screen by
  the first output's scale. Coordinates from `accessible_tree` are not checked
  against this on Wayland.
- **Text**: only characters on the active layout (up to the AltGr+Shift level,
  AltGr taken as Right Alt) can be typed; anything else is refused before the
  first key. Dead keys are not composed. Marked `# ponytail:` in the code.
- **Pointer** is an absolute device mapped over KWin's whole virtual screen. A
  multi-monitor layout with unequal scales is unverified.
- **Popups**: a surface KWin does not list as a window is not seen; the click
  gate judges the listed window under the pointer.
- **Not verified against a live compositor**: window activation and every
  input event, because the build was forbidden to touch the running desktop.
  The uinput path is verified on the real kernel with the device grabbed
  (`tests/test_uinput_kernel.py`); what KWin then does with those events is
  the first live run.
