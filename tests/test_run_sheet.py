"""A run in C builds no sheet in Python: run_begin's SHEET_OWN gives the run a
blank sheet of its own out of the Python heap, which a cart's sprite file
fills in C (moycore.sheet_file), and the project's sheet is built at its first
read (ProjectStore.defer_sheet), which the run then adopts with what it drew
(moycore.sheet_adopt)."""

import subprocess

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
    assert sheet is not None and built == [sheet] and not p.sheet_deferred()
    assert p.sheet is sheet and built == [sheet]   # built once
    p.defer_sheet()
    p.sheet = None                                 # a set ends the deferral
    assert p.sheet is None and not p.sheet_deferred()
