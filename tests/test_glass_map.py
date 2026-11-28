"""The on-glass name map (`tests/glass_map.json`, docs/testing_2026-12.md §7).

The map was written once, from the on-glass suite files as they stood when
the plan's work began: every (old test id, board) pair. It is never
regenerated. Each pair names where its check went:

    glass:<path>::<name>    a board test (until P2, the old id itself)
    host:<node id>          a host test that holds the check
    dup:<path>::<name>      the same check under another name, or the
                            session's own (`tests/on_glass.py::session`)
    deleted:<why>, <owner>, <date>

A board's coverage cannot shrink without the map saying where it went: a
pair with no target, a host node id that does not collect, a glass or dup
target that is not there, and a board test the map does not know all fail.
"""

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "tests" / "glass_map.json"
KINDS = ("glass", "host", "dup", "deleted")


def _pairs():
    return json.loads(MAP.read_text(encoding="utf-8"))["pairs"]


def _split(target):
    kind, _, rest = target.partition(":")
    return kind, rest


def _defs(path):
    """The module-level function names in `path` (tests and fixtures)."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return {n.name for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _suite_files():
    """The files a board runs: the per-board suites and, from P2, tests/glass."""
    files = sorted(ROOT.glob("tests/test_*_on_glass.py"))
    files += sorted((ROOT / "tests" / "glass").rglob("test_*.py"))
    return [str(f.relative_to(ROOT)) for f in files]


def test_every_pair_is_one_and_names_where_it_went():
    seen = set()
    for p in _pairs():
        key = (p["test"], p["board"])
        assert key not in seen, "%s on %s twice" % key
        seen.add(key)
        kind, rest = _split(p.get("target") or "")
        assert kind in KINDS and rest.strip(), \
            "%s on %s has no target: %r" % (p["test"], p["board"], p.get("target"))
        if kind == "deleted":
            parts = [s.strip() for s in rest.split(",")]
            assert len(parts) >= 3 and all(parts) and \
                re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[-1]), \
                "%s: deleted:<why>, <owner>, <date>, not %r" % (p["test"], rest)


def test_every_glass_and_dup_target_is_there():
    defs = {}
    for p in _pairs():
        kind, rest = _split(p["target"])
        if kind not in ("glass", "dup"):
            continue
        path, _, name = rest.partition("::")
        name = name.partition("[")[0]
        assert (ROOT / path).is_file(), "%s: no file %s" % (p["test"], path)
        if path not in defs:
            defs[path] = _defs(path)
        assert name in defs[path], "%s on %s: %s is not in %s" % (
            p["test"], p["board"], name, path)


def test_every_board_test_is_in_the_map():
    """A board test added after the snapshot is added to it, by its own
    commit, as its own glass target."""
    known = {_split(p["target"])[1].partition("[")[0] for p in _pairs()
             if _split(p["target"])[0] == "glass"}
    missing = ["%s::%s" % (f, n) for f in _suite_files() for n in sorted(_defs(f))
               if n.startswith("test_") and "%s::%s" % (f, n) not in known]
    assert not missing, "board tests the map does not know: %s" % missing


def test_every_host_target_collects():
    ids = sorted({_split(p["target"])[1] for p in _pairs()
                  if _split(p["target"])[0] == "host"})
    if not ids:
        return
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTHONPATH", None)
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q",
         "-p", "no:cacheprovider"] + ids,
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    got = [ln.strip() for ln in out.stdout.splitlines() if "::" in ln]
    lost = [i for i in ids
            if not any(g == i or g.startswith(i + "[") for g in got)]
    assert out.returncode == 0 and not lost, \
        "host targets that do not collect: %s\n%s" % (lost, out.stdout[-3000:])
