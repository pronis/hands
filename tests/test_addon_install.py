"""Regression tests for the add-on installation prerequisite checks."""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "addon-install.sh"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(0o755)


def test_install_rejects_missing_cairo_gobject_before_uv_sync() -> None:
    with tempfile.TemporaryDirectory() as temporary_directory:
        temporary_path = Path(temporary_directory)
        bin_directory = temporary_path / "bin"
        bin_directory.mkdir()
        uv_log = temporary_path / "uv.log"
        _write_executable(
            bin_directory / "pkg-config",
            "#!/bin/sh\n[ \"$2\" = cairo-gobject ] && exit 1\nexit 0\n",
        )
        _write_executable(
            bin_directory / "uv",
            f"#!/bin/sh\nprintf invoked > {shlex.quote(str(uv_log))}\n",
        )

        result = subprocess.run(
            ["/bin/sh", str(INSTALL_SCRIPT)],
            env={
                **os.environ,
                "PATH": f"{bin_directory}{os.pathsep}{os.environ['PATH']}",
                "UV": str(bin_directory / "uv"),
            },
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 1
        assert "cairo-gobject" in result.stderr
        assert (
            "sudo dnf install cairo-gobject-devel gobject-introspection-devel "
            "pkgconf-pkg-config python3-devel" in result.stderr
        )
        assert (
            "sudo apt install libcairo2-dev libgirepository1.0-dev pkg-config python3-dev"
            in result.stderr
        )
        assert (
            "sudo pacman -S --needed cairo gobject-introspection pkgconf python"
            in result.stderr
        )
        assert not uv_log.exists()


def test_install_syncs_locked_dev_environment_when_prerequisites_exist() -> None:
    with tempfile.TemporaryDirectory() as temporary_directory:
        temporary_path = Path(temporary_directory)
        bin_directory = temporary_path / "bin"
        bin_directory.mkdir()
        uv_log = temporary_path / "uv-args.log"
        _write_executable(bin_directory / "pkg-config", "#!/bin/sh\nexit 0\n")
        _write_executable(
            bin_directory / "uv",
            f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {shlex.quote(str(uv_log))}\n",
        )

        result = subprocess.run(
            ["/bin/sh", str(INSTALL_SCRIPT)],
            env={
                **os.environ,
                "PATH": f"{bin_directory}{os.pathsep}{os.environ['PATH']}",
                "UV": str(bin_directory / "uv"),
                "PYTHON_PIN": "3.12",
            },
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 0, result.stderr
        assert uv_log.read_text().splitlines() == [
            "sync",
            "--locked",
            "--python",
            "3.12",
            "--extra",
            "dev",
        ]
