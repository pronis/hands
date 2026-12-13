"""No tracked file says `hai` (the old name) outside a short list with reasons (rename plan F7b)."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# `hai` as a word or a prefix (`hai-x`, `HAI_X`); `Haiku`, `hailed` and `Hainiu` are other words.
OLD = re.compile(r"(?<![a-z])hai(?![a-z])", re.IGNORECASE)

ALLOWED = {
    "tests/test_no_old_name.py": "names the pattern it looks for",
    "tests/test_pronis_env_readers.py": "sends the old spelling to show it opens nothing",
    "tests/test_live_gate.py": "sets the old name to show it opens nothing",
}


def tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [name for name in out.split("\0") if name]


def test_nothing_outside_the_list_says_hai():
    files = tracked()
    assert len(files) > 20, files
    found = []
    for name in files:
        path = ROOT / name
        if OLD.search(name):
            found.append(f"{name} (the file name)")
        if name in ALLOWED or not path.is_file() or path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if OLD.search(line):
                found.append(f"{name}:{number}")
    assert found == []


def test_every_allowed_path_still_says_hai():
    for name, reason in ALLOWED.items():
        if name == "tests/test_no_old_name.py":
            continue
        text = (ROOT / name).read_text(encoding="utf-8")
        assert OLD.search(text), f"{name} is clean: drop it ({reason})"
