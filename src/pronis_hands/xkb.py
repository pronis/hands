"""Keysym to (evdev keycode, modifiers) through the active keyboard layout, via libxkbcommon.

uinput speaks physical keys, the caller speaks characters and keysym names
(`a`, `Return`, `@`). On a Belgian azerty layout `a` sits where a US keyboard has
`q`, so the mapping is read from the layout the compositor is really using
rather than assumed.
"""

from __future__ import annotations

import ctypes
import ctypes.util
from dataclasses import dataclass

from pronis_hands.x11 import BackendError

# evdev codes for the modifiers a level can need, and for the spec's modifier words.
KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_LEFTALT, KEY_RIGHTALT, KEY_LEFTMETA = 29, 42, 56, 100, 125
MODIFIER_WORDS = {
    "ctrl": KEY_LEFTCTRL,
    "control": KEY_LEFTCTRL,
    "shift": KEY_LEFTSHIFT,
    "alt": KEY_LEFTALT,
    "super": KEY_LEFTMETA,
    "meta": KEY_LEFTMETA,
    "win": KEY_LEFTMETA,
}
# ponytail: levels 0-3 only (plain, Shift, AltGr, Shift+AltGr), with AltGr taken
# to be Right Alt — true of `be` and every common European layout. A layout whose
# ISO_Level3_Shift lives elsewhere, or a symbol only on level 4+, is refused;
# upgrade is xkb_keymap_key_get_mods_for_level plus a modifier-to-key lookup.
_LEVEL_MODS = ((), (KEY_LEFTSHIFT,), (KEY_RIGHTALT,), (KEY_LEFTSHIFT, KEY_RIGHTALT))
_XKB_KEYSYM_CASE_INSENSITIVE = 1

_lib = None


def _xkb():
    global _lib
    if _lib is None:
        path = ctypes.util.find_library("xkbcommon")
        if path is None:
            raise BackendError("libxkbcommon is not installed")
        lib = ctypes.CDLL(path)
        vp, u32 = ctypes.c_void_p, ctypes.c_uint32
        lib.xkb_context_new.restype = vp
        lib.xkb_context_new.argtypes = [ctypes.c_int]
        lib.xkb_keymap_new_from_names.restype = vp
        lib.xkb_keymap_new_from_names.argtypes = [vp, vp, ctypes.c_int]
        lib.xkb_keymap_min_keycode.restype = u32
        lib.xkb_keymap_min_keycode.argtypes = [vp]
        lib.xkb_keymap_max_keycode.restype = u32
        lib.xkb_keymap_max_keycode.argtypes = [vp]
        lib.xkb_keymap_num_levels_for_key.restype = u32
        lib.xkb_keymap_num_levels_for_key.argtypes = [vp, u32, u32]
        lib.xkb_keymap_key_get_syms_by_level.restype = ctypes.c_int
        lib.xkb_keymap_key_get_syms_by_level.argtypes = [
            vp,
            u32,
            u32,
            u32,
            ctypes.POINTER(ctypes.POINTER(u32)),
        ]
        lib.xkb_keysym_from_name.restype = u32
        lib.xkb_keysym_from_name.argtypes = [ctypes.c_char_p, ctypes.c_int]
        lib.xkb_utf32_to_keysym.restype = u32
        lib.xkb_utf32_to_keysym.argtypes = [u32]
        _lib = lib
    return _lib


class _RuleNames(ctypes.Structure):
    _fields_ = [(f, ctypes.c_char_p) for f in ("rules", "model", "layout", "variant", "options")]


@dataclass(frozen=True)
class Chord:
    """Press `modifiers`, tap `key`, release: evdev keycodes."""

    key: int
    modifiers: tuple[int, ...] = ()


class Keymap:
    """The keysyms one layout can produce, each with the first key and level that makes it."""

    def __init__(self, layout: str, variant: str = "") -> None:
        lib = _xkb()
        ctx = lib.xkb_context_new(0)
        names = _RuleNames(b"evdev", b"pc105", layout.encode(), variant.encode(), b"")
        keymap = lib.xkb_keymap_new_from_names(ctx, ctypes.byref(names), 0)
        if not keymap:
            raise BackendError(f"no xkb keymap for layout {layout!r} variant {variant!r}")
        self._by_sym: dict[int, Chord] = {}
        first, last = lib.xkb_keymap_min_keycode(keymap), lib.xkb_keymap_max_keycode(keymap)
        for keycode in range(first, last + 1):
            levels = min(lib.xkb_keymap_num_levels_for_key(keymap, keycode, 0), len(_LEVEL_MODS))
            for level in range(levels):
                syms = ctypes.POINTER(ctypes.c_uint32)()
                got = lib.xkb_keymap_key_get_syms_by_level
                n = got(keymap, keycode, 0, level, ctypes.byref(syms))
                if n == 1:  # a level that yields several keysyms is no plain character
                    self._by_sym.setdefault(syms[0], Chord(keycode - 8, _LEVEL_MODS[level]))

    def chord_for_name(self, name: str) -> Chord:
        """The chord for a keysym name as xdotool spells it (`Return`, `a`, `F5`)."""
        sym = _xkb().xkb_keysym_from_name(name.encode(), _XKB_KEYSYM_CASE_INSENSITIVE)
        return self._chord(sym, name)

    def chord_for_char(self, char: str) -> Chord:
        return self._chord(_xkb().xkb_utf32_to_keysym(ord(char)), repr(char))

    def _chord(self, sym: int, label: str) -> Chord:
        chord = self._by_sym.get(sym) if sym else None
        if chord is None:
            raise BackendError(f"{label} is not on the active keyboard layout")
        return chord
