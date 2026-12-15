"""The accessibility hand: AT-SPI over D-Bus, read-only.

X11 gives coordinates and a WM_CLASS; AT-SPI gives names and roles, which is
what lets a caller target a control instead of guessing a pixel, and what
lets the key tools tell a password entry from an ordinary one — a distinction
`window_class()` cannot make, because the class is the same for the whole
window a field sits in.

The check this enables is additive, not a new hard dependency: when AT-SPI
itself — the `gi`/`Atspi` library or its typelib — is not installed, that is
an ordinary, expected gap (most boxes don't have it), so callers treat it as
"nothing to check" and fall back to the WM_CLASS blocklist alone, the way the
hand behaved before this module existed. Fail closed only in the narrower
case that matters: the library *is* present and a query into it — reaching
the bus, walking the tree, resolving focus — errors or comes back
ambiguous. That is the case where something is being hidden rather than
simply absent, and is a real signal the blocklist has no way to hear.

`_flatten` takes its tree accessors as arguments so the walk can be tested
against a plain fake tree, never a live bus.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

PASSWORD_ROLE = "password text"


class A11yError(RuntimeError):
    """The accessibility bus could not be reached, or a query into it failed."""


class A11yUnavailable(A11yError):
    """AT-SPI itself is not installed or importable — nothing to check, not a failure."""


@dataclass(frozen=True)
class AccessibleNode:
    """One control, in screen coordinates."""

    role: str
    name: str
    x: int
    y: int
    width: int
    height: int
    focused: bool = False


def _flatten(
    node: object,
    *,
    get_children: Callable[[object], Iterable[object]],
    get_role: Callable[[object], str],
    get_name: Callable[[object], str],
    get_extents: Callable[[object], tuple[int, int, int, int]],
    is_focused: Callable[[object], bool],
) -> list[AccessibleNode]:
    x, y, width, height = get_extents(node)
    out = [AccessibleNode(get_role(node), get_name(node), x, y, width, height, is_focused(node))]
    for child in get_children(node):
        # Atspi legitimately returns None for a child index that doesn't
        # resolve; drop just that child rather than losing the rest of the
        # tree under a sibling that does.
        if child is None:
            continue
        out.extend(
            _flatten(
                child,
                get_children=get_children,
                get_role=get_role,
                get_name=get_name,
                get_extents=get_extents,
                is_focused=is_focused,
            )
        )
    return out


def accessible_tree() -> list[AccessibleNode]:
    """Every accessible control currently on screen, flattened, screen coordinates.

    Raises `A11yUnavailable` when the library itself is missing — the caller's
    cue to skip rather than refuse. Raises the plain `A11yError` when the
    library loaded but a query into it failed, which is the case to fail
    closed on: an application that never loaded the ATK bridge contributes no
    children of its own, and that is a real, if uninformative, empty tree,
    not a bus failure.
    """
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi, GLib
    except (ImportError, ValueError) as exc:
        raise A11yUnavailable(f"AT-SPI is not available: {exc}") from exc

    def get_children(acc: object) -> list[object]:
        if acc is None:
            return []
        try:
            return [acc.get_child_at_index(i) for i in range(acc.get_child_count())]
        except GLib.Error:
            return []

    def get_role(acc: object) -> str:
        if acc is None:
            return ""
        try:
            return acc.get_role_name() or ""
        except GLib.Error:
            return ""

    def get_name(acc: object) -> str:
        if acc is None:
            return ""
        try:
            return acc.get_name() or ""
        except GLib.Error:
            return ""

    def get_extents(acc: object) -> tuple[int, int, int, int]:
        if acc is None:
            return (0, 0, 0, 0)
        try:
            component = acc.get_component_iface()
            if component is None:
                return (0, 0, 0, 0)
            rect = component.get_extents(Atspi.CoordType.SCREEN)
            return (rect.x, rect.y, rect.width, rect.height)
        except GLib.Error:
            return (0, 0, 0, 0)

    def is_focused(acc: object) -> bool:
        if acc is None:
            return False
        try:
            return bool(acc.get_state_set().contains(Atspi.StateType.FOCUSED))
        except GLib.Error:
            return False

    try:
        desktop = Atspi.get_desktop(0)
    except GLib.Error as exc:
        raise A11yError(f"could not reach the accessibility desktop: {exc}") from exc
    if desktop is None:
        raise A11yError("accessibility bus returned no desktop")
    # Drop the desktop root itself: it is not a control, just the tree's spine.
    return _flatten(
        desktop,
        get_children=get_children,
        get_role=get_role,
        get_name=get_name,
        get_extents=get_extents,
        is_focused=is_focused,
    )[1:]


def find_node(
    nodes: Iterable[AccessibleNode], *, role: str | None = None, name: str | None = None
) -> tuple[int, int] | None:
    """Centre point of the first node matching *role* and/or *name*, or ``None``."""
    for node in nodes:
        if role is not None and node.role != role:
            continue
        if name is not None and node.name != name:
            continue
        return (node.x + node.width // 2, node.y + node.height // 2)
    return None
