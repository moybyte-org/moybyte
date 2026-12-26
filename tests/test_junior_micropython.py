"""Editor Junior runs on the boards' MicroPython.

The host suite drives Junior on CPython, which takes what a board's
MicroPython refuses (a list assigned into a slice of a bytearray, among
others): Undo of a drawer move raised `NotImplementedError: array/bytes
required on right side` in the browser console while every host test passed.
This boots the desk console as tests/test_frame_alloc.py stages it (the
T-Deck's image with the windowed tier's modules, frozen, on a 1024x600
panel), opens Moy's Jump in Junior and walks its verbs: a drawer move, its
Undo and Redo, a tile turned into things and back, the sky, a solid switch,
a rule added, undone and redone, a stroke on the backdrop picture the game
draws and its Undo, the keys' ring and hint strip, every tab,
Grow and the way back, after each of the starter's levels played in the
frame. Each verb runs between frames, and a frame, a verb or the game that
raises is kept and fails the test.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_frame_alloc as FA  # noqa: E402
from unix_mp import require_unix_mp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CART = ROOT / "system_carts" / "moybyte.moys_jump.moy"

DRIVER = r'''
import sys
import json
import _thread
import time
ROOT = @ROOT@
sys.path.insert(0, ROOT + "/stage")
sys.path.insert(0, ROOT + "/fakes")
DONE = _thread.allocate_lock()
DONE.acquire()
FRAME_S = 1 / 60


class Keys:
    """One key pressed, as the input Junior's `handle_input` reads."""

    def __init__(self, name, held=False):
        self.name = name
        self.down = held

    def pressed(self, name):
        return name == self.name

    def held(self, name):
        return self.down and name == "a"

    def steps(self, name):
        return int(name == self.name)

    def any_pressed(self):
        return True


def main():
    info = {"errors": [], "verbs": []}
    errors = info["errors"]
    try:
        import fake_machine
        sys.modules["machine"] = fake_machine
        import moycore as _real_moycore
        import moycore_shim
        moycore_shim.install(_real_moycore, moycore_shim)
        sys.modules["moycore"] = moycore_shim
        import moybyte_sd
        moybyte_sd._live_mounted = True
        import device_boot
        import moy_runtime
        import moy_loop
        from wm_windowed import WindowedWM

        def _load(self, boot, store):
            carts, root = boot.load_carts(store, [], root=ROOT + "/carts", media="SD")
            import os
            import moy_store_base
            moy_store_base.seeded(root, [n for n in os.listdir(root)
                                         if moy_store_base.builtin_ns(n)])
            self.on_sd = True
            return carts, root, None

        moy_runtime.BusStore.load = _load
        import desktop_spine
        desktop_spine.POWER_SAVE_MS = 0
        build = moy_runtime.build_desktop

        def _windowed(*a, **k):
            k["wm"] = WindowedWM
            k["game_wh"] = (320, 240)
            k["panel_diagonal_in"] = 7.0        # a desk's glass: Junior opens on a desk
            return build(*a, **k)

        moy_runtime.build_desktop = _windowed
        ws = moy_runtime.run_desktop().ws
        frame = ws.frame

        # the kernel's step runs on past a frame that raises: keep each one
        def checked(dt):
            try:
                frame(FRAME_S)
            except Exception as e:
                if not errors:
                    sys.print_exception(e)
                errors.append("frame: " + repr(e))
                raise
        ws.frame = checked
        step = moy_loop.step

        def steps(n=6):
            for _ in range(n):
                step()

        def verb(name, fn, n=6):
            try:
                fn()
            except Exception as e:
                sys.print_exception(e)
                errors.append(name + ": " + repr(e))
                return
            steps(n)
            pl = ws.run.player
            if pl.cart_error:               # the game in Junior's frame stopped
                errors.append(name + ": the game: " + str(pl.cart_error))
                pl.cart_error = None
            info["verbs"].append(name)

        steps(60)
        ws.home.open_desk()
        steps(10)
        cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
        ws.open_in_editor(cart)
        steps(30)
        app = ws.editor_app
        info["junior"] = bool(app.junior)
        j = ws.editor_desk.junior_view()
        # its pictures in colour, from the sheet a desk image carries in its
        # fonts module (this staging has none), load and draw here
        import fontset as _fs
        was = _fs._data

        class _Fonts:
            ICONS = {"junior.moyjr": open(ROOT + "/junior.moyjr", "rb").read()}
        _fs._data = _Fonts
        j.pics = type(j.pics)()
        steps(5)
        info["pictures"] = [n for n in ("walk", "press:a", "then", "level") if j.pics.has(n)]
        _fs._data = was
        import junior_kinds as K
        import junior_rules as R
        p = ws.run.project
        k = j.kinds()
        # every level played in the frame a while: the starter's Blocks
        # compiled, run on this MicroPython
        info["levels"] = []
        for n in range(j.mapview().count()):
            verb("level%d" % n, lambda n=n: j.play_level(n), 90)
            ns = ws.run.player.ns
            info["levels"].append(ns.get("level") if ns is not None else None)
        verb("level0", lambda: j.play_level(0))
        # a drawer move (the brick from Ground to Backdrop), Undo, Redo, Undo
        verb("tab_map", lambda: j.tap(("tab", "map")))
        verb("move", lambda: j.move_kind(18, K.BACKDROP))
        info["moved"] = not p.flags[18] & 1
        verb("undo", lambda: j.tap(("undo", False)))
        info["undone"] = bool(p.flags[18] & 1)
        verb("redo", lambda: j.tap(("undo", True)))
        info["redone"] = not p.flags[18] & 1
        verb("undo_again", lambda: j.tap(("undo", False)))
        # a backdrop picture turned into things on every level, and back
        cells = bytes(p.tilemap.cells)
        verb("to_things", lambda: j.move_kind(19, K.THINGS))
        info["things"] = K.thing_tag(19) in k.drawer(K.THINGS)
        verb("undo_things", lambda: j.tap(("undo", False)))
        info["cells_back"] = bytes(p.tilemap.cells) == cells
        # a stamp on the level, its Undo, and a new level
        m = j.mapview()
        m.stamp = 18
        got = []

        import moy_journal

        def notes():
            return [e["note"] for e in moy_journal.journal_list(ws.cart["path"]) if e.get("note")]
        verb("stamp", lambda: got.append(j.did(m.put(j.level, 2, 2)) or notes()[-1][0]))
        info["stamped"] = got
        verb("undo_stamp", lambda: j.tap(("undo", False)))
        count = m.count()
        verb("new_level", lambda: j.tap(("level", -1)))
        info["levels_made"] = m.count() - count
        # a stroke on the Paint page, its Undo, and a new picture
        verb("tab_paint", lambda: j.tap(("tab", "paint")))
        pv = j.paintview()

        def stroke():
            pe = pv.editor()
            pv._gen = pe._hist.gen
            pe.n, pe.size, pe.erase = pv.sprite(), 1, False
            pe.begin_stroke()
            pe.paint(1, 1)
            pe.paint(2, 1)
            j.did(pv.release(0, 0))
        verb("paint", stroke)
        info["painted"] = notes()[-1][0]
        verb("undo_paint", lambda: j.tap(("undo", False)))
        verb("new_picture", lambda: j.tap(("new", K.BACKDROP)))
        # the backdrop picture: a stroke the game draws, and its Undo
        verb("backdrop_open", lambda: j.tap(("pic", K.PICTURE)) or ws.mark_dirty())

        def backdrop():
            x, y, s = pv._geo
            pv.press(x + 10 * s, y + 10 * s)
            pv.drag(x + 30 * s, y + 10 * s)
            j.did(pv.release(0, 0))
        verb("backdrop_paint", backdrop, 30)
        bd = pv.backdrop
        info["backdrop"] = [notes()[-1][1], bd().get(20, 10), "backdrop" in p.images]
        verb("backdrop_undo", lambda: j.tap(("undo", False)))
        info["backdrop_undone"] = bd().get(20, 10)
        verb("tab_map", lambda: j.tap(("tab", "map")))
        # the sky, and its Undo
        sky = k.sky()
        verb("sky", lambda: j.tap(("stamp", K.SKY)))
        info["sky"] = [sky, k.sky()]
        verb("undo_sky", lambda: j.tap(("undo", False)))
        info["sky_back"] = k.sky()
        # a thing's solid switch, and its Undo
        verb("tab_rules", lambda: j.tap(("tab", "rules")))
        solid = k.solid("critter")
        verb("solid", lambda: j.tap(("solid", "critter")))
        info["solid"] = [solid, k.solid("critter")]
        verb("undo_solid", lambda: j.tap(("undo", False)))
        info["solid_back"] = k.solid("critter")
        # a rule added, undone and redone
        verb("rule", lambda: j.edit(R.add_rule, "moy", "press:a",
                                    [R.make_action(j.program(), "jump")]))
        info["rules"] = [s.when for s in R.strips(j.program(), "moy")]
        verb("undo_rule", lambda: j.tap(("undo", False)))
        info["rules_undone"] = [s.when for s in R.strips(j.program(), "moy")]
        verb("redo_rule", lambda: j.tap(("undo", True)))
        info["rules_redone"] = [s.when for s in R.strips(j.program(), "moy")]
        # the keys: the ring, the hint strip and the play line's key
        for name in ("down", "down", "right"):
            verb("key_" + name, lambda name=name: j.handle_input(Keys(name)))
        info["keys"] = j.keys
        # every tab, under the keys and then by touch
        for tab in ("paint", "map", "music", "rules"):
            verb("tab_" + tab, lambda tab=tab: j.tap(("tab", tab)))
        # the keys on the picture: a line drawn with A held, and its Undo
        verb("keys_paint", lambda: j.tap(("tab", "paint")) or j.tap(("pic", "moy")))
        j.focus = (1, 0)
        n = len(notes())
        verb("keys_to_picture", lambda: j.handle_input(Keys("b")))
        for name, held in (("a", True), ("right", True), ("down", True), ("", False)):
            verb("stroke_" + name, lambda name=name, held=held: j.handle_input(Keys(name, held)))
        info["key_stroke"] = [j._on_grid(), len(notes()) - n]
        verb("undo_stroke", lambda: j.tap(("undo", False)))
        # Grow to the full Editor and back
        verb("grow", app.grow_junior)
        info["grown"] = not app.junior
        verb("back", app.back_to_junior)
        info["back"] = bool(app.junior)
        steps(10)
        print("RESULT " + json.dumps(info))
    except BaseException as exc:             # noqa -- say it, then end the run
        sys.print_exception(exc)
    DONE.release()


_thread.stack_size(4 << 20)
_thread.start_new_thread(main, ())
DONE.acquire()
time.sleep_ms(50)
'''


def _ran(tmp_path, driver, desk):
    """What `driver` reported, with no error."""
    exe = require_unix_mp(
        "moycore", "moy_gfx", "moy_audio", board_model=True,
        why="Junior's verbs on the boards' MicroPython: the host suite runs them on "
            "CPython, which takes idioms a board refuses.")
    FA._stage(tmp_path, exe, desk=desk)
    if not (tmp_path / "carts" / CART.name).exists():
        shutil.copytree(CART, tmp_path / "carts" / CART.name)
    script = tmp_path / "driver.py"
    shutil.copy(ROOT / "native" / "moy_ui" / "icons" / "junior" / "junior.moyjr", tmp_path)
    script.write_text(driver.replace("@ROOT@", repr(str(tmp_path))))
    out = subprocess.run([exe, "-X", "heapsize=64M", str(script)],
                         stdin=subprocess.PIPE, capture_output=True, text=True, timeout=600)
    text = out.stdout + out.stderr
    info = None
    for line in text.splitlines():
        if line.startswith("RESULT "):
            info = json.loads(line[7:])
    assert info is not None, "the driver reported nothing:\n" + text[-4000:]
    assert not info["errors"], (info["errors"][:3], text[-3000:])
    return info


def test_junior_s_verbs_run_on_the_boards_micropython(tmp_path):
    info = _ran(tmp_path, DRIVER, desk=True)
    assert info["junior"], info
    assert info["pictures"] == ["walk", "press:a", "then", "level"], info
    assert info["moved"] and info["undone"] and info["redone"], info
    assert info["things"] and info["cells_back"], info
    assert info["sky"][0] != info["sky"][1] and info["sky_back"] == info["sky"][0], info
    assert info["solid"][0] != info["solid"][1] and info["solid_back"] == info["solid"][0], info
    assert "press:a" in info["rules"] and "press:a" not in info["rules_undone"], info
    assert info["rules_redone"] == info["rules"], info
    assert info["stamped"] == ["map"] and info["levels_made"] == 1, info
    assert info["painted"] == "paint", info
    assert info["backdrop"] == [-3, 11, True] and info["backdrop_undone"] == 0, info
    assert info["key_stroke"] == [True, 1], info
    assert info["keys"] and info["grown"] and info["back"], info
    assert info["verbs"][-2:] == ["grow", "back"], info
    assert info["levels"] == list(range(len(info["levels"]))), info
    assert "level6" in info["verbs"], info


# The handheld's Junior on the T-Deck's own console: DRIVER up to its boot, with no desk.
SMALL = DRIVER.split("        steps(60)\n        ws.home.open_desk()")[0].replace(
    "        moy_runtime.build_desktop = _windowed\n", "").replace(
    "        from wm_windowed import WindowedWM\n", "") + r'''        steps(60)
        ws.home.edit([c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0])
        steps(30)
        app = ws.editor_app
        L = ws.junior_layer
        j = L.junior
        info["junior"] = [bool(app.junior), ws.sys_canvas.w, ws.sys_canvas.h]
        import junior_rules as R
        p = ws.run.project

        def files():
            return (json.loads(json.dumps(j.program()["objects"])), bytes(p.tilemap.cells), bytes(p.sheet.pix))
        was = files()
        for words in (False, True):
            if words:
                verb("words", L.words)
            var = R.counters(j.program())[0]["p"]["var"]
            for page, sheets in (
                    ("rules", [("rule", -1, -1), ("tile", 0, -1), ("add", 0, -1), ("tile", 0, 0),
                               ("cnew",), ("counter", var), ("more",)]),
                    ("paint", [("pics",), ("more",)]), ("map", [("pics",), ("levels",), ("more",)]),
                    ("music", [("more",)])):
                verb(page, lambda page=page: L.take(("tab", page)))
                for t in sheets:
                    verb("%s_%s" % (page, t[0]), lambda t=t: L.sheet("more") if t[0] == "more" else L.take(t), 20)
                    for name in ("down", "right", "down"):
                        verb("key_" + name, lambda name=name: L.handle_input(Keys(name)), 2)
                    verb("back", L.back)
        j.pick = None
        info["looked"] = files() == was
        verb("rules", lambda: L.take(("tab", "rules")))
        j.pick = {"kind": "add", "strip": 0, "tile": -1}
        verb("jump", lambda: L.take(("pick", "jump")))
        verb("map", lambda: L.take(("tab", "map")))
        verb("stamp", lambda: j.did(j.mapview().put(0, 3, 3)))
        verb("music", lambda: L.take(("tab", "music")))
        verb("drum", lambda: L.take(("drum", 1)))
        verb("hear", lambda: L.take(("hear",)))
        info["changed"] = [a != b for a, b in zip(was, files())]
        for k in range(3):
            verb("undo", lambda: L.take(("undo", False)))
        info["undone"] = files() == was
        verb("play", lambda: L.take(("play",)), 20)
        info["ran"] = [bool(ws.run.player.ns), ws.run.player.ns.get("level")]
        info["quiet"] = not j.musicview().heard
        verb("fix", ws.home.fix_in_junior, 10)
        info["fixed"] = bool(app.junior)
        verb("grow", app.grow_junior)
        info["grown"] = not app.junior
        verb("to_junior", lambda: app.open_zone_tab("to_junior"), 10)
        info["back"] = bool(app.junior)
        path = ws.cart["path"]
        verb("home", ws.home.go_home)
        verb("again", lambda: ws.open_in_editor([c for c in ws.carts.all if c["path"] == path][0]), 20)
        j, p = ws.junior_layer.junior, ws.run.project
        info["kept"] = files() == was
        print("RESULT " + json.dumps(info))
    except BaseException as exc:             # noqa -- say it, then end the run
        sys.print_exception(exc)
    DONE.release()
''' + DRIVER[DRIVER.index("\n\n_thread.stack_size"):]


def test_the_handheld_s_junior_runs_on_the_boards_micropython(tmp_path):
    """Every page and sheet with and without its words, by keys; a rule, a stamp and a beat, and
    their Undo; Hear, Junior's Play and Fix in Junior; Grow and the way back; opened again."""
    info = _ran(tmp_path, SMALL, desk=False)
    assert info["junior"] == [True, 320, 240], info
    assert info["looked"] and info["changed"] == [True, True, False] and info["undone"], info
    assert info["ran"][0] and info["quiet"] and info["fixed"], info
    assert info["grown"] and info["back"] and info["kept"], info
