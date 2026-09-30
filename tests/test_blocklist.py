"""The blocklist itself: what it refuses, and that it fails closed."""

import pytest

from hai_hands import blocklist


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
