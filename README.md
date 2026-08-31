# hai-hands

HAI OS desktop-control hand: a small MCP server exposing screenshot + pointer/keyboard input (xdotool on X11; ydotool documented for Wayland), every input tool marked destructive for the approval gate, with a window-class blocklist enforced inside the server — terminals, password managers, and secure input are never controllable. Contract: Spec 3b in the vault's `HAI OS Fabric Specs.md`. Verified under Xvfb only; never drives the real display in tests.

Part of HAI OS — OpenJarvis (fork: EvolveJarvis) is the core; this is a sidecar. Build-week rules: `nexus/docs/week/RULES.md`.
