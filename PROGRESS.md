# Progress

- 2026-09-04 hands | H1 Spec 3b desktop-control MCP server | done | Server restored from tag h1-attempt2-good with its one bug fixed — X11Backend now holds a single persistent X connection, since closing it after a warp re-centres the pointer under Xvfb | e1208a5
- 2026-09-06 hands | AT-SPI password check corrected to additive | done | Re-applied 9ed6818's accessible-tree read and key_type refusal, splitting A11yUnavailable (library missing → skip, blocklist-only, noted+logged once) from A11yError (library present but query failed → still refuse) so a missing AT-SPI no longer refuses every keystroke; gate: "OK: ruff pytest" (73 passed, 7 skipped in this sandbox — Xvfb cannot start here at all, unlike the gate machine that dropped the original commit) | b84377a
