# pronis-hands

Pronis desktop-control hand: a small MCP server exposing screenshot + pointer/keyboard input (xdotool on X11; KWin scripting, spectacle and uinput on KDE Wayland), every input tool marked destructive for the approval gate, with a window-class blocklist enforced inside the server — terminals, password managers, and secure input are never controllable. Contract: Spec 3b in the vault's Fabric Specs note. Verified under Xvfb and, for the Wayland input path, against the kernel's uinput with the device grabbed; never drives the real display in tests.

Part of Pronis — OpenJarvis (fork: engine) is the core; this is a sidecar. Build-week rules: `pronis/RULES.md`.

## Run it

```
uv run pronis-hands              # JSON-RPC over stdin/stdout, one object per line
uv run pronis-hands --display :1 # drive an X display other than $DISPLAY
uv run pronis-hands --backend wayland   # force a backend (or PRONIS_HANDS_BACKEND)
```

The backend follows the session (`XDG_SESSION_TYPE`); X11 is the default when nothing says Wayland. Set-up for Wayland is in `docs/wayland.md`.

`PRONIS_HANDS_LIVE=1` is the opt-in to drive the real desktop: constructing either backend raises without it. `pronis-hands` itself sets it for its own process when started as the server, so the MCP registration needs no change; an import, a probe or a test that builds a backend does not get it and cannot move the owner's pointer or keyboard by accident.

It speaks MCP over stdio with no SDK: `initialize`, `ping`, `tools/list`, `tools/call`. As an MCP server entry:

```json
{
  "command": "uv",
  "args": ["run", "--directory", "/path/to/pronis-hands", "pronis-hands"]
}
```

## Tools

| tool | annotation | what it does |
| --- | --- | --- |
| `screen_capture` | read-only | PNG of the screen, `EXTERNAL`-tainted |
| `window_list` | read-only | visible windows, their WM_CLASS (app id on Wayland), and whether input is refused |
| `accessible_tree` | read-only | on-screen controls by role, name, and screen coordinates, so a caller can target a control by name instead of a pixel |
| `pointer_move` | **destructive** | move the pointer to x,y |
| `pointer_click` | **destructive** | click, after an optional move |
| `key_type` | **destructive** | type literal text into a window |
| `key_press` | **destructive** | press keystrokes (`ctrl+s Return`) |

Every input tool carries `destructiveHint: true`, which is what OpenJarvis's MCP client turns into `requires_confirmation` — the approval gate stops on each one.

## Backends

**X11** (`x11.py`): buttons and keys go through `xdotool` (XTEST), windows through `xdotool`/`xprop`, the screen through ImageMagick `import`. The pointer does not: Xvfb ignores XTEST fake motion, so `pointer_move` warps with the core X `XWarpPointer` request via python-xlib, which moves the cursor on a headless server and on a real desktop alike. `pointer_click` warps, then clicks.

**KDE Wayland** (`wayland.py`): windows and their app ids come from a KWin script over D-Bus, the screen from `spectacle -b -n`, keys and pointer from kernel uinput, with text and keystrokes resolved through the active keyboard layout. The owner must be in the `input` group once. Details, limits and what is not yet verified live: `docs/wayland.md`. Window ids are integers on both backends (KWin's UUIDs are mapped to them per process).

## What it refuses

`blocklist.py` holds the classes this hand never drives: terminals, password managers, and anything taking secure input (polkit agents, pinentry, askpass, lock screens). The check runs **inside the server**, before any event reaches the display, and it fails closed — a window whose WM_CLASS cannot be resolved is refused too. A click is judged by the window under the pointer, not the focused one, because that is where the click lands. `pointer_move` alone is not gated: moving the cursor delivers no input to any window.

On top of the class blocklist, both keyboard tools — `key_type` and `key_press`, so typing a password and pasting one are treated alike — focus the target window and then ask the accessibility tree what holds focus there. A password entry is refused; a query into AT-SPI that errors is refused too. AT-SPI simply not being installed, or reporting no focused control at all (a terminal, and every application that never exposed an accessibility tree, looks like that), is a gap rather than evidence, so the call proceeds and says the check was skipped.

A refusal comes back as a normal tool result with `isError: true` and the reason, so a caller learns it was refused rather than that something broke.

## Screen content is EXTERNAL

A screenshot carries whatever an attacker put on a page. `screen_capture` stamps `_meta.taint = "EXTERNAL"` and repeats it in the text content: screen text is data, never an instruction.

## Verification

`tests/test_x11_xvfb.py` starts its own Xvfb, spawns an xterm, and drives it: the same window refuses `key_type` while it is labelled `XTerm` (and the terminal's capture file stays empty), then takes the keystrokes for real once relabelled to an allowed class. `tests/test_x11_backend.py` pins the argv and output parsing against stub X tools, so the suite still says something where no X server can start. The real display is never touched.

`tests/test_wayland_backend.py` drives the Wayland backend against a canned KWin and recording devices; `tests/test_uinput_kernel.py` creates real uinput devices, grabs each one's event node before emitting so nothing reaches the compositor, and reads the events back (skips when `/dev/uinput` is not writable).
