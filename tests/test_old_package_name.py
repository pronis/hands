"""`hai_hands` still imports, as an alias of `hands` (rename plan R2, removed in R7)."""

import subprocess
import sys
from pathlib import Path

import hands

CHECK = """
import warnings
warnings.simplefilter("error")
from unittest import mock
import hai_hands.server as old
import hands.server as new
assert old is new and new.__spec__.name == "hands.server", new.__spec__
import hai_hands, hands
assert hai_hands is hands
with mock.patch("hai_hands.server._error", lambda *a: "patched"):
    assert new._error() == "patched"
print("ok")
"""


def _run(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=60)


def test_alias_is_the_same_module_object():
    r = _run("-c", CHECK)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr


def test_import_emits_no_warning():
    r = _run("-W", "error", "-c", "import hai_hands")
    assert r.returncode == 0, r.stderr


def test_python_m_old_name_runs_like_the_new():
    old, new = _run("-m", "hai_hands", "--help"), _run("-m", "hands", "--help")
    assert old.returncode == new.returncode == 0, (old.stderr, new.stderr)
    assert old.stdout.replace("hai_hands", "hands") == new.stdout


def test_plain_name_is_this_repos_package():
    # Not a namespace package or a same-named folder on sys.path (the composition root has one).
    src = Path(__file__).resolve().parents[1] / "src"
    assert hands.__file__ is not None
    assert Path(hands.__file__).resolve().parent == (src / "hands").resolve()
