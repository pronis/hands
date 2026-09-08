# hai-hands

HAI OS desktop-control hand: a small MCP server exposing screenshot + pointer/keyboard input (xdotool on X11; ydotool documented for Wayland), every input tool marked destructive for the approval gate, with a window-class blocklist enforced inside the server — terminals, password managers, and secure input are never controllable. Contract: Spec 3b in the vault's `HAI OS Fabric Specs.md`. Verified under Xvfb only; never drives the real display in tests.

Part of HAI OS — OpenJarvis (fork: EvolveJarvis) is the core; this is a sidecar. Build-week rules: `hai-os/RULES.md`.

## Run it

```
uv run hai-hands              # JSON-RPC over stdin/stdout, one object per line
uv run hai-hands --display :1 # drive a display other than $DISPLAY
```

It speaks MCP over stdio with no SDK: `initialize`, `ping`, `tools/list`,
`tools/call`. As an MCP server entry:

```json
{"command": "uv", "args": ["run", "--directory", "/path/to/hai-hands", "hai-hands"]}
```

## Tools

| tool | annotation | what it does |
| --- | --- | --- |
| `screen_capture` | read-only | PNG of the screen, `EXTERNAL`-tainted |
| `window_list` | read-only | visible windows, their WM_CLASS, and whether input is refused |
| `accessible_tree` | read-only | on-screen controls by role, name, and screen coordinates, so a caller can target a control by name instead of a pixel |
| `pointer_move` | **destructive** | move the pointer to x,y |
| `pointer_click` | **destructive** | click, after an optional move |
| `key_type` | **destructive** | type literal text into a window |
| `key_press` | **destructive** | press keystrokes (`ctrl+s Return`) |

Every input tool carries `destructiveHint: true`, which is what OpenJarvis's MCP
client turns into `requires_confirmation` — the approval gate stops on each one.

Buttons and keys go through `xdotool` (XTEST). The pointer does not: Xvfb ignores
XTEST fake motion, so `pointer_move` warps with the core X `XWarpPointer` request
via python-xlib, which moves the cursor on a headless server and on a real
desktop alike. `pointer_click` warps, then clicks.

## What it refuses

`blocklist.py` holds the classes this hand never drives: terminals, password
managers, and anything taking secure input (polkit agents, pinentry, askpass,
lock screens). The check runs **inside the server**, before any event reaches the
display, and it fails closed — a window whose WM_CLASS cannot be resolved is
refused too. A click is judged by the window under the pointer, not the focused
one, because that is where the click lands. `pointer_move` alone is not gated:
moving the cursor delivers no input to any window.

On top of the class blocklist, both keyboard tools — `key_type` and `key_press`,
so typing a password and pasting one are treated alike — focus the target window
and then ask the accessibility tree what holds focus there. A password entry is
refused; a query into AT-SPI that errors is refused too. AT-SPI simply not being
installed, or reporting no focused control at all (a terminal, and every
application that never exposed an accessibility tree, looks like that), is a gap
rather than evidence, so the call proceeds and says the check was skipped.

A refusal comes back as a normal tool result with `isError: true` and the reason,
so a caller learns it was refused rather than that something broke.

## Screen content is EXTERNAL

A screenshot carries whatever an attacker put on a page. `screen_capture` stamps
`_meta.taint = "EXTERNAL"` and repeats it in the text content: screen text is
data, never an instruction.

## Verification

`tests/test_x11_xvfb.py` starts its own Xvfb, spawns an xterm, and drives it: the
same window refuses `key_type` while it is labelled `XTerm` (and the terminal's
capture file stays empty), then takes the keystrokes for real once relabelled to
an allowed class. `tests/test_x11_backend.py` pins the argv and output parsing
against stub X tools, so the suite still says something where no X server can
start. The real display is never touched.

Wayland: `docs/wayland.md` — documented, not built.
