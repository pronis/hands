"""Tree flattening and node matching against a fake accessible, never a live bus."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field

from pronis_hands.a11y import (
    PASSWORD_ROLE,
    AccessibleNode,
    _flatten,
    find_node,
)


@dataclass
class FakeAccessible:
    """Enough of an Atspi.Accessible to drive `_flatten`."""

    role: str
    name: str
    extents: tuple[int, int, int, int] = (0, 0, 0, 0)
    focused: bool = False
    children: list[FakeAccessible] = field(default_factory=list)


def _walk(root: FakeAccessible) -> list[AccessibleNode]:
    return _flatten(
        root,
        get_children=lambda acc: acc.children,
        get_role=lambda acc: acc.role,
        get_name=lambda acc: acc.name,
        get_extents=lambda acc: acc.extents,
        is_focused=lambda acc: acc.focused,
    )


def test_flatten_walks_every_descendant_in_screen_coordinates():
    tree = FakeAccessible(
        "frame",
        "Main Window",
        (0, 0, 800, 600),
        children=[
            FakeAccessible("push button", "OK", (10, 20, 80, 30)),
            FakeAccessible(
                "panel",
                "",
                (0, 50, 800, 500),
                children=[FakeAccessible("text", "Search", (5, 55, 200, 24), focused=True)],
            ),
        ],
    )
    nodes = _walk(tree)
    assert [n.role for n in nodes] == ["frame", "push button", "panel", "text"]
    ok = next(n for n in nodes if n.name == "OK")
    assert (ok.x, ok.y, ok.width, ok.height) == (10, 20, 80, 30)
    search = next(n for n in nodes if n.name == "Search")
    assert search.focused is True
    assert ok.focused is False


def test_flatten_on_a_leaf_returns_one_node():
    assert _walk(FakeAccessible("label", "hi", (1, 2, 3, 4))) == [
        AccessibleNode("label", "hi", 1, 2, 3, 4, False)
    ]


def test_flatten_skips_a_child_that_does_not_resolve_and_keeps_its_siblings():
    # Atspi legitimately returns None for a child index that doesn't
    # resolve; one bad index must not lose the rest of the tree.
    tree = FakeAccessible(
        "frame",
        "Main Window",
        (0, 0, 800, 600),
        children=[FakeAccessible("push button", "OK", (10, 20, 80, 30)), None],
    )
    nodes = _walk(tree)
    assert [n.role for n in nodes] == ["frame", "push button"]


def test_find_node_matches_by_role_and_name_and_returns_the_centre():
    nodes = [
        AccessibleNode("push button", "Cancel", 0, 0, 60, 20),
        AccessibleNode("push button", "OK", 100, 200, 80, 40),
    ]
    assert find_node(nodes, name="OK") == (100 + 40, 200 + 20)
    assert find_node(nodes, role="push button", name="Cancel") == (30, 10)


def test_find_node_returns_none_when_nothing_matches():
    assert find_node([AccessibleNode("label", "hi", 0, 0, 1, 1)], name="OK") is None


def test_find_node_on_an_empty_tree_is_none():
    assert find_node([], role=PASSWORD_ROLE) is None


def test_password_role_matches_atspis_own_name_for_a_password_entry():
    node = AccessibleNode(PASSWORD_ROLE, "Password", 0, 0, 10, 10)
    assert find_node([node], role=PASSWORD_ROLE) == (5, 5)


def test_accessible_tree_raises_unavailable_when_gi_cannot_be_imported():
    # A subprocess, not `monkeypatch.setitem(sys.modules, "gi", None)`: the
    # latter mutates process-wide import state, and pytest collects every
    # test module before running any of them, so a module imported earlier
    # in the run may already hold a live reference to the real `gi` this
    # would clobber. A fresh interpreter can force `gi` unavailable with no
    # way for that to touch this process's own import state, so a test
    # collected later can never inherit it.
    script = (
        "import sys; sys.modules['gi'] = None\n"
        "from pronis_hands.a11y import A11yUnavailable, accessible_tree\n"
        "try:\n"
        "    accessible_tree()\n"
        "except A11yUnavailable:\n"
        "    print('raised')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "raised", result.stdout + result.stderr
