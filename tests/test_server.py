"""The MCP surface: annotations, taint, and the blocklist stopping a call dead."""

import base64
import io
import json

import pytest
from fakes import PNG, FakeBackend

from pronis_hands import a11y
from pronis_hands.__main__ import serve
from pronis_hands.server import INPUT_TOOLS, TOOLS, HandsServer
from pronis_hands.taint import TAINT

ALLOWED = 1001
TERMINAL = 2002
UNKNOWN = 3003


@pytest.fixture
def backend():
    return FakeBackend(classes={ALLOWED: ("editor", "Editor"), TERMINAL: ("xterm", "XTerm")})


def _focused_on(role: str = "text", name: str = "field") -> list[a11y.AccessibleNode]:
    """A canned tree with one ordinary focused control — a working, non-password desktop."""
    return [a11y.AccessibleNode(role, name, 0, 0, 10, 10, focused=True)]


@pytest.fixture
def server(backend):
    return HandsServer(backend, accessible_tree=_focused_on)


def call(server, name, **args):
    return server.call_tool(name, args)


# -- annotations ------------------------------------------------------------


def test_every_input_tool_is_marked_destructive():
    by_name = {t["name"]: t for t in TOOLS}
    assert INPUT_TOOLS <= set(by_name)
    for name in INPUT_TOOLS:
        annotations = by_name[name]["annotations"]
        assert annotations["destructiveHint"] is True, name
        assert annotations["readOnlyHint"] is False, name


def test_reading_tools_are_marked_read_only():
    by_name = {t["name"]: t for t in TOOLS}
    for name in ("screen_capture", "window_list"):
        assert by_name[name]["annotations"] == {
            **by_name[name]["annotations"],
            "readOnlyHint": True,
            "destructiveHint": False,
        }


def test_tools_list_carries_schema_and_annotations(server):
    result = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]
    assert {t["name"] for t in result["tools"]} == {t["name"] for t in TOOLS}
    for tool in result["tools"]:
        assert tool["inputSchema"]["type"] == "object"
        assert "destructiveHint" in tool["annotations"]


# -- the blocklist, inside the server ---------------------------------------


def test_typing_into_a_terminal_is_refused_and_nothing_is_sent(server, backend):
    result = call(server, "key_type", text="rm -rf ~", window=TERMINAL)
    assert result["isError"] is True
    assert "refused" in result["content"][0]["text"]
    assert "terminal" in result["content"][0]["text"]
    assert backend.calls == []


def test_keys_into_a_password_manager_are_refused(server, backend):
    backend.classes[4004] = ("keepassxc", "KeePassXC")
    result = call(server, "key_press", keys="ctrl+c", window=4004)
    assert result["isError"] is True
    assert "password manager" in result["content"][0]["text"]
    assert backend.calls == []


def test_unresolvable_class_is_refused(server, backend):
    result = call(server, "key_type", text="hi", window=UNKNOWN)
    assert result["isError"] is True
    assert "could not be resolved" in result["content"][0]["text"]
    assert backend.calls == []


def test_typing_into_an_ordinary_window_works(server, backend):
    result = call(server, "key_type", text="hello", window=ALLOWED)
    assert result["isError"] is False
    assert backend.calls == [("focus", ALLOWED), ("type_text", "hello")]


def test_the_focused_window_is_the_default_target(server, backend):
    backend.focused = TERMINAL
    assert call(server, "key_type", text="x")["isError"] is True
    backend.focused = ALLOWED
    assert call(server, "key_type", text="x")["isError"] is False
    assert ("type_text", "x") in backend.calls


def test_click_asks_about_the_window_under_the_pointer(server, backend):
    backend.under_pointer = TERMINAL
    result = call(server, "pointer_click", button=1, x=10, y=20)
    assert result["isError"] is True
    assert ("move_pointer", 10, 20) in backend.calls
    assert not any(c[0] == "click" for c in backend.calls)

    backend.under_pointer = ALLOWED
    assert call(server, "pointer_click", button=1)["isError"] is False
    assert ("click", 1) in backend.calls


def test_click_on_nothing_is_refused(server, backend):
    backend.under_pointer = None
    result = call(server, "pointer_click", button=1)
    assert result["isError"] is True
    assert not any(c[0] == "click" for c in backend.calls)


def test_pointer_move_alone_needs_no_window(server, backend):
    assert call(server, "pointer_move", x=5, y=6)["isError"] is False
    assert backend.calls == [("move_pointer", 5, 6)]


def test_window_list_marks_which_windows_are_refused(server):
    text = call(server, "window_list")["content"][0]["text"]
    assert "input=allowed" in text
    assert "input=refused" in text


# -- accessibility -----------------------------------------------------------


def test_accessible_tree_reports_the_controls_on_screen(backend):
    nodes = [
        a11y.AccessibleNode("push button", "OK", 10, 20, 80, 30),
        a11y.AccessibleNode("text", "Search", 5, 55, 200, 24, focused=True),
    ]
    server = HandsServer(backend, accessible_tree=lambda: nodes)
    result = call(server, "accessible_tree")
    assert result["isError"] is False
    text = result["content"][0]["text"]
    assert "OK" in text and "Search" in text and "focused" in text


def test_accessible_tree_reports_an_empty_toolkit_plainly_not_as_an_error(backend):
    server = HandsServer(backend, accessible_tree=lambda: [])
    result = call(server, "accessible_tree")
    assert result["isError"] is False
    assert "no accessible controls" in result["content"][0]["text"]


def test_accessible_tree_reports_an_unreachable_bus_as_an_error(backend):
    def broken():
        raise a11y.A11yError("no session bus")

    server = HandsServer(backend, accessible_tree=broken)
    result = call(server, "accessible_tree")
    assert result["isError"] is True
    assert "no session bus" in result["content"][0]["text"]


# Both key tools deliver keystrokes into the focused control, so both are
# gated by the same guard: typing a password and pasting one with ctrl+v land
# in the same field.
KEY_TOOLS = [("key_type", {"text": "hunter2"}), ("key_press", {"keys": "ctrl+v"})]


@pytest.mark.parametrize(("tool", "args"), KEY_TOOLS)
def test_key_input_into_a_focused_password_entry_is_refused(backend, tool, args):
    nodes = [a11y.AccessibleNode(a11y.PASSWORD_ROLE, "Password", 0, 0, 10, 10, focused=True)]
    server = HandsServer(backend, accessible_tree=lambda: nodes)
    result = call(server, tool, window=ALLOWED, **args)
    assert result["isError"] is True
    assert "password entry" in result["content"][0]["text"]
    # AT-SPI only reports FOCUSED for a window that holds real input focus,
    # so the guard must focus the window before it can read it — a refusal
    # still leaves focus moved, but nothing is ever delivered.
    assert backend.calls == [("focus", ALLOWED)]


@pytest.mark.parametrize(("tool", "args"), KEY_TOOLS)
def test_key_input_is_refused_when_the_accessibility_bus_is_unreachable(backend, tool, args):
    def broken():
        raise a11y.A11yError("no session bus")

    server = HandsServer(backend, accessible_tree=broken)
    result = call(server, tool, window=ALLOWED, **args)
    assert result["isError"] is True
    assert "accessibility check unavailable" in result["content"][0]["text"]
    assert backend.calls == [("focus", ALLOWED)]


def test_typing_proceeds_when_nothing_is_reported_as_focused(backend):
    # A terminal, and most apps that never expose an accessibility tree, look
    # exactly like "nothing focused" while accessibility is on — that is not
    # evidence of a hidden password field, so the WM_CLASS blocklist is the
    # floor here, not a refusal.
    server = HandsServer(backend, accessible_tree=lambda: [])
    result = call(server, "key_type", text="hi", window=ALLOWED)
    assert result["isError"] is False
    assert "password check skipped" in result["content"][0]["text"]
    assert backend.calls == [("focus", ALLOWED), ("type_text", "hi")]


def test_typing_into_a_blocked_window_is_still_refused_when_nothing_is_focused(backend):
    server = HandsServer(backend, accessible_tree=lambda: [])
    result = call(server, "key_type", text="hi", window=TERMINAL)
    assert result["isError"] is True
    assert "terminal" in result["content"][0]["text"]
    assert backend.calls == []


@pytest.mark.parametrize(("tool", "args"), KEY_TOOLS)
def test_key_input_still_works_when_at_spi_itself_is_unavailable(backend, tool, args):
    # A missing library is a gap, not a bus failure: the check is skipped and
    # the keys still land, on both key tools.
    def unavailable():
        raise a11y.A11yUnavailable("AT-SPI is not available: No module named 'gi'")

    server = HandsServer(backend, accessible_tree=unavailable)
    result = call(server, tool, window=ALLOWED, **args)
    assert result["isError"] is False
    assert "skipped" in result["content"][0]["text"]


def test_typing_still_works_when_at_spi_itself_is_unavailable(backend):
    # A missing library is a gap, not a bus failure: the check is skipped, the
    # WM_CLASS blocklist still gates the call, and the keys still land.
    def unavailable():
        raise a11y.A11yUnavailable("AT-SPI is not available: No module named 'gi'")

    server = HandsServer(backend, accessible_tree=unavailable)
    result = call(server, "key_type", text="hi", window=ALLOWED)
    assert result["isError"] is False
    assert "skipped" in result["content"][0]["text"]
    assert backend.calls == [("focus", ALLOWED), ("type_text", "hi")]


def test_typing_into_a_blocked_window_is_still_refused_when_at_spi_is_unavailable(backend):
    def unavailable():
        raise a11y.A11yUnavailable("AT-SPI is not available: No module named 'gi'")

    server = HandsServer(backend, accessible_tree=unavailable)
    result = call(server, "key_type", text="hi", window=TERMINAL)
    assert result["isError"] is True
    assert "terminal" in result["content"][0]["text"]
    assert backend.calls == []


# -- taint ------------------------------------------------------------------


def test_screenshots_are_external_tainted(server):
    result = call(server, "screen_capture")
    image, note = result["content"]
    assert base64.b64decode(image["data"]) == PNG
    assert image["mimeType"] == "image/png"
    assert result["_meta"]["taint"] == TAINT == "EXTERNAL"
    assert TAINT in note["text"]


# -- protocol ---------------------------------------------------------------


def test_initialize_reports_tool_capability(server):
    result = server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
    assert result["result"]["serverInfo"]["name"] == "hai-hands"
    assert "tools" in result["result"]["capabilities"]


def test_notifications_get_no_answer(server):
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_unknown_method_and_tool_are_errors(server):
    assert server.handle({"jsonrpc": "2.0", "id": 1, "method": "nope"})["error"]["code"] == -32601
    bad = server.handle(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "fly"}}
    )
    assert bad["error"]["code"] == -32602


def test_bad_arguments_come_back_as_tool_errors_not_crashes(server):
    assert call(server, "key_type", text=7, window=ALLOWED)["isError"] is True
    assert call(server, "pointer_move", x="left", y=2)["isError"] is True


def test_stdio_loop_answers_one_json_line_per_request(server):
    stdin = io.StringIO(
        '{"jsonrpc":"2.0","id":1,"method":"initialize"}\n'
        '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        "not json\n"
        '{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n'
    )
    stdout = io.StringIO()
    serve(server, stdin, stdout)
    answers = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert [a.get("id") for a in answers] == [1, None, 2]
    assert answers[1]["error"]["code"] == -32700
    assert len(answers[2]["result"]["tools"]) == len(TOOLS)
