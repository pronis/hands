"""Every `HAI_X` reader also takes `PRONIS_X`, the new name first (rename plan F2, R3b).

This package reads two variables in two places and inlines the two-name read instead of
carrying a helper module; the scan holds a future reader to the same line.
"""

import re
from pathlib import Path

import pytest

from hands.__main__ import session_backend
from hands.x11 import BackendError, require_live

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [p for p in ROOT.joinpath("src").rglob("*.py") if p.is_file()]
# A read of a HAI_ name (`.get(`, `environ[`, `getenv(`, `in environ`), not an assignment.
READ = re.compile(
    r"""(get\(|environ\[|getenv\()\s*["']HAI_\w+["'](?!\]\s*=)|["']HAI_\w+["']\s+in\b"""
)


def raw_readers() -> list[str]:
    return [
        f"{path.relative_to(ROOT)}:{number}"
        for path in SOURCES
        for number, line in enumerate(path.read_text().splitlines(), 1)
        if READ.search(line) and "PRONIS_" not in line
    ]


def test_no_reader_takes_the_old_name_alone():
    assert len(SOURCES) > 5, SOURCES
    assert sum("HAI_HANDS" in p.read_text() for p in SOURCES) >= 2  # the scan sees the readers
    assert raw_readers() == []


def test_the_backend_reads_the_new_name_first():
    assert session_backend({"PRONIS_HANDS_BACKEND": "wayland"}) == "wayland"
    both = {"PRONIS_HANDS_BACKEND": "wayland", "HAI_HANDS_BACKEND": "x11"}
    assert session_backend(both) == "wayland"
    assert session_backend({"HAI_HANDS_BACKEND": "x11", "XDG_SESSION_TYPE": "wayland"}) == "x11"
    with pytest.raises(ValueError, match="mir"):
        session_backend({"PRONIS_HANDS_BACKEND": "mir"})


def test_the_live_gate_reads_the_new_name(monkeypatch):
    monkeypatch.delenv("HAI_HANDS_LIVE", raising=False)
    monkeypatch.setenv("PRONIS_HANDS_LIVE", "1")
    require_live()
    monkeypatch.setenv("PRONIS_HANDS_LIVE", "true")
    with pytest.raises(BackendError):
        require_live()
