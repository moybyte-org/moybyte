"""A run in C reads its own world from its cart's folder
(native/moycore/moycore_files.h, THE RUN'S WORLD): run_begin's WORLD_OWN
gives it its map, tile flags and scenes, and a run with a folder its pmem,
which it saves itself (moycore.pmem_to, pmem_flush), so a launch builds none
of them in Python (ProjectStore.defer_world). The boards' module on the
desktop MicroPython and the CPython host's twin (runtime/host/moycore.py)
run the same C."""

import json
import subprocess
import sys
import types

from unix_mp import ROOT, require_unix_mp, runtime_tree

MAP = "3 2\n000102\n0a0b0c\n"
FLAGS = "00 01\n03\t80\n"
MAIN = ("function _update() "
        "M = mget(0, 0) .. ',' .. mget(2, 1) .. ',' .. mget(5, 5) "
        "F = fget(1) .. ',' .. fget(3) .. ',' .. fget(4) "
        "S = table.concat(__scene_names(), ',') "
        "P = pmem(1) .. ',' .. pmem(255) "
        "pmem(1, 77) end "
        "function _draw() end")


def _cart(folder, files=True, flags=FLAGS):
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "World", "runtime": "lua", "main": "main.lua"}))
    (folder / "main.lua").write_text(MAIN)
    if not files:
        return
    (folder / "map.moymap").write_text(MAP)
    (folder / "flags.moyflags").write_text(flags)
    (folder / "scenes").mkdir()
    for name in ("alpha", "zed", "extra"):
        (folder / "scenes" / (name + ".moyscene")).write_text("[]")


DRIVE = r'''
import sys
sys.path.insert(0, %r)
import moycore
from array import array
fb = bytearray(16 * 16 * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))

def play(folder, world):
    moycore.run_begin(fb, 16, 16, None, None, moycore.WORLD_OWN if world else None, 0, 0,
                      snap, aq, None, None, None, True, None, folder)
    print("TO", moycore.pmem_to(folder + "/pmem.bin"))
    print("LOAD", moycore.load(()))
    moycore.tick(1 / 30)
    for g in "MFSP":
        print(g, moycore.get_global(g))
    print("FLUSH", moycore.pmem_flush())
    moycore.close()

for folder, world in %r:
    play(folder, world)
'''


def _got(out):
    return [ln.split(" ", 1) for ln in out.splitlines() if " " in ln]


def _check(lines):
    got = [v for _k, v in lines]
    # its map (a cell holds its tile + 1) and flags from the folder, its
    # scenes in the cart's order (moy_carts.load's scene_names), its pmem all
    # zero with no file yet
    assert got[:7] == ["True", "None", "-1,11,-1", "1,128,0", "alpha,extra,zed", "0,0",
                       "0"], lines
    # ...and the cell it wrote, saved, is the next run's
    assert got[7:14] == ["True", "None", "-1,11,-1", "1,128,0", "alpha,extra,zed", "77,0",
                         "0"], lines
    # no files: a blank 20 x 15 map, zero flags, no scenes
    assert got[14:21] == ["True", "None", "-1,-1,-1", "0,0,0", "", "0,0", "0"], lines


def _folders(tmp_path):
    a, b = tmp_path / "world.moy", tmp_path / "bare.moy"
    _cart(a)
    _cart(b, files=False)
    return [(str(a), True), (str(a), True), (str(b), True)]


def test_a_run_reads_its_world_from_its_folder_on_the_boards_module(tmp_path):
    exe = require_unix_mp(why="moycore's run world")
    folders = _folders(tmp_path)
    script = tmp_path / "drive.py"
    script.write_text(DRIVE % (runtime_tree(), folders))
    out = subprocess.run([exe, "-X", "heapsize=16m", str(script)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    _check(_got(out.stdout))
    assert _pmem_cell(folders[0][0], 1) == 77


def _pmem_cell(folder, i):
    from runtime import moy_carts
    return moy_carts.load_pmem(folder)[i]


def test_a_run_reads_its_world_from_its_folder_on_the_cpython_host(tmp_path):
    import importlib
    sys.path.insert(0, str(ROOT / "runtime" / "host"))
    try:
        moycore = importlib.import_module("moycore")
    finally:
        sys.path.pop(0)
    from array import array
    fb = bytearray(16 * 16 * 2)
    snap = array("i", bytes(4 * moycore.SNAP_LEN))
    aq = array("i", bytes(4 * (1 + moycore.AQ_SLOTS * 32)))
    lines = []
    folders = _folders(tmp_path)
    for folder, world in folders:
        moycore.run_begin(fb, 16, 16, None, None, moycore.WORLD_OWN if world else None,
                          0, 0, snap, aq, None, None, None, True, None, folder)
        lines.append(("TO", str(moycore.pmem_to(folder + "/pmem.bin"))))
        lines.append(("LOAD", str(moycore.load(()))))
        moycore.tick(1 / 30)
        for g in "MFSP":
            lines.append((g, str(moycore.get_global(g))))
        lines.append(("FLUSH", str(moycore.pmem_flush())))
        moycore.close()
    _check(lines)
    assert _pmem_cell(folders[0][0], 1) == 77


def test_a_flags_file_that_is_something_else_reads_as_all_zero(tmp_path):
    from runtime import editors_sheet
    import pytest
    assert list(editors_sheet.tile_flags(FLAGS)[:5]) == [0, 1, 3, 0x80, 0]
    for bad in ("0102030", "zz", "00" * 513):
        with pytest.raises(ValueError):
            editors_sheet.tile_flags(bad)


# -- the Python half: what nothing reads is never built -------------------------

def _store(tmp_path):
    from runtime.project import Project
    from runtime import moy_carts
    folder = tmp_path / "world.moy"
    _cart(folder)
    cart = moy_carts.load(str(folder))
    ws = types.SimpleNamespace(carts_store=moy_carts, can_manage=True,
                               with_sd=lambda fn: fn())
    p = Project(ws)
    p.cart = cart
    return p


def test_a_run_in_c_takes_its_world_and_no_python_one_is_built(tmp_path):
    p = _store(tmp_path)
    p.defer_world()
    assert p.world_deferred() and p.pmem_held() is None
    assert p.play_world(True, own=True) is False
    assert p.own_world() and p.world_deferred()
    assert p.play_map is None and p.play_flags is None and p.play_scenes is None
    assert p.flag_edits(lambda n, m: None) is False      # reads nothing either
    assert p.play_world() is False                         # a Play: nothing edited
    assert p.world_deferred() and p.pmem_held() is None
    assert p.pmem_file() == str(tmp_path / "world.moy" / "pmem.bin")


def test_the_editors_world_is_built_at_its_first_read(tmp_path):
    p = _store(tmp_path)
    p.defer_world()
    p.play_world(True, own=True)
    tm = p.tilemap                         # the Editor's map tab opens
    assert not p.world_deferred()
    assert (tm.w, tm.h) == (3, 2) and p.flags[3] == 0x80
    assert p.scenes.names == ["alpha", "extra", "zed"]
    # an Editor flag edit reaches the run, which read the same file
    p.flags[5] = 4
    put = []
    assert p.flag_edits(lambda n, m: put.append((n, m))) is True
    assert put == [(5, 4)]
    # a Play after an edit of the map restarts the run, which then takes the Editor's
    assert p.play_world() is False
    tm.mset(0, 0, 3)
    assert p.play_world() is True
    assert p.play_world(True, own=True) is False
    assert not p.own_world() and p.play_map is not None


def test_a_python_run_builds_its_world_as_it_starts(tmp_path):
    p = _store(tmp_path)
    p.defer_world()
    p.play_world(True)
    assert not p.world_deferred() and not p.own_world()
    assert (p.play_map.w, p.play_map.h) == (3, 2)
    assert p.pmem is not None and p.pmem_held() is p.pmem
