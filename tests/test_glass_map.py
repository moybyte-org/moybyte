"""The on-glass name map (`tests/glass_map.json`, docs/testing_2026-12.md §7).

The map was written once, from the on-glass suite files as they stood when
the plan's work began: every (old test id, board) pair. It is never
regenerated. Each pair names where its check went:

    glass:<path>::<name>    a board test in tests/glass
    host:<node id>          a host test that holds the check
    dup:<path>::<name>      the same check under another name, or the
                            session's own (`tests/on_glass.py::session`)
    absent:<path>::<name>   a check the board only ever skipped, at run
                            time, for lack of what its board.toml now
                            declares it lacks: the target's needs are unmet
                            on the board (ABSENCE, never a pass)
    deleted:<why>, <owner>, <date>

A board's coverage cannot shrink without the map saying where it went: a
pair with no target, a host node id that does not collect, a glass or dup
target that is not there, and a board test the map does not know all fail,
and so does a glass target its board cannot run: one whose `needs` (and
`check`) the board's capabilities (tools/board_caps.py) do not meet, one in
another board's own module, or one the board's xfail list names, since a
check the board ran before is not new to it.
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
KINDS = ("glass", "host", "dup", "absent", "deleted")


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
    """The files a board runs: the suite, tests/glass."""
    files = sorted((ROOT / "tests" / "glass").rglob("test_*.py"))
    return [str(f.relative_to(ROOT)) for f in files]


def _marks(path):
    """{test name: {"needs": set, "check": set, "xfail_on": set}} from the
    decorators in `path` (`@needs(...)`, `@check(...)`, `@xfail_on(...)`)."""
    out = {}
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for n in tree.body:
        if not (isinstance(n, ast.FunctionDef) and n.name.startswith("test_")):
            continue
        got = {"needs": set(), "check": set(), "xfail_on": set()}
        for d in n.decorator_list:
            if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id in got:
                got[d.func.id].update(a.value for a in d.args if isinstance(a, ast.Constant))
        out[n.name] = got
    return out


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
        if kind not in ("glass", "dup", "absent"):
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


def test_every_glass_target_runs_on_its_board():
    """The board that ran the old test runs its target: the target's needs
    and check are in the board's capabilities, a board's own module is that
    board's, and no xfail names the board."""
    sys.path.insert(0, str(ROOT / "tools"))
    import board_caps
    dirs = board_caps.board_dirs(ROOT)
    caps = {b: board_caps.caps(d) for b, d in dirs.items()}
    marks, bad = {}, []
    for p in _pairs():
        kind, rest = _split(p["target"])
        if kind not in ("glass", "absent"):
            continue
        path, _, name = rest.partition("::")
        name = name.partition("[")[0]
        if path not in marks:
            marks[path] = _marks(path)
        m, have = marks[path][name], caps[p["board"]]
        lacks = sorted(m["needs"] - have) + sorted(
            "check:" + c for c in m["check"] if "check:" + c not in have)
        own = Path(path).parent.name == "boards"
        if kind == "absent":
            if not lacks:
                bad.append("%s on %s: absent, but the board's capabilities admit it"
                           % (rest, p["board"]))
            continue
        if lacks:
            bad.append("%s on %s: board.toml declares no %s" % (rest, p["board"], lacks))
        if own and Path(path).stem != "test_" + p["board"]:
            bad.append("%s on %s: another board's own module" % (rest, p["board"]))
        if p["board"] in m["xfail_on"] and p["test"] != rest:
            bad.append("%s on %s: an xfail on a board that ran the check" % (rest, p["board"]))
    assert not bad, "\n".join(bad)


def test_a_glass_marker_sits_on_a_test():
    """`needs`, `check`, `peer_needs` and `xfail_on` act only on a collected
    test: on a helper they mark nothing, and the test they were meant for
    runs on every board (a helper put between a marker and its test sent a
    Zero's Wi-Fi check to every console, 2026-12-18)."""
    marks = {"needs", "check", "peer_needs", "xfail_on"}
    stray = []
    for path in sorted((ROOT / "tests" / "glass").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for d in node.decorator_list:
                f = d.func if isinstance(d, ast.Call) else d
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                if name in marks and not node.name.startswith("test_"):
                    stray.append("%s:%d %s on %s" % (path.relative_to(ROOT), node.lineno,
                                                     name, node.name))
    assert not stray, stray


def test_a_check_names_the_cart_it_runs_in_full():
    """`run` takes a part of a title too, the first on the shelf that has it:
    "star" ran Catch the Stars for Star Catcher on a board that held both. A
    name in the suite that is a part of an official cart's is one's whole."""
    titles = {json.loads(p.read_text(encoding="utf-8"))["title"].lower()
              for p in (ROOT / "system_carts").glob("*/manifest.json")}
    said = {}
    for p in [ROOT / "tests" / "on_glass.py", *(ROOT / "tests" / "glass").rglob("*.py")]:
        text = p.read_text(encoding="utf-8")
        seeds = re.search(r"^VM_FREE_SEEDS = (\(\(.*?\)\))$", text, re.M | re.S)
        names = re.findall(r'"run ([^"%]+)"', text) + re.findall(r'spec="([^"]+)"', text)
        for name in names + [s for s, _t in ast.literal_eval(seeds.group(1))] if seeds else names:
            said[name.lower()] = p.name
    assert "star catcher" in said and "bench lua" in said
    parts = {n: f for n, f in said.items() if n not in titles and any(n in t for t in titles)}
    assert not parts, parts
