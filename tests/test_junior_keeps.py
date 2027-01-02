"""What a child made in Editor Junior is still there: over home and back, in
the full Editor's tabs, behind an Undo and beside another game. On a desk and
on a handheld, by the steps of junior_child.py's child."""

import json
import os
from pathlib import Path

import pytest

from runtime import blocks as B
from runtime import junior_kinds as K
from runtime import junior_music as Mu
from runtime import moy_journal, project_store, ticks
from runtime import junior_rules as R
from junior_child import Child, Wrong

BODIES = pytest.mark.parametrize("body", ["desk", "hand"])


@pytest.fixture
def child(tmp_path):
    def make(body="desk", start="new", name="a"):
        return Child(tmp_path / name, body, start)
    return make


def _home(c):
    c.ws.still_now()
    c.ws.home.go_home()
    c.frames(3)


def _rest(c):
    """The edit saved, and main.py made of it."""
    c.ws.still_now()
    c.frames(3)
    c.ws.run.project.finish_code()
    c.frames(2)


def _level(c, n=1):
    c.ws.still_now()
    text = (Path(c.path) / ("scenes/level%d.moyscene" % n)).read_text()
    return [(r["tag"], r["x"] // 8) for r in json.loads(text)]


def _main(c):
    return (Path(c.path) / "main.py").read_text()


def _rules(c, page="hero"):
    return [s.when for s in R.strips(c.j.program(), page)]


def _put(c, key, *cells):
    c.take(("tab", "map"))
    c.take(("drawer", c.j.kinds().kind_of(key)))
    c.take(("stamp", key))
    for cell in cells:
        c._cell(*cell)


def _song(c):
    return c.j.musicview().song()["chords"]


def _drawer(c, kind):
    return c.j.kinds().drawer(kind)


def _hero_pixels(c):
    return c.j.kinds().painted(c.j.kinds().tile_of("hero"))


# -- home and back ------------------------------------------------------------------

@BODIES
def test_a_level_made_today_is_there_after_home(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    c.take(("tab", "map"))
    c.take(("level", -1))
    _put(c, "hero", (5, 5), (9, 5))
    was = _level(c, 2)
    _home(c)
    c.reopen()
    assert c.j.mapview().count() == 2
    c.take(("level", -1))
    _home(c)
    assert _level(c, 2) == was


@BODIES
def test_a_name_given_today_is_on_the_shelf_after_home(child, body):
    c = child(body)
    c.take(("tab_full", "cards"))
    assert c.ws.run.project.commit_manifest(title="Cat Game")
    _home(c)
    assert [x["title"] for x in c.ws.carts.all if x["path"] == c.path] == ["Cat Game"]
    c.ws.open_in_editor(next(x for x in c.ws.carts.all if x["path"] == c.path))
    c.frames(4)
    assert c.ws.cart["title"] == "Cat Game"
    c.ws.run.project.commit_manifest(author="Ana")
    _home(c)
    assert json.loads((Path(c.path) / "manifest.json").read_text())["title"] == "Cat Game"


# -- the full Editor's tabs ---------------------------------------------------------------

def _grow(c, tab):
    """As a child goes: Grow, then the tab."""
    _rest(c)
    c.ws.editor_app.grow_junior()
    c.frames(3)
    c.ws.editor_app.set_tab(tab)
    c.frames(3)


def _back(c):
    assert c.ws.editor_app.back_to_junior()
    c.frames(4)


@BODIES
def test_the_scene_tab_has_what_junior_placed(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    _put(c, "hero", (2, 12))
    _grow(c, "scene")
    _back(c)
    _put(c, "hero", (9, 5))
    was = _level(c)
    _grow(c, "scene")
    se = c.ws.scene_ui.sceneedit
    assert [(r["tag"], r["x"] // 8) for r in se.rows] == was
    se.place(8, 8, "coin")
    c.ws.scene_ui._sync_live()
    c.ws.editor_app.save_current()
    assert _level(c) == was + [("coin", 1)]


@BODIES
def test_the_code_tab_has_the_rule_junior_made(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    _put(c, "hero", (2, 12))
    _grow(c, "code")
    _back(c)
    i = c.j.edit(R.add_rule, "hero", "press:b")
    c.j.edit(R.add_action, "hero", i, "sfx")
    _grow(c, "code")
    assert 'btnp("b")' in c.ws.editor.text()
    c.ws.history.code_burst_open()
    c.ws.editor.goto_row(0, 0)
    for ch in "# mine\n":
        c.ws.editor.insert(ch)
    c.ws.editor_app.save_current()
    assert _main(c).startswith("# mine") and 'btnp("b")' in _main(c)


@BODIES
def test_the_code_tab_has_the_block_added_in_blocks(child, body):
    """No Junior in it: Code, Blocks, a block, a rest that makes main.py, Code."""
    c = child(body)
    c.ws.editor_app.grow_junior()
    c.ws.editor_app.set_tab("code")
    c.frames(3)
    c.ws.editor_app.set_tab("blocks")
    c.frames(3)
    c.ws.block_ui.blocks_ed.insert_block("cls", {"color": "pink"})
    c.ws.editor_app.save_current()
    _rest(c)
    assert 'col("pink")' in _main(c)
    c.ws.editor_app.set_tab("code")
    c.frames(3)
    assert 'col("pink")' in c.ws.editor.text()


@BODIES
def test_the_code_tab_keeps_its_place_where_nothing_moved(child, body):
    """A look at another tab gives the same editor back, its caret and its
    Undo; a line typed a moment ago is never read over."""
    c = child(body)
    c.ws.editor_app.grow_junior()
    c.ws.editor_app.set_tab("code")
    c.frames(3)
    ed = c.ws.editor
    c.ws.editor_app.set_tab("blocks")
    c.ws.editor_app.set_tab("code")
    assert c.ws.editor is ed
    c.ws.history.code_burst_open()
    ed.goto_row(0, 0)
    ed.insert("#")
    c.ws.editor_app.set_tab("paint")
    c.ws.editor_app.set_tab("code")
    assert c.ws.editor is ed and ed.text().startswith("#")
    c.frames(3)
    c.ws.editor_app.set_tab("paint")
    c.frames(3)
    c.ws.editor_app.set_tab("code")
    assert c.ws.editor is ed


# -- a handheld's keys ----------------------------------------------------------------------

@pytest.mark.parametrize("rights", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("body", ["hand", "tall"])
def test_up_past_the_top_stays_in_junior(child, body, rights):
    """Junior shows no bar on a handheld: no key goes to the Editor's, whose
    tabs a press would open under Junior."""
    c = child(body)
    c.do_draw(0, 1, 1)
    c.do_rule(0, 0, 0)
    for name in ["up"] * 12 + ["right"] * rights + ["a"]:
        c.drv.hold(name, True, "pad")
        c.frames(1)
        c.drv.hold(name, False, "pad")
        c.frames(1)
    assert c.ws.bar_layer.focus is None
    assert c.ws.editor_app.junior and c.ws.editor_app.tab == "blocks"


@BODIES
def test_a_rule_is_kept_whatever_tab_is_open_under_junior(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    c.ws.editor_app.tab = "code"
    c.j.edit(R.add_rule, "hero", "press:b")
    _home(c)
    c.fresh()
    assert _rules(c) == ["press:b"]


# -- + new, and Undo ------------------------------------------------------------------------

@BODIES
@pytest.mark.parametrize("kind", K.DRAWERS)
def test_a_new_picture_is_one_step(child, body, kind):
    """+ new, then Undo: the empty picture goes and the stroke before it stays."""
    c = child(body)
    c.do_draw(0, 2, 1)
    c.do_draw(0, 5, 2)
    was = _hero_pixels(c)
    c.take(("drawer", kind))
    c.take(("new", kind))
    key = c.j.paintview().pic
    assert key in _drawer(c, kind)
    c.take(("undo", False))
    c.frames(3)
    assert key not in _drawer(c, kind) and c.j.paintview().pic == "hero"
    assert _hero_pixels(c) == was and c.j.can_undo(True)
    c.take(("undo", False))
    assert _hero_pixels(c) < was
    c.take(("undo", True))
    c.take(("undo", True))
    c.frames(3)
    assert _hero_pixels(c) == was and key in _drawer(c, kind)
    _home(c)
    c.fresh()
    assert key in _drawer(c, kind)


@BODIES
@pytest.mark.parametrize("looked", ["before", "behind"])
def test_a_look_at_paint_costs_no_song(child, body, looked):
    """A game with nobody in it opens Paint on an empty picture: seen before
    the Undo or behind it, Redo has the song still."""
    c = child(body)
    c.take(("tab", "music"))
    c.take(("beat", 1))
    c.frames(3)
    c.ws.still_now()
    was = _song(c)
    if looked == "before":
        c.take(("tab", "paint"))
    c.take(("undo", False))
    c.frames(3)
    assert _song(c) != was and not c.j.can_undo()
    if looked == "behind":
        c.take(("tab", "paint"))
        c.frames(3)
    c.take(("undo", True))
    c.frames(3)
    assert _song(c) == was


@BODIES
def test_a_new_ground_picture_drawn_again_behind_an_undo_is_ground(child, body):
    """+ new in Ground, a stroke, Undo, another stroke: still Ground, and so
    over a restart."""
    c = child(body)
    c.do_draw(0, 1, 1)
    c.take(("drawer", K.GROUND))
    c.take(("new", K.GROUND))
    t = c.j.paintview().pic
    c._stroke(1, 1)
    assert t in c.j.kinds().drawer(K.GROUND)
    c.take(("undo", False))
    c.frames(3)
    assert c.j.kinds().blank(t)
    c.take(("pic", t))
    c._stroke(2, 2)
    assert t in c.j.kinds().drawer(K.GROUND)
    _home(c)
    c.fresh()
    assert t in c.j.kinds().drawer(K.GROUND)


# -- a picture that is used nowhere ----------------------------------------------------------

def _nowhere(c, how):
    """A thing drawn that stands on no level, by each way there: its kind."""
    c.do_draw(0, 1, 1)
    c.take(("drawer", K.THINGS))
    c.take(("new", K.THINGS))
    tag = c.j.paintview().pic
    c._stroke(5, 3)
    if how == "rubbed out":
        _put(c, tag, (5, 5))
    if how == "a tile too":
        _put(c, tag, (5, 5), (7, 5))
        c.take(("tab", "map"))
        c.ws.run.project.tilemap.mset(9, 9, c.j.kinds().tile_of(tag))
    if how in ("rubbed out", "a tile too"):
        c.take(("stamp", K.ERASE))
        c._cell(5, 5)
        c._cell(7, 5)
    if how == "its rule gone":
        c.j.edit(R.add_rule, tag, "press:b")
        c.ws.still_now()
        c.j.edit(R.remove_rule, tag, 0)
    c.frames(2)
    return tag


@BODIES
@pytest.mark.parametrize("how", ["drawn", "rubbed out", "a tile too", "its rule gone"])
def test_a_thing_that_stands_nowhere_is_a_thing_tomorrow(child, body, how):
    c = child(body)
    tag = _nowhere(c, how)
    assert tag in _drawer(c, K.THINGS)
    shown = c.shown()
    _home(c)
    c.fresh()
    assert c.shown() == shown
    _put(c, tag, (3, 3))
    assert (tag, 3) in _level(c)


@BODIES
@pytest.mark.parametrize("to", [K.GROUND, K.BACKDROP])
def test_a_move_of_a_thing_that_stands_nowhere_is_one_step(child, body, to):
    c = child(body)
    tag = _nowhere(c, "drawn")
    t = c.j.kinds().tile_of(tag)
    n = c.j.kinds().painted(t)
    assert c.j.move_kind(tag, to)
    c.frames(3)
    assert t in _drawer(c, to) and tag not in _drawer(c, K.THINGS)
    c.take(("undo", False))
    c.frames(3)
    assert tag in _drawer(c, K.THINGS) and t not in _drawer(c, to)
    assert c.j.kinds().painted(t) == n
    c.take(("undo", True))
    c.frames(3)
    shown = c.shown()
    assert t in shown[to]
    _home(c)
    c.fresh()
    assert c.shown() == shown


@BODIES
def test_a_shipped_picture_moved_to_backdrop_is_there_tomorrow(child, body):
    """One of the sheet's first 32, which no cell has any more: no drawer had
    it once the game was opened again."""
    c = child(body, "Moy's Jump")
    tm = c.ws.run.project.tilemap
    t = next(t for t in _drawer(c, K.GROUND) if t < 32)
    for i in range(len(tm.cells)):
        if tm.cells[i] == t + 1:
            tm.cells[i] = 0
    tm.dirty = True
    tm.gen += 1
    assert c.j.move_kind(t, K.BACKDROP)
    c.frames(3)
    assert t in _drawer(c, K.BACKDROP)
    _home(c)
    c.fresh()
    assert t in _drawer(c, K.BACKDROP)


def test_the_program_says_only_the_kinds_nothing_else_shows(child):
    """blocks.json's `kinds` is there for a picture nothing uses, gone once
    something does, and nothing to the compiler; a game without it is read by
    what it uses."""
    c = child()
    c.do_draw(0, 1, 1)
    _put(c, "hero", (2, 12))
    c.do_rule(0, 0, 0)
    assert "kinds" not in c.j.program()
    tag = _nowhere(c, "drawn")
    t = c.j.kinds().tile_of(tag)
    prog = c.j.program()
    assert prog["kinds"] == [[t, K.THINGS]]
    assert B.compile_blocks(prog) == B.compile_blocks(dict(prog, kinds=[]))
    _put(c, tag, (5, 5))
    c.j.edit(R.add_rule, "hero", "press:b")
    assert "kinds" not in c.j.program()
    _rest(c)
    assert "kinds" not in json.loads((Path(c.path) / "blocks.json").read_text())
    for bad in (None, 7, [3], [[t]], [["33", "things"]], [[t, "other"]], [[True, "things"]]):
        c.j.program()["kinds"] = bad
        assert c.j.kinds().said() == {}


@BODIES
def test_a_move_takes_what_a_narrower_level_hides(child, body):
    """A ground on a level's second screen, the level a screen narrower, its
    picture moved to Things: wide again it is a thing there too, no wall."""
    c = child(body, "Moy's Jump")
    m, k, n = c.j.mapview(), c.j.kinds(), c.j.level
    c.take(("drawer", K.GROUND))
    c.take(("new", K.GROUND))
    t = c.j.paintview().pic
    c._stroke(5, 3)
    c.take(("tab", "map"))
    c.take(("wide", 1))
    assert m.screens(n) >= 2
    w = m.size()[0] * (m.screens(n) - 1)
    _put(c, t, (w + 3, 3))
    x, y = m.origin(n)
    assert c.ws.run.project.tilemap.mget(x + w + 3, y + 3) == t
    c.take(("wide", -1))
    assert c.j.move_kind(t, K.THINGS)
    c.frames(3)
    tag = k.tag_for(t)
    assert t not in _drawer(c, K.GROUND) and tag in _drawer(c, K.THINGS)
    c.take(("wide", 1))
    assert c.ws.run.project.tilemap.mget(x + w + 3, y + 3) != t
    assert (tag, x + w + 3) in _level(c, n + 1)
    for _ in range(2):
        c.take(("undo", False))
    assert t in _drawer(c, K.GROUND) and c.ws.run.project.tilemap.mget(x + w + 3, y + 3) == t


@BODIES
@pytest.mark.parametrize("kind", K.DRAWERS)
def test_a_new_picture_takes_no_rules_away(child, body, kind):
    """A thing with a rule, nowhere on a level and its picture rubbed out: + new
    of any kind gives another picture, and its rule stays."""
    c = child(body)
    tag = _nowhere(c, "drawn")
    c.j.edit(R.add_rule, tag, "press:b")
    t = c.j.kinds().tile_of(tag)
    c.j.kinds()._paint(t, bytes(64))
    c.j.did(("paint", tag))
    _rest(c)
    c.take(("tab", "map"))
    c.take(("drawer", kind))
    c.take(("new", kind))
    _rest(c)
    assert c.j.paintview().pic not in (t, tag)
    assert len(R.strips(c.j.program(), tag)) == 1


@pytest.mark.parametrize("body", ["hand", "tall"])
def test_a_sound_picked_before_its_pictures_are_drawn(child, body, monkeypatch):
    """A board draws a picker's pictures a few a frame: a sound picked while
    some are owed takes the picker from under them."""
    from runtime import junior_small
    c = child(body)
    c.do_draw(0, 1, 1)
    c.do_rule(0, 0, 0)

    def one(self):
        owed = self.page.idle_owed
        if owed:
            self.page.idle_step()
        return bool(owed)
    monkeypatch.setattr(junior_small.Small, "_pictures", one)
    for k in range(4):
        assert c.do_ready(0, 0, k)[-1] == Mu.READY[k][0]
    c.frames(5)
    assert c.ws.editor_app.junior and len(R.strips(c.j.program(), "hero")[0].acts) >= 4


@pytest.mark.parametrize("body", ["desk", "hand", "tall"])
def test_a_picker_stays_open_after_another_game(child, body):
    """Another game opened, and this one again: a picture the Junior from
    before drew once more closed the picker just opened."""
    c = child(body, "Moy's Jump")
    c.do_act(209, 357, 266)
    c.do_away(c.OUT.index("another"), 1, 0)
    c.take(("tab", "rules"))
    c.take(("page", R.LEVEL))
    for k in range(len(c.j.strips()[0].acts)):
        c.take(("tile", 0, k))
        m = c.j.mapview()
        c.frames(5)
        assert c.j.pick is not None and c.j.mapview() is m
        c.take(("off",))


@pytest.mark.parametrize("body", ["hand", "tall"])
def test_home_by_the_keys_goes_home_with_no_error(child, body):
    """A on Junior's Home button, which the page runs as it draws."""
    c = child(body)
    c.do_draw(0, 1, 1)
    L = c.ws.junior_layer
    if body == "hand":
        L.sheet("more")             # its Home is on the sheet
        c.frames(2)
    L.run("focus_to", "sheet_leave" if body == "hand" else "leave")
    c.frames(2)
    c.drv.hold("a", True, "pad")
    c.frames(3)
    c.drv.hold("a", False, "pad")
    c.frames(3)
    assert c.ws.wm.top_is("launcher") and c.ws.cart_error is None
    c.fresh()
    assert _hero_pixels(c) == 2


@BODIES
def test_a_note_changed_in_the_music_tab_after_a_play_stays(child, body):
    """The full Editor's Music tab looked at, Junior's Play, a note changed in
    the tab, and Junior's own song changed after it: both are there."""
    c = child(body)
    c.do_full(4 * 7 + c.FULL.index("music"), 0, 1)
    c.do_play(0, 0, 0)
    c.take(("tab_full", "music"))
    c.frames(3)
    me = c.ws.music_ui.musicedit
    me.set_pitch(61)
    c.frames(2)
    assert c.ws.editor_app.back_to_junior()
    c.frames(4)
    assert c.ws.run.audio.bank.sfx[0].steps[me.step][0] == 61
    c.do_beat(0, 2, 0)
    _home(c)
    c.fresh()
    assert c.ws.run.audio.bank.sfx[0].steps[me.step][0] == 61


@BODIES
def test_a_note_changed_in_the_music_tab_after_an_undo_there_stays(child, body):
    """Undo in the full Editor's Music tab reads the song again and starts the
    game beside it: the note changed next is the game's and Junior's too, and
    a ready sound picked in Junior saves the song with it."""
    c = child(body)
    c.do_draw(0, 1, 1)
    c.do_beat(0, 1, 0)
    c.take(("tab_full", "music"))
    c.frames(2)
    assert c.ws.history.undo()
    c.frames(1)
    me = c.ws.music_ui.musicedit
    me.view, me.sfx_idx = me.SFX_VIEW, 0
    me.select_cursor(0)
    me.set_pitch(41)
    c.ws.history.edit_ms = ticks._ticks_ms()
    c.ws.mark_dirty()
    c.frames(1)
    assert c.ws.editor_app.back_to_junior()
    c.frames(4)
    assert c.ws.run.audio.bank.sfx[0].steps[0][0] == 41
    assert c.j.musicview().editor().bank is c.ws.run.audio.bank
    c.take(("tab", "rules"))
    c.do_ready(0, 0, 3)
    _home(c)
    c.fresh()
    assert c.ws.run.audio.bank.sfx[0].steps[0][0] == 41


@BODIES
def test_a_look_at_the_full_editor_is_no_step(child, body):
    """Each of its tabs looked at after an edit in Junior: nothing is written,
    and Junior's Undo takes the edit."""
    c = child(body, "Moy's Jump")
    c.do_full(c.FULL.index("scene"), 0, 1)
    c.do_wide(1, 0, 0)
    c.do_draw(0, 1, 1)
    _rest(c)
    n = [e["seq"] for e in moy_journal.journal_list(c.path)]
    for tab in c.FULL:
        c.do_full(c.FULL.index(tab), 0, 1)
        _rest(c)
        assert [e["seq"] for e in moy_journal.journal_list(c.path)] == n, tab
    c.do_undo(1, 0, 0)
    assert c.at == 0


@BODIES
@pytest.mark.parametrize("when", ["start", "press:b"])
def test_a_rule_with_no_action_yet_is_there_tomorrow(child, body, when):
    c = child(body)
    tag = _nowhere(c, "drawn")
    c.j.edit(R.add_rule, tag, when)
    _rest(c)
    was = _main(c)
    _home(c)
    c.fresh()
    assert _rules(c, tag) == [when]
    _rest(c)
    assert _main(c) == was


def test_a_rule_with_no_action_compiles_to_nothing():
    """A thing's "level starts" alone is kept and is none of the code."""
    prog = B.level_program(320, 240)
    was = B.compile_blocks(prog)
    R.add_rule(prog, "t40", "start")
    assert B.prune_empty_objects(prog)["objects"][-1]["tag"] == "t40"
    assert B.compile_blocks(prog) == was


# -- a full card, a hand at the files -------------------------------------------------------

class _Full:
    """The card full: the store refuses each save, at once as where it has no
    room to take one (`now`), or its saver a frame later, as a board's."""

    def __init__(self, now):
        self.now = now

    def __enter__(self):
        import moy_catalogue
        self.cat, self.native = moy_catalogue, moy_journal._native
        self.was = (self.native.save_step, self.native.save_steps, moy_catalogue.save_wait)
        out = self.out = []

        def step(cart, group, rows, *a):
            if self.now:
                raise OSError(28, "No room")
            out.append(group)

        def said():
            got = self.was[1]() + [(g, 0, 0, 28) for g in out]
            del out[:]
            return got
        self.native.save_step, self.native.save_steps = step, said
        return self

    def __exit__(self, *a):
        self.native.save_step, _said, self.cat.save_wait = self.was
        for o in list(project_store._OUT):
            o.p.saver_look()                    # the last answers
        self.native.save_steps = _said


def _quiet(c):
    """Junior left alone a while, as each retry waits for."""
    _rest(c)
    for _ in range(4):
        if c.ws.history.edit_ms is not None:
            c.ws.history.edit_ms = ticks._ticks_ms() - 10 ** 6
        c.frames(1)
    _rest(c)


@BODIES
def test_a_level_first_saved_on_a_full_card_can_be_undone_to_empty(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    _quiet(c)
    with _Full(now=False):
        _put(c, "hero", (5, 5))
        _quiet(c)
        assert c.ws.cart_error
    _quiet(c)
    _put(c, "hero", (7, 7))
    _quiet(c)
    assert ("hero", 7) in _level(c)
    while c.j.can_undo():
        c.take(("undo", False))
    _quiet(c)
    assert _level(c) == [] and _hero_pixels(c) == 0


@BODIES
def test_undo_on_a_card_that_refuses_at_once_breaks_nothing(child, body):
    """Undo, an edit, another page, Play and home with no room at all: nothing
    breaks, and with room again the edits made are saved."""
    c = child(body)
    c.do_draw(0, 1, 1)
    _put(c, "hero", (3, 12))
    _quiet(c)
    with _Full(now=True):
        c.take(("undo", False))
        _quiet(c)
        _put(c, "hero", (7, 7))
        c.take(("tab", "paint"))
        c.do_draw(0, 4, 3)
        _quiet(c)
        n = _hero_pixels(c)
        c.take(("play",))
        c.frames(3)
        c.ws.editor_app.junior_full_back()
        c.frames(3)
    _quiet(c)
    assert not c.ws.run.project.unsaved
    _home(c)
    c.fresh()
    assert _level(c) == [("hero", 7)] and _hero_pixels(c) == n


@BODIES
def test_undo_is_dark_where_only_the_name_changed(child, body):
    """The name is the full Editor's to take back: Junior's Undo has no step."""
    c = child(body)
    c.take(("tab_full", "cards"))
    c.frames(3)
    c.ws.run.project.commit_manifest(title="Cat Game")
    c.frames(3)
    c.ws.editor_app.back_to_junior()
    c.frames(4)
    assert not c.j.can_undo()
    assert c.ws.cart["title"] == "Cat Game"


def _by_hand(c, name, change):
    """File `name` changed on the card while the game is closed: what it was."""
    _home(c)
    p = Path(c.path) / name
    was = p.read_text()
    p.write_text(json.dumps(change(json.loads(was))))
    c.fresh()
    return was


@BODIES
def test_a_thing_with_a_long_name_stays_that_thing_when_stamped(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    long = "the_very_long_snake"
    t = c.j.kinds().tile_of("hero")

    def named(prog):
        prog.setdefault("objects", []).append({"tag": long, "tile": t, "scripts": []})
        return prog
    _by_hand(c, "blocks.json", named)
    _put(c, long, (4, 4))
    assert _level(c) == [(long, 4)]


@BODIES
@pytest.mark.parametrize("name,change", [
    ("scenes/level1.moyscene", lambda rows: [{"tag": "hero", "tile": 32, "x": None, "y": 96}]),
    ("scenes/level1.moyscene", lambda rows: [{"tag": "hero", "tile": 32, "x": "left", "y": 96}]),
    ("scenes/level1.moyscene", lambda rows: [{"tag": "hero", "tile": None, "x": 8, "y": 96}]),
    ("blocks.json", lambda p: dict(p, objects=None)),
    ("blocks.json", lambda p: dict(p, scripts=None)),
    ("blocks.json", lambda p: dict(p, objects=[None, {"tag": "hero", "scripts": None}]))], ids=(
        "x-null", "x-text", "tile-null", "objects-null", "scripts-null", "object-null"))
def test_a_game_with_a_broken_file_opens(child, body, name, change):
    """A file changed by hand: the game opens, its picture there, and takes a rule."""
    c = child(body)
    c.do_draw(0, 1, 1)
    _by_hand(c, name, change)
    for tab in ("paint", "map", "rules"):
        c.take(("tab", tab))
        c.frames(2)
    assert c.j.kinds().painted(32)
    c.do_rule(0, 0, 0)
    _rest(c)
    assert c.ws.cart_error is None and R.strips(c.j.program(), "hero")


@BODIES
def test_a_program_that_is_none_opens_in_the_full_editor_with_its_code(child, body):
    """blocks.json a list: as where there is none, the code is the game's own."""
    c = child(body)
    c.do_draw(0, 1, 1)
    c.do_rule(0, 0, 0)
    _rest(c)
    was = _main(c)
    with pytest.raises(Wrong, match="full Editor"):
        _by_hand(c, "blocks.json", lambda p: [p])
    c.ws.run.project.finish_code()
    c.frames(3)
    _home(c)
    assert _main(c) == was


# -- another game -------------------------------------------------------------------------

@pytest.mark.parametrize("way", ["straight", "window"])
def test_one_games_things_stay_out_of_another(child, way):
    c = child()
    c.do_draw(0, 1, 1)
    c.do_new(2, 1, 3)
    c.do_new(1, 1, 4)
    c.ws.still_now()
    if way == "window":
        c.ws.wm.close_window_kind("menu")
        c.frames(3)
    c.ws.open_in_editor(next(x for x in c.ws.carts.all if x.get("title") == "Moy's Jump"))
    c.frames(5)
    alone = child(start="Moy's Jump", name="b")
    for d in K.DRAWERS:
        assert c.j.kinds().drawer(d) == alone.j.kinds().drawer(d)
    c.take(("tab", "paint"))
    c.take(("new", K.THINGS))
    tag = c.j.paintview().pic
    c.ws.open_in_editor(next(x for x in c.ws.carts.all if x["path"] == c.path))
    c.frames(5)
    assert c.ws.cart["path"] == c.path
    assert "hero" in c.j.kinds().tags() and tag not in c.j.kinds().tags()


@BODIES
@pytest.mark.parametrize("way", ["home", "straight"])
def test_the_first_stroke_of_the_next_new_game_is_its_hero(child, body, way):
    """One game left on its Paint page, another made: it opens on someone to
    draw, and what is drawn is in its drawer."""
    c = child(body)
    c.do_draw(0, 1, 1)
    if way == "home":
        _home(c)
    c.ws.still_now()
    c.ws.home.new_kind("junior")
    c.frames(6)
    if c.j.tab != "paint":
        c.take(("tab", "paint"))
    assert c.j.paintview().pic == "hero"
    c._stroke(1, 1)
    assert _drawer(c, K.THINGS) == ["hero"] and _hero_pixels(c) > 0
    c.take(("undo", False))
    assert _hero_pixels(c) == 0


# -- the files moved under it ------------------------------------------------------------------

def _files(c):
    return {f: f.read_bytes() for f in Path(c.path).rglob("*") if f.is_file() and "journal" not in f.parts}


EDITS = {"rule": lambda c: c.j.edit(R.add_rule, "hero", "press:b"),
         "stamp": lambda c: c.j.did(c.j.mapview().put(0, 9, 3)),
         "level": lambda c: c.j.did(c.j.mapview().add_level()),
         "beat": lambda c: c.ws.junior_layer.take(("drum", 1)) if c.body == "hand" else c.j.tap(("drum", 1))}


@BODIES
@pytest.mark.parametrize("mine", [True, False])
@pytest.mark.parametrize("edit", sorted(EDITS))
def test_a_game_something_else_wrote_while_junior_had_it_open(child, body, edit, mine):
    """An earlier copy of the game put back over it, Junior open: it shows that
    one, as a console just started does. An edit not on the card yet is asked
    about, whatever page made it, and one that was is Undo's."""
    c = child(body)
    c.do_draw(0, 1, 1)
    c.do_new(2, 1, 3)
    _rest(c)
    early = _files(c)
    c.do_new(0, 1, 2)
    c.do_level(0, 0, 0)
    c.do_beat(0, 2, 0)
    c.take(("tab", "music"))
    _rest(c)
    c.j.mapview().stamp = "t33"
    EDITS[edit](c)
    edited = c.game()
    held = bool(c.ws.editor_app.unsaved())
    assert held == (body == "hand")             # a desk's is on the card at once
    for f in _files(c):
        if f not in early:
            f.unlink()
    for f, data in early.items():
        f.write_bytes(data)
        os.utime(f, ns=(1, 2 * 10 ** 18))       # never in the tick of a save before it
    c.ws.carts.rescan()
    c.frames(3)
    assert bool(c.ws.editor_app.asked) == held
    if held:
        c.ws.editor_app._whose(mine)
        c.frames(3)
        assert not c.ws.editor_app.unsaved()    # saved, or let go: no later save brings it back
    c.agree()
    if held and mine:
        doc = {"rule": "blocks", "beat": "sounds"}.get(edit, "scenes")     # the rest is the other writer's
        now = c.game()[doc]
        if edit == "level":
            assert edited[doc]["level3"] == now.get("level3"), sorted(now)
        elif edit == "stamp":
            assert edited[doc]["level1"] == now["level1"]
        else:
            assert edited[doc] == now
    else:
        assert c.j.mapview().count() == 1 and not _drawer(c, K.GROUND) and _rules(c) == []
    assert c.j.can_undo()
    was, shown = c.game(), c.shown()
    _home(c)
    c.fresh()
    assert c.game() == was and c.shown() == shown


# -- a press that breaks ----------------------------------------------------------------------

@BODIES
@pytest.mark.parametrize("rules", [1, 2])
def test_the_bin_takes_a_level_rules_last_tile(child, body, rules):
    c = child(body)
    c.do_draw(0, 1, 1)
    c.take(("tab", "music"))
    c.take(("mrule",))
    c.take(("tab", "rules"))
    c.take(("page", R.LEVEL))
    if rules == 2:
        c.take(("rule", -1, -1))
        c.take(("pick", "press:b"))
    at = _rules(c, R.LEVEL).index("start")
    c.take(("tile", at, 0))
    c.take(("bin",))
    c.frames(3)
    assert "start" not in _rules(c, R.LEVEL) and len(_rules(c, R.LEVEL)) == rules - 1
    c.take(("undo", False))
    c.frames(3)
    assert "start" in _rules(c, R.LEVEL)


# -- home as Play starts ------------------------------------------------------------------

@BODIES
def test_play_and_home_in_one_frame_go_home(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    c.j.edit(R.add_rule, "hero", "press:b")
    (c.j.tap if body == "desk" else c.ws.junior_layer.take)(("play",))
    c.ws.home.go_home()
    c.frames(5)
    assert not c.ws.editor_app.junior
    c.fresh()
    assert _rules(c) == ["press:b"]


# -- a press that changes nothing ------------------------------------------------------------

@BODIES
def test_the_lit_instrument_tapped_again_is_no_step(child, body):
    from runtime import junior_music, moy_journal
    c = child(body, "Moy's Jump")
    c.take(("tab", "music"))
    wave = c.j.musicview()._wave()
    lit = next(i for i, row in enumerate(junior_music.INSTRUMENTS) if row[1] == wave)
    n = len(moy_journal.journal_list(c.path))
    c.take(("inst", lit))
    c.frames(3)
    c.ws.still_now()
    assert len(moy_journal.journal_list(c.path)) == n and not c.j.can_undo()


# -- a file lost --------------------------------------------------------------------------

@BODIES
def test_a_game_whose_blocks_are_gone_keeps_its_code(child, body):
    """blocks.json lost and main.py whole: the code is all there is of the
    game, so it opens in the full Editor and no empty program is written."""
    c = child(body)
    c.do_rule(0, 0, 0)
    _rest(c)
    _home(c)
    was = _main(c)
    (Path(c.path) / "blocks.json").unlink()
    with pytest.raises(AssertionError, match="full Editor"):
        c.fresh()
    app = c.ws.editor_app
    assert not app.junior_band_shown()
    app.set_tab("blocks")
    c.frames(3)
    c.ws.block_ui.blocks_ed.insert_block("cls", {"color": "red"})
    app.save_current()
    _home(c)
    assert _main(c) == was
