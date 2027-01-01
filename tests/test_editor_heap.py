"""Leaving the Editor gives its heap back, on the boards' MicroPython (the
board model `make unix-micropython` builds, booted as the T-Deck's console
by `test_frame_alloc`'s driver).

The Editor's parts -- the block, map, scene and music editors' UIs and the
paint surface (`Workstation.EDITOR_PARTS`) -- are built at their first use,
and going home lets them go (`Workstation.release_editor`), with the
workspace the Editor held and its head row's page (`EditorApp.release`).
A Guition S3 shares 8 MB of PSRAM between the Python heap and the C side,
and a visit that kept its parts left the heap a page short of growing.

So this opens the Editor on Star Catcher, walks every tab the cart offers,
goes home, and reads the live heap, the C engine's bytes
(`moy_uitree.mem`) and the buffers' (`moy_mem.bufs`, the pages' drawing
contexts among them) against what they were before the visit, then visits
again. The modules a visit imports are imported before the first reading:
on a board they are frozen, and here their bytecode would be the reading.
What the first visit keeps is what the console keeps once a process: its
caches (each glyph size and icon drawn, the pages' compiled templates, a
page module's state) and the Code and Config tabs' pages, which their
layers keep as the shell's other pages keep theirs (FIRST_KEPT,
FIRST_KEPT_C). The visits after it settle at keeping nothing (SLACK).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_frame_alloc as FA  # noqa: E402

# What a visit imports, imported before the readings (the driver checks the
# visit imports nothing else, so a new import names itself here).
MODULES = ("block_editor_ui", "block_pictures", "cards_layer", "clip_record", "code_complete",
           "code_layer", "code_ui", "dev_ble", "dev_camera", "editor_settings",
           "dev_leds", "dev_lora", "dev_mic", "dev_midi", "dev_usb", "editor_app", "editor_blocks",
           "editor_music", "editor_scene", "editor_sound", "editor_ui", "editors_base",
           "editors_block", "editors_music", "editors_scene", "map_editor_ui",
           "handbook_book", "music_editor_ui", "music_view", "note_grid", "paint_layer", "scene_editor_ui",
           "history_router", "uitree_editor", "uitree_pics", "view_host", "world2d")

DRIVER = r'''
def visits(loop):
    import gc, sys, json, moy_mem, moy_uitree
    ws = loop.ws

    def steps(n):
        for _ in range(n):
            loop.step()

    def live():
        gc.collect()
        gc.collect()
        return [gc.mem_alloc(), moy_uitree.mem()[0], sum([n for _at, n in moy_mem.bufs()])]

    steps(40)
    for m in MODULES:
        __import__(m)
    mods = set(sys.modules)
    cart = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")
    out = {"visits": []}
    for _ in range(3):
        before = live()
        ws.open_in_editor(cart)
        steps(5)
        tabs = []
        for t in ("cards", "blocks", "code", "paint", "map", "scene", "music"):
            if ws.editor_app._offers(t):
                ws.text.set_menu_view(t)
                steps(5)
                tabs.append(ws.menu_view)
        built = [a for a in ws.EDITOR_PARTS if ws.built(a) is not None]
        opened = live()
        ws.home.go_home()
        steps(5)
        out["visits"].append({"before": before, "opened": opened, "left": live(),
                              "tabs": tabs, "built": built, "top": ws.wm.top_kind(),
                              "kept": [a for a in ws.EDITOR_PARTS if ws.built(a) is not None],
                              "project": ws.editor_app.project is not None})
    out["imported"] = sorted(set(sys.modules) - mods)
    print("RESULT " + json.dumps(out))
'''

# What the first visit keeps, Python heap and the C engine's: 69,120 B and
# 7,828 B, the pages' drawing contexts outside both (`moy_mem.buf`).
FIRST_KEPT = 80 * 1024
FIRST_KEPT_C = 28 * 1024
SLACK = 2 * 1024


@pytest.fixture(scope="module")
def result(tmp_path_factory, once):
    info, _ = once("editor_heap", lambda: FA._run(
        tmp_path_factory.mktemp("editor_heap"), entry="visits",
        more="MODULES = %r\n" % (MODULES,) + DRIVER,
        why="the Editor's heap on the boards' MicroPython: this is its check there"))
    print(info)
    return info


def test_a_visit_walks_every_tab_and_imports_nothing_unlisted(result):
    v = result["visits"][0]
    assert {"cards", "code", "paint", "map", "scene", "music"} <= set(v["tabs"]), v["tabs"]
    assert len(v["built"]) >= 4, "the visit built no parts: the pin measures nothing"
    assert result["imported"] == [], (
        "a visit imports %s: list it in MODULES" % result["imported"])


def test_going_home_lets_the_editor_s_parts_and_workspace_go(result):
    for v in result["visits"]:
        assert v["top"] == "launcher"
        assert v["kept"] == [] and not v["project"], v


def test_the_first_visit_gives_back_all_but_the_console_s_caches(result):
    v = result["visits"][0]
    py, c = (v["left"][i] - v["before"][i] for i in (0, 1))
    assert v["opened"][0] - v["before"][0] > FIRST_KEPT + 48 * 1024, v     # the pin has power
    assert py <= FIRST_KEPT, "the first visit kept %d B of Python heap" % py
    assert c <= FIRST_KEPT_C, "the first visit kept %d B of the C engine's" % c


def test_the_visits_settle_at_giving_back_everything(result):
    assert result["visits"][0]["opened"][2] > result["visits"][0]["before"][2]  # the buffers are read
    v = result["visits"][-1]
    py, c, bufs = (v["left"][i] - v["before"][i] for i in (0, 1, 2))
    assert py <= SLACK and c <= SLACK and bufs == 0, v
