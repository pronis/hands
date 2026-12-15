#!/bin/sh
# The addon install hook (pronis machine/addons): check the system libraries pygobject builds against, then sync this repo's environment.
# install.sh passes UV and PYTHON_PIN; a hand run falls back to PATH and the pin install.sh uses.
# pygobject publishes no wheel, so `uv sync` builds it, and pycairo under it, from source against the
# system cairo and gobject-introspection headers. A stock Ubuntu/Mint desktop has neither, and the
# failure otherwise lands deep in the sync as `meson.build:31:12: ERROR: Dependency "cairo" not found`
# (reported 2026-09-18 on Linux Mint 22): checked first, so it costs a second.
set -eu
missing=""
if command -v pkg-config >/dev/null 2>&1; then
  for mod in cairo cairo-gobject gobject-introspection-1.0; do
    pkg-config --exists "$mod" 2>/dev/null || missing="$missing $mod"
  done
else
  missing=" pkg-config"
fi
if [ -n "$missing" ]; then
  echo "missing build dependencies for pygobject (pronis-hands):$missing" >&2
  echo "   These are system packages, so this is the one step that needs an admin:" >&2
  echo "   Fedora:       sudo dnf install cairo-gobject-devel gobject-introspection-devel pkgconf-pkg-config python3-devel" >&2
  echo "   Debian/Ubuntu: sudo apt install libcairo2-dev libgirepository1.0-dev pkg-config python3-dev" >&2
  echo "   Arch:         sudo pacman -S --needed cairo gobject-introspection pkgconf python" >&2
  echo "   Then re-run the installer, or turn Desktop control off in the marketplace." >&2
  exit 1
fi
cd "$(dirname "$0")/.."
"${UV:-uv}" sync --locked --python "${PYTHON_PIN:-3.12}" --extra dev
