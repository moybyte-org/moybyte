"""A launch allocates almost nothing on the Python heap (#81).

A tap on a card starts a run, and everything the start allocates in Python is
garbage the next collection pays for in a stopped frame: on a warm T-Deck a
Lua app's launch once allocated over 100 KB gross. The run itself is C's (the
Lua state, a compiled module); what Python owes a launch is the handle on it.

HOW IT MEASURES. The T-Deck's console boots on the boards' model (the
unix MicroPython of `make unix-micropython`, its modules frozen, its hardware
faked: `test_frame_alloc._run`), its settings rows warm as a used console's
are (the recents list full, a play record for each of `_PLAYS_CAP` carts).
Each cart is selected on the home, launched, run a few frames and closed
home twice to warm it, then launched once more with the collector off:
`gc.mem_alloc()` across `ws.open` is the launch's gross allocation. A
fourth launch runs with the launch's parts wrapped, so a failure prints
where the bytes went.

WHAT IT PINS. A Lua game, a Lua app and a compiled cart each launch under
their ceiling (`CEILING`). A ceiling is what the launch allocates today with
room for noise; a change that brings one down lowers it.
"""

import json
import shutil

import pytest

from test_frame_alloc import ROOT, _run

LUA_APP = {"format": "moy-1", "title": "Mesh Probe", "id": "test.mesh_probe",
           "runtime": "lua", "main": "main.lua",
           "moybyte": {"type": "app", "permissions": ["graphics", "input"]}}

# An app's script of a few KB, as a real one's is: a table of rows and the
# draw over them. It defines no `_layout`, so the launch's responsive probe
# (lua_ext.wants_layout) reads it to its end.
LUA_APP_MAIN = ("local ROWS = {\n"
                + "".join('  {name = "node %03d", rssi = -%d, hops = %d, seen = "%02d:%02d"},\n'
                          % (i, 40 + i % 60, i % 5, i % 24, i % 60) for i in range(80))
                + "}\n\n"
                "function _draw()\n"
                "  cls(1)\n"
                "  for i, r in ipairs(ROWS) do\n"
                "    print(r.name .. \" \" .. r.rssi, 4, 4 + i * 8, 7)\n"
                "  end\n"
                "end\n")

DRIVER = r'''
PARTS = {}


def _wrap(owner, name, key, static=False):
    real = getattr(owner, name)

    def f(*a, **k):
        b = gc.mem_alloc()
        try:
            return real(*a, **k)
        finally:
            PARTS[key] = PARTS.get(key, 0) + gc.mem_alloc() - b
    setattr(owner, name, staticmethod(f) if static else f)


def _warm_rows(ws):
    """The settings rows of a console in use: the recents full and a play
    record for each of the most carts the record keeps."""
    cm = ws.carts
    paths = ["/sd/carts/used.game%02d.moy" % i for i in range(cm._PLAYS_CAP)]
    ws.system.set("plays", {p: [3, 20261201 + i % 20] for i, p in enumerate(paths)},
                  persist=False)
    ws.system.set("desk_mru", paths[:cm._MRU_CAP], persist=False)


def _launch(loop, item, frames=10):
    ws = loop.ws
    ws.home.select_cart(item)
    for _ in range(3):
        loop.step()
    gc.collect()
    gc.disable()
    a = gc.mem_alloc()
    ws.open(plan="solo")
    spent = gc.mem_alloc() - a
    gc.enable()
    started = (ws.run.cart_frame is not None
               or getattr(ws.run.player, "lua", None) is not None)
    for _ in range(frames):
        loop.step()
    err = str(ws.cart_error)
    ws.home.go_home()
    for _ in range(10):
        loop.step()
    return spent, started, err


def launches(loop):
    info = {}
    import cart_manager
    import player
    import player_face
    ws = loop.ws
    for _ in range(30):
        loop.step()
    _warm_rows(ws)
    items = {it.get("title"): it for it in ws.home.runnable_items() if it.get("path")}
    for title in ("Brick Siege Lua", "Mesh Probe", "Frame Probe"):
        item = items[title]
        for _ in range(2):
            _launch(loop, item)
        spent, started, err = _launch(loop, item)
        info[title] = {"spent": spent, "started": started, "error": err}
    _wrap(cart_manager.CartManager, "note_recent", "note_recent")
    _wrap(player, "make_system_api", "make_system_api")
    _wrap(player_face.AppFace, "bind", "face.bind")
    _wrap(player.Player, "start", "Player.start")
    _wrap(player.Player, "_wants_layout", "_wants_layout", static=True)
    for name in ("_begin_run", "_prepare_world", "_grant_services",
                 "_build_namespace", "_start_runtime"):
        _wrap(player.Player, name, name)
    for name in ("rehydrate", "reslim"):
        _wrap(cart_manager.CartManager, name, name)
    import console
    for name in ("build_tilemap", "build_flags", "_build_pmem", "build_scenes"):
        _wrap(console.Workstation, name, name)
    import project
    _wrap(project.Project, "__init__", "Project")
    import moycore_glue
    for name in ("_sheet_of", "_lua_files", "_sheet_adopt", "cart_chunks",
                 "_run_flags", "put_scenes", "install_handles"):
        _wrap(moycore_glue, name, "glue." + name)
    _wrap(moycore_glue.MoycoreRun, "__init__", "MoycoreRun")
    for title in ("Brick Siege Lua", "Mesh Probe", "Frame Probe"):
        PARTS.clear()
        _launch(loop, items[title])
        info[title]["parts"] = dict(PARTS)
    print("RESULT " + json.dumps(info))
'''


def _stage(dest):
    carts = dest / "carts"
    shutil.copytree(ROOT / "system_carts" / "moybyte.brick_siege_lua.moy",
                    carts / "moybyte.brick_siege_lua.moy")
    app = carts / "test.mesh_probe.moy"
    app.mkdir()
    (app / "manifest.json").write_text(json.dumps(LUA_APP))
    (app / "main.lua").write_text(LUA_APP_MAIN)


@pytest.fixture(scope="module")
def launched(tmp_path_factory, once):
    return once("launch_alloc", lambda: _run(
        tmp_path_factory.mktemp("launch_alloc"), entry="launches", more=DRIVER,
        stage=_stage,
        why="This is the only check of what a launch allocates on the boards' "
            "Python heap: garbage a launch leaves is a whole-heap collection "
            "in a later frame."))


# What each launch may allocate, in bytes: what it allocates today (#81),
# rounded up. A Lua cart's scripts stay in its folder and its run's C reads
# them there (native/moy_play/moy_play.h, THE SCRIPTS): Python hands it the
# folder, so a Lua launch is its run's begin, its namespace (only the names
# Lua does not hold in C) and the recents (`note_recent`: the `desk_mru`
# row's text and the one play record it edits into the `plays` row's); a Lua
# app's adds the responsive probe, a buffer of a few hundred bytes whatever
# its script's size; a compiled cart's is its run's begin, whose module,
# main.wasm's head and sha256 its C reads from the folder
# (native/moy_play/moy_play_cart.c).
CEILING = {"Brick Siege Lua": 18 << 10, "Mesh Probe": 19 << 10, "Frame Probe": 17 << 10}


@pytest.mark.parametrize("title", sorted(CEILING))
def test_a_launch_allocates_under_its_ceiling(launched, title):
    info, text = launched
    got = info[title]
    assert got["started"] and got["error"] == "None", (got, text[-3000:])
    assert got["spent"] <= CEILING[title], (
        "%s's launch allocated %d bytes (ceiling %d); by part: %s"
        % (title, got["spent"], CEILING[title], got["parts"]))
