"""tools/board_caps.py: each board's capability set is what its board.toml
says, every hardware row names the check that covers it, and every name the
on-glass suite (tests/glass) asks for is one some board can declare."""

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import board_caps  # noqa: E402

DIRS = board_caps.board_dirs(ROOT)
GLASS = ROOT / "tests" / "glass"


def _rows(board):
    return board_caps.rows(DIRS[board])


def _suite_marks():
    """[(path, test name, {"needs", "peer_needs", "check": set})] for every
    test in tests/glass, from its decorators."""
    out = []
    for f in sorted(GLASS.rglob("test_*.py")):
        for n in ast.parse(f.read_text(encoding="utf-8")).body:
            if not (isinstance(n, ast.FunctionDef) and n.name.startswith("test_")):
                continue
            got = {"needs": set(), "peer_needs": set(), "check": set()}
            for d in n.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) \
                        and d.func.id in got:
                    got[d.func.id].update(a.value for a in d.args
                                          if isinstance(a, ast.Constant))
            out.append((f.relative_to(ROOT), n.name, got))
    return out


@pytest.mark.parametrize("board", sorted(DIRS))
def test_every_driven_row_names_its_check(board):
    """A row the OS or a class drives or leases names a check: a generic one
    board_caps.CHECKS knows, "own" (the board's module), or "none" with its
    why. A `never` row is pads nothing touches, and needs none."""
    bad = []
    for r in _rows(board):
        checks = board_caps._checks_of(r)
        if r["class"] == "never":
            continue
        if not checks:
            bad.append("%s: no check" % r["name"])
        for c in checks:
            if c not in board_caps.CHECKS:
                bad.append("%s: check %r is not one of %s" % (r["name"], c,
                                                            sorted(board_caps.CHECKS)))
        if "none" in checks and not str(r.get("check_why", "")).strip():
            bad.append("%s: check = \"none\" says no check_why" % r["name"])
        if "none" in checks and len(checks) > 1:
            bad.append("%s: \"none\" beside another check" % r["name"])
        if r.get("check_why") and "none" not in checks:
            bad.append("%s: a check_why on a row that names a check" % r["name"])
    assert not bad, "%s/board.toml: %s" % (DIRS[board], bad)


@pytest.mark.parametrize("board", sorted(DIRS))
def test_a_check_s_facts_are_the_ones_it_reads(board):
    """A row's facts are read by one of the checks it names -- the panel
    check a [w, h] canvas, the LED check a count; a fact nothing reads is a
    typo."""
    reads = {"panel": {"canvas", "viewport", "viewport_turned", "rotated", "rotated_turned",
                       "retained"},
             "touch": {"size"}, "leds": {"count"}, "none": {"why"}}
    for r in _rows(board):
        facts = {k[len("check_"):]: v for k, v in r.items() if k.startswith("check_")}
        checks = board_caps._checks_of(r)
        read = set().union(*(reads.get(c, set()) for c in checks)) if checks else set()
        assert set(facts) <= read, (r["name"], checks, facts)
        if "panel" in checks:
            w, h = facts["canvas"]
            assert isinstance(w, int) and isinstance(h, int), (r["name"], facts)
        if "leds" in checks:
            assert isinstance(facts["count"], int) and facts["count"] > 0, (r["name"], facts)


def test_an_own_check_has_the_board_s_module():
    for board in sorted(DIRS):
        if any(c == "own" for _r, c, _f in board_caps.checks(DIRS[board])):
            mod = GLASS / "boards" / ("test_%s.py" % board)
            assert mod.is_file(), "%s names an own check and has no %s" % (board, mod)
            names = [n.name for n in ast.parse(mod.read_text(encoding="utf-8")).body
                     if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
            assert names, mod


def test_a_board_module_is_a_board_s():
    for mod in sorted((GLASS / "boards").glob("test_*.py")):
        assert mod.stem[len("test_"):] in DIRS, "%s names no board" % mod


@pytest.mark.parametrize("board", sorted(DIRS))
def test_every_check_a_row_names_runs_on_the_board(board):
    """For each generic check a row names, some test in tests/glass is that
    check (`@glass.check(name)`) and its needs are the board's (a pair test's
    `peer_needs`, where the board is the peer)."""
    have = board_caps.caps(DIRS[board])
    marks = _suite_marks()
    for row, c, _facts in board_caps.checks(DIRS[board]):
        if c in ("none", "own"):
            continue
        runs = [(p, n) for p, n, m in marks if c in m["check"] and (
            m["needs"] <= have or m["peer_needs"] and m["peer_needs"] <= have)]
        assert runs, "%s's %s row names check %r, which no test of tests/glass " \
                     "runs on it" % (board, row, c)


def test_every_name_the_suite_asks_for_is_one_a_board_can_declare():
    """A typo in `@needs` is a failure, never a skip on every board."""
    vocab = board_caps.vocabulary(ROOT)
    bad = []
    for path, name, m in _suite_marks():
        for n in sorted(m["needs"] | m["peer_needs"]):
            if n not in vocab:
                bad.append("%s::%s needs %r" % (path, name, n))
        for c in m["check"]:
            if c not in board_caps.CHECKS or c in ("none", "own"):
                bad.append("%s::%s is check %r" % (path, name, c))
    assert not bad, bad


def test_the_sets_are_what_the_tomls_say():
    c = {b: board_caps.caps(d) for b, d in DIRS.items()}
    assert {"handheld", "console", "fullscreen", "esp32s3", "wasm", "elf", "lua", "sd",
            "vm_stop", "attach_only", "lora", "battery", "check:panel", "caches"} <= c["tdeck"]
    assert {"desktop", "console", "windowed", "esp32p4", "ppa", "dsi", "resettable",
            "gpio", "check:lease"} <= c["p4"]
    assert {b for b in c if "turns" in c[b]} == {"guition_s3", "guition_p4", "p4", "elecrow_p4"}
    assert {b for b in c if "radio_rests" in c[b]} == {"guition_p4", "elecrow_p4"}
    assert "vm_stop" not in c["p4"] and "fullscreen" not in c["p4"]
    assert "timed_lanes" in c["p4"] and "timed_lanes" not in c["tdeck"]
    # the CoreS3's spi2 is the panel's bus, the Waveshare's a lease
    assert "lease:spi2" in c["p4"] and "spi2" in c["cores3"] and "lease:spi2" not in c["cores3"]
    for z in ("xiao_zero", "c3_zero"):
        assert {"headless", "web_online", "roster_cut"} <= c[z]
        assert not c[z] & {"console", "wasm", "play", "caches"}, c[z] & {"console", "wasm", "play"}
    # a never row is no capability: the Guition S3's battery pads
    assert "battery" not in c["guition_s3"]
    for b, d in DIRS.items():
        native = {m[4:] if m.startswith("moy_") else m
                  for m in board_caps.board_config.native_modules(d)}
        for r in board_caps.rows(d):
            if r["name"] not in native:      # the Guition P4's `usb` is both
                assert (r["name"] in c[b]) == (r["class"] != "never"), (b, r["name"])


def test_a_define_the_board_does_not_set_is_absence(tmp_path):
    (tmp_path / "boards" / "X").mkdir(parents=True)
    (tmp_path / "boards" / "X" / "mpconfigboard.h").write_text(
        "#define MOY_VM_STOP                         (1)\n#define MOY_OTHER (0)\n")
    assert board_caps._define(tmp_path, "MOY_VM_STOP") == "1"
    assert board_caps._define(tmp_path, "MOY_OTHER") == "0"
    assert board_caps._define(tmp_path, "MOY_NONE") is None
