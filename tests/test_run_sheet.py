"""A run in C builds no sheet in Python: run_begin's SHEET_OWN gives the run a
blank sheet of its own out of the Python heap, which a cart's sprite file
fills in C (moycore.sheet_file). The project's sheet, the Editor's, is built
at its first read (ProjectStore.defer_sheet), and the run then takes a copy of
it with what it drew (moycore.sheet_adopt, ProjectStore.play_sheet)."""

import subprocess

import pytest

from unix_mp import require_unix_mp, runtime_tree

DRIVE = r'''
import sys
sys.path.insert(0, %r)
import moycore
from array import array
fb = bytearray(16 * 16 * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
h = moycore.run_begin(fb, 16, 16, None, moycore.SHEET_OWN, None, 0, 0, snap, aq,
                      None, None, None, True, None, None)
print("LOAD", moycore.load(((
    "function _update() sset(3, 2, 9) A = sget(3, 2) B = sget(5, 5) end "
    "function _draw() end", "@cart"),)))
moycore.tick(1 / 30)
print("OWN", moycore.get_global("A"), moycore.get_global("B"))
pix = bytearray(128 * 256)
pix[5 * 128 + 5] = 4
print("ADOPT", moycore.sheet_adopt(h, pix), pix[2 * 128 + 3], pix[5 * 128 + 5])
moycore.exec("function _update() sset(7, 1, 12) A = sget(3, 2) end", "probe")
moycore.tick(1 / 30)
print("AFTER", moycore.get_global("A"), pix[1 * 128 + 7])
print("AGAIN", moycore.sheet_adopt(h, bytearray(128 * 256)))
moycore.close()
'''


def test_a_runs_own_sheet_draws_and_is_adopted_with_what_it_drew(tmp_path):
    exe = require_unix_mp(why="moycore's run sheet")
    script = tmp_path / "drive.py"
    script.write_text(DRIVE % runtime_tree())
    out = subprocess.run([exe, "-X", "heapsize=16m", str(script)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    got = dict(ln.split(" ", 1) for ln in out.stdout.splitlines() if " " in ln)
    assert got["LOAD"] == "None"
    assert got["OWN"] == "9 0"                   # blank, and the cart's own sset lands
    # the run's pixels copied over the caller's, which it draws on from then
    assert got["ADOPT"] == "True 9 0"
    assert got["AFTER"] == "9 12"
    assert got["AGAIN"] == "False"               # none of its own left to give


FILE = r'''
import sys
sys.path.insert(0, %r)
import moycore
from array import array
fb = bytearray(16 * 16 * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
h = moycore.run_begin(fb, 16, 16, None, moycore.SHEET_OWN, None, 0, 0, snap, aq,
                      None, None, None, True, None, None)
print("FILE", moycore.sheet_file(h, %r), moycore.sheet_file(h, %r))
moycore.load(((
    "function _update() A = sget(0, 0) B = sget(3, 1) C = sget(0, 2) end "
    "function _draw() end", "@cart"),))
moycore.tick(1 / 30)
print("GOT", moycore.get_global("A"), moycore.get_global("B"), moycore.get_global("C"))
moycore.close()
'''


def test_a_runs_own_sheet_is_filled_from_its_sprite_file_in_c(tmp_path):
    exe = require_unix_mp(why="moycore's run sheet")
    sheet = tmp_path / "sprites.moygfx"
    sheet.write_text("a000\n\n0 0f\n")
    script = tmp_path / "drive.py"
    script.write_text(FILE % (runtime_tree(), str(sheet), str(tmp_path / "none.moygfx")))
    out = subprocess.run([exe, "-X", "heapsize=16m", str(script)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    got = dict(ln.split(" ", 1) for ln in out.stdout.splitlines() if " " in ln)
    assert got["FILE"] == "True False"           # a missing file leaves the sheet
    assert got["GOT"] == "10 15 0"


class _Store:
    pass


def test_a_deferred_sheet_is_built_at_its_first_read_and_handed_on():
    from project_store import ProjectStore
    p = ProjectStore(_Store())
    p.cart = {"sprites": None}
    p.defer_sheet()
    assert p.sheet_deferred()
    built = []
    p.on_sheet = built.append
    sheet = p.sheet
    assert sheet is not None and not p.sheet_deferred()
    assert built == [p.play_sheet] and p.play_sheet is not sheet, "the run's, a copy"
    assert p.sheet is sheet and len(built) == 1    # built once
    p.defer_sheet()
    p.sheet = None                                 # a set ends the deferral
    assert p.sheet is None and not p.sheet_deferred()


# -- the run's sheet is the run's (ProjectStore.play_sheet) ------------------------

PLAYED = {
    "python": ("main.py", "a = 0\ndef _init():\n    global a\n    a = sget(8, 0)\n"
                          "    sset(8, 0, 5)\ndef _update(dt):\n    global b\n    b = sget(9, 0)\n"
                          "def _draw():\n    cls(1)\n"),
    "lua": ("main.lua", "function _init() a = sget(8, 0) sset(8, 0, 5) end\n"
                        "function _update(dt) b = sget(9, 0) end\nfunction _draw() cls(1) end\n"),
}


def _played(tmp_path, runtime):
    """A cart that reads a sprite pixel, then writes it, on the Player."""
    import json
    from pathlib import Path

    import pytest

    from runtime import moy_carts
    from ws_helpers import build_ws
    if runtime == "lua":
        from runtime import lua_binding
        if not lua_binding.HostLuaRun.available():
            pytest.skip("host lua binding not built (needs a C compiler)")
    ws = build_ws(tmp_path / "ws")
    d = Path(ws.carts_root) / "local.played.moy"
    d.mkdir()
    main, src = PLAYED[runtime]
    (d / main).write_text(src, encoding="utf-8")
    (d / "sprites.moygfx").write_text(("0" * 128 + "\n") * 128, encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Played", "id": "local.played", "version": 1, "main": main,
        "runtime": runtime, "moybyte": {"type": "game", "permissions": ["graphics", "input"]}}),
        encoding="utf-8")
    ws.consent.made("local.played")
    ws.open(moy_carts.load(str(d)))
    _frame(ws)
    return ws


def _frame(ws):
    ws.input.begin_frame()
    ws.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error


def _var(ws, name):
    lua = ws.run.player.lua
    return lua.get_global(name) if lua else ws.ns.get(name)


@pytest.mark.parametrize("read", [False, True], ids=["alone", "beside_the_editors"])
@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_a_second_start_reads_the_carts_sheet_and_not_what_the_first_drew(tmp_path, runtime, read):
    ws = _played(tmp_path, runtime)
    p = ws.run.project
    assert _var(ws, "a") == 0 and p.play_sheet.pix[8] == 5
    if read:
        assert p.sheet.pix[8] == 0
    for start in (ws.start, ws.restart):
        assert start()
        _frame(ws)
        assert _var(ws, "a") == 0
    assert p.sheet.pix[8] == 0 and not p.sheet.dirty and p.sheet is not p.play_sheet


@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_a_sprite_edit_reaches_the_run_at_its_next_frame_and_leaves_what_it_drew(tmp_path, runtime):
    ws = _played(tmp_path, runtime)
    p = ws.run.project
    p.sheet.pset(9, 0, 7)
    _frame(ws)
    _frame(ws)
    assert _var(ws, "b") == 7
    assert p.play_sheet.pix[8] == 5 and p.sheet.pix[8] == 0, "the run's own pixel stays the run's"
