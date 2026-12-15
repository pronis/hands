"""Window classes this hand never controls.

Spec 3b: the blocklist is enforced inside the server, not left to the caller —
terminals, password managers and anything with secure input are refused here,
before a single event reaches the display.
"""

from __future__ import annotations

# Exact window classes (lowercased WM_CLASS on X11, app ids on Wayland), by why they are blocked.
_TERMINALS = frozenset(
    {
        "xterm",
        "uxterm",
        "lxterm",
        "koi8rxterm",
        "gnome-terminal",
        "gnome-terminal-server",
        "org.gnome.terminal",
        "org.gnome.console",
        "kgx",
        "konsole",
        "org.kde.konsole",
        "org.kde.yakuake",
        "com.gexperts.tilix",
        "com.raggesilver.blackbox",
        "qterminal",
        "xfce4-terminal",
        "mate-terminal",
        "deepin-terminal",
        "io.elementary.terminal",
        "alacritty",
        "kitty",
        "wezterm",
        "org.wezfurlong.wezterm",
        "ghostty",
        "com.mitchellh.ghostty",
        "foot",
        "footclient",
        "terminator",
        "tilix",
        "guake",
        "yakuake",
        "urxvt",
        "rxvt",
        "rxvt-unicode",
        "st",
        "st-256color",
        "hyper",
        "terminology",
        "ptyxis",
        "org.gnome.ptyxis",
        "warp",
        "cool-retro-term",
    }
)

_PASSWORD_MANAGERS = frozenset(
    {
        "keepassxc",
        "keepass2",
        "bitwarden",
        "enpass",
        "seahorse",
        "org.gnome.seahorse.application",
        "keeper",
        "dashlane",
        "buttercup",
        "qtpass",
        "gnome-keyring-prompt",
        "gcr-prompter",
    }
)

_SECURE_INPUT = frozenset(
    {
        "polkit-gnome-authentication-agent-1",
        "polkit-kde-authentication-agent-1",
        "lxpolkit",
        "xsecurelock",
        "i3lock",
        "swaylock",
        "kscreenlocker_greet",
        "org.kde.kscreenlocker_greet",
        "gnome-screensaver",
        "xscreensaver",
        "systemd-ask-password",
        "gpg-agent",
        "ssh-askpass",
        "x11-ssh-askpass",
    }
)

# Run whatever is typed into them: KRunner is a command prompt, and plasmashell
# draws the panels and the desktop widgets, which can launch commands too.
_COMMAND_LAUNCHERS = frozenset(
    {"krunner", "org.kde.krunner", "plasmashell", "org.kde.plasmashell"}
)

# Substrings that mark a class blocked whatever it is bundled as: a password
# prompt renames itself far more often than it stops being a password prompt.
_MARKERS: tuple[str, ...] = (
    "pinentry",
    "askpass",
    "keepass",
    "bitwarden",
    "1password",
    "proton.pass",
    "kwallet",
    "protonpass",
    "lastpass",
    "polkit",
    "lockscreen",
    "screenlock",
    "authentication-agent",
)

BLOCKED_CLASSES = _TERMINALS | _PASSWORD_MANAGERS | _SECURE_INPUT | _COMMAND_LAUNCHERS


def reason(wm_class: str | None) -> str | None:
    """Why *wm_class* may not be controlled, or ``None`` when it may be.

    Fails closed: a class that could not be resolved is refused, because an
    unidentified window is exactly the case the blocklist exists for.
    """
    if not wm_class or not wm_class.strip():
        return "window class could not be resolved"
    name = wm_class.strip().lower()
    if name in _TERMINALS:
        return f"{wm_class!r} is a terminal"
    if name in _PASSWORD_MANAGERS:
        return f"{wm_class!r} is a password manager"
    if name in _SECURE_INPUT:
        return f"{wm_class!r} takes secure input"
    if name in _COMMAND_LAUNCHERS:
        return f"{wm_class!r} runs commands typed into it"
    for marker in _MARKERS:
        if marker in name:
            return f"{wm_class!r} matches the blocked marker {marker!r}"
    return None


def is_blocked(wm_class: str | None) -> bool:
    """True when this hand refuses to drive a window of *wm_class*."""
    return reason(wm_class) is not None
