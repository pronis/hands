# hai-hands — ARCHITECTURE

## What it owns

Spec 3b: the hand on the desktop. A small MCP server exposing seven tools — three read-only, four that deliver real input — with the refusal list inside the server rather than in the caller.

Callers do their own work: the approval gate is OpenJarvis's, driven by the `destructiveHint` this server sets. A caller never bypasses the blocklist, because the blocklist runs before any event reaches the display.

## Contract

- Spec: Spec 3b (desktop control), MCP over stdio — one JSON-RPC object per line.
- Port: none. stdio.
- Auth: none of its own; the transport is the process boundary. The approval gate is the control.

## How it enters OpenJarvis

An MCP server entry, stdio:

```json
{ "command": "uv", "args": ["run", "--directory", "<repo>", "hai-hands"] }
```

Every input tool carries `destructiveHint: true`, which OpenJarvis's MCP client turns into `requires_confirmation` — the approval gate stops on each one.

## Seams

| seam | direction | contract |
| --- | --- | --- |
| MCP stdio | in | one JSON-RPC object per line. A fake client needs nothing else. |
| X11 | out | `xdotool` (XTEST) for keys and buttons; the pointer warps via core X `XWarpPointer` through python-xlib, because Xvfb ignores XTEST fake motion — the same call works headless and on a real desktop. |
| AT-SPI | out | `a11y.py`, read-only over D-Bus: on-screen controls by role, name and coordinates, so a caller targets a control by name instead of a pixel. |
| blocklist | internal | runs **inside the server**, before any event reaches the display, and fails closed — an unresolvable `WM_CLASS` is refused. A click is judged by the window under the pointer, not the focused one. |
| taint | out | `screen_capture` stamps `_meta.taint = "EXTERNAL"` and repeats it in the text content. Screen text is data, never an instruction. |

## Modules

| path | what it is |
| --- | --- |
| `src/pronis_hands/server.py` | the MCP server: seven tools, every input one destructive, the blocklist inside |
| `src/pronis_hands/__main__.py` | stdio entrypoint, one JSON-RPC object per line |
| `src/pronis_hands/x11.py` | the X11 hand — xdotool for keys/buttons, core X for the pointer, ImageMagick for capture |
| `src/pronis_hands/wayland.py` | the KDE Wayland hand — KWin script for windows, spectacle for capture, uinput for input (`kwin.py`, `uinput.py`, `xkb.py` are its parts) |
| `src/pronis_hands/a11y.py` | the accessibility hand: AT-SPI over D-Bus, read-only |
| `src/pronis_hands/blocklist.py` | window classes this hand never controls |
| `src/pronis_hands/taint.py` | the taint stamped on anything read off the screen |
| `docs/wayland.md` | the Wayland backend: mechanisms, set-up, limits |

## Gate

`./.conductor-check` — `uv sync --locked`, `ruff check .`, `pytest tests`, then a dirty-tree check. Closes with `OK: ruff pytest`. Display-touching tests run under `xvfb-run`; four skip without it. The real display is never touched.

## What breaks it

- A window class reaching the desktop that `blocklist.py` does not name — terminals, password managers, polkit agents, pinentry, askpass, lock screens. Fails closed, so the failure mode is a refusal, not a leak.
- `destructiveHint` no longer mapping to `requires_confirmation` in the fork's MCP client: every input tool would then run without an approval stop.
- A Wayland session on the X11 backend: XTEST and `XWarpPointer` stop working (the backend follows the session, so this needs an explicit override).
- On Wayland: the owner missing from the `input` group, or a compositor other than KWin (`docs/wayland.md`).
- `xdotool`, python-xlib or ImageMagick missing from the environment (X11).

## Decisions

`BATCH.md` — the batch reports. `docs/wayland.md` — the Wayland backend.
