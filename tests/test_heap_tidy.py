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
    out["stale"] = steps(still)                          # garbage goes on a still screen
    print("RESULT " + json.dumps(out))
'''


def _stage(dest):
    shutil.copytree(ROOT / "system_carts" / "moybyte.brick_siege_lua.moy",
                    dest / "carts" / "moybyte.brick_siege_lua.moy")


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
