"""Undo over every kind of change the Editor's tabs make, crossed with when it
is asked: at once, after the idle autosave, after a tab change, after Play,
after Home and a reopen, and on a console started afresh (a page reload). In
each cell the arrow is lit, a press gives the cart back what it held, and Redo
gives the change back. A commit verb no row reaches fails
`test_every_commit_has_a_row`."""

import json
import random
import shutil
from pathlib import Path

import pytest

from blocks_helpers import go_to_insert
from runtime import blocks, host_app, moy_carts, moy_catalogue, moy_journal
from runtime.editors_scene import SceneEditor
from runtime.project_store import ProjectStore

ROOT = Path(__file__).resolve().parents[1]
EDIT = [{"key": "spd", "type": "int", "min": 0, "max": 10, "default": 3, "card": "SPD {value}"}]


# -- the cart and the console --------------------------------------------------

def _boot(tmp):
    return host_app.build_workstation(str(tmp / "carts"))


def _cart(ws):
    return next(c for c in ws.carts.all if c["title"].startswith("Table"))


def _fresh(tmp, base):
    """A console with one cart of its own: a new Python one with no assets, or
    a copy of a seed cart (Lua, or blocks with every asset)."""
    carts = tmp / "carts"
    moy_carts.ensure_dirs(str(carts))
    if base == "py":
        moy_carts.create("Table", str(carts), src="def _draw():\n    cls(1)\n", type="game",
                         edit=EDIT)
        return _boot(tmp)
    seed = {"lua": "moybyte.sakura_lua.moy", "blocks": "moybyte.catch_the_stars.moy"}[base]
    dst = carts / "local.table.moy"
    shutil.copytree(ROOT / "system_carts" / seed, dst)
    man = json.loads((dst / "manifest.json").read_text())
    man["title"], man["id"] = "Table", "local.table"
    for k in ("system", "order", "seed", "fixture", "editor"):
        man["moybyte"].pop(k, None)
    man["moybyte"]["edit"] = EDIT
    (dst / "manifest.json").write_text(json.dumps(man))
    return _boot(tmp)


def _frames(ws, n=2):
    drv = host_app.ConsoleDriver(ws)
    for _ in range(n):
        drv.frame(1 / 30)


def _show(ws, tab):
    ws.text.set_menu_view(tab)
    _frames(ws)


def _open(tmp, base, tab):
    ws = _fresh(tmp, base)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    return ws


def _save(ws):
    ws.editor_app.save_current()
    _frames(ws)


def _idle(ws):
    from runtime import ticks
    ws.history.edit_ms = ticks._ticks_ms() - 9000
    ws.history.idle_tick()
    ws.run.project.finish_code()
    _frames(ws)


def _holds(ws):
    """What the cart's files say, and which files there are."""
    p = Path(_cart(ws)["path"])
    c = moy_carts.load(str(p))
    out = {k: c.get(k) for k in ("src", "cfg", "flags", "map", "sprites", "images", "title",
                                 "author", "sources", "sounds", "graduated")}
    for k in ("sprites", "map"):
        out[k] = (out[k] or "").strip()
    out["scenes"] = {n: SceneEditor(t).serialize() for n, t in (c.get("scenes") or {}).items()}
    out["scene_names"] = list(c.get("scene_names") or ())
    out["blocks"] = {k: v for k, v in (c.get("blocks") or {}).items() if k not in ("made", "owed")}
    out["files"] = {}
    for f in p.rglob("*"):
        r = str(f.relative_to(p))
        if f.is_file() and not r.startswith(("journal", "thumbs", "pmem")) and "/." not in "/" + r:
            out["files"][r] = f.read_bytes() if r.endswith(".pcm") else True
    return out


# -- the changes ---------------------------------------------------------------

def _type(ws):
    ws.history.code_burst_open()
    ws.editor.goto_row(0, 0)
    for c in "# x\n":
        ws.editor.insert(c)


def _stroke(n, color):
    def do(ws):
        pe = ws.paint
        pe.n, pe.color = n, color
        pe.begin_stroke()
        pe.paint(2, 2)
        pe.end_stroke()
    return do


def _flag(ws):
    ws.paint.n = 3
    ws.paint_layer._toggle_flag(2)


def _put(cx, brush):
    def do(ws):
        me = ws.map_ui.mapedit
        me.brush = brush
        me.begin_edit()
        me.place(cx, 3)
        me.end_edit()
    return do


def _place(x):
    def do(ws):
        ws.scene_ui.sceneedit.place(x, 40)
        ws.scene_ui._sync_live()
    return do


def _unplace(ws):
    ws.scene_ui.sceneedit.sel = 0
    ws.scene_ui.sceneedit.delete_sel()
    ws.scene_ui._sync_live()


def _pitch(step, pitch):
    def do(ws):
        me = ws.music_ui.musicedit
        me.select_cursor(step)
        me.set_pitch(pitch if me.cur_step()[0] != pitch else pitch + 1)
    return do


def _block(color):
    def do(ws):
        be = ws.block_ui.blocks_ed
        go_to_insert(be, 1)
        be.insert_block("cls", {"color": color})
    return do


def _unblock(ws):
    be = ws.block_ui.blocks_ed
    for _ in be.rows:
        if be.delete():
            return
        be.move(1)
    raise AssertionError("no block to delete")


def _music(verb, *args):
    return lambda ws: getattr(ws.music_ui.musicedit, verb)(*args)


def _cards(verb, *args):
    return lambda ws: getattr(ws.cards_layer, verb)(*args)


# name: the tab, the cart it is made in, the change, and another of its kind
KINDS = {
    "code": ("code", "py", _type, _type),
    "code of blocks": ("code", "blocks", _type, _type),
    "code in Lua": ("code", "lua", _type, _type),
    "a stroke": ("paint", "blocks", _stroke(3, 9), _stroke(4, 7)),
    "the first sprite": ("paint", "py", _stroke(3, 9), _stroke(4, 7)),
    "a flag": ("paint", "blocks", _flag, _stroke(4, 7)),
    "a map cell": ("map", "blocks", _put(3, 5), _put(5, 6)),
    "the first map cell": ("map", "py", _put(3, 5), _put(5, 6)),
    "a thing placed": ("scene", "blocks", _place(40), _place(80)),
    "a thing deleted": ("scene", "blocks", _unplace, _place(80)),
    "the first scene": ("scene", "py", _place(40), _place(80)),
    "a note": ("music", "blocks", _pitch(0, 50), _pitch(1, 44)),
    "the first sound": ("music", "py", _pitch(0, 50), _pitch(1, 44)),
    "a sound duplicated": ("music", "blocks", _music("duplicate_sfx"), _pitch(1, 44)),
    "a sound deleted": ("music", "blocks", _music("delete_sound"), _pitch(1, 44)),
    "a sound past the last": ("music", "blocks", _music("select_sfx", 99), _pitch(1, 44)),
    "a sound's name": ("music", "blocks", _music("set_name", "zz"), _pitch(1, 44)),
    "a recording": ("music", "blocks", _music("add_clip", bytes(400), "rec"), _pitch(1, 44)),
    "a block": ("blocks", "blocks", _block("red"), _block("blue")),
    "a block deleted": ("blocks", "blocks", _unblock, _block("blue")),
    "a setting": ("cards", "py", _cards("set_int", "spd", 5), _cards("set_int", "spd", 8)),
    "title and author": ("cards", "py", _cards("commit_meta", "Table two", "me"),
                         _cards("set_int", "spd", 8)),
}
# What only Editor Junior writes: its Undo's own tests hold them.
JUNIORS = {"commit_flags", "commit_image", "drop_scene"}
WHENS = ("at once", "autosave", "tab", "play", "reopened", "restarted")


def _then(ws, tmp, tab, when):
    if when == "autosave":
        _idle(ws)
    elif when == "tab":
        _show(ws, "cards" if tab != "cards" else "code")
        _show(ws, tab)
    elif when == "play":
        ws.editor_app.leave()
        _frames(ws)
        ws.spine.exit_to_caller()
        _frames(ws)
    elif when != "at once":
        ws.home.go_home()
        _frames(ws)
        if when == "restarted":
            ws = _boot(tmp)
        ws.open_in_editor(_cart(ws))
        _frames(ws)
        _show(ws, tab)
    return ws


CELLS = [(k, w, later) for k in KINDS for w in WHENS for later in (False, True)
         if not later or w in ("at once", "autosave", "restarted")]


@pytest.mark.parametrize("kind, when, later", CELLS,
                         ids=["%s-%s%s" % (k, w, "-later" if n else "") for k, w, n in CELLS])
def test_undo_gives_it_back(tmp_path, kind, when, later):
    tab, base, change, another = KINDS[kind]
    ws = _open(tmp_path, base, tab)
    if later:
        another(ws)
        _save(ws)
    was = _holds(ws)
    change(ws)
    ws = _then(ws, tmp_path, tab, when)
    assert ws.history.can_both()[0], "the arrow is dim"
    assert ws.history.undo()
    _save(ws)
    assert _holds(ws) == was
    assert ws.history.can_both()[1], "Redo is dim"
    assert ws.history.redo()
    _save(ws)
    assert _holds(ws) != was


@pytest.mark.parametrize("when", ["at once", "reopened", "restarted"])
@pytest.mark.parametrize("text", ["", '{"spd": 3'], ids=["empty", "broken"])
@pytest.mark.parametrize("kind, file", [("a setting", "config.json"), ("a note", "sounds.json")])
def test_undo_goes_back_to_a_file_that_was_empty_or_broken(tmp_path, kind, file, text, when):
    """What the change was made over is a place to go back to, however it reads."""
    tab, base, change, _ = KINDS[kind]
    _fresh(tmp_path, base)
    d = next((tmp_path / "carts").glob("*table*"))
    (d / file).write_text(text)
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    change(ws)
    ws = _then(ws, tmp_path, tab, when)
    steps = 0
    while ws.history.can_both()[0]:
        assert ws.history.undo(), "the arrow is lit and does nothing"
        steps += 1
        assert steps < 9
    _save(ws)
    assert steps and (d / file).read_text() == text
    for _ in range(steps):
        assert ws.history.redo()
    _save(ws)
    assert (d / file).read_text() != text


def test_every_commit_has_a_row(tmp_path, monkeypatch):
    """Every verb that writes a cart's files is reached by a row above."""
    verbs = [n for n in dir(ProjectStore) if n.startswith(("commit_", "drop_"))]
    seen = set()
    for n in verbs:
        def spy(self, *a, _n=n, _fn=getattr(ProjectStore, n), **kw):
            seen.add(_n)
            return _fn(self, *a, **kw)
        monkeypatch.setattr(ProjectStore, n, spy)
    for i, (tab, base, change, _another) in enumerate(KINDS.values()):
        ws = _open(tmp_path / str(i), base, tab)
        change(ws)
        _save(ws)
    assert seen | JUNIORS == set(verbs)


def test_a_new_script_says_it_has_no_undo(tmp_path):
    ws = _open(tmp_path, "lua", "cards")
    assert ws.cards_layer.commit_newf("extra") == ""
    _show(ws, "cards")
    assert ws.history.can_both() == (False, False)


# -- a walk, press after press ---------------------------------------------------

def _pixels(ws):
    return ws.sheet.to_hex()


def test_every_stroke_goes_back_one_by_one_across_the_autosaves(tmp_path):
    """The steps in RAM outlive the saves, and where they end the walk goes on
    in the versions saved before them, no state twice."""
    ws = _open(tmp_path, "blocks", "paint")
    states = [_pixels(ws)]
    for i in range(ws.paint.UNDO_DEPTH + 6):        # more than RAM keeps
        _stroke(100 + i, 9)(ws)
        states.append(_pixels(ws))
        if i % 3 == 2:
            _idle(ws)
    _idle(ws)
    seen = [_pixels(ws)]
    while ws.history.can_both()[0]:
        assert ws.history.undo()
        seen.append(_pixels(ws))
    in_ram = ws.paint.UNDO_DEPTH
    # stroke by stroke, then the saves of the third and of none
    assert [states.index(p) for p in seen] == (
        list(range(in_ram + 6, 5, -1)) + [3, 0])
    assert not ws.history.undo()


def test_redo_outlives_an_autosave(tmp_path):
    ws = _open(tmp_path, "blocks", "paint")
    for n in (3, 4):
        _stroke(n, 9)(ws)
    after = _pixels(ws)
    _idle(ws)
    assert ws.history.undo()
    _idle(ws)
    assert ws.history.can_both() == (True, True)
    assert ws.history.redo()
    assert _pixels(ws) == after
    _idle(ws)
    assert ws.history.can_both() == (True, False)


def test_a_saved_undo_is_no_edit(tmp_path):
    """A, B, undone to A and saved: A's entry stands, and nothing is recorded."""
    ws = _open(tmp_path, "blocks", "map")
    _put(3, 5)(ws)
    _idle(ws)
    path = _cart(ws)["path"]
    entries = moy_journal.journal_list(path)
    assert ws.history.undo()
    _idle(ws)
    assert moy_journal.journal_list(path) == entries
    assert ws.history.can_both() == (False, True)


def test_a_change_no_undo_step_was_made_of_is_saved_after_an_undo(tmp_path):
    """Undone to a saved step's place and then changed past the undo steps (the
    code of the shell's own): the change is saved, not that step's bytes."""
    ws = _open(tmp_path, "blocks", "map")
    _put(3, 5)(ws)
    _idle(ws)
    assert ws.history.undo()
    ws.run.project.tilemap.mset(1, 1, 7)
    _save(ws)
    assert _holds(ws)["map"] == ws.run.project.tilemap.to_hex()
    assert ws.history.can_undo()
    ws.text.set_menu_view("code")
    ws.editor.set_text("typed()\n")
    _save(ws)
    ws.editor.set_text("typed(2)\n")
    _save(ws)
    assert ws.history.undo() and ws.editor.text() == "typed()\n"


def test_a_new_level_cut_before_its_map_is_taken_back_whole(tmp_path):
    """The scene is written, the manifest names it, and the power goes before
    the map: the cart loads as it was before the save."""
    ws = _open(tmp_path, "blocks", "scene")
    was = _holds(ws)
    p, h = ws.run.project, _cart(ws)["h"]
    p.tilemap.mset(1, 1, 7)
    man, _ = moy_carts.manifest_scene(ws.cart, "new", True)
    names = ("scenes/new.moyscene", "scenes", "map.moymap")
    moy_catalogue.journal_base(h, names, (), True, None, ("[]", man, p.tilemap.to_hex()))
    moy_catalogue.save_step(h, 1 << 20, (("scenes/new.moyscene", "[]", True), ("manifest.json", man, False),
                                         ("scenes", "", True)), mark=True)
    assert "new" in moy_carts.load(_cart(ws)["path"])["scene_names"]
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    assert _holds(ws) == was
    assert not moy_catalogue.journal_can_both(_cart(ws)["h"])[0]


def test_a_step_that_ends_before_it_is_whole_writes_nothing(tmp_path):
    """Its files go to the saver as one save, once each editor has given its own."""
    ws = _open(tmp_path, "blocks", "scene")
    was, p = _holds(ws), ws.run.project
    with pytest.raises(KeyboardInterrupt):
        with p.step():
            assert p.commit_scene("new", "[]")
            raise KeyboardInterrupt
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    assert _holds(ws) == was


def test_an_edit_over_an_undone_step_ends_redo_at_once(tmp_path):
    ws = _open(tmp_path, "blocks", "map")
    _put(3, 5)(ws)
    ws = _then(ws, tmp_path, "map", "restarted")
    assert ws.history.undo()
    assert ws.history.can_both() == (False, True)
    _put(5, 6)(ws)
    assert ws.history.can_both() == (True, False)
    assert not ws.history.redo()


def test_a_drawing_and_a_flag_undone_to_the_first_and_redone_are_both_on_the_card(tmp_path):
    """Two steps of one page in two files, with a save at each stop."""
    ws = _open(tmp_path, "py", "paint")
    _stroke(3, 9)(ws)
    _idle(ws)
    _flag(ws)
    _idle(ws)
    now = _holds(ws)
    for press in ("undo", "redo", "undo", "redo"):
        assert getattr(ws.history, press)() and getattr(ws.history, press)()
        _idle(ws)
    assert _holds(ws) == now
    ws = _then(ws, tmp_path, "paint", "restarted")
    assert _doc(ws, "paint").strip() == now["sprites"]


def test_an_eraser_on_an_empty_cell_leaves_redo(tmp_path):
    ws = _open(tmp_path, "blocks", "map")
    _put(3, 5)(ws)
    ws = _then(ws, tmp_path, "map", "restarted")
    now = _holds(ws)
    assert ws.history.undo()
    me = ws.map_ui.mapedit
    me.begin_edit()
    me.erase(9, 9)
    me.end_edit()
    assert ws.history.can_both() == (False, True)
    _idle(ws)
    assert ws.history.redo()
    _idle(ws)
    assert _holds(ws) == now


def test_the_arrow_of_an_undo_not_saved_yet(tmp_path):
    """All of it taken back in RAM, with the file still holding it: nothing is
    left to undo, and the arrow says so."""
    ws = _open(tmp_path, "blocks", "map")
    _put(3, 5)(ws)
    _idle(ws)
    assert ws.history.undo()
    assert ws.history.can_both() == (False, True)
    assert not ws.history.undo()


def test_undo_takes_back_the_code_that_left_the_blocks(tmp_path):
    ws = _open(tmp_path, "blocks", "code")
    ws.history.code_burst_open()
    ws.editor.goto_row(0, 0)
    for c in "x = 1\n":
        ws.editor.insert(c)
    _idle(ws)
    assert ws.cart["graduated"]
    assert ws.history.undo()
    _idle(ws)
    assert not ws.cart["graduated"]
    assert not moy_carts.load(_cart(ws)["path"]).get("graduated")


@pytest.mark.parametrize("make", ["recorded over", "deleted"])
@pytest.mark.parametrize("when", ["autosave", "reopened", "restarted"])
def test_a_recording_taken_back_to_the_day_before_can_be_redone(tmp_path, when, make):
    ws = _open(tmp_path, "blocks", "music")
    assert ws.music_ui.musicedit.add_clip(bytes([1]) * 4000, "rec")
    _idle(ws)
    ws = _then(ws, tmp_path, "music", "restarted")
    was, me = _holds(ws), ws.music_ui.musicedit
    me.view, me.sfx_idx = me.SFX_VIEW, [bool(s.clip) for s in me.bank.sfx].index(True)
    me.delete_sound() if make == "deleted" else me.recut_clip(bytes([2]) * 3000)
    _idle(ws)
    now = _holds(ws)
    assert now != was
    assert ws.history.undo()
    _idle(ws)
    assert _holds(ws) == was
    ws = _then(ws, tmp_path, "music", when)
    assert ws.history.can_both()[1] and ws.history.redo()
    _idle(ws)
    assert _holds(ws) == now


def test_a_recording_past_its_room_says_it_is_gone(tmp_path, monkeypatch):
    """Recordings have a share of the journal of their own: the oldest ones'
    bytes go first, and a step back to one still goes, and says so."""
    ws = _open(tmp_path, "blocks", "music")
    path = Path(_cart(ws)["path"])
    full = moy_carts.CLIP_MAX_BYTES - 2
    me = ws.music_ui.musicedit
    assert me.add_clip(bytes([1]) * full, "rec")
    _idle(ws)
    for n in range(2, 8):
        assert me.recut_clip(bytes([n]) * full)
        _idle(ws)
    held = sum(f.stat().st_size for f in (path / "journal" / "s").glob("*.pcm"))
    assert 0 < held <= 4 * 44100
    said = []
    ws = _then(ws, tmp_path, "music", "restarted")
    monkeypatch.setattr(ws.notices, "notice", lambda *a, **kw: said.append(a[0]))
    for n in range(6, 0, -1):
        assert ws.history.undo()
        live = [f for f in path.glob("*.pcm")]
        assert bool(live) != bool(said)
        if live:
            assert live[0].read_bytes() == bytes([n]) * full
    assert said


# -- the apps whose Undo is their own: the document's, while it is open -----------

@pytest.mark.parametrize("saved", (False, True), ids=("at once", "autosave"))
def test_paints_undo_outlives_its_autosave(tmp_path, saved):
    from test_paint_app import _open_paint
    ws = _boot(tmp_path)
    app = _open_paint(ws)
    before = bytes(app.doc.pix)
    drv = host_app.ConsoleDriver(ws)
    x, y = app._spec()[:2]
    drv.touch(x + 10, y + 8)
    drv.frame(1 / 30)
    drv.touch_drag(x + 26, y + 8)
    drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)
    assert bytes(app.doc.pix) != before
    if saved:
        app._idle = app.AUTOSAVE_S
        drv.frame(1 / 30)
        assert not app._unsaved
    app._verb("undo")
    assert bytes(app.doc.pix) == before


@pytest.mark.parametrize("saved", (False, True), ids=("at once", "autosave"))
def test_a_storys_undo_outlives_its_save(tmp_path, saved):
    from test_storybook_app import _edit, _key, _stored
    ws, app, _ed = _edit(tmp_path)
    st = app.story
    n = len(st.slides[1]["objects"])
    _key(ws, app, ord("t"))                     # a text box
    _key(ws, app, 27)
    _key(ws, app, 0, "right")
    assert st.can_undo() and len(st.slides[1]["objects"]) == n + 1
    if saved:
        app.commit()
        assert len(_stored(ws, st.name)["slides"][1]["objects"]) == n + 1
    while st.can_undo():
        st.undo()
    assert len(st.slides[1]["objects"]) == n


@pytest.mark.parametrize("when", ("at once", "autosave"))
def test_a_themes_undo_outlives_its_save(tmp_path, when):
    from test_theme_mode import _open as open_theme
    ws = _boot(tmp_path)
    open_theme(ws)
    was = ws.editor.text()
    ws.history.code_burst_open()
    ws.editor.goto_row(0, 0)
    ws.editor.insert(" ")
    if when == "autosave":
        _idle(ws)
        assert ws.editor_app.theme.clean()
    assert ws.history.can_both()[0]
    assert ws.history.undo()
    assert ws.editor.text() == was


@pytest.mark.parametrize("save", ("before the undo", "by the undo"))
@pytest.mark.parametrize("tab, base, first, then", [
    ("cards", "py", lambda ws: ws.cards_layer.commit_meta("Table 3", "you"),
     lambda ws: ws.cards_layer.set_int("spd", 5)),
    ("paint", "blocks", lambda ws: (_stroke(3, 9)(ws), _save(ws), _flag(ws)), _stroke(4, 11)),
], ids=["a name", "a flag"])
def test_the_day_afters_undo_goes_past_its_own_change_to_the_tabs_other_file(tmp_path, tab, base, first, then, save):
    """The step before is one of the tab's other file: it is the next to be
    undone, and a change made instead of it leaves it where it was."""
    ws = _open(tmp_path, base, tab)
    start = _holds(ws)
    first(ws)
    _save(ws)
    before = _holds(ws)
    assert before != start
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    then(ws)
    if save == "before the undo":
        _save(ws)
        made = _holds(ws)
        assert made != before
    assert ws.history.undo()
    assert ws.history.undo(), "the first day's change"
    _save(ws)
    assert _holds(ws)["title"] == start["title"] and _holds(ws)["flags"] == start["flags"]
    assert ws.history.redo()
    _save(ws)
    assert (_holds(ws)["title"], _holds(ws)["flags"]) == (before["title"], before["flags"])
    assert ws.history.redo()
    _save(ws)
    if save == "before the undo":
        assert _holds(ws) == made


# -- the steps' budget in RAM --------------------------------------------------

def _doc(ws, tab):
    """The open tab's document as text, from RAM."""
    p = ws.run.project
    if tab == "code":
        return ws.editor.text()
    if tab == "map":
        return p.tilemap.to_hex()
    if tab == "paint":
        return p.sheet.to_hex()
    if tab == "blocks":
        prog = ws.block_ui.blocks_ed.program
        return json.dumps({k: v for k, v in prog.items() if k not in ("made", "owed")},
                          sort_keys=True)
    if tab == "scene":
        return ws.scene_ui.sceneedit.serialize()
    return json.dumps(p.sounds_data() if tab != "music" else ws.music_ui.musicedit.bank.to_dict())


EDITS = [
    ("code", lambda i: lambda ws: (_type(ws), ws.editor.insert(str(i)))),
    ("map", lambda i: _put(1 + i, 5)),
    ("paint", lambda i: _stroke(64 + i, 8)),
    ("blocks", lambda i: _block(("red", "blue")[i % 2])),
    ("scene", lambda i: _place(8 * i)),
    ("music", lambda i: _pitch(i % 4, 20 + i))]


@pytest.mark.parametrize("tab,edit", EDITS)
@pytest.mark.parametrize("seed", (1, 2, 3))
def test_past_its_budget_undo_goes_on_in_the_journal(tmp_path, tab, edit, seed):
    """Edits with a save now and then, the steps held to a few: Undo goes edit
    by edit back to the oldest held, on through every state saved before it and
    to the first, each once; Redo comes back to the last."""
    rnd = random.Random(seed)
    ws = _open(tmp_path, "blocks", tab)
    hist = ws.history.active_history()
    states, saved = [_doc(ws, tab)], [0]
    for i in range(24):
        edit(i)(ws)
        _frames(ws)
        ws.history._seal_active_local()
        states.append(_doc(ws, tab))
        hist = ws.history.active_history()
        if i == 0:
            hist.max_cost = 5 * max(hist._costs[0], 1)
        if rnd.random() < 0.3:
            _save(ws)
            saved.append(i + 1)
    assert len(set(states)) == 25
    held = len(hist._undo)
    assert 1 <= held < 12 and sum(hist._costs) <= hist.max_cost
    want = states[-1 - held:-1][::-1] + [states[i] for i in saved[::-1] if i < 24 - held]
    seen = []
    while ws.history.undo():
        seen.append(_doc(ws, tab))
    assert [states.index(s) for s in seen] == [states.index(s) for s in want]
    while ws.history.redo():
        pass
    assert _doc(ws, tab) == states[-1]


@pytest.mark.parametrize("tab,edit", EDITS)
@pytest.mark.parametrize("yesterday", (True, False), ids=("a step before", "none before"))
def test_a_change_made_after_an_undo_outlives_undo_and_redo(tmp_path, tab, edit, yesterday):
    """Three changes saved and undone, one new one made; Undo as often as a
    person presses it and Redo as often: the new change is back, and the ones
    it was made in place of are not."""
    ws = _open(tmp_path, "blocks", tab)
    if yesterday:
        edit(9)(ws)
        ws = _then(ws, tmp_path, tab, "restarted")
    for i in range(3):
        edit(i)(ws)
        _frames(ws)
        ws.history._seal_active_local()
    _idle(ws)
    for _ in range(3):
        assert ws.history.undo()
    edit(4)(ws)
    ws.history._seal_active_local()
    mine = _doc(ws, tab)
    assert ws.history.can_both() == (True, False)
    while ws.history.undo():
        pass
    _frames(ws)
    while ws.history.redo():
        _frames(ws)
    assert _doc(ws, tab) == mine
    _idle(ws)
    assert _doc(ws, tab) == mine and ws.history.can_both() == (True, False)


def test_redo_brings_no_undone_title_over_a_setting_changed_after_it(tmp_path):
    ws = _open(tmp_path, "blocks", "cards")
    p = ws.run.project
    assert p.commit_manifest(title="Table 2")
    assert ws.history.undo() and ws.cart["title"] == "Table"
    p.record_config("spd", p.config.get("spd"), 9)
    p.config["spd"] = 9
    assert ws.history.can_both() == (True, False)
    assert not ws.history.redo()
    assert ws.cart["title"] == "Table" and p.config["spd"] == 9


def test_undo_past_a_games_first_actor_shows_none(tmp_path):
    """The scene's file goes with its first actor, and the tab shows what the
    file says, then and at the next opening."""
    ws = _open(tmp_path, "py", "scene")
    _place(80)(ws)
    _idle(ws)
    assert ws.history.undo()
    _idle(ws)
    _place(160)(ws)
    _idle(ws)
    ws = _then(ws, tmp_path, "scene", "restarted")
    assert len(ws.scene_ui.sceneedit.rows) == 1
    assert ws.history.undo()
    assert ws.scene_ui.sceneedit.rows == [] and not ws.run.project.scenes.scene()
    _idle(ws)
    assert ws.scene_ui.sceneedit.rows == [] and _holds(ws)["scenes"] == {}
    assert ws.history.redo() and len(ws.scene_ui.sceneedit.rows) == 1


@pytest.mark.parametrize("kind", ("cards", "paint"))
def test_nothing_is_ahead_of_a_change_saved_after_an_undone_one(tmp_path, kind):
    """The undone change was to the tab's other file: a Redo, or a restart and a
    Redo, would put it over what was made in its place."""
    ws = _open(tmp_path, "blocks", kind)
    p = ws.run.project
    if kind == "cards":
        assert p.commit_manifest(title="Table 2")
    else:
        _flag(ws)
    _idle(ws)
    assert ws.history.undo()
    if kind == "cards":
        p.record_config("spd", p.config.get("spd"), 9)
        p.config["spd"] = 9
    else:
        _stroke(1, 9)(ws)
    _idle(ws)
    made = _holds(ws)
    assert not ws.history.redo() and _holds(ws) == made
    ws = _then(ws, tmp_path, kind, "restarted")
    assert ws.history.can_both() == (True, False)
    assert not ws.history.redo() and _holds(ws) == made


def test_an_actor_placed_after_an_undone_first_one_is_in_the_game(tmp_path):
    """The undo's save took the scene off the game's list: the next actor's puts
    it on again, or nothing plays it and the next opening takes its file away."""
    ws = _open(tmp_path, "py", "scene")
    for x in (80, 120):
        _place(x)(ws)
        _idle(ws)
        assert ws.history.undo()
        _idle(ws)
    _place(160)(ws)
    _idle(ws)
    d = Path(_cart(ws)["path"])
    assert json.loads((d / "manifest.json").read_text())["moybyte"]["assets"]["scenes"] == ["main"]
    ws = _then(ws, tmp_path, "scene", "restarted")
    assert [r["x"] for r in ws.scene_ui.sceneedit.rows] == [160]
    assert (d / "scenes" / "main.moyscene").exists()


def _with_settings(tmp_path, config=None):
    """A game whose settings stand in its manifest, as the shipped ones' do."""
    ws = _fresh(tmp_path, "py")
    path = Path(_cart(ws)["path"])
    man = json.loads((path / "manifest.json").read_text())
    man["moybyte"]["config"] = {"spd": 7, "lives": 4}
    (path / "manifest.json").write_text(json.dumps(man))
    if config is None:
        (path / "config.json").unlink(missing_ok=True)
    else:
        (path / "config.json").write_text(json.dumps(config))
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "cards")
    return ws


@pytest.mark.parametrize("config", (None, {"spd": 5}), ids=("no file", "a file of some"))
def test_undo_in_config_gives_back_the_settings_the_game_came_with(tmp_path, config):
    ws = _with_settings(tmp_path, config)
    p = ws.run.project
    came = dict(p.config)
    assert came["lives"] == 4
    p.record_config("spd", p.config["spd"], 9)
    p.config["spd"] = 9
    _idle(ws)
    ws = _then(ws, tmp_path, "cards", "restarted")
    assert ws.run.project.config == dict(came, spd=9)
    assert ws.history.undo()
    assert ws.run.project.config == came and ws.cart["cfg"] == came
    _idle(ws)
    assert moy_carts.load(_cart(ws)["path"])["cfg"] == came


def test_play_from_config_with_nothing_changed_makes_no_undo_step(tmp_path):
    ws = _with_settings(tmp_path)
    files = _holds(ws)
    ws.editor_app.leave()
    _frames(ws)
    assert _holds(ws) == files and ws.history.can_both() == (False, False)


def test_undo_and_redo_in_config_walk_the_setting_and_the_title(tmp_path):
    """A setting in one visit, the title in the next: undone to the start and
    done again to the end, on the screen and in the files."""
    ws = _with_settings(tmp_path)
    p = ws.run.project
    p.record_config("spd", 7, 9)
    p.config["spd"] = 9
    _idle(ws)
    ws.home.go_home()
    _frames(ws)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "cards")
    p = ws.run.project
    assert p.commit_manifest(title="Table 2")
    _idle(ws)
    for verb in ("undo", "undo", "redo", "redo"):
        assert getattr(ws.history, verb)(), verb
        _frames(ws)
    _idle(ws)
    assert (ws.cart["title"], p.config["spd"]) == ("Table 2", 9)
    got = _holds(ws)
    assert (got["title"], got["cfg"]["spd"]) == ("Table 2", 9)


@pytest.mark.parametrize("tab", ("scene", "map", "paint"))
def test_undo_under_a_held_finger_takes_back_what_it_did(tmp_path, tab):
    """Ctrl+Z while a finger drags an actor, holds a tile or draws: that is
    what goes, what it does after it is its own, and Undo to the start is the
    start."""
    ws = _open(tmp_path, "py", tab)
    start = _doc(ws, tab)
    if tab == "scene":
        ui = ws.scene_ui
        se = ui.sceneedit
        se.place(40, 40)
        se.place(120, 80)
        before = _doc(ws, tab)
        x0, y0, scale, _w, _h = ui._sv_metrics()
        x, y = x0 + 44 * scale, y0 + 44 * scale
        ui._press = (x, y)
        ui.press(x, y)
        ui.drag(x + 40 * scale, y + 16 * scale)
        assert _doc(ws, tab) != before
        assert ws.history.undo() and _doc(ws, tab) == before
        ui.drag(x + 64 * scale, y + 40 * scale)
        ui.release(x + 64 * scale, y + 40 * scale)
        assert _doc(ws, tab) == before and len(se.rows) == 2
    elif tab == "map":
        ui = ws.map_ui
        _put(2, 5)(ws)
        before = _doc(ws, tab)
        ax, ay, aw, ah = ui._mv_area()
        x, y = ax + aw // 2, ay + ah // 2
        ui._press = (x, y)
        ui._map_click(x, y)
        assert _doc(ws, tab) != before
        assert ws.history.undo() and _doc(ws, tab) == before
        ui._map_revert_paint()          # the press becomes a pan
        ui._map_release(x, y)
        assert _doc(ws, tab) == before
    else:
        pe = ws.paint
        _stroke(0, 7)(ws)
        before = _doc(ws, tab)
        pe.begin_stroke()
        pe.paint(4, 4)
        assert ws.history.undo() and _doc(ws, tab) == before
        pe.begin_stroke()               # each pixel of a stroke begins it
        pe.paint(5, 5)
        pe.end_stroke()
        assert _doc(ws, tab) != before and ws.history.undo()
        assert _doc(ws, tab) == before
    while ws.history.undo():
        pass
    assert _doc(ws, tab) == start


def test_a_long_undo_in_paint_leaves_the_map_alone(tmp_path):
    """Three cells of the map, then seventy strokes in Paint, each saved, and
    the game opened again: every Undo in Paint keeps the cells, on the screen
    and in the file."""
    ws = _open(tmp_path, "blocks", "paint")
    for i in range(5):
        _stroke(64 + i, 8)(ws)
        _save(ws)
    _show(ws, "map")
    for i in range(3):
        _put(1 + i, 5)(ws)
        _save(ws)
    _show(ws, "paint")
    for i in range(70):
        _stroke(70 + i, 8)(ws)
        _save(ws)
    cells, file = _doc(ws, "map"), _holds(ws)["map"]
    ws.home.go_home()
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "paint")
    n = 0
    while ws.history.undo():
        n += 1
        _frames(ws)
        assert _doc(ws, "map") == cells, n
    ws.home.go_home()
    _frames(ws)
    assert n > 30 and _holds(ws)["map"] == file


def test_undo_past_two_stays_in_code_gives_the_code_of_the_blocks_shown(tmp_path):
    """A block, a line of code, both undone in Blocks, a line of code again:
    Undo to its end shows the blocks as they came, and the game's code is
    theirs, so that it opens as a game of blocks again."""
    ws = _open(tmp_path, "blocks", "blocks")
    came = _doc(ws, "blocks")

    def line():
        _show(ws, "code")
        ws.editor.goto_row(0, 0)
        ws.editor.insert("x = 1\n")
        _type(ws)
        _save(ws)

    def undone():
        _show(ws, "blocks")
        for _ in range(20):
            if not ws.history.undo():
                break
            _frames(ws)
        _save(ws)
        assert _doc(ws, "blocks") == came

    _block("red")(ws)
    _save(ws)
    line()
    undone()
    line()
    assert ws.cart["graduated"]
    undone()
    ws.home.go_home()
    ws = _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "blocks")
    cart = moy_carts.load(_cart(ws)["path"])
    assert not ws.block_ui.blk_graduated and not cart.get("graduated")
    assert blocks.source_roundtrips(cart["blocks"], cart["src"])


@pytest.mark.parametrize("tab,edit", EDITS)
def test_far_back_the_files_hold_what_is_on_the_screen(tmp_path, tab, edit):
    """Every edit saved, far past the journal's budget, then Undo and a save at
    each step: the files hold the state on the screen, also where its step was
    thinned out of the journal."""
    ws = _open(tmp_path, "blocks", tab)
    docs, files = [_doc(ws, tab)], [_holds(ws)]
    for i in range(90):
        edit(i)(ws)
        _frames(ws)
        ws.history._seal_active_local()
        _save(ws)
        docs.append(_doc(ws, tab))
        files.append(_holds(ws))
    wrong = presses = 0
    while ws.history.undo() and presses < 200:
        presses += 1
        doc = _doc(ws, tab)
        _save(ws)
        wrong += _holds(ws) not in [f for d, f in zip(docs, files) if d == doc]
    assert (wrong, presses < 200) == (0, True) and presses > 12


def test_every_tab_holds_its_steps_to_a_budget(tmp_path):
    ws = _open(tmp_path, "blocks", "code")
    for tab in ("code", "paint", "map", "scene", "blocks", "music", "cards"):
        _show(ws, tab)
        assert 0 < ws.history.active_history().max_cost <= 256 * 1024, tab


@pytest.mark.parametrize("tab,edit", EDITS)
def test_a_step_out_of_the_journal_is_shown_first_and_written_after(tmp_path, tab, edit):
    """Undo of a saved step answers from RAM: the files keep the newest state
    until the tab is quiet, and hold what is shown from then on, for a tab left
    at once too. An edit over it goes on from there."""
    ws = _open(tmp_path, "blocks", tab)
    states, files = [_doc(ws, tab)], [_holds(ws)]
    for i in range(3):
        edit(i)(ws)
        _frames(ws)
        ws.history._seal_active_local()
        _save(ws)
        states.append(_doc(ws, tab))
        files.append(_holds(ws))
    ws.history.active_history().clear()
    assert ws.history.undo() and ws.history.undo()
    assert _doc(ws, tab) == states[1] and _holds(ws) == files[3]
    assert ws.history.can_both() == (True, True)
    _idle(ws)
    assert _doc(ws, tab) == states[1] and _holds(ws) == files[1]
    assert ws.history.redo()
    assert _doc(ws, tab) == states[2] and _holds(ws) == files[1]
    _show(ws, "cards" if tab == "code" else "code")
    assert _holds(ws) == files[2]
    _show(ws, tab)
    assert ws.history.undo() and _doc(ws, tab) == states[1]
    edit(7)(ws)
    _frames(ws)
    ws.history._seal_active_local()
    now = _doc(ws, tab)
    _save(ws)
    assert ws.history.can_both() == (True, False)
    ws.history.active_history().clear()
    assert ws.history.undo() and _doc(ws, tab) == states[1]
    assert ws.history.undo() and _doc(ws, tab) == states[0]
    assert ws.history.redo() and ws.history.redo() and _doc(ws, tab) == now


def test_a_refused_write_of_an_undone_step_waits(tmp_path, monkeypatch):
    """The store refuses the files of a step taken back: nothing is saved over
    them, and the next quiet moment writes them."""
    ws = _open(tmp_path, "blocks", "blocks")
    files = [_holds(ws)]
    for i in range(2):
        _block(("red", "blue")[i])(ws)
        ws.history._seal_active_local()
        _save(ws)
        files.append(_holds(ws))
    ws.history.active_history().clear()
    assert ws.history.undo()
    from runtime import moy_catalogue
    with monkeypatch.context() as m:
        real = moy_catalogue.save_step

        def refuse(h, group, files, go=False, **k):
            if go:
                raise OSError("card gone")
            real(h, group, files, **k)
        m.setattr(moy_catalogue, "save_step", refuse)
        _block("green")(ws)
        _idle(ws)
        assert _holds(ws) == files[2] and ws.run.project.save_failed
    now = _doc(ws, "blocks")
    _idle(ws)
    assert _doc(ws, "blocks") == now and _holds(ws) not in files
    ws.history.active_history().clear()
    assert ws.history.undo()
    _idle(ws)
    assert _holds(ws) == files[1]


def test_a_level_and_a_picture_are_undone_with_no_file_written(tmp_path, monkeypatch):
    """Editor Junior's Undo of a new level, of one taken away and of the
    backdrop is taken in RAM, each redone too, and its files follow."""
    from tests.test_kids_desk import DT, _ws as _junior_ws
    ws, drv = _junior_ws(tmp_path, "tdeck")
    ws.home.new_kind("junior")
    for _ in range(6):
        drv.frame(DT)
    j, p = ws.junior_layer.junior, ws.run.project
    path = Path(ws.cart["path"])

    def shown():
        return (list(p.scenes.names), [p.scenes.raw(n) for n in p.scenes.names],
                bytes(p.tilemap.cells), (p.images or {}).get("backdrop"), list(ws.cart["scene_names"]))

    def on_disk():
        cart = moy_carts.load(str(path))
        return (cart["scene_names"], [cart["scenes"][n] for n in cart["scene_names"]],
                (cart["images"] or {}).get("backdrop"))
    was = [shown()]
    for edit in (lambda: j.did(j.mapview().add_level()), lambda: j.did(j.mapview().add_level()),
                 lambda: j.did(j.mapview().drop_level()),
                 lambda: p.commit_image("backdrop", json.dumps({"format": "moyimg", "w": 1, "h": 1}))):
        edit()
        for _ in range(4):
            drv.frame(DT)           # its save comes with the first still one
        was.append(shown())
    assert len(set(map(repr, was[:3]))) == 3
    ws.history.settle()

    def no(*a, **k):
        raise AssertionError("written in the press")
    with monkeypatch.context() as m:
        for name in ("journal_undo", "journal_redo", "journal_go"):
            m.setattr(moy_catalogue, name, no)
        for k in range(len(was) - 2, -1, -1):
            assert j.undo()
            assert shown() == was[k], k
        for k in range(1, len(was)):
            assert j.undo(True)
            assert shown() == was[k], k
        assert j.undo() and j.undo()
    ws.history.settle()
    names, texts, _cells, pic, _ = was[2]
    assert on_disk() == (names, texts, pic) and shown() == was[2]
