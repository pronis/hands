"""The blocklist itself: what it refuses, and that it fails closed."""

import pytest

from pronis_hands import blocklist


@pytest.mark.parametrize(
    "wm_class",
    [
        "xterm",
        "XTerm",
        "gnome-terminal-server",
        "Alacritty",
        "kitty",
        "org.gnome.Ptyxis",
        "KeePassXC",
        "Bitwarden",
        "1Password",
        "pinentry-gtk-2",
        "polkit-gnome-authentication-agent-1",
        "x11-ssh-askpass",
        "i3lock",
        # Wayland app ids as KWin reports them
        "org.kde.konsole",
        "org.kde.yakuake",
        "org.keepassxc.KeePassXC",
        "com.bitwarden.desktop",
        "me.proton.pass.electron",
        "org.kde.kwalletmanager",
        "kwalletd6",
        "org.gnome.seahorse.Application",
        "org.kde.polkit-kde-authentication-agent-1",
        "kscreenlocker_greet",
    ],
)
def test_blocked_classes_are_refused(wm_class):
    assert blocklist.is_blocked(wm_class)
    assert blocklist.reason(wm_class)


@pytest.mark.parametrize(
    "wm_class",
    ["Firefox", "libreoffice-writer", "Gimp", "code", "XClock", "brave-browser", "org.kde.dolphin"],
)
def test_ordinary_applications_are_controllable(wm_class):
    assert not blocklist.is_blocked(wm_class)
    assert blocklist.reason(wm_class) is None


@pytest.mark.parametrize("wm_class", [None, "", "   "])
def test_unresolved_class_fails_closed(wm_class):
    assert blocklist.is_blocked(wm_class)


def test_reason_names_why_not_just_that():
    assert "terminal" in blocklist.reason("xterm")
    assert "password manager" in blocklist.reason("KeePassXC")
    assert "secure input" in blocklist.reason("x11-ssh-askpass")


# -- KRunner and Plasma's shell run whatever is typed into them ------------


def test_krunner_and_plasmashell_are_refused_on_both_backends():
    from pronis_hands.server import HandsServer, Refused
    from pronis_hands.wayland import WaylandBackend
    from pronis_hands.x11 import X11Backend

    cases = [("krunner", "org.kde.krunner"), ("plasmashell", "org.kde.plasmashell")]
    for resource_class, app_id in cases:
        # Wayland: KWin reports resourceClass and desktopFileName
        raw = {"id": "{u}", "resourceClass": resource_class, "desktopFile": app_id,
               "title": "t", "x": 0, "y": 0, "width": 1, "height": 1}  # fmt: skip
        snap = {"active": "{u}", "cursor": [0, 0], "screen": [1, 1], "windows": [raw]}
        wayland = WaylandBackend(snapshot=lambda snap=snap: snap)
        wid = wayland.list_windows()[0].id
        # X11: xprop prints WM_CLASS as (instance, class)
        x11 = X11Backend(display=":99")
        x11._run = lambda argv, binary=False, c=resource_class: f'WM_CLASS(STRING) = "{c}", "{c}"\n'  # type: ignore[method-assign]
        for backend, window in ((wayland, wid), (x11, 1)):
            with pytest.raises(Refused):
                HandsServer(backend)._refuse_if_blocked(window)
