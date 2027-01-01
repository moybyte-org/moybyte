"""The console collects its heap while nobody waits (`Workstation.heap_tidy`).

A collection stops the console for as long as the live heap takes to mark,
some 47 ms on a Guition S3, and a launch and a run's end once made one each
between the press and the picture. The end's is owed now, and the idle branch
makes it once the screen has stood still, as it makes one of a heap gone
stale under a finger; the launch and the run's start make the one still due,
so no run is built around the last one's world.

Boots the T-Deck's console on the boards' model (`test_frame_alloc._run`) and
counts collections with `gc.pauses`.
"""

import json
import shutil

import pytest

from test_frame_alloc import ROOT, _run

DRIVER = r'''
def tidy(loop):
    import console
    ws = loop.ws

    def steps(k):
        a = gc.pauses()[0]
        for _ in range(k):
            loop.step()
        return gc.pauses()[0] - a

    def did(fn):
        a = gc.pauses()[0]
        fn()
        return gc.pauses()[0] - a

    still = console.HEAP_QUIET + 40
    item = [it for it in ws.home.runnable_items() if it.get("title") == "Brick Siege Lua"][0]
    ws.home.select_cart(item)
    steps(still)
    out = {"settled": steps(still)}
    out["launch"] = did(lambda: ws.open(plan="solo"))    # ... and its launch waits for none
    steps(5)
    out["leave"] = did(lambda: ws.home.go_home())
    out["owed"] = ws.heap_owed
    out["picture"] = steps(3)
    out["idle"] = steps(still)                           # the end's, once the home stands still
    out["paid"] = not ws.heap_owed
    ws.open(plan="solo")
    steps(5)
    ws.home.go_home()
    out["relaunch"] = did(lambda: ws.open(plan="solo"))  # at once: the last world goes first
    out["relaunch_paid"] = not ws.heap_owed
    ws.home.go_home()
    steps(still)
    junk = [bytearray(1000) for _ in range(console.HEAP_STALE // 1000 + 1)]
    junk = None
    warmed, tick = [], ws.covers.prefetch_tick

    def warm():
        warmed.append(gc.pauses()[0])
        tick()
    ws.covers.prefetch_tick = warm                       # a still pass's other work
    alone = []
    for _ in range(still):
        a, n = gc.pauses()[0], len(warmed)
        loop.step()
        if gc.pauses()[0] != a:
            alone.append(len(warmed) - n)
    out["stale"], out["alone"], out["warmed"] = len(alone), alone, len(warmed)  # garbage goes on a still screen
    print("RESULT " + json.dumps(out))
'''


APPS = r'''
def apps(loop):
    import app_perms, console
    ws = loop.ws
    still = console.HEAP_QUIET + 40

    def steps(k):
        a = gc.pauses()[0]
        for _ in range(k):
            loop.step()
        return gc.pauses()[0] - a

    def junk():
        for _ in range(console.HEAP_STALE // 1000 + 1):
            bytearray(1000)
    by = {}
    for c in ws.carts.all:
        by[c.get("title")] = c
    app_perms.made_here(ws, by["Calc"])
    app_perms.made_here(ws, by["Notes"])
    out = {}
    ws.open(by["Calc"])
    steps(still)
    junk()
    out["app"] = [steps(still), len(ws.procs.list), ws.procs.ticking()]
    ws.open(by["Notes"])
    steps(still)
    junk()
    n = ws.frame_state.frames_drawn
    out["two"] = [steps(still), len(ws.procs.list), ws.procs.ticking()]
    out["rests"] = ws.frame_state.frames_drawn - n
    p = ws.procs.list[0]
    d = p.draws
    p.player.face.owe()                 # the app behind has something to show
    steps(still)
    out["moved"] = [p.draws - d, ws.frame_state.frames_drawn - n, p.owed]
    ws.open(by["Brick Siege Lua"], plan="solo")
    steps(5)
    out["game"] = ws.procs.ticking()
    print("RESULT " + json.dumps(out))
'''


LUA_APP = r'''
def lua_app(loop):
    import app_perms, console, lua_ext, moycore
    ws = loop.ws
    for name in ("uitree.lua", "uitree_engine.lua"):     # frozen in an image
        with open("%s/" + name) as f:
            lua_ext._uitree_src[name] = f.read()

    def steps(k):
        for _ in range(k):
            loop.step()
    still = console.HEAP_QUIET + 40
    c = [c for c in ws.carts.all if c.get("path", "").endswith("pinger_lua.moy")][0]
    app_perms.made_here(ws, c)
    ws.open(c)
    steps(still)
    lua = ws.run.player.lua
    moycore.gc()
    kb = [moycore.lua_gc_mode(-1)[0]]
    err = lua.exec("local t = {} for i = 1, 6000 do t[i] = { i } end")
    kb.append(moycore.lua_gc_mode(-1)[0])
    steps(still)                        # a page's garbage in the app's own heap
    kb.append(moycore.lua_gc_mode(-1)[0])
    print("RESULT " + json.dumps({"lua": [err, kb]}))
'''


LUA_PAGE = '''ui.app("Pinger", { icon = "calc" })
ui.page("keys", function() ui.label("At rest") end, { title = "Pinger" })
'''


def _stage(dest):
    for app in ("calc", "notes"):
        shutil.copytree(ROOT / "system_carts" / ("moybyte.%s.moy" % app),
                        dest / "carts" / ("moybyte.%s.moy" % app), dirs_exist_ok=True)
    shutil.copytree(ROOT / "system_carts" / "moybyte.brick_siege_lua.moy",
                    dest / "carts" / "moybyte.brick_siege_lua.moy")
    shutil.copytree(ROOT / "tests" / "fixtures" / "apps" / "pinger_lua.moy",
                    dest / "carts" / "pinger_lua.moy")
    (dest / "carts" / "pinger_lua.moy" / "main.lua").write_text(LUA_PAGE)
    (dest / "carts" / "pinger_lua.moy" / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "id": "local.pinger", "title": "Pinger", "runtime": "lua",
         "main": "main.lua", "extensions": ["moybyte.uitree"],
         "moybyte": {"type": "app", "permissions": []}}))


@pytest.fixture(scope="module")
def tidied(tmp_path_factory, once):
    return once("heap_tidy", lambda: _run(
        tmp_path_factory.mktemp("heap_tidy"), entry="tidy", more=DRIVER, stage=_stage,
        why="Only the boards' model counts its collections, which a person waits "
            "through where the console makes them in a launch or an exit."))


def test_a_launch_and_an_exit_from_a_still_screen_wait_for_no_collection(tidied):
    info, text = tidied
    assert (info["settled"], info["launch"], info["leave"], info["picture"]) == (0, 0, 0, 0), text


def test_the_heap_a_run_left_is_collected_when_the_screen_stands_still(tidied):
    info, text = tidied
    assert info["owed"] and info["idle"] == 1 and info["paid"], text


def test_a_run_never_starts_around_the_last_ones_world(tidied):
    info, text = tidied
    assert info["relaunch"] == 1 and info["relaunch_paid"], text


def test_a_stale_heap_is_collected_once_on_a_still_screen(tidied):
    info, text = tidied
    assert info["stale"] == 1, text
    assert info["alone"] == [0] and info["warmed"] > 12, text      # ... in a pass of its own


@pytest.fixture(scope="module")
def desk(tmp_path_factory, once):
    return once("heap_tidy_desk", lambda: _run(
        tmp_path_factory.mktemp("heap_tidy_desk"), entry="apps", more=APPS, stage=_stage, desk=True,
        why="A desk's apps stay open; only the boards' model counts its collections."))


def test_a_desk_with_apps_open_collects_and_one_with_a_game_does_not(desk):
    info, text = desk
    assert info["app"][0] == 1 and not info["app"][2], text
    assert info["two"][0] == 1 and info["two"][1] >= 1 and not info["two"][2], text
    assert info["game"], text


def test_an_app_at_rest_gives_back_what_its_last_page_left(tmp_path):
    """Its own heap, which only a major collection of Lua's would else shrink:
    Moy Home's page changes took 1.3 MB of an 8 MB console that way."""
    layer = next((ROOT / "runtime").rglob("uitree.lua")).parent
    info, text = _run(tmp_path, entry="lua_app", more=LUA_APP % layer, stage=_stage, desk=True,
                      why="A desk's app rests; only the boards' model has the boards' heaps.")
    err, (base, full, rested) = info["lua"]
    assert err is None and full > base + 200, text
    assert rested < base + 20, text


def test_a_desk_rests_round_an_app_behind_that_has_nothing_to_draw(desk):
    """The running set keeps the loop painting only for a window with a frame
    to show (`Procs.shows`): an app behind another draws when it moves."""
    info, text = desk
    assert info["rests"] == 0, text
    draws, frames, owed = info["moved"]
    assert draws >= 1 and draws <= frames < 12 and owed == 0, text
