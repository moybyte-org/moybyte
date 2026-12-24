"""A launch allocates almost nothing on the Python heap (#320).

A tap on a card starts a run, and everything the start allocates in Python is
garbage the next collection pays for in a stopped frame: on a warm T-Deck a
Lua app's launch once allocated over 100 KB gross. The run itself is C's (the
Lua state, a compiled module); what Python owes a launch is the handle on it.

HOW IT MEASURES. The T-Deck's console boots on the boards' model (the
unix MicroPython of `make unix-micropython`, its modules frozen, its hardware
faked: `test_frame_alloc._run`), its settings rows warm as a used console's
are (a play record for each of `_PLAYS_CAP` carts).
Each cart is selected on the home, launched, run a few frames and closed
home twice to warm it, then launched once more with the collector off:
`gc.mem_alloc()` across `ws.open` is the launch's gross allocation. A
fourth launch runs with the launch's parts wrapped, so a failure prints
where the bytes went.

WHAT IT PINS. A Lua game, a Lua app, a compiled (wasm) cart and a compiled
Python game each launch under their ceiling (`CEILING`). A ceiling is what
the launch allocates today with room for noise; a change that brings one
down lowers it.
"""

import json
import shutil

import pytest

from test_frame_alloc import ROOT, _run
from tools.mpy_cart import compile_cart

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
TITLES = ("Brick Siege Lua", "Mesh Probe", "Frame Probe", "Star Catcher Mpy")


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
    """The settings rows of a console in use: a play record for each of the
    most carts the record keeps."""
    cm = ws.carts
    paths = ["/sd/carts/used.game%02d.moy" % i for i in range(cm._PLAYS_CAP)]
    ws.system.set("plays", {p: [3, 20261201 + i % 20] for i, p in enumerate(paths)},
                  persist=False)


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
               or getattr(ws.run.player, "lua", None) is not None
               or getattr(ws.run.player, "code", None) is not None)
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
    # The compiled game arrived as files: its consent is a made cart's, so
    # its launch runs rather than asks first (app_perms.asks_first).
    import app_perms
    app_perms.made_here(ws, items["Star Catcher Mpy"])
    for title in TITLES:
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
    for name in ("build_tilemap", "build_flags", "build_scenes"):
        _wrap(console.Workstation, name, name)
    import project
    _wrap(project.Project, "__init__", "Project")
    import moycore_glue
    for name in ("_sheet_of", "_lua_files", "_sheet_adopt", "cart_chunks", "_world",
                 "put_scenes", "install_handles"):
        _wrap(moycore_glue, name, "glue." + name)
    _wrap(moycore_glue.MoycoreRun, "__init__", "MoycoreRun")
    import code_area
    for name in ("install", "run"):
        _wrap(code_area, name, "code_area." + name)
    for title in TITLES:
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
    mpy = compile_cart(ROOT / "system_carts" / "moybyte.star_catcher.moy",
                       carts / "test.star_mpy.moy", module=True)
    man = json.loads((mpy / "manifest.json").read_text())
    man.update(title="Star Catcher Mpy", id="test.star_mpy")
    for key in ("system", "order"):
        man["moybyte"].pop(key, None)
    (mpy / "manifest.json").write_text(json.dumps(man))


@pytest.fixture(scope="module")
def launched(tmp_path_factory, once):
    return once("launch_alloc", lambda: _run(
        tmp_path_factory.mktemp("launch_alloc"), entry="launches", more=DRIVER,
        stage=_stage,
        why="This is the only check of what a launch allocates on the boards' "
            "Python heap: garbage a launch leaves is a whole-heap collection "
            "in a later frame."))


# What each launch may allocate, in bytes: what it allocates today (#320),
# rounded up. A Lua cart's scripts stay in its folder and its run's C reads
# them there (native/moy_play/moy_play.h, THE SCRIPTS), as it reads its map,
# tile flags, scenes and pmem (native/moycore/moycore_files.h, THE RUN'S
# WORLD), as its audio session's kernel reads its sounds (moy_audio.bank_file),
# and its config is a dict the run's C encodes (modmoycore.c's
# cfg_put). What a Lua launch allocates is its handle -- its run's begin and
# process queue, its grant (AppContext and its roles), its audio session,
# its MoycoreRun and the registrations its state calls back through, its
# namespace (only the names Lua does not hold in C), the launch check's
# granted and absent permissions -- and two pieces that are not: the
# payloads the shelf's rehydrate loads into the entry it holds (moy_carts.load's
# `into`: its config, its scripts' list, its images' names), which the shelf
# drops again at home (#66), and the one play record `note_recent` edits into
# the `plays` row's text. The workspace (Project) is the one going home
# left, reused. A Lua app's adds the responsive probe, a buffer of a few
# hundred bytes whatever its script's size, and its face. A compiled cart's
# is its run's begin, whose module, main.wasm's head and sha256 its C reads
# from the folder (native/moy_play/moy_play_cart.c), its CartFrame (the one a
# closed run left, reused), and the Player's checks before its load, each one
# call into C: the module's imports against the table, read from its head
# (moycore.wasm_missing), and its fit (moy_wasm.fit, a stand-in engine's on
# this model). A compiled Python game's is
# a Python run's: its namespace (a copy of its Run's, whose verbs the Run's
# first launch made: cart_api.make_api), its Pmem (its cells a Buf the
# store's C reads its pmem.bin into), its own map, flags and scenes built
# from its folder, its sheet decoded from the folder's file in C
# (moycore.sheet_read), and its main.mpy's code, which the loader reads from
# the file a buffer at a time, because this model's store has no code area
# (code_area.run's fallback; test_code_area holds the area's path, its
# signature's heap among it). Star Catcher's has the 2D event world too: its
# WorldRun and names, and about 1 KiB for each kind the cart declares.
CEILING = {"Brick Siege Lua": 6 << 10, "Mesh Probe": 13 << 9, "Frame Probe": 9 << 9,
           "Star Catcher Mpy": 16 << 10}


@pytest.mark.parametrize("title", sorted(CEILING))
def test_a_launch_allocates_under_its_ceiling(launched, title):
    info, text = launched
    got = info[title]
    assert got["started"] and got["error"] == "None", (got, text[-3000:])
    assert got["spent"] <= CEILING[title], (
        "%s's launch allocated %d bytes (ceiling %d); by part: %s"
        % (title, got["spent"], CEILING[title], got["parts"]))
