# Batch reports

One section per conductor batch that touched this repo: what landed, what could
not be verified and why, what the next batch may build on, and what waits on a
decision only the owner can take.

## Batch H (hands) — Spec 3b desktop-control MCP server — 2026-09-04

### What landed

| commit | what |
| --- | --- |
| `e1208a5` | the server itself: six MCP tools over stdio JSON-RPC, xdotool for keys and buttons, core-X `XWarpPointer` for the pointer, the window-class blocklist enforced inside the server, `EXTERNAL` taint on screenshots |
| `710da59` | the H1 line in `PROGRESS.md` |

Supporting commits from before this batch, still load-bearing: `7af6521`
(the `.conductor-check` gate) and `63b16ce` (that gate ignoring the character
devices a task's sandbox bind-mounts over denied dotfiles, so a task can run
the gate itself).

### Verified on 2026-09-04, after every commit above

- The repo gate, `./.conductor-check`: `57 passed, 4 skipped`, closing line
  `OK: ruff pytest`.
- `tests/test_x11_backend.py` — 17 passed. This is the argv-and-parsing contract
  against stub X tools, including that two pointer moves share one X connection
  and never close it (the bug H1 was restored to fix).
- `tests/test_blocklist.py` — 22 passed. `tests/test_server.py` — 18 passed.
- Every input tool is destructive, read off the real stdio wire from a
  `python -m hai_hands` subprocess: `tools/list` returns
  `destructiveHint=True, readOnlyHint=False` for `pointer_move`,
  `pointer_click`, `key_type` and `key_press`, and
  `destructiveHint=False, readOnlyHint=True` for `screen_capture` and
  `window_list`.
- The blocklist refuses a blocked class and sends nothing: against a window
  labelled `xterm`, `key_type`, `key_press` and `pointer_click` each come back
  `isError=True` with `refused: window 7: 'xterm' is a terminal`, and the
  backend recorded zero calls. The same `key_type` against an allowed class
  goes through as `focus` then `type_text`.

### What stays unverified, and why

**The Xvfb end-to-end run — spawn a window, drive it, assert the effect —
could not be re-run.** `tests/test_x11_xvfb.py` skipped all four of its tests
with `could not start an Xvfb`. The cause is the task sandbox, not this repo: an
X server writes its lock file and its listening socket under `/tmp`, and both
paths are read-only there.

```
Fatal server error:
(EE) Could not create lock file in /tmp/.tX91-lock
$ touch /tmp/.X11-unix/probe
touch: cannot touch '/tmp/.X11-unix/probe': Read-only file system
```

`Xvfb -nolock` does not help (`the -nolock option can only be used by root`),
and this build has no option to move either path. The suite does run for the
conductor's own gate, which is unsandboxed: commits `e1208a5` and `710da59`
stand in history, so it passed there when they landed, and no source file has
changed since. That is evidence, not a re-run — the assertion has not been
observed holding today.

The fixture's skip message says only `could not start an Xvfb`; it swallows the
server's own error. A future reader of a skipped run cannot tell a missing
Xvfb from an unwritable `/tmp`.

### What later batches may rely on

- **The wire contract.** `initialize`, `ping`, `tools/list`, `tools/call`, one
  JSON object per line — what OpenJarvis's `StdioTransport` already speaks, so
  the engine's MCP client reads this server with no adapter.
- **`destructiveHint` is the approval gate's input.** Anything added here that
  delivers input to a window must carry it, or the gate will not stop on it.
- **Refusals arrive as tool results with `isError: true`**, never as JSON-RPC
  errors, so a caller can tell "refused" from "broken".
- **Screenshots are `EXTERNAL`-tainted** in `_meta.taint` and repeated in the
  text content. A consumer that treats screen text as instruction is the bug.
- **The blocklist fails closed** — an unresolvable WM_CLASS is refused like a
  blocked one — and a click is judged by the window under the pointer, not the
  focused one.
- Wayland is documented in `docs/wayland.md`, not built. Anything needing it
  starts there.

### Decisions only the owner can take

- **Wayland.** `ydotool` needs a uinput device and therefore a udev rule or
  group membership, i.e. sudo on the machine. Building the Wayland hand is
  blocked on that call; X11 alone covers the current desktop.
- **Whether the blocklist stays a fixed list.** It is compiled in, with no
  owner-facing knob by design. A user-editable allow/deny file is a knob the
  owner must learn, so it waits for a real need rather than being added on
  suspicion.
- **Whether a task sandbox that cannot start an X server should keep being
  handed GUI verification.** Today the only real-display assertion in this repo
  is observable to the unsandboxed gate and to nobody else.
