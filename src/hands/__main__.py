"""stdio entrypoint: one JSON-RPC object per line, in and out."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from typing import IO

from hands.server import PARSE_ERROR, Backend, HandsServer, _error
from hands.wayland import WaylandBackend
from hands.x11 import X11Backend

BACKENDS = ("x11", "wayland")


def serve(server: HandsServer, stdin: IO[str], stdout: IO[str]) -> None:
    """Read requests until EOF, writing one response line each."""
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            _write(stdout, _error(None, PARSE_ERROR, f"invalid JSON: {exc}"))
            continue
        if not isinstance(request, dict):
            _write(stdout, _error(None, PARSE_ERROR, "request must be a JSON object"))
            continue
        response = server.handle(request)
        if response is not None:
            _write(stdout, response)


def _write(stdout: IO[str], payload: dict) -> None:
    stdout.write(json.dumps(payload) + "\n")
    stdout.flush()


def session_backend(env: Mapping[str, str], override: str | None = None) -> str:
    """Which backend to drive: the override (flag, then PRONIS_HANDS_BACKEND), else the session.

    X11 stays the default when nothing says Wayland.
    """
    name = override or env.get("PRONIS_HANDS_BACKEND", env.get("HAI_HANDS_BACKEND"))
    if name:
        if name not in BACKENDS:
            raise ValueError(f"backend must be one of {BACKENDS}, not {name!r}")
        return name
    session = env.get("XDG_SESSION_TYPE", "")
    if session in BACKENDS:
        return session
    return "wayland" if env.get("WAYLAND_DISPLAY") and not env.get("DISPLAY") else "x11"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hai-hands", description=__doc__)
    parser.add_argument(
        "--display",
        default=None,
        help="X display to drive (default: $DISPLAY); implies --backend x11",
    )
    parser.add_argument(
        "--backend",
        choices=BACKENDS,
        default=None,
        help="display backend (default: $PRONIS_HANDS_BACKEND, else the session type)",
    )
    args = parser.parse_args(argv)
    override = args.backend or ("x11" if args.display else None)
    # This is the one process meant to drive the desktop; see x11.require_live.
    os.environ["PRONIS_HANDS_LIVE"] = "1"
    backend: Backend
    if session_backend(os.environ, override) == "wayland":
        backend = WaylandBackend()
    else:
        backend = X11Backend(display=args.display)
    serve(HandsServer(backend), sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
