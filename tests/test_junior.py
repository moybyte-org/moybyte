"""Editor Junior (docs/media/editor_2026-12/README.md, "Editor Junior"): the
rule strips a block program projects to and back (runtime/editors/
junior_rules.py), the pickers' legality, and the mode on a desk Editor
(runtime/editors/junior.py): its entry by the manifest, its exit by Grow and
the way back, the keys between the editor and the game, and Undo."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from runtime import host_app                    # noqa: E402
from runtime import junior_rules as R           # noqa: E402
from runtime import editor_panes as P           # noqa: E402

CART = ROOT / "system_carts" / "moybyte.moys_jump.moy"
DT = 1 / 30
SHOTS = os.environ.get("JUNIOR_SHOTS")


def _prog():
    return json.loads((CART / "blocks.json").read_text())


def _scene():
    return json.loads((CART / "scenes" / "level1.moyscene").read_text())


# -- the projection ----------------------------------------------------------------

def test_the_starter_projects_to_the_rules_the_readme_draws():
    prog = _prog()
    pages = [k for k, _t in R.pages(prog, R.tags_of(prog, _scene()))]
    assert pages[:3] == ["moy", "coin", "flag"] and pages[-1] == R.LEVEL
    moy = R.strips(prog, "moy")
    assert [(s.when, [R.action_of(prog, a) for a in s.acts]) for s in moy] == [
        ("held:lr", ["walk"]), ("press:up", ["jump"]), ("touch:spikes", ["sfx", "again"]),
        ("touch:flag", ["next"])]
    assert [R.number_of(s.acts[0]) for s in moy[:2]] == [2, 3]
    coin = R.strips(prog, "coin")
    assert [R.action_of(prog, a) for a in coin[0].acts] == ["score", "sfx", "gone"]
    level = R.strips(prog, R.LEVEL)
    assert [(s.kind, s.when, [R.action_of(prog, a) for a in s.acts]) for s in level] == [
        (R.START, "start", ["music"])]
    assert R.unreadable(prog) is None


def test_the_bare_fall_call_is_the_body_kept_and_not_shown():
    prog = _prog()
    upd = [s for s in prog["objects"][0]["scripts"] if s["t"] == "on_update"][0]
    assert R.is_body(upd["c"][-1]) and upd["c"][-1]["p"]["name"] == "fall"
    assert all(s.stmt is not upd["c"][-1] for s in R.strips(prog, "moy"))
    # a new rule goes before the body, so the frame's input comes before its fall
    R.add_rule(prog, "moy", "press:a")
    assert R.is_body(upd["c"][-1]) and upd["c"][-2]["p"]["cond"]["t"] == "btnp"


def test_projecting_every_page_leaves_the_program_as_it_was():
    raw = (CART / "blocks.json").read_text()
    prog = json.loads(raw)
    for key, _t in R.pages(prog, R.tags_of(prog, _scene())):
        for s in R.strips(prog, key):
            for a in s.acts or ():
                R.action_of(prog, a)
                R.number_of(a)
        R.triggers(prog, key, R.tags_of(prog))
        R.actions(prog, key)
    assert json.dumps(prog) == json.dumps(json.loads(raw))


def test_an_edit_and_its_inverse_round_trip_to_the_same_program():
    prog = _prog()
    want = json.dumps(prog)
    i = R.add_rule(prog, "coin", "press:b")
    R.add_action(prog, "coin", i, "hide")
    R.set_number(prog, "moy", 0, 0, 7)
    assert json.dumps(prog) != want
    R.set_number(prog, "moy", 0, 0, 2)
    R.remove_rule(prog, "coin", i)
    assert json.dumps(prog) == want
    # a trigger changed and back keeps the rule's actions and place
    R.set_trigger(prog, "moy", 1, "press:a")
    R.set_trigger(prog, "moy", 1, "press:up")
    assert json.dumps(prog) == want


def test_the_starters_strips_compile_and_peek_lights_their_if():
    from runtime import blocks
    prog = _prog()
    lines, lo, hi = R.peek(prog, "moy", 1)
    assert hi > lo and lines[lo].strip() == "if btnp(\"up\"):"
    assert "jump(3)" in "\n".join(lines[lo:hi])
    assert lines == blocks.compile_blocks(prog).rstrip("\n").split("\n")
    # a thing's only rule: its own lines, not its loop's
    lines, lo, hi = R.peek(prog, "coin", 0)
    assert hi - lo == 4 and lines[lo].strip() == "if touching(_self, \"moy\"):"
    lines, lo, hi = R.peek(prog, R.LEVEL, 0)
    assert lines[lo:hi] == ["    music(0)"]


def test_a_statement_junior_has_no_tile_for_is_grey_and_unreadable():
    prog = _prog()
    upd = [s for s in prog["objects"][1]["scripts"] if s["t"] == "on_update"][0]
    loop = {"t": "repeat", "p": {"times": 3}, "c": []}
    upd["c"].append(loop)
    grey = R.strips(prog, "coin")[-1]
    assert grey.kind == R.GREY and grey.stmt is loop
    assert R.unreadable(prog) is loop
    # ...and an action Junior has no tile for, inside a rule
    prog = _prog()
    act = {"t": "wait", "p": {"secs": 1}}
    R.strips(prog, "moy")[0].acts.append(act)
    assert R.action_of(prog, act) is None and R.unreadable(prog) is act


# -- the pickers: only what is legal there ---------------------------------------------

def test_a_strips_plus_offers_actions_and_a_trigger_slot_offers_triggers():
    prog = _prog()
    tags = R.tags_of(prog, _scene())
    acts = R.actions(prog, "moy")
    trig = R.triggers(prog, "moy", tags)
    assert set(acts) <= set(R.ACTIONS) and not set(acts) & set(trig)
    assert all(t not in R.ACTIONS for t in trig)
    # a thing touches the others, never itself; the level touches nothing
    assert "touch:coin" in trig and "touch:moy" not in trig
    assert not [t for t in R.triggers(prog, R.LEVEL, tags) if t.startswith("touch:")]
    # the level has its start already, a thing has none yet
    assert "start" not in R.triggers(prog, R.LEVEL, tags) and "start" in trig


def test_a_things_looks_are_never_the_levels_and_a_missing_proc_is_no_tile():
    prog = _prog()
    assert {"gone", "hide", "show"} <= set(R.actions(prog, "coin"))
    assert not {"gone", "hide", "show"} & set(R.actions(prog, R.LEVEL))
    prog["procs"] = [p for p in prog["procs"] if p["p"]["name"] != "jump"]
    assert "jump" not in R.actions(prog, "moy") and "walk" in R.actions(prog, "moy")


def test_junior_speed_and_jump_slots_pick_from_one_to_ten():
    prog = _prog()
    walk, jump = (R.strips(prog, "moy")[i].acts[0] for i in (0, 1))
    assert R.number_range(prog, walk) == (1, 10) and R.number_range(prog, jump) == (1, 10)
    from runtime import blocks
    assert blocks.block_slots(prog, walk)[0]["pick"] == (1, 10)


# -- the mode on a desk ----------------------------------------------------------------

def _shot(ws, name):
    if not SHOTS:
        return
    import pngwrite
    import pixel_goldens
    cv = ws.glass_canvas
    os.makedirs(SHOTS, exist_ok=True)
    pngwrite.write_png(os.path.join(SHOTS, name + ".png"),
                       pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h), cv.w, cv.h)


def _frames(ws, drv, n=4):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


@pytest.fixture
def junior(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True,
                                    first_variant="dark")
    ws.home.open_desk()
    cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    _frames(ws, drv)
    return ws, drv


def test_the_manifest_opens_junior_on_a_desk(junior):
    ws, drv = junior
    app, d = ws.editor_app, ws.editor_desk
    assert app.junior and d.key == P.JUNIOR and app.tab == "blocks"
    assert ws.wm.windows["menu"].full()
    assert app.playing() and ws.wm.input_holder() == "menu"
    _shot(ws, "rules")


def _j(ws):
    return ws.editor_desk.junior_view()


def _rect(ws, want):
    """The glass rect of the first target the last draw placed for which
    `want(target)` holds."""
    j = _j(ws)
    ox, oy = ws.editor_desk._origin()
    for (x, y, w, h), t in j._targets:
        if want(t):
            return (ox + x, oy + y, w, h)
    raise AssertionError("no such target: %r" % ([t for _r, t in j._targets],))


def _tap(ws, drv, want, hold=False):
    x, y, w, h = _rect(ws, want)
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    if hold:
        from runtime import junior
        j = _j(ws)
        j._press = (j._press[0], j._press[1], j._press[2] - junior.HOLD_MS - 1)
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    _frames(ws, drv, 2)


def _acts(ws, page, i):
    prog = ws.block_ui.blocks_ed.program
    return [R.action_of(prog, a) for a in R.strips(prog, page)[i].acts]


def test_a_handheld_opens_the_junior_cart_in_the_full_editor(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
    ws.open_in_editor(cart)
    assert not ws.editor_app.junior and not ws.editor_app.junior_for()


def test_a_strips_plus_picks_an_action_saved_and_the_level_restarted(junior):
    ws, drv = junior
    j = _j(ws)
    _tap(ws, drv, lambda t: t[0] == "add" and t[1] == 0)
    assert j.pick == {"kind": "add", "strip": 0, "tile": -1}
    offered = [t[1] for _r, t in j._targets if t[0] == "pick"]
    assert offered == R.actions(ws.block_ui.blocks_ed.program, "moy")
    _shot(ws, "rules-picker")
    _tap(ws, drv, lambda t: t == ("pick", "jump"))
    assert j.pick is None and _acts(ws, "moy", 0) == ["walk", "jump"]
    assert j.restarted and ws.editor_app.playing()
    saved = json.loads(open(ws.cart["path"] + "/blocks.json").read())
    assert [R.action_of(saved, a) for a in R.strips(saved, "moy")[0].acts] == ["walk", "jump"]


def test_a_trigger_slot_offers_triggers_and_its_bin_removes_the_rule(junior):
    ws, drv = junior
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("tile", 1, -1))
    offered = [t[1] for _r, t in j._targets if t[0] == "pick"]
    assert offered == R.triggers(ws.block_ui.blocks_ed.program, "moy", j.tags())
    _tap(ws, drv, lambda t: t == ("bin",))
    prog = ws.block_ui.blocks_ed.program
    assert [s.when for s in R.strips(prog, "moy")] == ["held:lr", "touch:spikes", "touch:flag"]


def test_a_number_tile_opens_the_numbers_and_a_cell_sets_it(junior):
    ws, drv = junior
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("tile", 1, 0))
    assert j.pick["kind"] == "num" and (j.pick["lo"], j.pick["hi"], j.pick["cur"]) == (1, 10, 3)
    assert [t[1] for _r, t in j._targets if t[0] == "num"] == list(range(1, 11))
    _shot(ws, "rules-number")
    _tap(ws, drv, lambda t: t == ("num", 5))
    prog = ws.block_ui.blocks_ed.program
    assert R.number_of(R.strips(prog, "moy")[1].acts[0]) == 5


def test_holding_a_tile_shows_its_word_and_takes_no_tap(junior):
    ws, drv = junior
    j = _j(ws)
    x, y, w, h = _rect(ws, lambda t: t == ("tile", 1, -1))
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    j._press = (j._press[0], j._press[1], j._press[2] - 1000)
    drv.frame(DT)
    assert j.held is not None and j.held[1] == "up pressed"
    drv.touch_up()
    drv.frame(DT)
    assert j.held is None and j.pick is None


def test_undo_lands_on_the_page_it_changed_and_flashes_the_strip(junior):
    ws, drv = junior
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("page", "coin"))
    _tap(ws, drv, lambda t: t == ("tile", 0, 2))
    _tap(ws, drv, lambda t: t == ("bin",))
    assert _acts(ws, "coin", 0) == ["score", "sfx"]
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.page == "coin" and j.flash[:2] == ("coin", 0)
    assert _acts(ws, "coin", 0) == ["score", "sfx", "gone"]
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert _acts(ws, "coin", 0) == ["score", "sfx"]


def test_the_game_takes_the_keys_on_a_tap_and_gives_them_back(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("game",))
    assert ws.wm.input_holder() == "desktop"
    _shot(ws, "rules-game-keys")
    drv.escape()
    _frames(ws, drv, 2)
    assert ws.wm.input_holder() == "menu"
    _tap(ws, drv, lambda t: t == ("game",))
    assert ws.wm.input_holder() == "desktop"
    _tap(ws, drv, lambda t: t == ("page", "coin"))
    assert ws.wm.input_holder() == "menu"


def test_keys_show_the_ring_and_walk_the_readmes_focus_order(junior):
    ws, drv = junior
    j = _j(ws)
    drv.press("down")
    _frames(ws, drv, 2)
    assert j.keys and j.focus == (0, 0)
    rows = j._rows
    assert [t for _r, t in rows[0]][:4] == [("tab", k) for k, _g, _w in __import__(
        "runtime.junior", fromlist=["TABS"]).TABS]
    assert [t for _r, t in rows[2]][0] == ("tile", 0, -1) and rows[-1][-1][1] == ("play",)
    for name in ("down", "down", "down", "right"):
        drv.press(name)
        _frames(ws, drv, 2)
    assert j.focus == (3, 1)
    _shot(ws, "rules-keys")
    drv.press("a")
    _frames(ws, drv, 2)
    assert j.pick["kind"] == "num"
    drv.press("b")
    _frames(ws, drv, 2)
    assert j.pick is None
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    assert not j.keys


def test_words_peek_and_grow_and_back_to_junior(junior):
    from runtime import moy_carts
    ws, drv = junior
    app, j = ws.editor_app, _j(ws)
    app.open_zone_tab("words")
    _tap(ws, drv, lambda t: t == ("page", R.LEVEL))
    assert j.words
    _shot(ws, "rules-words")
    app.open_zone_tab("words")
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    j.picked = 1
    app.open_zone_tab("peek")
    _frames(ws, drv)
    assert j.peeking
    _shot(ws, "peek")
    _tap(ws, drv, lambda t: t == ("grow",))
    path = ws.cart["path"]
    assert not app.junior and ws.editor_desk.key == "code" and app.tab == "blocks"
    assert moy_carts.editor_of(path) is None
    assert app.junior_band() == (True, None)
    _frames(ws, drv)
    _shot(ws, "grown-readable")
    # a block Junior has no tile for turns the way back off, and says which
    be = ws.block_ui.blocks_ed
    loop = {"t": "repeat", "p": {"times": 3}, "c": []}
    be._record()
    R.strips(be.program, "coin")[0].where.append(loop)
    be.reflow()
    assert app.junior_band() == (False, loop)
    assert not app.back_to_junior()
    _frames(ws, drv)
    _shot(ws, "grown")
    ws.history.undo()
    assert app.back_to_junior()
    assert app.junior and moy_carts.editor_of(path) == "junior"


def test_a_grey_tile_opens_the_full_editor_there_and_the_band_leads_back(junior):
    ws, drv = junior
    app = ws.editor_app
    be = ws.block_ui.blocks_ed
    loop = {"t": "repeat", "p": {"times": 3}, "c": []}
    be._record()
    R.strips(be.program, "moy")[0].where.insert(0, loop)
    be.reflow()
    _frames(ws, drv)
    _tap(ws, drv, lambda t: t[0] == "grey")
    assert not app.junior and app.tab == "blocks" and be.selected_block() is loop
    assert app.junior_band() == (True, None)
    assert app.back_to_junior() and app.junior


def test_rail_tabs_without_a_junior_page_open_the_full_editors_tab(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("tab", "paint"))
    assert not ws.editor_app.junior and ws.editor_app.tab == "paint"
    assert ws.editor_app.back_to_junior() and ws.editor_app.junior


def test_play_runs_the_game_full_screen_in_a_window_of_its_own(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("play",))
    win = ws.wm.windows["desktop"]
    assert win.own and win.full() and ws.wm.input_holder() == "desktop"


# -- the Map page and the levels ---------------------------------------------------

def _cell(ws, cx, cy):
    """The glass point at the middle of the open level's cell (cx, cy)."""
    m = _j(ws).mapview()
    x, y, _cols, _rows, cell = m._geo
    ox, oy = ws.editor_desk._origin()
    return (ox + x + (cx - m.cam[0]) * cell + cell // 2,
            oy + y + (cy - m.cam[1]) * cell + cell // 2)


def _stamp(ws, drv, key, cx, cy):
    _tap(ws, drv, lambda t: t == ("stamp", key))
    _j(ws).mapview().show(cx, cy)
    _frames(ws, drv, 1)
    drv.touch(*_cell(ws, cx, cy))
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    _frames(ws, drv, 2)


def _actors(ws, tag):
    return [(a.x, a.y) for a in ws.ns["actors"](tag)]


def _scene_file(ws, n):
    return json.loads(open(ws.cart["path"] + "/scenes/level%d.moyscene" % n).read())


@pytest.fixture
def jmap(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("tab", "map"))
    assert ws.editor_app.junior and _j(ws).tab == "map"
    return ws, drv


def test_the_map_page_shows_the_levels_a_new_page_and_the_stamps(jmap):
    ws, drv = jmap
    j = _j(ws)
    assert [t[1] for _r, t in j._targets if t[0] == "level"] == [0, 1, 2, -1]
    assert [t[1] for _r, t in j._targets if t[0] == "stamp"] == [
        "ground", "grass", "coin", "spikes", "flag", "moy", "erase"]
    x, y, cols, rows, cell = j.mapview()._geo
    assert 24 <= cell <= 28 and cols == 20 and rows < 15      # the rest a drag away
    s = j.u
    w = [r for r, t in j._targets if t == ("stamp", "coin")][0][2]
    assert w == 72 * s


def test_a_levels_page_plays_that_level_in_the_frame(jmap):
    ws, drv = jmap
    _tap(ws, drv, lambda t: t == ("level", 1))
    _frames(ws, drv, 3)
    j = _j(ws)
    assert j.level == 1 and ws.editor_app.playing() and ws.ns["level"] == 1
    assert _actors(ws, "moy") == [(168, 96)] and j.restarted
    assert ws.ns["scene"]() == ws.ns["scene"]("level2")
    _shot(ws, "map")
    # the level is that run's alone: a start Junior did not make is level 1's
    assert ws.run.player.config_over is None
    assert ws.start()
    _frames(ws, drv, 2)
    assert ws.ns["level"] == 0 and ws.run.project.config.get("level") is None


def test_an_edit_restarts_the_level_played_not_the_cart(jmap):
    ws, drv = jmap
    _tap(ws, drv, lambda t: t == ("level", 2))
    _frames(ws, drv, 3)
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("tile", 1, 0))
    _tap(ws, drv, lambda t: t == ("num", 5))
    _frames(ws, drv, 3)
    assert ws.ns["level"] == 2 and _actors(ws, "moy") == [(328, 96)]


def test_the_game_moving_on_moves_junior_to_its_level(jmap):
    ws, drv = jmap
    ws.ns["next_level"]()
    _frames(ws, drv, 2)
    assert _j(ws).level == 1


def test_a_coin_stamp_places_an_actor_in_the_levels_scene_and_plays_it(jmap):
    ws, drv = jmap
    _tap(ws, drv, lambda t: t == ("level", 1))
    _stamp(ws, drv, "coin", 2, 3)
    want = (160 + 2 * 8, 24)
    was = json.loads((CART / "scenes" / "level2.moyscene").read_text())
    assert want not in [(a["x"], a["y"]) for a in was]
    assert ("coin", want) in [(a["tag"], (a["x"], a["y"])) for a in _scene_file(ws, 2)]
    _frames(ws, drv, 3)
    assert want in _actors(ws, "coin") and ws.ns["level"] == 1


def test_terrain_stamps_write_solid_tiles_and_the_eraser_takes_them(jmap):
    ws, drv = jmap
    tm = ws.run.project.tilemap
    _stamp(ws, drv, "ground", 5, 6)
    assert tm.mget(5, 6) == 18 and ws.run.project.flags[18] & 1
    head = open(ws.cart["path"] + "/map.moymap").read().split("\n")
    assert head[7][10:12] == "13"                   # tile 18, stored + 1
    _stamp(ws, drv, "erase", 5, 6)
    assert tm.mget(5, 6) == -1


def test_the_moy_stamp_moves_the_levels_start(jmap):
    ws, drv = jmap
    _stamp(ws, drv, "moy", 4, 9)
    moys = [a for a in _scene_file(ws, 1) if a["tag"] == "moy"]
    assert [(a["x"], a["y"]) for a in moys] == [(32, 72)]
    _frames(ws, drv, 3)
    assert ws.ns["px"] == 32


def test_a_drag_on_the_page_pans_it_and_stamps_nothing(jmap):
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    tm = ws.run.project.tilemap
    cells = bytes(tm.cells)
    x, y = _cell(ws, 5, 5)
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_drag(x, y - 4 * m._geo[4])
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert m.cam[1] > 0 and bytes(tm.cells) == cells and not j._done


def test_undo_from_another_tab_lands_on_the_map_and_flashes_the_stamp(jmap):
    ws, drv = jmap
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("level", 1))
    _stamp(ws, drv, "coin", 2, 3)
    _tap(ws, drv, lambda t: t == ("level", 0))
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "map" and j.level == 1
    assert j.mapview().flash[:3] == (1, 2, 3)
    assert (176, 24) not in [(a["x"], a["y"]) for a in j.mapview().scene(1).rows]
    _frames(ws, drv, 2)
    _shot(ws, "map-undo")
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert (176, 24) in [(a["x"], a["y"]) for a in j.mapview().scene(1).rows]


def test_undo_walks_rules_and_map_steps_in_the_order_they_were_made(jmap):
    ws, drv = jmap
    j = _j(ws)
    _stamp(ws, drv, "coin", 2, 4)
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("tile", 1, 0))
    _tap(ws, drv, lambda t: t == ("num", 5))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "rules"
    assert R.number_of(R.strips(ws.block_ui.blocks_ed.program, "moy")[1].acts[0]) == 3
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "map" and j.mapview().flash[:3] == (0, 2, 4)


def test_a_new_level_comes_with_ground_a_start_and_a_flag_and_plays(jmap):
    ws, drv = jmap
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("level", -1))
    _frames(ws, drv, 3)
    tm = ws.run.project.tilemap
    assert j.level == 3 and j.mapview().count() == 4 and tm.w == 80
    assert all(tm.mget(60 + cx, 13) >= 0 for cx in range(20))
    assert ws.ns["level"] == 3 and _actors(ws, "moy") == [(488, 96)]
    assert [t[1] for _r, t in j._targets if t[0] == "level"][-1] == -1
    ws.editor_app.save_current()
    man = json.loads(open(ws.cart["path"] + "/manifest.json").read())
    assert man["moybyte"]["assets"]["scenes"][-1] == "level4"
    assert sorted(a["tag"] for a in _scene_file(ws, 4)) == ["flag", "moy"]
    # its flag is the last level's: touching it wins
    ws.ns["next_level"]()
    assert ws.ns["won"] == 1 and ws.ns["level"] == 3


def test_the_flag_on_the_level_before_a_new_one_goes_on_to_it(jmap):
    ws, drv = jmap
    _tap(ws, drv, lambda t: t == ("level", -1))
    _tap(ws, drv, lambda t: t == ("level", 2))
    _frames(ws, drv, 3)
    assert ws.ns["level"] == 2
    ws.ns["next_level"]()
    assert ws.ns["won"] == 0 and ws.ns["level"] == 3
    assert _actors(ws, "moy") == [(488, 96)]
