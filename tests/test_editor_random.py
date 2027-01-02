"""A random person in the Editor: seeded edits over its tabs, left by a random
way, the game opened again on a fresh console or, with `--same`, in the one it
was left in, and every file and every tab compared with what the person saw; at
the end everything undone, back to the start, or as far as a history that gave
up its oldest steps goes. On a handheld and on a desk. A failing run is shrunk to the shortest steps that fail the same way.

The tests play a few fixed seeds. More of them, by hand:

    .venv/bin/python tests/test_editor_random.py [--desk] [--full] [--late] [--same] [--seed N] [--runs N] [--steps N] [--one SEED]

`--full`: the store runs out of room now and then, and has it again. `--late`:
the saver writes beside the frames. `--same`: no restart between two openings,
every way in, the keys elsewhere on the desk, and another's writes of the
game's files.
"""

import argparse
import contextlib
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time as _time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import pytest  # noqa: E402

from runtime import blocks as B, host_app, moy_carts, moy_journal, ticks  # noqa: E402
from runtime.editors_scene import SceneEditor  # noqa: E402
from runtime.editors_sheet import SpriteSheet, TileMap, tile_flags  # noqa: E402
from runtime.project_store import ProjectStore  # noqa: E402
from store_room import Room  # noqa: E402

DT = 1 / 30
EDIT = [{"key": "spd", "type": "int", "min": 0, "max": 10, "default": 3, "card": "SPD {value}"},
        {"key": "hard", "type": "choice", "options": ["yes", "no"], "default": "no", "card": "HARD {value}"}]
TABS = ("cards", "blocks", "code", "paint", "map", "scene", "music")
SPACES = {"cards": "settings", "blocks": "blocks", "code": "code", "paint": "art", "map": "art",
          "scene": "world", "music": "sound"}
KINDS = ("blocks", "py", "lua", "multi", "multi")       # the game of seed N is KINDS[N % 5]


class Clock:
    """The console's ticks, moved by the run alone."""
    t = 1000000

    def ticks_ms(self):
        return self.t

    def __getattr__(self, n):
        return getattr(_time, n)


CLOCK = Clock()
ROOMY = 50                          # a journal this long may have given up its start since (moy_journal.h, THE BUDGET)
SAVER = [False]                     # whether the saver is a board's, its writes behind the frame that asks


class Bad(Exception):
    """What the person sees or finds is not what it must be."""


# -- the carts -------------------------------------------------------------------------------

def _copy_seed(carts, seed, folder, title):
    dst = carts / folder
    shutil.copytree(ROOT / "system_carts" / seed, dst)
    man = json.loads((dst / "manifest.json").read_text())
    man["title"], man["id"] = title, folder[:-4]
    for k in ("system", "order", "seed", "fixture", "editor"):
        man.setdefault("moybyte", {}).pop(k, None)
    man["moybyte"]["edit"] = EDIT
    (dst / "manifest.json").write_text(json.dumps(man))
    return dst


def make_store(root, kind):
    carts = root / "carts"
    moy_carts.ensure_dirs(str(carts))
    if kind == "py":
        moy_carts.create("Table", str(carts), src="def _draw():\n    cls(1)\n", type="game", edit=EDIT)
    elif kind == "multi":
        d = carts / "local.table.moy"
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps(
            {"format": "moy-1", "title": "Table", "main": "main.lua", "runtime": "lua", "type": "game",
             "id": "local.table", "sources": ["lib.lua", "main.lua"]}))
        (d / "main.lua").write_text("function _draw() cls(1) end\n")
        (d / "lib.lua").write_text("function helper() end\n")
    else:
        _copy_seed(carts, {"lua": "moybyte.sakura_lua.moy", "blocks": "moybyte.catch_the_stars.moy"}[kind],
                   "local.table.moy", "Table")
    _copy_seed(carts, "moybyte.catch_the_stars.moy", "local.other.moy", "Other")


def boot(root, desk):
    kw = dict(sys_size=(1024, 600), panel_diagonal_in=7.0, font_scale=1, windowed=True) if desk else {}
    ws = host_app.build_workstation(str(root / "carts"), **kw)
    ws.drv = host_app.ConsoleDriver(ws)
    if desk:
        ws.home.open_desk()
    for c in ws.carts.all:
        if ws.notices.asks(c):
            import app_perms
            ws.consent.record(app_perms.app_id(c), app_perms.perms_of(c))
    return ws


def cart_of(ws, title="Table"):
    return next(c for c in ws.carts.all if str(c.get("title")).startswith(title))


def frames(ws, n=2, ms=33):
    for _ in range(n):
        CLOCK.t += ms
        ws.drv.frame(DT)
        if SAVER[0]:                # a board's saver writes beside the frames
            moy_journal._native._save_hold(False)
            moy_journal._native._save_hold(True)


def files(root, folder="local.other.moy"):
    d = root / "carts" / folder
    return {str(p.relative_to(d)): p.read_bytes() for p in d.rglob("*")
            if p.is_file() and "thumbs" not in str(p) and "pmem" not in p.name}


# -- what the cart is, on the card and in the Editor ------------------------------------------

def _prog(p):
    if p is None:
        return None
    p = {k: v for k, v in B.prune_empty_objects(p).items() if k not in ("made", "owed")}
    return json.loads(json.dumps(p, sort_keys=True))


def _scene(text):
    return SceneEditor(text or "").serialize()


def _sheet(text):
    return bytes(SpriteSheet.from_hex(text, cols=16, rows=32).pix) if text else bytes(128 * 256)


def _map(text):
    if not text:
        text = TileMap().to_hex()
    m = TileMap.from_hex(text)
    return (m.w, m.h, bytes(m.cells))


def _cards(cfg):
    """The settings as the cards show them: one not kept is its schema's default."""
    return dict([(f["key"], f["default"]) for f in EDIT], **(cfg or {}))


def on_card(path):
    """The cart's documents as its files tell them."""
    c = moy_carts.load(str(path))
    if not c:
        raise Bad("the cart does not load: %s" % path)
    out = {"code:" + n: moy_carts.source_text(c, n) or "" for n in moy_carts.cart_sources(c)}
    out["paint"] = _sheet(c.get("sprites"))
    out["flags"] = bytes(tile_flags(c["flags"])) if c.get("flags") else bytes(512)
    out["map"] = _map(c.get("map"))
    for n in c.get("scene_names") or ():
        out["scene:" + n] = _scene((c.get("scenes") or {}).get(n))
    out["music"] = json.loads(json.dumps(c.get("sounds"))) if c.get("sounds") else None
    out["blocks"] = _prog(c.get("blocks"))
    out["cards"] = _cards(c.get("cfg"))
    out["title"] = (c.get("title"), c.get("author") or "")
    out["grad"] = bool(c.get("graduated"))
    return out


def in_ram(ws):
    """The documents the Editor holds, as the person sees them: those it has built alone."""
    app = ws.built("editor_app")
    p = app.project if app is not None else None
    if p is None or not p.cart:
        return {}
    out = {}
    front = ws.run.project is p
    for n in () if p.cart.get("blocks") else moy_carts.cart_sources(p.cart):
        if moy_carts.source_text(p.cart, n) is not None:
            out["code:" + n] = moy_carts.source_text(p.cart, n)
    main = p.cart.get("main", "main.py")
    if front and main in ws.history.owed_files() or main in p.unsaved and p.left_blocks():
        # undone and not written yet, or typed in a game of blocks and refused
        out["code:" + main] = moy_carts.source_text(p.cart, main)
    if ws.editor is not None and not ws.editor.read_only:
        out["code:" + ws.text.code_file_name()] = ws.editor.text()
    if ws.paint is not None and ws.paint.sheet is p._sheet or p._sheet is not None and "sprites.moygfx" in p.unsaved:
        out["paint"] = bytes(p._sheet.pix)
    if not p._world_later:
        out["flags"] = bytes(p._flags)
        out["map"] = (p._tilemap.w, p._tilemap.h, bytes(p._tilemap.cells))
        for n in p._scenes.names:
            out["scene:" + n] = _scene(p._scenes.raw(n))
    se = getattr(ws.built("scene_ui"), "sceneedit", None)
    if se is not None and ws.scene_ui.scene_name:
        out["scene:" + ws.scene_ui.scene_name] = _scene(se.serialize())
    me = getattr(ws.built("music_ui"), "musicedit", None)
    if me is not None and front:
        out["music"] = json.loads(json.dumps(me.bank.to_dict()))
    elif "sounds.json" in p.unsaved and p._bank is not None:       # a full card's, its tab closed by another game
        out["music"] = json.loads(json.dumps(p._bank.to_dict()))
    if p.left_blocks():                 # with code the store refused, which has yet to say so
        out["grad"] = True
    be = getattr(ws.built("block_ui"), "blocks_ed", None)
    if be is not None and not ws.block_ui.blk_protect and (not ws.block_ui.blk_graduated
                                                           or "blocks.json" in p.unsaved):
        out["blocks"] = _prog(be.program)
    if p.config is not None:
        out["cards"] = _cards(p.config)
        out["title"] = (p.cart.get("title"), p.cart.get("author") or "")
    return out


def _brief(v):
    s = repr(v)
    return s if len(s) < 160 else s[:70] + " ... " + s[-70:] + " (%d)" % len(s)


def differ(want, got, what, skip=()):
    for k in sorted(set(want) | set(got)):
        if k in skip or k not in want or k not in got:
            continue
        a, b = want[k], got[k]
        if a == b:
            continue
        if k == "music" and (a is None or b is None):
            continue                    # the bank a game without one is shown
        raise Bad("%s: %s is %s, and was %s" % (what, k, _brief(b), _brief(a)))


# -- the steps -------------------------------------------------------------------------------

def _touch(ws, tab):
    """What the routers mark at an edit's press."""
    ws.history.edit_ms = CLOCK.t
    ws.mark_dirty()
    desk = ws.editor_app._desk()
    if desk is not None:
        desk._owe_restart(tab)


def edit_code(ws, r):
    ed = ws.editor
    if ed is None or ed.read_only:
        return
    ws.history.code_burst_open()
    k = r.randrange(6)
    ed.goto_row(r.randrange(len(ed.lines)), 0)
    if k < 3:
        for ch in "%s%d\n" % (r.choice(("# ", "x = ", "--")), r.randrange(100)):
            ed.key(ord(ch)) if ch != "\n" else ed.key(13)
    elif k == 3:
        ed.key(ord(r.choice("(=ab\"")))
    elif k == 4:
        for _ in range(r.randrange(1, 9)):
            ed.key(8)
    else:
        ed.key(ord(" "))
    _touch(ws, "code")


def edit_paint(ws, r):
    pe = ws.paint
    if pe is None:
        return
    pe.n, pe.color = r.randrange(24), r.randrange(1, 16)
    k = r.randrange(9)
    if k < 4:
        pe.begin_stroke()
        for _ in range(r.randrange(1, 5)):
            pe.paint(r.randrange(8), r.randrange(8))
        pe.end_stroke()
    elif k == 4:
        pe.fill(r.randrange(8), r.randrange(8))
    elif k == 5:
        ws.paint_layer._toggle_flag(r.randrange(8))
    elif k == 6:
        pe.clear()
    elif k == 7:
        pe.rotate()
    else:
        pe.stamp_shape(0, 0, r.randrange(8), r.randrange(8))
    _touch(ws, "paint")


def edit_map(ws, r):
    me = ws.map_ui.mapedit
    if me is None:
        return
    me.brush = r.randrange(1, 64)
    w, h = me.tilemap.w, me.tilemap.h
    me.begin_edit()
    k = r.randrange(6)
    x, y = r.randrange(w), r.randrange(h)
    if k < 3:
        me.place(x, y)
    elif k == 3:
        me.erase(x, y)
    elif k == 4:
        me.fill_rect(x, y, min(w - 1, x + 4), min(h - 1, y + 3))
    else:
        me.end_edit()
        ws.map_ui._map_resize(*r.choice(((1, 0), (-1, 0), (0, 1), (0, -1))))
        me.begin_edit()
    me.end_edit()
    _touch(ws, "map")


def edit_scene(ws, r):
    se = ws.scene_ui.sceneedit
    if se is None:
        return
    k = r.randrange(6)
    if k < 3 or not se.rows:
        se.place(r.randrange(40) * 8, r.randrange(30) * 8)
    else:
        se.sel = r.randrange(len(se.rows))
        if k == 3:
            se.delete_sel()
        elif k == 4:
            se.nudge_sel(r.choice((-8, 8)), 8)
        else:
            se.set_tag(r.choice(("foe", "star", "hero")))
    ws.scene_ui._sync_live()
    _touch(ws, "scene")


def edit_music(ws, r):
    me = ws.music_ui.musicedit
    if me is None:
        return
    k = r.randrange(9)
    me.select_cursor(r.randrange(8))
    if k < 3:
        me.set_pitch(r.randrange(40, 70))
    elif k == 3:
        me.cycle_wave()
    elif k == 4:
        me.duplicate_sfx()
    elif k == 5:
        me.set_name(r.choice(("zip", "zap", "zop")))
    elif k == 6:
        me.add_slot()
    elif k == 7:
        me.delete_sound()
    else:
        me.nudge_speed(r.choice((-1, 1)))
    _touch(ws, "music")


def edit_blocks(ws, r):
    be = ws.block_ui.blocks_ed
    if be is None or ws.block_ui.blk_graduated or ws.block_ui.blk_protect:
        return
    k = r.randrange(7)
    for _ in range(r.randrange(8)):
        be.move(1)
    if k < 3:
        be.insert_block("cls", {"color": r.choice(("red", "blue", "green"))})
    elif k == 3:
        be.delete()
    elif k == 4:
        be.new_var()
    elif k == 5:
        be.duplicate()
    else:
        be.move_block(r.choice((-1, 1)))
    _touch(ws, "blocks")


def edit_cards(ws, r):
    k = r.randrange(5)
    cl = ws.cards_layer
    if k < 3 and cl.field("spd"):
        cl.set_int("spd", r.randrange(11))
    elif k == 3:
        cl.commit_meta("Table %d" % r.randrange(5), r.choice(("", "me", "you")))
    _touch(ws, "cards")


EDITS = {"code": edit_code, "paint": edit_paint, "map": edit_map, "scene": edit_scene, "music": edit_music,
         "blocks": edit_blocks, "cards": edit_cards}


class Run:
    was_full = pushed = named = long = False

    def __init__(self, root, desk, kind, room):
        self.root, self.desk, self.kind, self.room = root, desk, kind, room
        make_store(root, kind)
        self.ws = boot(root, desk)
        self.other = None
        self.path = cart_of(self.ws)["path"]
        self.open()
        self.start = on_card(self.path)
        self.tabs = [t for t in TABS if self.ws.editor_app._offers(t)]
        self.other = files(root)

    # -- the verbs
    def open(self, how="shelf"):
        """The game in the Editor, by the way in `how`."""
        ws = self.ws
        cart = cart_of(ws)
        if how == "projects" and self.desk:
            ws.home.open_projects()
            frames(ws, 2)
        elif how == "other":
            ws.open_in_editor(cart_of(ws, "Other"))
            frames(ws, 2)
        elif how in ("played", "fix"):          # run first; `fix`: the pause card's Edit takes the run's own game
            ws.open(cart)
            frames(ws, 3)
            if how == "fix":
                cart = ws.cart or cart
                ws.spine.exit_to_caller()
            else:
                ws.home.go_home()
            frames(ws, 2)
        ws.open_in_editor(cart)
        frames(ws, 3)
        if ws.cart is None or ws.editor_app.project is None:
            raise Bad("the Editor did not open the game")

    def tab(self, t):
        ws = self.ws
        if self.desk:
            d = ws.editor_desk
            d.switch(SPACES[t])
            frames(ws, 1)
            for i, (pane, _r, _p) in enumerate(d.panes()):
                if t in pane:
                    d._tabs[pane] = pane.index(t)
                    d.focus_pane(i)
        else:
            ws.text.set_menu_view(t)
        frames(ws, 1)
        if ws.editor_app.tab != t:
            raise Bad("tab %s did not open: %s" % (t, ws.editor_app.tab))

    def pane(self, i):
        """On a desk, a press on another pane of the workspace on show."""
        if self.desk:
            self.ws.editor_desk.focus_pane(i)
            frames(self.ws, 1)

    def seen(self):
        """What the person would say the game is: the Editor's documents over the files."""
        ws = self.ws
        ws.history._seal_active_local()
        out, ram = on_card(self.path), in_ram(ws)
        if "map" in ram:                # the world is built: a scene it has not is undone away
            out = {k: v for k, v in out.items() if not k.startswith("scene:")}
        out.update(ram)
        return out

    def step(self, s):
        ws, op = self.ws, s[0]
        app = ws.editor_app
        if op == "tab" and not self.long:
            self.long = len(moy_journal.journal_list(str(self.path))) >= ROOMY
        if op != "leave" and ws.wm.input_kind() != "menu":
            return                      # the keys stayed with the other game: nothing reaches the Editor
        if op == "tab":
            self.tab(s[1])
        elif op == "pane":
            self.pane(s[1])
        elif op == "edit":
            t = app.tab
            if t in EDITS:
                EDITS[t](ws, random.Random(s[1]))
                frames(ws, 1)
        elif op in ("undo", "redo"):
            self.walk(op, s[1])
        elif op == "wait":
            frames(ws, 2, 3000)
            frames(ws, 3, 400)
        elif op == "file":
            names = ws.text.code_sources()
            if app.tab == "code" and len(names) > 1:
                ws.text.open_code_file(names[s[1] % len(names)])
                frames(ws, 1)
        elif op == "sync":              # the shelf read again: nothing of its own is taken for another's
            up = ws.notice_up
            ws.carts.synced()
            frames(ws, 1)
            if ws.confirm.open or app.asked or ws.notice_up is not up and "changed" in str(ws.notice_up):
                raise Bad("the Editor takes its own save for somebody else's: %s" % (ws.notice_up,))
        elif op == "beside" and self.desk:
            # another game opened in front of the Editor, looked at, and the Editor's window pressed
            ws.open(cart_of(ws, "Other"))
            frames(ws, 3)
            if s[1] & 1:
                frames(ws, 2, 3000)
            ws.wm.move_focus("menu")
            frames(ws, 3)
            if ws.confirm.open:
                ws.confirm.cancel()
                frames(ws, 1)
        elif op == "full":
            self.room.full = bool(s[1])
            self.was_full = True
        elif op == "restart" and self.desk:     # the game started anew beside the Editor, and the Editor pressed
            want = self.parses(self.seen())
            app.leave(restart=True, keys=False)
            frames(ws, 4)
            ws.wm.move_focus("menu")
            frames(ws, 2)
            if ws.wm.input_kind() == "menu":
                differ(want, self.seen(), "after Restart beside", self.made(self.seen()))
        elif op == "away" and self.desk:
            self.away(s[1], s[2])
        elif op == "push":
            self.push(s[1])
        elif op == "leave":
            self.leave(*s[1:])

    def away(self, how, seed):
        """An edit, and the keys go elsewhere on the desk: the pause saves it all the same."""
        ws, app = self.ws, self.ws.editor_app
        if how == "game":
            app.leave()
            frames(ws, 3)
            ws.wm.move_focus("menu")
            frames(ws, 1)
        if app.tab in EDITS:
            EDITS[app.tab](ws, random.Random(seed))
        frames(ws, 1)
        want = self.parses(self.seen())
        {"game": lambda: ws.wm.move_focus("desktop"), "settings": ws.open_settings,
         "projects": ws.home.open_projects}[how]()
        self.pause()
        got = on_card(self.path)
        if not self.was_full:
            differ(want, got, "the files, the keys with %s" % how, self.made(got))
        ws.wm.move_focus("menu")
        frames(ws, 2)

    def push(self, seed):
        """Another writes a file of the game (a cable, the page): after the pause, or while an edit or an undo
        waits for its save. One in the same file is asked about, and either answer is given. On a full card it
        comes with room again: what a refused change kept from being read is read then."""
        ws, r, full, late = self.ws, random.Random(seed), self.room.full, False
        settled = r.random() < .5
        if settled:
            ws.editor_app.save_current()
            frames(ws, 2)
        elif r.random() < .5:
            self.press("undo")
            frames(ws, 1)
        want, d = self.seen(), Path(self.path)
        if self.named and not settled:      # the person's own title taken back: the one another gave is there
            want.pop("title", None)
        names = [n for n in ("sprites.moygfx", "map.moymap", "main.lua") if (d / n).exists()]
        if self.kind == "py":
            names.append("main.py")
        name = r.choice(names + ["manifest.json"])
        f, k = d / name, None
        if name == "manifest.json":
            man = json.loads(f.read_text())
            man["title"] = "Table %d" % r.randrange(90, 99)
            new, k = json.dumps(man), "title"
        elif name.startswith("main"):
            new = f.read_text() + ("--" if name == "main.lua" else "#") + " theirs %d\n" % r.randrange(99)
            k = "code:" + name
        else:
            new = f.read_text()
            rows = new.find("\n")          # (the first line is what the file is)
            at = r.choice([i for i, c in enumerate(new) if c in "0123456789abcdef" and i > rows] or [None])
            if at is None:
                return                  # cleared
            new = new[:at] + ("1" if new[at] != "1" else "2") + new[at + 1:]
            k = "paint" if name[0] == "s" else "map"
        where = r.choice(("editor", "editor", "home", "played") + (("beside",) if self.desk else ()))
        if k == "title" and ws.run.project.meta_owed:
            where = "editor"                # (nothing more is asked of it below)
        if where in ("home", "played"):
            ws.home.go_home()
        if where == "played":
            ws.open(cart_of(ws))
        elif where == "beside":
            ws.open(cart_of(ws, "Other"))
        frames(ws, 3)
        if ws.confirm.open:                 # no room for one more game
            ws.confirm.cancel()
            frames(ws, 1)
        if k == "title":                    # the rest of it as it stands by now
            new = json.dumps(dict(json.loads(f.read_text()), title=man["title"]))
        f.write_text(new)
        t = _time.time_ns() + 2 * 10 ** 9 + seed
        os.utime(f, ns=(t, t))
        ws.carts.synced([d.name])
        frames(ws, 2)
        theirs, mine = on_card(self.path), want
        if k == "title" and ws.run.project.meta_owed:
            self.named = True
            return
        want = dict(want)
        want[k] = theirs[k]
        self.pushed = True
        self.named = self.named or k == "title"
        if where == "played":
            cart = ws.cart
            ws.spine.exit_to_caller()
            frames(ws, 1)
            ws.open_in_editor(cart)
        elif where == "home":
            ws.open_in_editor(cart_of(ws))
        elif where == "beside":
            asked = ws.editor_app.asked
            ws.wm.move_focus("menu")
            frames(ws, 1)
            if asked and not ws.editor_app.asked:       # gone back to with no answer: the person's stays
                want = mine
            if ws.confirm.open:
                ws.confirm.cancel()
            if r.random() < .5 or ws.editor_app.strayed():      # its window closed, and the game opened again
                if ws.editor_app.asked:
                    want = mine
                ws.wm.close_window_kind("menu")
                ws.open_in_editor(cart_of(ws))
        frames(ws, 3)
        if ws.editor_app.asked:
            if (settled or where != "editor") and not full:
                raise Bad("asked about another's %s with nothing unsaved (%s)" % (name, where))
            if r.random() < .5:
                ws.confirm.picked(0)
                want = mine
            else:
                ws.confirm.picked(1)
                if k == "paint":
                    want["flags"] = theirs["flags"]     # the tab's other file
                late = full
            frames(ws, 3)
            late = late and ws.run.project.unread
        if full:
            self.room.full = False
            self.pause()
            if self.parses({"code:": 0}) == {}:     # it waits for the Editor to be left
                ws.editor_app.save_current()
                frames(ws, 3)
            if ws.run.project.unsaved or ws.run.project.unread or ws.editor_app.asked:
                raise Bad("with room again %s is not saved, %s read" % (
                    ws.run.project.unsaved, "not" if ws.run.project.unread else "all"))
        for t in self.tabs:
            self.tab(t)
        got = on_card(self.path)
        if late and dict(got, **in_ram(ws)).get(k) == mine.get(k):
            want = mine         # the new one, picked while another refused change kept it from being read: not yet kept
        differ(want, dict(got, **in_ram(ws)), "the Editor after another wrote %s (%s)" % (name, where), self.made(got))

    def pause(self):
        """What the idle save is given to write in."""
        ws = self.ws
        frames(ws, 2, 3000)
        frames(ws, 3, 400)
        frames(ws, 20, 100)
        if self.was_full:               # a refused save waits a minute at the most
            frames(ws, 140, 1000)

    def parses(self, want):
        """`want` but for the code that does not parse, which waits in RAM by design (#154)."""
        ws = self.ws
        ed = ws.editor
        if ed is not None and not ws.carts_store.runtime_compile_check(ws.cart, ed.text())[0]:
            want = {k: v for k, v in want.items() if not k.startswith("code:")}
        return want

    def made(self, got):
        """What the files say that the person did not: the code the blocks make."""
        return ("grad",) + (("code:main.py",) if self.kind == "blocks" and not got["grad"] else ())

    def walk(self, op, n):
        """Undo or redo, `n` of them, and the same back: what it gives is what was, and no other tab moves."""
        ws = self.ws
        tab = ws.editor_app.tab
        was, top = self.seen(), not ws.history.can_redo()
        went = 0
        for _ in range(n):
            if not self.press(op):
                break
            went += 1
            frames(ws, 1)
        now = self.seen()
        own = {"code": ("code:", "blocks", "grad"), "blocks": ("code:", "blocks", "grad"), "cards": ("cards", "title"),
               "paint": ("paint", "flags"), "map": ("map",), "scene": ("scene:",), "music": ("music",)}[tab]
        rest = [k for k in was if not k.startswith(own)]
        differ({k: was[k] for k in rest}, now, "%s %d in %s moved another tab" % (op, went, tab))
        back = "redo" if op == "undo" else "undo"
        # edits no save had seen are one step once an undo went past them: back is as far as `was`
        mine = {k: v for k, v in was.items() if k.startswith(own) and k != "grad"
                and not (k.startswith("code:") and self.kind == "blocks")}
        if self.named:                  # (the history has no step of the name another gave)
            mine.pop("title", None)
        came = 0
        for _ in range(went):
            if all(self.seen().get(k) == v for k, v in mine.items()):
                break
            if not self.press(back):
                break
            came += 1
            frames(ws, 1)
        if top or op == "redo":         # from between two saves it comes back to the newest
            differ(mine, self.seen(), "%s %d in %s and %s as often" % (op, went, tab, back))
        for _ in range(came):
            self.press(op)
        frames(ws, 1)

    def press(self, verb):
        """The bar's Undo or Redo: its press arms the idle save, as the routers do."""
        ws = self.ws
        ws.history.edit_ms = CLOCK.t
        p = ws.run.project
        lit, owed, busy, why = getattr(ws.history, "can_" + verb)(), dict(p.unsaved), p.saver_busy(), ws.history._why
        took = getattr(ws.history, verb)()
        if p.unsaved == owed and not busy and ws.history._why == why:       # (a save refused just now darkens it)
            if lit and not took:
                raise Bad("%s is lit and does nothing" % verb)
            if took and not lit and owed:
                raise Bad("%s is dark and moves" % verb)
        return took

    def leave(self, way, again=None):
        """Left by `way`, and open again in a fresh console (but for play and other), or where `again` names
        a way in, in this one."""
        ws = self.ws
        want = self.seen()
        fresh = again is None or way in ("restart", "update", "cut")
        waits = self.room.full and not fresh and way != "play"      # the console holds what the store refused
        if self.room.full and not waits:
            if way == "restart":        # a restart with no room asks, where anything waits
                card = on_card(self.path)
                left = ws.keep_everything()
                try:
                    differ(want, card, "", ("grad", "code:main.py") if self.kind == "blocks" else ("grad",))
                except Bad as exc:
                    if not left:
                        raise Bad("a restart with no room asks nothing: %s" % exc)
            self.room.full = False          # room again, and nothing more is done to the game
            want = self.seen()
            held = in_ram(ws)
            p = ws.editor_app.project
            for f in set(p._refused).union(p.unsaved):  # saved now, and no page that shows it is left to ask
                k = {"sounds.json": "music", "map.moymap": "map", "sprites.moygfx": "paint"}.get(f)
                if k not in held:
                    want.pop(k, None)
        if way == "home":
            if self.desk:
                ws.home.open_library()
            ws.home.go_home()
        elif way == "x":
            if self.desk:
                ws.wm.close_window_kind("menu")
            else:
                ws.home.go_home()
        elif way == "restart":
            left = ws.keep_everything()
            if left:
                raise Bad("a restart can't save %s" % (left,))
        elif way == "update":
            ws.leave_every_surface()
        elif way == "other":
            ws.open_in_editor(cart_of(ws, "Other"))
            fresh = False
        elif way == "run":              # another game, played from the home or the desk
            ws.open(cart_of(ws, "Other"))
            if ws.confirm.open:             # no room for one more game: the Editor is not left
                ws.confirm.cancel()
                frames(ws, 1)
                return
        elif way == "play":
            ws.editor_app.leave()
            frames(ws, 3)
            fresh = False
        elif way == "playout":          # Play, and home from the game
            ws.editor_app.leave()
            frames(ws, 3)
            ws.home.go_home()
        elif way == "cut":              # the power, after the idle save had its time
            want = self.parses(want)
            self.pause()
        frames(ws, 2)
        held = [] if waits or way in ("cut", "run") else ws.editor_app.unsaved()
        if way == "play" and ws.cart_error and held == ["cards"]:
            held = []       # what a game that stopped at its start was given is saved as the Editor is left
        if held:
            raise Bad("left by %s, the Editor still holds %s" % (way, held))
        if way == "play":
            del want["grad"]            # the save Play makes may take the code out of the blocks
            if self.kind == "blocks":
                want.pop("code:main.py", None)
            differ(want, self.seen(), "after Play")
            if ws.wm.top_is_player():
                ws.spine.exit_to_caller()
            frames(ws, 2)
            differ(want, self.seen(), "back from Play")
            return
        got = on_card(self.path)
        skip = self.made(got)
        if not waits:
            differ(want, got, "the files after %s" % way, skip)
        if not waits and len(skip) > 1 and way != "cut":
            if not B.source_roundtrips(moy_carts.load(str(self.path))["blocks"], got["code:main.py"] or ""):
                raise Bad("main.py is not what the blocks make, after %s" % way)
        if files(self.root) != self.other:
            a, b = self.other, files(self.root)
            odd = [k for k in set(a) | set(b) if a.get(k) != b.get(k) and not k.startswith("journal")]
            if odd:
                raise Bad("another game's files moved: %s, after %s" % (odd, way))
            self.other = b
        if fresh:
            self.ws = ws = boot(self.root, self.desk)
        self.open("shelf" if fresh or again is None else again)
        for t in self.tabs:
            self.tab(t)
        frames(ws, 2)
        differ(want, dict(on_card(self.path), **in_ram(self.ws)),
               "open again after %s%s" % (way, "" if fresh or again is None else " in the same console, by " + again), skip)

    def unwind(self):
        """Every tab undone to its floor: the start, in every file, where the history still has it."""
        whole = len(moy_journal.journal_list(str(self.path))) < ROOMY and not self.long
        for t in self.tabs:
            self.tab(t)
            if not whole:
                self.walk("undo", 400)      # (no other tab moves)
            for f in (self.ws.text.code_sources() if t == "code" else (None,)):
                if f is not None and not self.ws.text.open_code_file(f):
                    raise Bad("the script %s does not open" % f)
                n = 0
                while self.press("undo"):
                    n += 1
                    if n > 400:
                        raise Bad("undo in %s never ends" % t)
                frames(self.ws, 1)
        self.leave("home")
        end = on_card(self.path)
        if self.pushed or not whole:
            return                      # (its history begins at what another wrote, or later than the start)
        skip = [k for k in end if k.startswith("scene:") and k != "scene:main"]
        differ(self.start, end, "undone to the start", skip + ["grad"])


# -- the runs ------------------------------------------------------------------------

# Runs that lost something before the Editor saved every tab that holds a change; from 100 on
# with a store that fills. A step added to `steps_of` makes other runs of them: choose again then.
SEEDS = {"handheld": (12, 16, 20, 47, 66, 113, 115, 116, 138, 139, 3020, 3093),
         "desk": (3, 7, 8, 9, 20, 116, 122, 123, 3165)}
# ...and runs that lost what was made after an undo, where the saver writes beside the frames.
LATE = {"handheld": (1, 10, 12, 13, 47), "desk": (9, 25, 31)}
# ...and runs that lost it, or what another wrote, where the game was opened again in the same console.
SAME = {"handheld": (3, 19, 20, 21, 103, 115), "desk": (7, 10, 30, 35, 46, 56)}
WAYS = ("home", "x", "restart", "update", "other", "run", "play", "playout", "cut")
AGAIN = ("shelf", "projects", "other", "played", "fix")


def steps_of(seed, n, desk, full=False, same=False):
    r, q, z = random.Random(seed), random.Random(-seed), random.Random("beside %d" % seed)
    out = []
    for _ in range(n):
        k = r.random()
        if k < .5:
            out.append(("edit", r.randrange(1 << 30)))
        elif k < .68:
            out.append(("tab", r.choice(TABS)))
        elif k < .74:
            out.append(("pane", r.randrange(4)) if desk else ("file", r.randrange(4)))
        elif k < .84:
            out.append((r.choice(("undo", "redo")), r.randrange(1, 6)))
        elif k < .86 and full:
            out.append(("full", r.randrange(3)))
        elif k < .87:
            out.append(("sync",))
        elif k < .9:
            out.append(("beside", r.randrange(2)) if desk and r.random() < .3 else ("wait",))
        else:
            out.append(("leave", r.choice(WAYS)) + ((q.choice(AGAIN),) if same else ()))
        if same and out[-1][0] == "leave" and q.random() < .5:
            # a step of the day before taken back, and something else made in its place
            t = q.choice(TABS)
            out += [("tab", t), ("undo", q.randrange(1, 4)), ("edit", q.randrange(1 << 30)),
                    ("leave", q.choice(("home", "x", "other", "run")), q.choice(AGAIN))]
        if same and desk and z.random() < .1:
            out.append(("restart",))
        if same and q.random() < .1:
            out.append(("away", q.choice(("game", "settings", "projects")), q.randrange(1 << 30))
                       if desk and q.random() < .6 else ("push", q.randrange(1 << 30)))
    return out


def _told(mp, wrong):
    """A save over an undone step that the page itself saved trusts the place
    (`ProjectStore.stands_at`): here it is held against the page as a step
    told is."""
    ask = ProjectStore.stands_at

    def stands_at(self, hist, step, files):
        if hist.sure():
            path = self.cart["path"]
            for f, text in files:
                if f != "manifest.json" and not f.endswith(".pcm") and moy_journal.journal_snap(path, max(
                        [e["seq"] for e in moy_journal.journal_list(path, f)] or [0])) is not None:
                    was = self._step_text(path, f, step)
                    if not self._same_page(f, text, was):
                        wrong.append("step %s of %s is not the page's" % (step, f))
        return ask(self, hist, step, files)
    mp.setattr(ProjectStore, "stands_at", stands_at)


def play(steps, desk, kind, late=False):
    """None, or what went wrong."""
    root = Path(tempfile.mkdtemp(prefix="redit_"))
    SAVER[0] = late
    at = "the start"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ticks, "time", CLOCK)
        mp.setattr(host_app, "_seed_system_carts", moy_carts.ensure_dirs)   # the run's own carts alone
        wrong = []
        _told(mp, wrong)
        try:
            r = Run(root, desk, kind, Room(mp))
            moy_journal._native._save_hold(late)
            for at in steps:
                if at[0] != "tab" or at[1] in r.tabs:
                    r.step(at)
                if wrong:
                    raise Bad(wrong[0])
            at = "the end"
            r.leave("home")
            at = "the undoing"
            r.unwind()
        except Bad as exc:
            return "%s [at %s]" % (exc, at)
        except Exception as exc:  # noqa: BLE001 -- whatever the console raises is a find
            tb = traceback.extract_tb(exc.__traceback__)
            return "%s: %s [at %s] %s" % (type(exc).__name__, exc, at, " < ".join(
                "%s:%d" % (os.path.basename(f.filename), f.lineno) for f in reversed(tb[-5:])))
        finally:
            moy_journal._native._save_hold(False)
            shutil.rmtree(root, ignore_errors=True)


def shrink(steps, why, desk, kind, late=False, budget=120):
    """The shortest steps that fail the same way, and what they say."""
    def shape(w):
        return re.sub(r"\d+", "#", w.split(" is ")[0].split("[at")[0][:60])
    want = shape(why)
    size = max(1, len(steps) // 2)
    while size:
        i = 0
        while i < len(steps) and budget:
            budget -= 1
            less = steps[:i] + steps[i + size:]
            got = play(less, desk, kind, late)
            if got is not None and shape(got) == want:
                steps, why = less, got
            else:
                i += size
        size //= 2
    return steps, why


def one(seed, n, desk, full, late=False, same=False):
    """None, or what the run of `seed` found, shrunk."""
    kind = KINDS[seed % len(KINDS)]
    steps = steps_of(seed, n, desk, full, same)
    why = play(steps, desk, kind, late)
    if why is None:
        return None
    steps, why = shrink(steps, why, desk, kind, late)
    return "seed %d, %s, %s: %s\n  %s" % (seed, "desk" if desk else "handheld", kind, why, steps)


@pytest.mark.parametrize("body, seed", [(b, n) for b in SEEDS for n in SEEDS[b]])
def test_what_a_person_made_is_there_when_the_game_opens_again(body, seed):
    got = one(seed, 30, body == "desk", full=seed >= 100)
    assert got is None, got


@pytest.mark.parametrize("body, seed", [(b, n) for b in LATE for n in LATE[b]])
def test_it_is_there_with_a_boards_saver_too(body, seed):
    got = one(seed, 30, body == "desk", full=False, late=True)
    assert got is None, got


@pytest.mark.parametrize("body, seed", [(b, n) for b in SAME for n in SAME[b]])
def test_it_is_there_in_the_console_it_was_left_in(body, seed):
    got = one(seed, 30, body == "desk", full=seed >= 100, same=True)
    assert got is None, got


@pytest.mark.parametrize("seed", (160200, 160201))
def test_a_long_life_loses_nothing(seed):
    """Past the history's budget, its oldest steps given up."""
    why = play(steps_of(seed, 600, False), False, KINDS[seed % len(KINDS)])
    assert why is None, why


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    a.add_argument("--desk", action="store_true")
    a.add_argument("--full", action="store_true", help="the store runs out of room now and then")
    a.add_argument("--late", action="store_true", help="the saver writes beside the frames, as on a board")
    a.add_argument("--same", action="store_true", help="opened again with no restart between")
    a.add_argument("--seed", type=int, default=1, help="the first")
    a.add_argument("--runs", type=int, default=20)
    a.add_argument("--steps", type=int, default=30)
    a.add_argument("--one", type=int, help="this seed alone")
    o = a.parse_args()
    seeds = range(o.seed, o.seed + o.runs) if o.one is None else (o.one,)
    bad, t = 0, _time.time()
    for seed in seeds:
        with contextlib.redirect_stdout(io.StringIO()):
            got = one(seed, o.steps, o.desk, o.full, o.late, o.same)
        if got is not None:
            bad += 1
            print(got, flush=True)
    print("%d runs, %d failed, %d s" % (len(seeds), bad, _time.time() - t))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
