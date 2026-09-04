"""stdio entrypoint: one JSON-RPC object per line, in and out."""

from __future__ import annotations

import argparse
import json
import sys
from typing import IO

from hai_hands.server import PARSE_ERROR, HandsServer, _error
from hai_hands.x11 import X11Backend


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hai-hands", description=__doc__)
    parser.add_argument("--display", default=None, help="X display to drive (default: $DISPLAY)")
    args = parser.parse_args(argv)
    serve(HandsServer(X11Backend(display=args.display)), sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
