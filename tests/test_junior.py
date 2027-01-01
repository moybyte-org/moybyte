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

from ws_helpers import settle_badges, things      # noqa: E402
from runtime import moy_journal, host_app                    # noqa: E402
from runtime import junior_rules as R           # noqa: E402
from runtime import junior_kinds as K           # noqa: E402
from runtime import junior_hints as Hn          # noqa: E402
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
    assert pages[:4] == ["moy", "coin", "flag", "critter"] and pages[-1] == R.LEVEL
    moy = R.strips(prog, "moy")
    assert [(s.when, [R.action_of(prog, a) for a in s.acts]) for s in moy] == [
        ("held:lr", ["walk"]), ("always", ["fall"])]
    assert [R.number_of(s.acts[0]) for s in moy] == [2, 5]
    assert moy[1].kind == R.ALWAYS
    # the bump rules are on the bumped thing's page (§2.2); what each level
    # lacks is missing from its thing's page (§3)
    for tag, rules in (("coin", [("bump:moy", ["plus:score", "gone"])]), ("flag", []),
                       ("spikes", []), ("cloud", []),
                       ("critter", [("bump:moy", ["again"]), ("always", ["move:right"])])):
        assert [(s.when, [R.action_of(prog, a) for a in s.acts])
                for s in R.strips(prog, tag)] == rules, tag
    level = R.strips(prog, R.LEVEL)
    assert [(s.kind, s.when, [R.action_of(prog, a) for a in s.acts]) for s in level] == [
        (R.START, "start", ["music"])]
    assert R.unreadable(prog) is None


def test_the_bare_body_call_is_kept_and_not_shown():
    prog = _prog()
    upd = [s for s in prog["objects"][0]["scripts"] if s["t"] == "on_update"][0]
    assert R.is_body(upd["c"][-1]) and upd["c"][-1]["p"]["name"] == "body"
    assert all(s.stmt is not upd["c"][-1] for s in R.strips(prog, "moy"))
    # a new rule goes before always and the body: the frame's input, then
    # the pull, then the body's move
    R.add_rule(prog, "moy", "press:a")
    assert R.is_body(upd["c"][-1]) and upd["c"][-2]["t"] == "always"
    assert upd["c"][-3]["p"]["cond"]["t"] == "btnp"
    # the level's hidden doors are its body too
    assert R.strips(prog, R.LEVEL)[0].when == "start" and len(R.strips(prog, R.LEVEL)) == 1


def test_always_and_level_starts_stand_on_as_many_rows_as_a_child_makes():
    """A trigger is not one a page (owner, 2026-12-01: "why can't i have
    multiple stuff on always?"): a second always strip, a second "level
    starts", each with as many actions as it lays out, compiled to real
    code that runs them all."""
    from runtime import blocks
    prog = _prog()
    tags = R.tags_of(prog, _scene())
    for key in ("moy", "coin", R.LEVEL):
        assert {"always", "start"} <= set(R.triggers(prog, key, tags)), key
    hide = R.make_action(prog, "hide")
    i = R.add_rule(prog, "coin", "always", [hide])
    j = R.add_rule(prog, "coin", "always", [R.make_action(prog, "move:left")])
    R.add_action(prog, "coin", j, "show")
    R.add_action(prog, "coin", j, "plus:score")
    ss = R.strips(prog, "coin")
    assert [(s.kind, s.when) for s in ss] == [
        (R.RULE, "bump:moy"), (R.ALWAYS, "always"), (R.ALWAYS, "always")]
    assert (i, j) == (1, 2)
    assert [R.action_of(prog, a) for a in ss[2].acts] == ["move:left", "show", "plus:score"]
    # two "level starts" on the level's page, each its own on_start
    k = R.add_rule(prog, R.LEVEL, "start")
    R.add_action(prog, R.LEVEL, k, "plus:score")
    R.add_action(prog, R.LEVEL, k, "plus:score")
    starts = [s for s in R.strips(prog, R.LEVEL) if s.kind == R.START]
    assert len(starts) == 2 and [R.action_of(prog, a) for a in starts[1].acts] == [
        "plus:score", "plus:score"]
    # and Moy may have two always strips too, both before its body
    R.add_rule(prog, "moy", "always", [R.make_action(prog, "walk")])
    upd = [s for s in prog["objects"][0]["scripts"] if s["t"] == "on_update"][0]["c"]
    assert [b["t"] for b in upd[-3:]] == ["always", "always", "call"]
    src = blocks.compile_blocks(prog)
    coin = src[src.index('def update_coin(coin):'):]
    coin = coin[:coin.index("\n\n")]
    assert coin.count("coin.hidden = True") == 1 and coin.count("_move(coin, \"left\", 1)") == 1
    assert coin.count("score += 1") == 2
    init = src[src.index("def _init():"):]
    assert init[:init.index("\n\n")].count("score += 1") == 2
    # an always strip turned into a rule keeps its actions, and back
    i = R.set_trigger(prog, "coin", 1, "press:a")
    assert R.strips(prog, "coin")[i].when == "press:a"
    i = R.set_trigger(prog, "coin", i, "always")
    assert R.strips(prog, "coin")[i].kind == R.ALWAYS
    R.remove_rule(prog, "coin", i)
    assert [s.when for s in R.strips(prog, "coin")] == ["bump:moy", "always"]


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
    R.set_trigger(prog, "coin", 0, "press:a")
    R.set_trigger(prog, "coin", 0, "bump:moy")
    assert json.dumps(prog) == want


def test_the_starters_strips_are_real_code():
    """§7: "always → fall 5" is the line `fall(5)` in Moy's script, before its
    body, and a bump is one `if` in the bumped thing's script."""
    from runtime import blocks
    src = blocks.compile_blocks(_prog())
    moy = src[src.index('def update_moy(moy):'):]
    assert moy.index("fall(5)") < moy.index("body()")
    coin = src[src.index('def update_coin(coin):'):].split("\n")[1:]
    assert [ln.strip() for ln in coin if "global" not in ln][0] == 'if _bump(coin, "moy"):'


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
    assert all(R.action_info(a) for a in acts) and not set(acts) & set(trig)
    assert all(R.action_info(t) is None for t in trig)
    # a thing is bumped by the others, never itself; the level by nothing
    assert "bump:coin" in trig and "bump:moy" not in trig
    assert "bump:moy" in R.triggers(prog, "coin", tags)
    assert not [t for t in R.triggers(prog, R.LEVEL, tags) if t.startswith("bump:")]
    # "level starts" and "always" on every page, however many it has
    assert "start" in R.triggers(prog, R.LEVEL, tags) and "start" in trig


def test_a_things_looks_are_never_the_levels_and_a_missing_proc_is_no_tile():
    prog = _prog()
    assert {"gone", "hide", "show"} <= set(R.actions(prog, "coin"))
    assert not {"gone", "hide", "show"} & set(R.actions(prog, R.LEVEL))
    prog["procs"] = [p for p in prog["procs"] if p["p"]["name"] != "jump"]
    assert "jump" not in R.actions(prog, "moy") and "walk" in R.actions(prog, "moy")
    # walk, jump and fall are the hero's; move is a thing's
    assert "walk" not in R.actions(prog, "coin", "moy")
    assert "move:right" in R.actions(prog, "coin", "moy")
    assert "move:right" not in R.actions(prog, "moy", "moy")
    # a sound is the starter's sound(n), which tells the doors one played
    assert R.make_action(prog, "sfx") == {"t": "call", "p": {"name": "sound", "args": [0]}}


def _ways(prog, page="moy"):
    return [(s.when, [(R.action_of(prog, a), a["p"]["args"][1]) for a in s.acts
                      if R.action_of(prog, a) in R.AIMED]) for s in R.strips(prog, page)]


def test_walk_and_jump_go_their_rules_way():
    """A walk or a jump carries its trigger's way, written when it is
    picked and again when the trigger changes; a trigger with no way
    keeps the one it had."""
    from runtime import blocks
    prog = _prog()
    assert _ways(prog)[0] == ("held:lr", [("walk", "left or right")])
    assert [R.way_of(w) for w in ("held:lr", "held:up", "press:down", "press:a", "press:b",
                                  "bump:coin", "always", "start")] == [
        "left or right", "up", "down", "a", "b", None, None, None]
    i = R.add_rule(prog, "moy", "held:up", [R.make_action(prog, "walk")])
    R.add_action(prog, "moy", i, "jump")
    assert _ways(prog)[i] == ("held:up", [("walk", "up"), ("jump", "up")])
    i = R.set_trigger(prog, "moy", i, "held:down")
    assert _ways(prog)[i] == ("held:down", [("walk", "down"), ("jump", "down")])
    R.set_action(prog, "moy", i, 0, "jump")
    assert _ways(prog)[i] == ("held:down", [("jump", "down"), ("jump", "down")])
    i = R.set_trigger(prog, "moy", i, "press:b")
    assert _ways(prog)[i] == ("press:b", [("jump", "b"), ("jump", "b")])
    i = R.set_trigger(prog, "moy", i, "bump:coin")
    assert _ways(prog)[i] == ("bump:coin", [("jump", "b"), ("jump", "b")])
    src = blocks.compile_blocks(prog)
    assert 'walk(2, "left or right")' in src and 'walk(2, "up")' not in src
    assert src.count('jump(3, "b")') == 2


def test_walk_needs_a_direction_key_and_jump_any_key():
    prog = _prog()
    for when in ("held:lr", "held:left", "held:right", "held:up", "held:down", "press:up",
                 "press:down"):
        assert {"walk", "jump"} <= set(R.actions(prog, "moy", "moy", when)), when
    for when in ("press:a", "press:b"):
        got = R.actions(prog, "moy", "moy", when)
        assert "jump" in got and "walk" not in got, when
    for when in ("bump:coin", "always", "start"):
        assert not {"walk", "jump"} & set(R.actions(prog, "moy", "moy", when)), when
    assert "fall" in R.actions(prog, "moy", "moy", "always")
    # a call whose way is not a word is no walk Junior shows
    walk = R.make_action(prog, "walk", "held:up")
    assert walk == {"t": "call", "p": {"name": "walk", "args": [2, "up"]}}
    walk["p"]["args"][1] = 0
    assert R.action_of(prog, walk) is None


def test_the_picker_offers_under_a_no_walk(junior):
    ws, drv = junior
    j = _j(ws)
    _jump(ws, drv)
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    _tap(ws, drv, lambda t: t[0] == "add" and t[1] == 1)
    offered = [t[1] for _r, t in j._targets if t[0] == "pick"]
    assert "jump" in offered and "walk" not in offered and "fall" in offered


def test_junior_speed_and_jump_slots_pick_from_one_to_ten():
    prog = _prog()
    walk = R.strips(prog, "moy")[0].acts[0]
    jump = R.make_action(prog, "jump")
    assert R.number_range(prog, walk) == (1, 10) and R.number_range(prog, jump) == (1, 10)
    assert R.number_range(prog, R.make_action(prog, "move:up")) == (1, 10)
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
                                    first_variant=os.environ.get("JUNIOR_VARIANT", "dark"))
    ws.home.open_desk()
    cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    _frames(ws, drv)
    assert ws.editor_desk.junior_view().level == 1 == ws.ns["level"]   # a fresh copy: Level 2
    ws.editor_desk.junior_view().play_level(0)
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


def _tap(ws, drv, want, hold=False, same=False):
    """A tap on the first target `want` takes: its press and release on
    their own frames, or with `same` in one frame, as a slow browser frame
    delivers a quick tap (`web_input.frame_cut`)."""
    x, y, w, h = _rect(ws, want)
    drv.touch(x + w // 2, y + h // 2)
    if not same:
        drv.frame(DT)
    if hold:
        from runtime import junior
        j = _j(ws)
        j._press = (j._press[0], j._press[1], j._press[2] - junior.HOLD_MS - 1)
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    _frames(ws, drv, 2)


def _jump(ws, drv):
    """Level 2's fix made (docs/junior_learning_2026-12.md §3.4): "A pressed
    -> jump 3" on Moy's page, its second strip, before always."""
    j = _j(ws)
    j.edit(R.add_rule, "moy", "press:a", [R.make_action(j.program(), "jump")])
    _frames(ws, drv, 2)
    assert [s.when for s in j.strips()] == ["held:lr", "press:a", "always"]


def _acts(ws, page, i):
    prog = ws.block_ui.blocks_ed.program
    return [R.action_of(prog, a) for a in R.strips(prog, page)[i].acts]


def test_a_strips_plus_picks_an_action_saved_and_the_level_restarted(junior):
    ws, drv = junior
    j = _j(ws)
    _tap(ws, drv, lambda t: t[0] == "add" and t[1] == 0)
    assert j.pick == {"kind": "add", "strip": 0, "tile": -1}
    offered = [t[1] for _r, t in j._targets if t[0] == "pick"]
    assert offered == R.actions(ws.block_ui.blocks_ed.program, "moy", "moy")
    assert "jump" in offered and "move:right" not in offered      # the hero's own
    _shot(ws, "rules-picker")
    _tap(ws, drv, lambda t: t == ("pick", "jump"))
    assert j.pick is None and _acts(ws, "moy", 0) == ["walk", "jump"]
    assert j.restarted and ws.editor_app.playing()
    saved = json.loads(open(ws.cart["path"] + "/blocks.json").read())
    assert [R.action_of(saved, a) for a in R.strips(saved, "moy")[0].acts] == ["walk", "jump"]


def test_a_tap_whose_press_and_release_share_a_frame_is_a_tap(junior):
    """The router walks no layer on the frames after it while the game
    plays, so the release is taken with the press (#353)."""
    ws, drv = junior
    j = _j(ws)
    assert ws.wm.top_is_player()
    _tap(ws, drv, lambda t: t[0] == "add" and t[1] == 0, same=True)
    assert j.pick == {"kind": "add", "strip": 0, "tile": -1} and j._press is None
    _tap(ws, drv, lambda t: t == ("pick", "jump"), same=True)
    assert j.pick is None and _acts(ws, "moy", 0) == ["walk", "jump"]


def test_wait_and_again_make_a_strip_a_timeline_each_thing_in_its_place(junior):
    """Junior's wait and again (§5): the actions before the wait run as the
    trigger fires, the wait pauses that strip alone, "again" at its end
    starts it over; a waiting strip ignores its trigger; each thing keeps its
    own place. "again" stays the strip's last tile."""
    ws, drv = junior
    j = _j(ws)
    prog = j.program()
    assert "wait" in R.actions(prog, "coin") and "repeat" in R.actions(prog, R.LEVEL)
    j.edit(R.add_rule, R.LEVEL, "always", [R.make_action(prog, "plus:score")])
    i = len(R.strips(j.program(), R.LEVEL)) - 1
    j.edit(R.add_action, R.LEVEL, i, "wait")
    j.edit(R.add_action, R.LEVEL, i, "repeat")
    j.edit(R.add_action, R.LEVEL, i, "sfx")          # goes before "again"
    assert _acts(ws, R.LEVEL, i) == ["plus:score", "wait", "sfx", "repeat"]
    clock = [0]
    _frames(ws, drv, 2)
    ws.ns["time"] = lambda: clock[0]
    ws.ns["_TLS"].clear()                              # the level page's place
    ws.ns["score"] = 0
    _frames(ws, drv, 5)
    assert ws.ns["score"] == 1                         # once, then the wait
    clock[0] = 999                                     # 2 half-seconds less a tick
    _frames(ws, drv, 3)
    assert ws.ns["score"] == 1
    clock[0] = 2000
    _frames(ws, drv, 3)
    assert ws.ns["score"] == 2                         # again: the strip from its start
    # a thing's timeline keeps its place on that thing
    j.edit(R.add_rule, "coin", "always", [R.make_action(j.program(), "wait")])
    from runtime import blocks as B
    assert "_tl(coin, 1, True)" in B.compile_blocks(j.program())
    j.tap(("tab", "rules"))
    j.tap(("page", R.LEVEL))
    _frames(ws, drv, 2)
    _shot(ws, "timeline")


def test_bumps_the_ground_and_back_to_start_on_a_things_page(junior):
    """"Bumps the ground" fires once as a thing starts touching Ground, and
    "back to start" puts it where its level's scene placed it (§5): a coin
    that falls to the ground goes back up, again and again."""
    ws, drv = junior
    j = _j(ws)
    prog = j.program()
    assert "ground" in R.triggers(prog, "coin", ("moy", "coin"))
    assert "ground" not in R.triggers(prog, R.LEVEL, ("moy", "coin"))
    assert "home" in R.actions(prog, "coin", "moy") and "home" not in R.actions(prog, "moy", "moy")
    j.play_level(3)
    j.edit(R.add_rule, "coin", "always", [R.make_action(prog, "move:down")])
    j.edit(R.add_rule, "coin", "ground", [R.make_action(j.program(), "home")])
    assert [s.when for s in R.strips(j.program(), "coin")][-2:] == ["ground", "always"]
    _frames(ws, drv, 2)
    c = things(ws, "coin")[0]
    row = [r for r in ws.ns["scene"]() if r.tag == "coin"][0]
    ys = []
    for _ in range(240):
        drv.frame(DT)
        ys.append(c.y)
    assert c.home == (row.x, row.y) and c.x == row.x
    backs = [k for k in range(1, len(ys)) if ys[k] < ys[k - 1] - 8]
    assert max(ys) >= row.y + 16 and len(backs) >= 2     # fell, and came back
    j.tap(("page", "coin"))
    _frames(ws, drv, 2)
    _shot(ws, "ground-home")


def test_the_dice_is_a_trigger_that_fires_by_chance(junior):
    """The dice (§9, phase 5): "sometimes", a trigger on every page that
    fires on a frame by chance, about once in 90."""
    ws, drv = junior
    j = _j(ws)
    prog = j.program()
    assert all("dice" in R.triggers(prog, k, ("moy", "coin")) for k in (R.LEVEL, "moy", "coin"))
    j.edit(R.add_rule, R.LEVEL, "dice", [R.make_action(prog, "plus:score")])
    assert R.strips(j.program(), R.LEVEL)[-1].when == "dice"
    _frames(ws, drv, 2)
    ws.ns["score"] = 0
    ws.ns["rnd"] = lambda n=1.0: n                       # never under 1
    _frames(ws, drv, 5)
    assert ws.ns["score"] == 0
    ws.ns["rnd"] = lambda n=1.0: 0                       # every frame
    _frames(ws, drv, 5)
    assert ws.ns["score"] >= 4
    j.tap(("page", R.LEVEL))
    _frames(ws, drv, 2)
    _shot(ws, "dice")


# -- counters as pictures (docs/junior_learning_2026-12.md §2.4) -----------------------

def test_a_counter_is_a_block_of_the_drawing_laid_out_in_the_corner():
    """The starter's score is its one counter: the coin's picture and the
    number, at the top-left corner, from 0. A new counter goes under it, a
    variable of its own; it starts the game at its number and shows as a
    number or once for each; gone, its variable and its tiles stay."""
    from runtime import blocks as B
    prog = _prog()
    assert [(b["p"]["var"], b["p"]["pic"], b["p"]["show"], b["p"]["start"])
            for b in R.counters(prog)] == [("score", 5, R.NUMBER, 0)]
    assert R.counted(prog) == ["score"]
    var = R.add_counter(prog, 12)
    assert var == "counter" and var in prog["vars"]
    R.set_counter(prog, var, start=3, show=R.EACH)
    assert [(b["p"]["x"], b["p"]["y"]) for b in R.counters(prog)] == [(2, 2), (2, 12)]
    src = B.compile_blocks(prog)
    assert "\ncounter = 3\n" in src and "\nscore = 0\n" in src
    assert '_counter(score, 5, 2, 2, "number")' in src
    assert '_counter(counter, 12, 2, 12, "each")' in src
    # its tiles: + and - on every page, "reaches" a trigger with a number
    assert ["plus:score", "minus:score", "plus:counter", "minus:counter"] == [
        a for a in R.actions(prog, "coin", "moy") if R.counter_var(a)]
    assert {"reach:score", "reach:counter"} <= set(R.triggers(prog, R.LEVEL))
    i = R.add_rule(prog, R.LEVEL, "reach:counter", [R.make_action(prog, "minus:counter")])
    s = R.strips(prog, R.LEVEL)[i]
    assert s.when == "reach:counter" and R.when_number(s.stmt) == 0     # it counts down
    R.set_number(prog, R.LEVEL, i, -1, 1)
    R.set_number(prog, R.LEVEL, i, 0, 2)
    s = R.strips(prog, R.LEVEL)[i]
    assert R.when_number(s.stmt) == 1 and s.acts[0]["p"]["value"] == -2
    assert R.number_of(s.acts[0]) == 2 and R.action_of(prog, s.acts[0]) == "minus:counter"
    j = R.add_rule(prog, R.LEVEL, "reach:score")
    assert R.when_number(R.strips(prog, R.LEVEL)[j].stmt) == 10          # it counts up
    R.remove_counter(prog, var)
    assert [b["p"]["var"] for b in R.counters(prog)] == ["score"]
    assert R.action_of(prog, R.strips(prog, R.LEVEL)[i].acts[0]) == "minus:counter"
    assert R.unreadable(prog) is None
    assert "\ncounter = 0\n" in B.compile_blocks(prog)


def test_counters_draw_as_a_number_or_once_for_each():
    """The counter's drawing: the picture and the shadowed number, as the
    starter's score always drew; or the picture once for each, ten at
    most."""
    from runtime import blocks as B
    ns = {}
    exec(B._HELPER_COUNTER, ns)
    got = []
    ns["spr"] = lambda *a: got.append(("spr",) + a)
    ns["print"] = lambda *a: got.append(("print",) + a)
    ns["col"] = lambda c: c
    ns["_counter"](7, 5, 2, 2, "number")
    assert got == [("spr", 5, 2, 2), ("print", 7, 13, 4, "dark_blue"),
                   ("print", 7, 12, 3, "white")]
    del got[:]
    ns["_counter"](3, 12, 2, 12, "each")
    assert got == [("spr", 12, 2, 12), ("spr", 12, 11, 12), ("spr", 12, 20, 12)]
    del got[:]
    ns["_counter"](40, 12, 2, 12, "each")
    ns["_counter"](-1, 12, 2, 12, "each")
    assert len(got) == 10


def test_counter_reaches_fires_once_as_it_becomes_the_number(junior):
    """"Score reaches 3" fires on the frame the score becomes 3, once for
    the rule even on a page of many things, and again only after the score
    left 3 and came back."""
    ws, drv = junior
    j = _j(ws)
    j.edit(R.add_counter, 12)
    j.edit(R.add_rule, R.LEVEL, "reach:score", [R.make_action(j.program(), "plus:counter")])
    i = len(R.strips(j.program(), R.LEVEL)) - 1
    j.edit(R.set_number, R.LEVEL, i, -1, 3)
    j.edit(R.add_rule, "coin", "reach:score", [R.make_action(j.program(), "minus:counter")])
    j.play_level(3)                                   # coins on it
    _frames(ws, drv, 3)
    assert len(things(ws, "coin")) > 1
    ws.ns["score"] = 0
    ws.ns["counter"] = 0
    _frames(ws, drv, 3)
    assert ws.ns["counter"] == 0
    ws.ns["score"] = 3
    _frames(ws, drv, 4)
    assert ws.ns["counter"] == 1                      # once, on the level's page
    # the coin's page waits for 10 (the score counts up): it fires once,
    # however many coins run it
    ws.ns["score"] = 10
    _frames(ws, drv, 4)
    assert ws.ns["counter"] == 0
    ws.ns["score"] = 3
    _frames(ws, drv, 2)
    assert ws.ns["counter"] == 1


def test_the_level_page_s_counters_row_is_edited_in_place(junior):
    """The counters row (§2.4): the + opens the pictures, a picture is a new
    counter; a counter's tile opens the number it starts at (0 to 10, its
    bin takes it away); its look flips between the number and one each; a
    "reaches" tile opens its number. Each is one undo step."""
    ws, drv = junior
    j = _j(ws)
    j.tap(("tab", "rules"))
    j.tap(("page", R.LEVEL))
    _frames(ws, drv, 2)
    assert _rect(ws, lambda t: t == ("counter", "score"))
    j.tap(("cnew",))
    _frames(ws, drv, 2)
    pics = [t[1] for _r, t in j._targets if t[0] == "cpicked"]
    assert pics and 5 not in pics                     # the coin is the score's already
    j.tap(("cpicked", pics[0]))
    var = R.counters(j.program())[-1]["p"]["var"]
    assert R.counters(j.program())[-1]["p"]["pic"] == pics[0]
    j.tap(("counter", var))
    assert (j.pick["kind"], j.pick["lo"], j.pick["hi"]) == ("cnum", 0, 10)
    _frames(ws, drv, 2)
    j.tap(("num", 3))
    j.tap(("chow", var))
    b = R.counter_of(j.program(), var)
    assert (b["p"]["start"], b["p"]["show"]) == (3, R.EACH)
    j.edit(R.add_rule, R.LEVEL, "reach:" + var, [R.make_action(j.program(), "again")])
    i = len(R.strips(j.program(), R.LEVEL)) - 1
    _frames(ws, drv, 2)
    j.tap(("tile", i, -1))
    assert j.pick["kind"] == "num" and j.pick["cur"] == 0
    _frames(ws, drv, 2)
    tall = _rect(ws, lambda t: t == ("bin",))
    assert tall[3] > 2 * tall[2] - 4, "the whole rule's"
    _shot(ws, "reaches-bin")
    j.tap(("num", 1))
    assert R.when_number(R.strips(j.program(), R.LEVEL)[i].stmt) == 1
    _frames(ws, drv, 2)
    _shot(ws, "counters")
    j.undo()
    assert R.when_number(R.strips(j.program(), R.LEVEL)[i].stmt) == 0
    j.tap(("counter", var))
    j.tap(("bin",))
    assert R.counter_of(j.program(), var) is None
    j.undo()
    assert R.counter_of(j.program(), var) is not None


def _apex(ws, drv):
    """How high "jump 3" takes Moy from where it stands, in pixels."""
    _frames(ws, drv, 20)
    y0 = top = things(ws, "moy")[0].y
    ws.ns["jump"](3, "a")
    for _ in range(150):
        drv.frame(DT)
        top = min(top, things(ws, "moy")[0].y)
    return y0 - top


def test_the_fall_tile_is_gravity_and_a_child_can_change_it(junior):
    """§2.3: "always → fall 5" is the pull; at 2 the jump goes two and a
    half times as high; at 0 nothing pulls, and A is a dash the way Moy
    faces, three cells along."""
    ws, drv = junior
    j = _j(ws)
    _jump(ws, drv)
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    h5 = _apex(ws, drv)
    assert 24 <= h5 <= 30                                # "jump 3": three tiles and a half
    _tap(ws, drv, lambda t: t == ("tile", 2, 0))         # the fall tile's number
    _frames(ws, drv, 1)
    _shot(ws, "rules-fall")
    assert j.pick["kind"] == "num" and (j.pick["lo"], j.pick["hi"]) == (0, 10)
    _tap(ws, drv, lambda t: t == ("num", 2))
    assert R.number_of(R.strips(ws.block_ui.blocks_ed.program, "moy")[2].acts[0]) == 2
    h2 = _apex(ws, drv)
    assert 2.2 * h5 <= h2 <= 2.8 * h5
    _tap(ws, drv, lambda t: t == ("tile", 2, 0))
    _tap(ws, drv, lambda t: t == ("num", 0))
    x, y = things(ws, "moy")[0].x, things(ws, "moy")[0].y
    assert _apex(ws, drv) == 0 and things(ws, "moy")[0].x == x + 24 and things(ws, "moy")[0].y == y
    # no fall rule at all is no pull too: the strip's bin
    _tap(ws, drv, lambda t: t == ("tile", 2, -1))
    _tap(ws, drv, lambda t: t == ("bin",))
    assert [s.when for s in R.strips(ws.block_ui.blocks_ed.program, "moy")] == [
        "held:lr", "press:a"]
    assert _apex(ws, drv) == 0 and things(ws, "moy")[0].x == x + 24      # the edit restarted the level


def test_a_bump_fires_once_a_touch_in_the_running_cart(junior):
    """Spikes that only make a sound, with Moy standing in them: one sound,
    not one a frame."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(4)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("page", "spikes"))
    j.edit(R.add_rule, "spikes", "bump:moy", [R.make_action(j.program(), "sfx")])
    _frames(ws, drv, 4)
    _shot(ws, "rules-bump")
    assert [R.action_of(ws.block_ui.blocks_ed.program, a)
            for a in R.strips(ws.block_ui.blocks_ed.program, "spikes")[0].acts] == ["sfx"]
    heard = []
    ws.ns["sfx"] = lambda n, *a: heard.append(n)
    spike = things(ws, "spikes")[0]
    things(ws, "moy")[0].x, things(ws, "moy")[0].y = spike.x, spike.y
    _frames(ws, drv, 30)
    assert heard.count(0) == 1 and things(ws, "moy")[0].x == spike.x
    assert j.page == "spikes"


def test_a_trigger_slot_offers_triggers_and_its_bin_removes_the_rule(junior):
    ws, drv = junior
    j = _j(ws)
    _jump(ws, drv)
    _tap(ws, drv, lambda t: t == ("tile", 1, -1))
    offered = [t[1] for _r, t in j._targets if t[0] == "pick"]
    assert offered == R.triggers(ws.block_ui.blocks_ed.program, "moy", j.tags())
    _shot(ws, "trigger-bin")
    wide = _rect(ws, lambda t: t == ("bin",))
    assert wide[2] > 2 * wide[3], "the whole rule's bin is two cells"
    # an action's own is one cell, and a + has none: there is nothing to delete
    _tap(ws, drv, lambda t: t == ("off",))
    _tap(ws, drv, lambda t: t == ("add", 1, -1))
    assert j.pick["kind"] == "add" and ("bin",) not in [t for _r, t in j._targets]
    _tap(ws, drv, lambda t: t == ("off",))
    _tap(ws, drv, lambda t: t == ("tile", 1, -1))
    _tap(ws, drv, lambda t: t == ("bin",))
    prog = ws.block_ui.blocks_ed.program
    assert [s.when for s in R.strips(prog, "moy")] == ["held:lr", "always"]


def test_a_number_tile_opens_the_numbers_and_a_cell_sets_it(junior):
    ws, drv = junior
    j = _j(ws)
    _jump(ws, drv)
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
    _jump(ws, drv)
    x, y, w, h = _rect(ws, lambda t: t == ("tile", 1, -1))
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    j._press = (j._press[0], j._press[1], j._press[2] - 1000)
    drv.frame(DT)
    assert j.held is not None and j.held[1] == ("game_a", "pressed")   # the key in use
    drv.touch_up()
    drv.frame(DT)
    assert j.held is None and j.pick is None


def test_undo_lands_on_the_page_it_changed_and_flashes_the_strip(junior):
    ws, drv = junior
    j = _j(ws)
    j.play_level(3)                                     # the coins' level
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("page", "coin"))
    _tap(ws, drv, lambda t: t == ("tile", 0, 1))
    _tap(ws, drv, lambda t: t == ("bin",))
    assert _acts(ws, "coin", 0) == ["plus:score"]
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.page == "coin" and j.flash[:2] == ("coin", 0)
    assert _acts(ws, "coin", 0) == ["plus:score", "gone"]
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert _acts(ws, "coin", 0) == ["plus:score"]


def test_a_push_under_an_open_junior_shows_and_is_edited_on(junior):
    """The game's blocks written from outside: the strips are the pushed ones,
    and the next change goes on from them."""
    ws, drv = junior
    j = _j(ws)
    path = Path(ws.cart["path"]) / "blocks.json"
    prog = json.loads(path.read_text())
    R.add_action(prog, "moy", 0, "plus:score")
    path.write_text(json.dumps(prog))
    art = path.parent / "sprites.moygfx"
    row = art.read_text()
    art.write_text("9" * 8 + row[8:])
    was = j.looks, j.edits
    ws.carts.synced()
    _frames(ws, drv, 4)
    assert not ws.confirm.open and j.looks > was[0] and j.edits > was[1]
    assert list(ws.run.project.sheet.pix[:8]) == [9] * 8
    j = _j(ws)
    want = R.action_of(prog, R.strips(prog, "moy")[0].acts[-1])
    assert _acts(ws, "moy", 0)[-1] == want
    j.edit(R.add_action, "coin", 0, "plus:score")
    _frames(ws, drv, 2)
    ws.home.go_home()
    got = json.loads(path.read_text())
    assert R.action_of(got, R.strips(got, "moy")[0].acts[-1]) == want
    assert len(R.strips(got, "coin")[0].acts) == len(R.strips(prog, "coin")[0].acts) + 1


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
    _tap(ws, drv, lambda t: t == ("page", R.LEVEL))
    assert ws.wm.input_holder() == "menu"


def _walk(ws, drv, *names):
    """The keys pressed one by one; the target the focus rests on."""
    j = _j(ws)
    for name in names:
        drv.press(name)
        _frames(ws, drv, 2)
    r, c = j.focus
    return j._rows[r][c][1]


def test_keys_show_the_ring_and_walk_the_page_as_it_is_drawn(junior):
    """README "Keys and the pad": the rail and the game's column go up and
    down, left and right of the page's rows; a picker keeps the focus, opens
    on what is there and gives it back to its tile."""
    ws, drv = junior
    j = _j(ws)
    _jump(ws, drv)
    assert _walk(ws, drv, "down") == ("tab", "rules") and j.keys, "the first press shows it"
    assert _walk(ws, drv, "down") == ("tab", "paint")
    assert _walk(ws, drv, "up", "up", "left") == ("tab", "rules")
    assert _walk(ws, drv, "right") == ("page", "moy")
    assert _walk(ws, drv, "up") == ("page", "moy"), "no way onto the rail but left"
    assert _walk(ws, drv, "down") == ("tile", 0, -1)
    assert _walk(ws, drv, "down", "right") == ("tile", 1, 0)
    _shot(ws, "rules-keys")
    assert _walk(ws, drv, "a") == ("num", 3) and j.pick["kind"] == "num"
    assert _walk(ws, drv, "left", "left", "left", "left") == ("num", 1), "kept in the picker"
    assert _walk(ws, drv, "b") == ("tile", 1, 0) and j.pick is None
    # past the row's end the game's column, and back
    assert _walk(ws, drv, "right", "right") == ("game",)
    assert _walk(ws, drv, "down", "down") == ("play",)
    assert _walk(ws, drv, "up") == ("game",)
    assert _walk(ws, drv, "left")[0] in ("tile", "add", "page")
    # down the page to its foot, and out by the left
    assert _walk(ws, drv, *["down"] * 6) == ("rule", -1, -1)
    assert _walk(ws, drv, "left")[0] in ("tab", "undo")
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    assert not j.keys


def test_a_tab_opened_by_its_key_puts_the_keys_on_its_page(junior):
    ws, drv = junior
    j = _j(ws)
    assert _walk(ws, drv, "down", "right") == ("page", "moy")
    for name in ("paint", "map"):
        j.step_tab(1)
        _frames(ws, drv, 2)
        assert (j.tab, _walk(ws, drv)) == (name, ("grid",))
    assert _walk(ws, drv, *["left"] * 30) == ("tab", "map"), "past the level's edge, its tab"


LONG = ["walk", "jump", "sfx", "wait", "jump", "sfx", "wait", "jump", "sfx"]


@pytest.fixture
def long_rule(junior):
    """Moy's first rule with nine actions: four past the strip's edge."""
    ws, drv = junior
    j = _j(ws)
    for act in LONG[1:]:
        assert act in R.actions(j.program(), "moy", "moy", "held:lr")
        j.edit(R.add_action, "moy", 0, act)
    _frames(ws, drv, 2)
    assert _acts(ws, "moy", 0) == LONG
    return ws, drv


def _in_strip(ws):
    """The whole of the first strip's stops that show, as drawn."""
    from runtime import junior
    return [t for (_x, _y, w, _h), t in _j(ws)._targets
            if t[0] in ("tile", "add") and t[1] == 0 and w == junior.TILE * _j(ws).u]


def test_the_keys_reach_change_and_delete_every_action_of_a_long_rule(long_rule):
    ws, drv = long_rule
    j = _j(ws)
    assert ("tile", 0, 8) not in _in_strip(ws)
    assert _walk(ws, drv, "down", "right", "down") == ("tile", 0, -1)
    for k in range(len(LONG)):
        assert _walk(ws, drv, "right") == ("tile", 0, k)
        assert ("tile", 0, k) in _in_strip(ws), "in view, whole"
    _shot(ws, "rules-long")
    assert _walk(ws, drv, "left") == ("tile", 0, 7) == j._rows[j.focus[0]][j.focus[1]][1]
    # changed: the last jump's number
    assert _walk(ws, drv, "a")[0] == "num" and j.pick["tile"] == 7
    was = R.number_of(j.strips()[0].acts[7])
    assert _walk(ws, drv, "right", "a") == ("tile", 0, 7)
    assert R.number_of(j.strips()[0].acts[7]) != was
    # deleted, by the picker's bin
    _walk(ws, drv, "a")
    assert _walk(ws, drv, "down", *["right"] * 6) == ("bin",)
    assert _walk(ws, drv, "a") == ("tile", 0, 7)
    assert _acts(ws, "moy", 0) == LONG[:7] + LONG[8:]
    # and one more: the + is where the keys are left, so A again adds the next
    assert _walk(ws, drv, "right", "a")[0] == "pick" and j.pick["kind"] == "add"
    assert _walk(ws, drv, "a") == ("add", 0, -1) and ("add", 0, -1) in _in_strip(ws)
    assert len(_acts(ws, "moy", 0)) == 9
    assert _walk(ws, drv, *["left"] * 9) == ("tile", 0, 0) and ("tile", 0, 0) in _in_strip(ws)


def _swipe(ws, drv, x0, y0, x1, y1):
    ox, oy = ws.editor_desk._origin()
    drv.touch(ox + x0, oy + y0)
    drv.frame(DT)
    for k in range(1, 9):
        drv.touch_drag(ox + x0 + (x1 - x0) * k // 8, oy + y0 + (y1 - y0) * k // 8)
        drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)


def test_a_finger_slides_a_long_rule_and_a_tap_on_its_arrow_does(long_rule):
    ws, drv = long_rule
    j = _j(ws)
    (x, y, w, h), = [r for r, t in j._targets if t == ("tile", 0, 3)]
    _swipe(ws, drv, x + w // 2, y + h // 2, x + w // 2 - 260, y + h // 2 + 8)
    assert j.pick is None, "a swipe opens no picker"
    assert ("tile", 0, 0) not in _in_strip(ws) and ("tile", 0, 6) in _in_strip(ws)
    for _ in range(3):
        if any(t[:1] == ("pan",) and t[2] == 1 for _r, t in j._targets):
            _tap(ws, drv, lambda t: t[0] == "pan" and t[2] == 1)
    assert _in_strip(ws)[-1] == ("add", 0, -1)
    _tap(ws, drv, lambda t: t == ("tile", 0, 8))
    assert j.pick["kind"] == "snd" and j.pick["tile"] == 8
    _shot(ws, "rules-long-picker")
    _tap(ws, drv, lambda t: t == ("bin",))
    assert _acts(ws, "moy", 0) == LONG[:-1]
    _tap(ws, drv, lambda t: t[0] == "pan" and t[2] == -1)
    _tap(ws, drv, lambda t: t[0] == "pan" and t[2] == -1)
    assert ("tile", 0, 0) in _in_strip(ws)
    # another strip did not move, and one that fits has no arrows
    assert {t[1] for _r, t in j._targets if t[0] == "pan"} == {("moy", 0)}


def test_more_rules_than_fit_are_reached_by_the_keys_and_by_a_finger(junior):
    ws, drv = junior
    j = _j(ws)
    for key in ("press:a", "press:b", "held:up", "held:down", "press:left", "press:right"):
        j.edit(R.add_rule, "moy", key, [R.make_action(j.program(), "jump")])
    _frames(ws, drv, 2)
    n = len(j.strips())

    def shown():
        return [t[1] for _r, t in j._targets if t[0] == "tile" and t[2] == -1]
    assert n == 8 and shown() == [0, 1, 2, 3, 4]
    assert _walk(ws, drv, "down", "right", "down") == ("tile", 0, -1)
    for i in range(1, n):
        assert _walk(ws, drv, "down") == ("tile", i, -1) and i in shown()
    assert _walk(ws, drv, "down") == ("rule", -1, -1)
    assert _walk(ws, drv, *["up"] * n) == ("tile", 0, -1) and shown()[0] == 0
    (x, y, w, h), = [r for r, t in j._targets if t == ("tile", 3, -1)]
    _swipe(ws, drv, x + w // 2, y + h // 2, x + w // 2, y - 280)
    _shot(ws, "rules-many")
    assert shown() == [3, 4, 5, 6, 7] and j.pick is None


def test_the_rules_follow_a_finger_coast_on_and_stop_under_the_next_press(junior):
    """The list moves by pixels, as every page's does: what is cut at its
    edge is a target as far as it shows, a flick coasts, the press that stops
    it takes no tile, and a picker brings its strip whole into view."""
    ws, drv = junior
    j = _j(ws)
    for key in ("press:a", "press:b", "held:up", "held:down", "press:left", "press:right"):
        j.edit(R.add_rule, "moy", key, [R.make_action(j.program(), "jump")])
    _frames(ws, drv, 2)
    sv = j.strips_view
    ox, oy = ws.editor_desk._origin()
    (x, y, w, h), = [r for r, t in j._targets if t == ("tile", 3, -1)]
    x, y = ox + x + w // 2, oy + y + h // 2
    drv.touch(x, y)
    drv.frame(DT)
    for k in (20, 40, 40, 40, 40):
        drv.touch_drag(x, y - k)
        drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 3)
    assert sv.offset == 40 and not j.list.moving, "let go at rest it stays"
    top, foot = sv.view[1], sv.view[1] + sv.view[3]
    cut = [r for r, t in j._targets if t[0] == "tile" and r[3] < h]
    assert len(cut) >= 2 and all(top <= r[1] and r[1] + r[3] <= foot for r in cut)
    drv.touch(x, y)
    drv.frame(DT)
    for k in range(1, 4):
        drv.touch_drag(x, y - 25 * k)
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    was = sv.offset
    drv.frame(DT)
    assert j.list.moving and sv.offset > was
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert j.pick is None and not j.list.moving
    sv.offset = 40
    j.tap(("tile", 0, 0))
    _frames(ws, drv, 2)
    assert j.pick["strip"] == 0 and sv.offset == 0


@pytest.mark.parametrize("words, way", ((False, range(20, 160, 20)), (True, (30, 60, *range(70, 100), *range(100, 60, -1)))))
def test_a_scroll_draws_the_strips_it_uncovers_and_nothing_else(junior, monkeypatch, words, way):
    """A frame that only scrolls the list is the list's alone
    (`EditorDesk._junior`): the engine moves the last frame's pixels, the
    strips it uncovers are painted, and the glass and the targets are what
    a whole frame there leaves, each word down to its foot."""
    from runtime.junior import Junior
    ws, drv = junior
    j = _j(ws)
    for key in ("press:a", "press:b", "held:up", "held:down", "press:left", "press:right"):
        j.edit(R.add_rule, "moy", key, [R.make_action(j.program(), "jump")])
    drv.touch_up()
    settle_badges(ws)
    j.words = words
    ws.toast_until = j.restarted = 0                # what the edits told goes by the wall clock
    _frames(ws, drv, 90)
    whole, strips = [], []
    draw, paint = Junior.draw, Junior.paint_strip
    monkeypatch.setattr(Junior, "draw", lambda self, *a: whole.append(1) or draw(self, *a))
    monkeypatch.setattr(Junior, "paint_strip", lambda self, cv, i, x, y: strips.append(i) or paint(self, cv, i, x, y))
    ox, oy = ws.editor_desk._origin()
    (x, y, w, h), = [r for r, t in j._targets if t == ("tile", 3, -1)]
    x, y = ox + x + w // 2, oy + y + h // 2
    seen = []

    def step(what):
        del whole[:], strips[:]
        what()
        drv.frame(DT)
        seen.append((len(whole), len(strips)))
        glass, stops = bytes(ws.glass_canvas._buf), list(j._targets)
        ws.editor_desk._surround = None             # a whole frame of the same
        ws.mark_dirty()
        drv.frame(DT)
        assert bytes(ws.glass_canvas._buf) == glass and j._targets == stops
    drv.touch(x, y)
    _frames(ws, drv, 2)
    for up in way:
        step(lambda: drv.touch_drag(x, y - up))
    drv.touch_up()
    assert j.strips_view.offset > 50
    assert not any([n for n, _s in seen[1:]])
    assert max([n for _n, n in seen[1:]]) <= 3, "one uncovered, two under the foot's fade"
    _frames(ws, drv, 90)
    at = j.strips_view.offset
    del whole[:]
    j.list.wheel(1)
    ws.mark_dirty()
    drv.frame(DT)
    while j.list.busy:
        ws.mark_dirty()
        drv.frame(DT)
    ws.mark_dirty()                                 # it rests: the frame after its last step
    drv.frame(DT)
    assert j.strips_view.offset != at and not whole
    ws.mark_dirty()                                 # and one for a reason of its own
    drv.frame(DT)
    assert whole


def test_a_row_of_counters_slides_to_the_one_the_keys_are_on(junior):
    ws, drv = junior
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("page", R.LEVEL))
    for pic in j.counter_pictures()[:4]:
        j.edit(R.add_counter, pic)
    _frames(ws, drv, 2)
    names = [b["p"]["var"] for b in R.counters(j.program())]
    assert len(names) >= 5
    assert _walk(ws, drv, "down", "right", "down") == ("counter", names[0])
    for name in names:
        assert _walk(ws, drv) == ("counter", name)
        assert any(t == ("counter", name) for _r, t in j._targets)
        assert _walk(ws, drv, "right") == ("chow", name)
        _walk(ws, drv, "right")
    assert _walk(ws, drv) == ("cnew",) and any(t == ("cnew",) for _r, t in j._targets)
    _shot(ws, "counters-long")


def test_words_and_grow_to_the_rule_last_touched_and_back_to_junior(junior):
    from runtime import moy_carts
    ws, drv = junior
    app, j = ws.editor_app, _j(ws)
    _jump(ws, drv)
    app.open_zone_tab("words")
    _tap(ws, drv, lambda t: t == ("page", R.LEVEL))
    assert j.words
    _shot(ws, "rules-words")
    app.open_zone_tab("words")
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    _tap(ws, drv, lambda t: t == ("tile", 1, 0))        # the jump's number
    _tap(ws, drv, lambda t: t == ("off",))
    app.open_zone_tab("grow")
    path = ws.cart["path"]
    assert not app.junior and ws.editor_desk.key == "blocks" and app.tab == "blocks"
    # the full Editor lands on the jump tile's block, inside its rule
    be = ws.block_ui.blocks_ed
    _frames(ws, drv)
    _shot(ws, "grown-rule")
    assert be.selected_block() is R.strips(be.program, "moy")[1].acts[0]
    assert be.selected_block() == {"t": "call", "p": {"name": "jump", "args": [3, "a"]}}
    # the row reads the call's own number, and lands in the middle of the view
    bu = ws.block_ui
    assert bu._blk_row_text(be.selected_block()) == 'jump 3 "a"'
    assert bu._blk_row_text(R.strips(be.program, "moy")[0].acts[0]) == 'walk 2 "left or right"'
    vx, vy, vw, vh = bu._page.rect_of("lines")
    row = bu._cur_at
    assert abs((row[1] + row[3] // 2) - (vy + vh // 2)) <= row[3] // 2
    assert moy_carts.editor_of(path) == "grown"
    assert app.junior_band() == (True, None)
    _frames(ws, drv)
    _shot(ws, "grown-readable")
    # a block Junior has no tile for turns the way back off, and says which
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


def _desk(carts):
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), panel_diagonal_in=7.0,
                                    font_scale=1, windowed=True)
    ws.home.open_desk()
    return ws, host_app.ConsoleDriver(ws)


@pytest.mark.parametrize("way", ("home", "window"))
def test_an_editor_left_holds_nothing_of_the_game_junior_had(junior, way):
    """Left by going home, the desk's Editor holds nothing of the game Junior
    had; left by its window's X, which keeps the workspace, no picture in
    colour and no store of the list's page. The next visit draws as the first."""
    import gc
    import weakref
    ws, drv = junior
    j = ws.editor_desk.junior_view()
    cart = ws.cart

    def leave():
        game = [weakref.ref(x) for x in (ws.run.project, ws.run.project.sheet, ws.run.project.tilemap)]
        pictures, page = weakref.ref(j.pics._sheet), j.list.page
        assert not page.gone()
        ws.home.go_home() if way == "home" else ws.wm.close_window_kind("menu")
        _frames(ws, drv)
        gc.collect()
        assert pictures() is None and page.gone() and page not in ws.editor_desk.pages()
        if way == "home":
            assert [g() for g in game] == [None, None, None]

    def rules():
        """The list as the glass has it, and how far it is scrolled."""
        _frames(ws, drv)
        x, y, w, h = j.list_rect()
        cv = ws.sys_canvas
        px = len(cv._buf) // (cv.w * cv.h)
        return j.strips_view.offset, [bytes(cv._buf[((y + n) * cv.w + x) * px:((y + n) * cv.w + x + w) * px])
                                      for n in range(h)]
    shown = []
    for _ in range(2):
        for tab in ("map", "paint", "rules"):
            j.tab = tab
            _frames(ws, drv)
        shown.append(rules())
        leave()
        ws.open_in_editor(cart)
        _frames(ws, drv)
    assert shown[0] == shown[1] and len(set(shown[0][1])) > 8


def test_an_editor_left_by_going_home_holds_nothing_of_its_game(tmp_path):
    """Every workspace shown and warmed, then home: no part the desk keeps
    holds the project, its sheet or its map."""
    import gc
    import weakref
    ws, drv = _desk(str(tmp_path / "carts"))
    cart = [c for c in ws.carts.all if c.get("title") == "Star Catcher"][0]
    for _ in range(2):
        ws.open_in_editor(cart)
        _frames(ws, drv)
        desk = ws.built_editor_desk
        assert len(desk.keys()) == 6
        for key in desk.keys():
            desk.switch(key)
            _frames(ws, drv)
            for _ in range(40):                 # quiet: the other workspaces warm
                drv.frame(DT)
        pe = ws.paint
        assert pe is not None and ws.paint_layer._made[0] is pe
        game = [weakref.ref(x) for x in (pe, ws.run.project, ws.run.project.sheet, ws.run.project.tilemap)]
        del pe
        ws.home.go_home()
        _frames(ws, drv)
        gc.collect()
        assert [g() for g in game] == [None] * 4


def test_a_grown_cart_keeps_its_way_back_to_junior_after_a_reboot(junior, tmp_path):
    from runtime import moy_carts
    ws, drv = junior
    path = ws.cart["path"]
    ws.editor_app.open_zone_tab("grow")
    assert not ws.editor_app.junior
    ws, drv = _desk(str(tmp_path / "carts"))        # the console rebooted
    other = [c for c in ws.carts.all if c.get("path") != path
             and moy_carts.is_python(c)][0]
    ws.open_in_editor(other)
    _frames(ws, drv)
    app = ws.editor_app
    assert not app.junior and not app.junior_band_shown()
    ws.open_in_editor([c for c in ws.carts.all if c.get("path") == path][0])
    _frames(ws, drv)
    assert not app.junior and ws.editor_desk.key != P.JUNIOR
    assert app.junior_band_shown() and app.junior_band() == (True, None)
    assert ws.editor_desk._band_shown()
    assert app.back_to_junior() and app.junior
    assert moy_carts.editor_of(path) == "junior"
    ws, drv = _desk(str(tmp_path / "carts"))
    ws.open_in_editor([c for c in ws.carts.all if c.get("path") == path][0])
    _frames(ws, drv)
    assert ws.editor_app.junior


def test_grow_from_music_opens_the_full_music_tab_on_the_song(junior):
    ws, drv = junior
    app, j = ws.editor_app, _j(ws)
    _tap(ws, drv, lambda t: t == ("tab", "music"))
    track = j.musicview().track()
    app.open_zone_tab("grow")
    _frames(ws, drv)
    _shot(ws, "grown-music")
    assert not app.junior and app.tab == "music"
    me = ws.music_ui.musicedit
    assert me.view == me.SONG_VIEW and me.track_idx == track
    assert app.back_to_junior() and app.junior


def test_the_song_grown_into_the_music_editor_plays_on_frames_that_draw_nothing(sound):
    """The host and the browser have no feeder task: the song the full Music
    editor plays moves on only as far as its mix is pulled, so every frame
    pulls a frame's worth of it, whether or not the pane drew that frame (a
    frame that skipped it left the song stalling in gaps on the page)."""
    ws, drv = sound
    _tap(ws, drv, lambda t: t == ("tab", "music"))
    ws.editor_app.open_zone_tab("grow")
    _frames(ws, drv)
    ws.music_ui.play_song()
    au = ws.audio_out
    drv.frame(DT)
    was, n = au.rendered, 330
    for _ in range(n):
        drv.frame(DT)                       # no mark_dirty: the frames the page runs
    assert ws.music_ui.music_preview == ("song", 0)
    assert abs(au.rendered - was - n * au.rate * DT) <= 1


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


def test_every_rail_tab_opens_a_junior_page(junior):
    ws, drv = junior
    j = _j(ws)
    for tab, kind in (("paint", "ptool"), ("map", "stamp"), ("music", "chord"),
                      ("rules", "page")):
        _tap(ws, drv, lambda t: t == ("tab", tab))
        assert ws.editor_app.junior and j.tab == tab
        assert any(t[0] == kind for _r, t in j._targets)


def test_play_runs_the_game_full_screen_in_a_window_of_its_own(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("play",))
    win = ws.wm.windows["desktop"]
    assert win.own and win.full() and ws.wm.input_holder() == "desktop"


def test_esc_over_play_goes_straight_back_to_junior(junior):
    """Junior's Play leaves by Esc with no pause card, and says so as it
    opens; the game docks in Junior's frame again, the keys the Editor's."""
    ws, drv = junior
    from runtime import ui_draw
    ui_draw.input_kind("keys")
    _tap(ws, drv, lambda t: t == ("play",))
    assert ws.notice_up[0] == "Esc to go back"
    drv.escape()
    _frames(ws, drv, 2)
    win = ws.wm.windows["desktop"]
    assert not ws.pause.open and not win.own and not win.full()
    assert win.docked and ws.wm.input_holder() == "menu" and ws.editor_app.junior
    _tap(ws, drv, lambda t: t == ("game",))
    drv.escape()                                    # the docked game: the keys back, as before
    _frames(ws, drv, 2)
    assert not ws.pause.open and ws.wm.input_holder() == "menu"


def test_a_keyboards_enter_picks_and_its_esc_goes_back(junior):
    """Enter is a keyboard's `run` and Esc the console's back, on a board as
    here: neither is the A or B a pad sends."""
    ws, drv = junior
    j = _j(ws)

    def enter():
        drv.key_down(13)
        _frames(ws, drv, 1)
        drv.key_up(13)
        _frames(ws, drv, 2)
    enter()                                         # the first press shows the ring
    j._focus_on(("add", 0, -1))
    enter()
    assert j.pick is not None and j.pick["kind"] == "add"
    drv.escape()
    _frames(ws, drv, 2)
    assert j.pick is None and j._rows[j.focus[0]][j.focus[1]][1] == ("add", 0, -1)
    j.tab = "paint"
    _frames(ws, drv, 2)
    j._focus_on(("grid",))
    drv.escape()
    _frames(ws, drv, 2)
    assert j._rows[j.focus[0]][j.focus[1]][1][0] == "ptool"
    drv.escape()
    _frames(ws, drv, 2)
    assert j._on_grid()
    n = len(_steps(ws))
    enter()
    assert len(_steps(ws)) == n + 1 and not j.paintview().drawing, "Enter paints one pixel"


def test_play_says_nothing_under_touch_alone(junior):
    ws, drv = junior
    from runtime import ui_draw
    ui_draw.input_kind("touch")
    _tap(ws, drv, lambda t: t == ("play",))
    assert ws.notice_up is None or ws.notice_up[0] != "Esc to go back"


# -- the game's sound follows the keys -------------------------------------------------

def _heard(ws):
    """Whether the game's session is the one the mix plays."""
    from runtime import audio_session
    na = audio_session.native()
    return na.focused() == ws.run.audio.h


@pytest.fixture
def sound(junior):
    from runtime import audio_session
    if audio_session.native() is None:
        pytest.skip("no host audio (no C compiler)")
    return junior


def test_the_game_is_heard_only_while_it_holds_the_keys(sound):
    ws, drv = sound
    assert ws.wm.input_holder() == "menu" and not _heard(ws)
    x, y, w, h = ws.wm.windows["desktop"].docked
    drv.touch(x + w // 2, y + h // 2)                   # the game itself, tapped
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert ws.wm.input_holder() == "desktop" and _heard(ws)
    for tab in ("paint", "map", "music", "rules"):      # any of the editor's side
        _tap(ws, drv, lambda t: t == ("tab", tab))
        assert ws.wm.input_holder() == "menu" and not _heard(ws)
        _tap(ws, drv, lambda t: t == ("game",))
        assert _heard(ws)
    drv.escape()
    _frames(ws, drv, 2)
    assert not _heard(ws)


def test_an_edit_restarts_the_game_muted(sound):
    ws, drv = sound
    au = ws.run.audio
    _tap(ws, drv, lambda t: t == ("tab", "music"))
    _tap(ws, drv, lambda t: t == ("beat", 0))
    _frames(ws, drv, 4)
    assert ws.run.audio is not au and ws.run.audio.h and not _heard(ws)


def test_hear_plays_alone_and_hands_the_sound_back(sound):
    ws, drv = sound
    from runtime import audio_session
    na = audio_session.native()
    mv = _j(ws).musicview()
    _tap(ws, drv, lambda t: t == ("tab", "music"))
    _tap(ws, drv, lambda t: t == ("hear",))
    assert mv._aud is not None and na.focused() == mv._aud.h and not _heard(ws)
    _tap(ws, drv, lambda t: t == ("hear",))
    assert mv._aud is None and na.focused() == 0
    _tap(ws, drv, lambda t: t == ("chord", 2))           # a touched chord: one chord step channel
    assert na.focused() == mv._aud.h and na.active(mv._aud.h) & 0xF == 0x1
    mv._aud_until = 1
    _frames(ws, drv, 1)
    assert mv._aud is None and na.focused() == 0
    _tap(ws, drv, lambda t: t == ("game",))
    assert _heard(ws)


# -- the Map page and the levels ---------------------------------------------------

def _cell(ws, cx, cy):
    """The glass point at the middle of the open level's cell (cx, cy)."""
    m = _j(ws).mapview()
    x, y, _cols, _rows, cell = m._geo
    ox, oy = ws.editor_desk._origin()
    return (ox + x + (cx - m.cam[0]) * cell + cell // 2,
            oy + y + (cy - m.cam[1]) * cell + cell // 2)


def _pick(ws, drv, key, target="stamp"):
    """Stamp `key` picked from its drawer (the eraser from the tray's end)."""
    if key != K.ERASE:
        kind = _j(ws).kinds().kind_of(key)
        _tap(ws, drv, lambda t: t == ("drawer", kind))
    _tap(ws, drv, lambda t: t == (target, key))


def _stamp(ws, drv, key, cx, cy, same=False):
    _pick(ws, drv, key)
    _j(ws).mapview().show(cx, cy)
    _frames(ws, drv, 1)
    drv.touch(*_cell(ws, cx, cy))
    if not same:
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    _frames(ws, drv, 2)


def _actors(ws, tag):
    return [(a.x, a.y) for a in things(ws, tag)]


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
    assert [t[1] for _r, t in j._targets if t[0] == "level"] == [0, 1, 2, 3]   # of seven
    assert ("eye",) in [t for _r, t in j._targets]
    assert [t[1] for _r, t in j._targets if t[0] == "drawer"] == list(K.DRAWERS)
    # Ground's drawer opens first: the terrain, its + new, the eraser
    assert [t[1] for _r, t in j._targets if t[0] in ("stamp", "new")] == [
        16, 17, 18, K.GROUND, K.ERASE]
    x, y, cols, rows, cell = j.mapview()._geo
    assert 24 <= cell <= 28 and cols == 20 and rows < 15      # the rest a drag away
    w = [r for r, t in j._targets if t == ("stamp", 18)][0][2]
    assert w == 64 * j.u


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
    _jump(ws, drv)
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


def test_a_stamp_whose_press_and_release_share_a_frame_places_its_actor(jmap):
    ws, drv = jmap
    _tap(ws, drv, lambda t: t == ("level", 1), same=True)
    _stamp(ws, drv, "coin", 2, 3, same=True)
    assert ("coin", (160 + 2 * 8, 24)) in [(a["tag"], (a["x"], a["y"]))
                                           for a in _scene_file(ws, 2)]


def test_terrain_stamps_write_solid_tiles_and_the_eraser_takes_them(jmap):
    ws, drv = jmap
    tm = ws.run.project.tilemap
    _stamp(ws, drv, 18, 5, 6)
    assert tm.mget(5, 6) == 18 and ws.run.project.flags[18] & 1
    head = open(ws.cart["path"] + "/map.moymap").read().split("\n")
    assert head[7][10:12] == "13"                   # tile 18, stored + 1
    _stamp(ws, drv, K.ERASE, 5, 6)
    assert tm.mget(5, 6) == -1


def test_the_moy_stamp_moves_the_levels_start(jmap):
    ws, drv = jmap
    _stamp(ws, drv, "moy", 4, 9)
    moys = [a for a in _scene_file(ws, 1) if a["tag"] == "moy"]
    assert [(a["x"], a["y"]) for a in moys] == [(32, 72)]
    _frames(ws, drv, 3)
    assert things(ws, "moy")[0].x == 32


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
    assert m.cam[1] > 0 and bytes(tm.cells) == cells and not _steps(ws)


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
    _jump(ws, drv)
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
    j.play_level(6)                                 # the last level shows the new page
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("level", -1))
    _frames(ws, drv, 3)
    tm = ws.run.project.tilemap
    assert j.level == 7 and j.mapview().count() == 8 and (tm.w, tm.h) == (120, 30)
    assert j.mapview().origin(7) == (20, 15)                # the second row of screens
    assert all(tm.mget(20 + cx, 28) >= 0 for cx in range(20))
    assert ws.ns["level"] == 7 and _actors(ws, "moy") == [(168, 216)]
    ws.editor_app.save_current()
    man = json.loads(open(ws.cart["path"] + "/manifest.json").read())
    assert man["moybyte"]["assets"]["scenes"][-1] == "level8"
    assert sorted(a["tag"] for a in _scene_file(ws, 8)) == ["flag", "moy"]
    # its flag is the last level's: touching it wins
    ws.ns["next_level"]()
    assert ws.ns["won"] == 1 and ws.ns["level"] == 7


def test_wider_moves_the_level_home_and_plays_it_wide_and_undo_takes_it_back(jmap):
    """Wider beside the level's page makes it a screen wider: the first time
    its cells and things move to its home, the new screens with ground
    across their foot; the game plays it wide from there. Undo puts it back
    on its screen as it was."""
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    _tap(ws, drv, lambda t: t == ("level", 1))
    tm = lambda: ws.run.project.tilemap
    slot = [[tm().mget(20 + cx, cy) for cx in range(20)] for cy in range(15)]
    starts = sorted((a["tag"], a["x"], a["y"]) for a in m.scene(1).rows)
    assert m.origin(1) == (20, 0) and m.screens(1) == 1 and m.most() == 3
    assert ("wide", -1) not in [t for _r, t in j._targets]      # narrower: dim
    _tap(ws, drv, lambda t: t == ("wide", 1))
    _frames(ws, drv, 3)
    assert m.screens(1) == 2 and m.origin(1) == m.home(1) == (60, 30) and m.cols(1) == 40
    assert (tm().w, tm().h) == (120, 45)
    assert [[tm().mget(60 + cx, 30 + cy) for cx in range(20)] for cy in range(15)] == slot
    assert all(tm().mget(20 + cx, cy) < 0 for cx in range(20) for cy in range(15))
    assert all(tm().mget(80 + cx, 43) == 16 and tm().mget(80 + cx, 44) == 17 for cx in range(40))
    assert sorted((a["tag"], a["x"], a["y"]) for a in m.scene(1).rows) == [
        (tag, x + 320, y + 240) for tag, x, y in starts]
    assert ws.ns["level"] == 1 and (ws.ns["level_x"], ws.ns["level_y"], ws.ns["level_w"]) == (480, 240, 320)
    assert _actors(ws, "moy") == [(488, 336)]
    assert m._geo[2] == 20                          # the page shows a screen, the rest pans
    _shot(ws, "map-wider")
    ws.editor_app.save_current()
    cfg = json.loads(open(ws.cart["path"] + "/config.json").read())
    assert cfg == {"screens2": 2}
    # Undo: its screen as it was; Redo: wide again
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert m.screens(1) == 1 and m.origin(1) == (20, 0) and j.tab == "map"
    assert [[tm().mget(20 + cx, cy) for cx in range(20)] for cy in range(15)] == slot
    assert sorted((a["tag"], a["x"], a["y"]) for a in m.scene(1).rows) == starts
    assert all(tm().mget(60 + cx, 30 + cy) < 0 for cx in range(60) for cy in range(15))
    assert m.flash[:3] == (1, 19, 12)
    _frames(ws, drv, 3)
    assert (ws.ns["level_x"], ws.ns["level_w"]) == (160, 160)
    ws.editor_app.save_current()
    assert json.loads(open(ws.cart["path"] + "/config.json").read()) == {}
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert m.screens(1) == 2
    # wider to the most, then narrower
    _tap(ws, drv, lambda t: t == ("wide", 1))
    assert m.screens(1) == 3 and ("wide", 1) not in [t for _r, t in j._targets]
    _tap(ws, drv, lambda t: t == ("wide", -1))
    assert m.screens(1) == 2 and m.origin(1) == (60, 30)
    _frames(ws, drv, 3)
    assert ws.ns["level_w"] == 320


def test_a_new_level_and_a_width_are_undo_steps_and_keep_the_steps_before_them(jmap):
    """The map grows for each; a cell put before is still Undo's after both,
    on the cell it was put on, and Redo brings all three back."""
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    tm = lambda: ws.run.project.tilemap
    j.play_level(2)
    first = bytes(tm().cells[:tm().w])
    m.stamp = 17
    j.stamp_at((5, 4))
    j.play_level(6)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("level", -1))
    assert m.count() == 8 and j.level == 7
    _tap(ws, drv, lambda t: t == ("wide", 1))
    assert m.screens(7) == 2 and tm().w == 120
    ws.editor_app.save_current()
    assert os.path.exists(ws.cart["path"] + "/scenes/level8.moyscene")
    j.undo()
    assert m.screens(7) == 1 and m.count() == 8 and m.origin(7) == m.screen(7)
    j.undo()
    assert m.count() == 7 and j.level == 6
    j.undo()
    x, y = m.origin(2)
    assert tm().mget(x + 5, y + 4) < 0 and bytes(tm().cells[:len(first)]) == first
    ws.editor_app.save_current()
    assert not os.path.exists(ws.cart["path"] + "/scenes/level8.moyscene")
    man = json.loads(open(ws.cart["path"] + "/manifest.json").read())
    assert "level8" not in json.dumps(man)
    for _ in range(3):
        j.undo(True)
    assert tm().mget(x + 5, y + 4) == 17 and m.count() == 8 and m.screens(7) == 2 and j.level == 7
    ws.editor_app.save_current()
    assert os.path.exists(ws.cart["path"] + "/scenes/level8.moyscene")


def test_the_last_level_goes_in_its_bin_and_undo_brings_it_back(jmap):
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    assert ("dropl",) not in [t for _r, t in j._targets]    # not the last: no bin
    j.play_level(6)
    _frames(ws, drv, 2)
    rows = m.scene(6).serialize()
    cells = bytes(ws.run.project.tilemap.cells)
    _shot(ws, "level-bin")
    _tap(ws, drv, lambda t: t == ("dropl",))
    assert m.count() == 6 and j.level == 5
    assert m.tiles(6) == set()
    _frames(ws, drv, 3)
    assert ws.ns["level"] == 5 and ws.run.player.cart_error is None
    ws.editor_app.save_current()
    assert not os.path.exists(ws.cart["path"] + "/scenes/level7.moyscene")
    j.undo()
    assert m.count() == 7 and j.level == 6 and m.scene(6).serialize() == rows
    assert bytes(ws.run.project.tilemap.cells) == cells
    _frames(ws, drv, 3)
    assert ws.ns["level"] == 6
    while m.count() > 1:
        j.play_level(m.count() - 1)
        j.tap(("dropl",))
    _frames(ws, drv, 2)
    assert ("dropl",) not in [t for _r, t in j._targets] and m.drop_level() is None


def test_keys_go_from_the_page_right_onto_wider(jmap):
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    drv.press("down")                               # the first press shows the ring
    _frames(ws, drv, 2)
    j.focus = (2, 0)
    m.cursor = (19, 5)
    drv.press("right")
    _frames(ws, drv, 2)
    assert j.focus == (2, 1) and j._rows[2][1][1] == ("wide", 1)
    drv.press("a")
    _frames(ws, drv, 2)
    assert m.screens(0) == 2


def test_each_levels_home_is_where_the_starters_program_plays_it(jmap):
    """JuniorMap.home and the starter's `restart` agree on every level a
    cart can have."""
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    j.play_level(6)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("level", -1))
    assert m.count() == 8
    cfg = ws.run.project.config
    for n in range(8):
        cfg["screens%d" % (n + 1)] = 2
    j.changed()
    _frames(ws, drv, 3)
    for n in range(8):
        ws.ns["level"] = n
        ws.ns["restart"]()
        assert (ws.ns["level_x"], ws.ns["level_y"]) == (m.home(n)[0] * 8, m.home(n)[1] * 8), n
        assert m.origin(n) == m.home(n)
    assert len({m.home(n) for n in range(8)}) == 8 and max(m.home(n)[1] for n in range(8)) + 15 <= 128


def test_the_flag_on_the_level_before_a_new_one_goes_on_to_it(jmap):
    ws, drv = jmap
    _j(ws).play_level(6)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("level", -1))
    _tap(ws, drv, lambda t: t == ("level", 6))
    _frames(ws, drv, 3)
    assert ws.ns["level"] == 6
    ws.ns["next_level"]()
    assert ws.ns["won"] == 0 and ws.ns["level"] == 7
    assert _actors(ws, "moy") == [(168, 216)]


def test_keys_stamp_on_the_page_at_their_cell(jmap):
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    _pick(ws, drv, "coin")
    drv.press("down")                               # the first press shows the ring
    _frames(ws, drv, 2)
    rows = [[t for _r, t in row] for row in j._rows]
    assert rows[1][0][0] == "level" and rows[1][-1] == ("eye",)
    assert rows[2] == [("grid",), ("wide", 1)]      # narrower is dim on a one-screen level
    assert rows[3] == [("drawer", k) for k in K.DRAWERS] and ("stamp", "coin") in rows[4]
    j.focus = (2, 0)
    _frames(ws, drv, 1)
    cx, cy = m.cursor_cell()
    for name in ("right", "right", "up"):
        drv.press(name)
        _frames(ws, drv, 2)
    assert m.cursor == (cx + 2, cy - 1) and j.focus == (2, 0)
    x, y, w, h = m.cursor_rect()
    assert w == h == m._geo[4]
    _shot(ws, "map-keys")
    drv.press("a")
    _frames(ws, drv, 2)
    assert ("coin", ((cx + 2) * 8, (cy - 1) * 8)) in [
        (a["tag"], (a["x"], a["y"])) for a in _scene_file(ws, 1)]
    drv.hold("up", True)                            # held, it runs to the level's top row
    for _ in range(60):
        drv.frame(DT)
    drv.hold("up", False)
    _frames(ws, drv, 2)
    assert m.cursor[1] == 0 and j.focus[0] == 2
    drv.press("up")                                 # and past it: the level pages
    _frames(ws, drv, 2)
    assert j.focus[0] == 1


@pytest.mark.parametrize("least", (False, True))
def test_no_word_stands_under_what_is_drawn_after_it(junior, monkeypatch, least):
    """With Words on, every pixel a word drew is still there at the frame's
    end and clear of the words beside it, on every page, full screen and in
    the window's least size."""
    from runtime.junior import Junior
    ws, drv = junior
    if least:
        win = ws.wm.windows["menu"]
        if win.saved is not None:
            ws.wm.toggle_max(win)
        ws.wm.resize_window(win, 1, 1)
        _frames(ws, drv)
    j = _j(ws)
    j.words = True
    word, draw, drawn, gone, met = Junior._word, Junior.draw, [], [], []

    def pixels(cv, r):
        x, y, w, h = r
        x, y = x + cv._ox, y + cv._oy
        return {(px, py): bytes(cv._buf[(py * cv.w + px) * 2:(py * cv.w + px) * 2 + 2])
                for py in range(max(0, y), min(cv.h, y + h))
                for px in range(max(0, x), min(cv.w, x + w))}

    def worded(self, cv, th, r, text, u, *past, **lead):
        under = (r[0] - 12, r[1] + r[3] + 1, r[2] + 46, 15)
        was = pixels(cv, under)
        word(self, cv, th, r, text, u, *past, **lead)
        now = pixels(cv, under)
        drawn.append((text, under[1] + cv._oy, {k: v for k, v in now.items() if v != was[k]}))

    def framed(self, cv, th, lay, dt):
        del drawn[:]
        draw(self, cv, th, lay, dt)
        for text, _top, ink in drawn:
            if any(bytes(cv._buf[(py * cv.w + px) * 2:(py * cv.w + px) * 2 + 2]) != v for (px, py), v in ink.items()):
                gone.append((self.tab, self.page, text))
        spans = sorted((top, min(ink)[0], max(ink)[0], text) for text, top, ink in drawn if ink)
        met.extend((self.tab, a[3], b[3]) for a, b in zip(spans, spans[1:]) if a[0] == b[0] and b[1] - a[2] < 4)
    monkeypatch.setattr(Junior, "_word", worded)
    monkeypatch.setattr(Junior, "draw", framed)
    seen = 0
    for tab, page in (("rules", "coin"), ("rules", R.LEVEL), ("rules", "moy"), ("paint", None),
                      ("paint", K.PICTURE), ("map", None), ("music", None)):
        j.tab = tab
        if tab == "rules":
            j.page = page
        elif page is not None:
            j.paintview().open(page)
        ws.mark_dirty()
        _frames(ws, drv, 2)
        seen += len([1 for _t, _r, ink in drawn if ink])
    assert seen > 30 and not gone and not met


def test_words_go_under_the_stamps_and_moy_hints_the_stamp(jmap):
    ws, drv = jmap
    j = _j(ws)
    stamp = [r for r, t in j._targets if t == ("stamp", 18)][0]
    ws.editor_app.open_zone_tab("words")
    _frames(ws, drv, 2)
    worded = [r for r, t in j._targets if t == ("stamp", 18)][0]
    assert worded[1] < stamp[1]                     # the tray grew for the words
    _shot(ws, "map-words")


# -- the kinds: the drawers, a move, "show me", the sky ------------------------------

def _drag_to(ws, drv, src, dst):
    """A press on target `src` dragged onto target `dst` and let go there."""
    x, y, w, h = _rect(ws, src)
    x2, y2, w2, h2 = _rect(ws, dst)
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    drv.touch_drag(x + w // 2, y + h // 2 - 30)
    drv.frame(DT)
    drv.touch_drag(x2 + w2 // 2, y2 + h2 // 2)
    drv.frame(DT)
    _shot(ws, "drawer-carry")
    drv.touch_up()
    drv.frame(DT)
    _frames(ws, drv, 2)


def _px(ws, x, y):
    """The glass's pixel at (x, y), as it holds it."""
    cv = ws.glass_canvas
    i = (y * cv.w + x) * 2
    return cv._buf[i] | cv._buf[i + 1] << 8


def _cells_of(ws, tile):
    tm = ws.run.project.tilemap
    return [(x, y) for y in range(tm.h) for x in range(tm.w) if tm.mget(x, y) == tile]


def _flags_file(ws, t):
    return int(open(ws.cart["path"] + "/flags.moyflags").read().replace("\n", "")[2 * t:2 * t + 2],
               16)


def test_the_drawers_hold_the_starters_kinds_each_in_its_look(jmap):
    ws, drv = jmap
    j = _j(ws)
    k = j.kinds()
    assert k.drawer(K.GROUND) == [16, 17, 18]
    assert k.drawer(K.BACKDROP) == [K.SKY, 12, 13, 14, 15, 19, 20, 21, 22, 23, 28, 29]
    assert k.drawer(K.THINGS) == ["moy", "coin", "flag", "critter", "door", "spikes", "gate",
                                  "cloud"]
    _shot(ws, "map-ground")
    _tap(ws, drv, lambda t: t == ("drawer", K.BACKDROP))
    stamps = [t[1] for _r, t in j._targets if t[0] in ("stamp", "tray")]
    assert stamps[0] == K.SKY and ("tray", 1) in [t for _r, t in j._targets]  # more than fit
    _shot(ws, "map-backdrop")
    _tap(ws, drv, lambda t: t == ("tray", 1))
    assert j.mapview().first == 1
    _tap(ws, drv, lambda t: t == ("drawer", K.THINGS))
    stamps = [t[1] for _r, t in j._targets if t[0] == "stamp"]
    assert stamps[:4] == ["moy", "coin", "flag", "critter"]
    _shot(ws, "map-things")
    # a thing's dot: filled while its kind has rules, a ring with none
    assert k.has_rules("coin") and not k.has_rules(K.thing_tag(19))


def test_show_me_lays_the_kinds_over_the_page(jmap):
    ws, drv = jmap
    j = _j(ws)
    m = j.mapview()
    x, y = _cell(ws, 5, 13)                     # the earth under the grass: Ground
    before = [_px(ws, x - 6 + i, y) for i in range(12)]
    _tap(ws, drv, lambda t: t == ("eye",))
    assert m.show_me and ("eye",) in [t for _r, t in j._targets]
    _frames(ws, drv, 2)
    after = [_px(ws, x - 6 + i, y) for i in range(12)]
    assert after != before                      # hatched
    _shot(ws, "map-show")
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("tab", "map"))
    assert m.show_me                            # it stays on until switched off
    _tap(ws, drv, lambda t: t == ("eye",))
    _frames(ws, drv, 2)
    assert [_px(ws, x - 6 + i, y) for i in range(12)] == before


def test_a_ground_picture_dragged_to_backdrop_lets_moy_through_one_undo_step(jmap):
    ws, drv = jmap
    j = _j(ws)
    p = ws.run.project
    _drag_to(ws, drv, lambda t: t == ("stamp", 18), lambda t: t == ("drawer", K.BACKDROP))
    assert not p.flags[18] & 1 and _flags_file(ws, 18) & 1 == 0
    assert _steps(ws)[-1][0] == "kinds" and len(_steps(ws)) == 1
    m = j.mapview()
    assert m.drawer == K.BACKDROP and m.stamp == 18 and 18 in j.kinds().drawer(K.BACKDROP)
    _frames(ws, drv, 3)
    assert not ws.ns["fget"](18, 0) and j.restarted
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert p.flags[18] & 1 and j.tab == "map" and m.drawer == K.GROUND and m.stamp == 18
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert not p.flags[18] & 1 and m.drawer == K.BACKDROP


def test_a_backdrop_picture_dragged_to_things_turns_every_cell_into_a_thing(jmap):
    ws, drv = jmap
    j = _j(ws)
    cells = _cells_of(ws, 19)
    assert cells
    _tap(ws, drv, lambda t: t == ("drawer", K.BACKDROP))
    while ("stamp", 19) not in [t for _r, t in j._targets]:
        _tap(ws, drv, lambda t: t == ("tray", 1))
    _drag_to(ws, drv, lambda t: t == ("stamp", 19), lambda t: t == ("drawer", K.THINGS))
    assert _cells_of(ws, 19) == []
    tag = K.thing_tag(19)
    got = []
    for n in range(7):
        got += [(a["x"] // 8, a["y"] // 8) for a in _scene_file(ws, n + 1) if a["tag"] == tag]
    assert sorted(got) == sorted(cells)
    assert tag in [k for k, _t in j.pages()] and R.strips(j.program(), tag) == []
    assert j.mapview().stamp == tag and j.mapview().drawer == K.THINGS
    _frames(ws, drv, 3)
    assert len(_actors(ws, tag)) == len([c for c in cells if c[0] < 20 and c[1] < 15])
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert sorted(_cells_of(ws, 19)) == sorted(cells)
    assert all(a["tag"] != tag for n in range(7) for a in _scene_file(ws, n + 1))
    assert tag not in j.kinds().drawer(K.THINGS)


def test_a_thing_dragged_to_ground_becomes_solid_cells_and_back_again(jmap):
    ws, drv = jmap
    j = _j(ws)
    p = ws.run.project
    coin = j.kinds().tile_of("coin")
    coins = [(a["x"] // 8, a["y"] // 8) for n in range(7) for a in _scene_file(ws, n + 1)
             if a["tag"] == "coin"]
    _tap(ws, drv, lambda t: t == ("drawer", K.THINGS))
    _drag_to(ws, drv, lambda t: t == ("stamp", "coin"), lambda t: t == ("drawer", K.GROUND))
    assert sorted(_cells_of(ws, coin)) == sorted(coins) and p.flags[coin] & 1
    assert all(a["tag"] != "coin" for n in range(7) for a in _scene_file(ws, n + 1))
    obj = [o for o in j.program()["objects"] if o["tag"] == "coin"][0]
    assert obj["tile"] == coin and R.strips(j.program(), "coin")      # its rules stay
    assert "coin" in [k for k, _t in j.pages()] and not j.kinds().placed("coin")
    assert coin in j.kinds().drawer(K.GROUND) and len(_steps(ws)) == 1
    assert "coin" not in j.kinds().drawer(K.THINGS)
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    assert ("page", "coin") not in [t for _r, t in j._targets]   # no coin cell on Level 1
    j.play_level(3)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("page", "coin"))               # Level 4's coin cells
    _shot(ws, "rules-unplaced")
    # one Undo takes all of it back: the coins, the flag, the object's picture
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert _cells_of(ws, coin) == [] and not p.flags[coin] & 1
    assert "tile" not in [o for o in j.program()["objects"] if o["tag"] == "coin"][0]
    assert j.tab == "map" and j.mapview().stamp == "coin"
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert sorted(_cells_of(ws, coin)) == sorted(coins)
    # and its picture moved back to Things brings the coins alive again
    _drag_to(ws, drv, lambda t: t == ("stamp", coin), lambda t: t == ("drawer", K.THINGS))
    assert sorted((a["x"] // 8, a["y"] // 8) for n in range(7) for a in _scene_file(ws, n + 1)
                  if a["tag"] == "coin") == sorted(coins)
    j.play_level(3)
    _frames(ws, drv, 3)
    assert _actors(ws, "coin")


def test_the_hero_stays_a_thing_and_a_short_drag_is_a_tap(jmap):
    ws, drv = jmap
    j = _j(ws)
    _tap(ws, drv, lambda t: t == ("drawer", K.THINGS))
    _drag_to(ws, drv, lambda t: t == ("stamp", "moy"), lambda t: t == ("drawer", K.GROUND))
    assert not _steps(ws) and "moy" in j.kinds().drawer(K.THINGS) and j.carry is None
    _tap(ws, drv, lambda t: t == ("stamp", "flag"))
    assert j.mapview().stamp == "flag" and not _steps(ws)


def test_holding_a_stamps_key_offers_the_drawers_to_move_it_to(jmap):
    ws, drv = jmap
    j = _j(ws)
    from runtime import junior
    drv.press("down")                               # the keys' ring
    _frames(ws, drv, 2)
    j.focus = (4, 2)                                # the stamps: brick, the third
    assert j._rows[4][2][1] == ("stamp", 18)
    drv.hold("a", True)
    drv.frame(DT)
    assert j._akey is not None and j.pick is None
    j._akey = (j._akey[0], j._akey[1] - junior.HOLD_MS - 1, j._akey[2])
    drv.frame(DT)
    drv.hold("a", False)
    _frames(ws, drv, 2)
    assert j.pick["kind"] == "move" and j.pick["key"] == 18
    assert [t for _r, t in j._targets if t[0] == "moveto"] == [
        ("moveto", K.BACKDROP), ("moveto", K.THINGS)]
    _shot(ws, "map-move")
    _tap(ws, drv, lambda t: t == ("moveto", K.BACKDROP))
    assert not ws.run.project.flags[18] & 1 and j.pick is None
    # a quick A is still a tap
    drv.press("down")
    _frames(ws, drv, 2)
    row = j._rows[4]
    c = next(c for c, (_r, t) in enumerate(row) if t[0] == "stamp" and t[1] not in (K.SKY, 18))
    j.focus = (4, c)
    key = row[c][1][1]
    drv.press("a")
    _frames(ws, drv, 3)
    assert j.pick is None and j.mapview().stamp == key


def test_the_sky_stamp_steps_the_sky_and_undo_takes_it_back(jmap):
    ws, drv = jmap
    j = _j(ws)
    k = j.kinds()
    assert k.sky() == "blue"
    _tap(ws, drv, lambda t: t == ("drawer", K.BACKDROP))
    blue = _px(ws, *_cell(ws, 1, 6))
    _tap(ws, drv, lambda t: t == ("stamp", K.SKY))
    assert k.sky() == "orange" and k.sky_block()["p"]["color"] == "orange"
    assert _steps(ws) == [("sky", "map")]
    _frames(ws, drv, 3)
    sky = _px(ws, *_cell(ws, 1, 6))
    assert sky == _px(ws, *_cell(ws, 1, 7)) and sky != blue
    src = open(ws.cart["path"] + "/main.py").read()
    assert 'cls(col("orange"))' in src
    _shot(ws, "map-sky")
    for want in K.SKIES[2:] + K.SKIES[:1]:
        _tap(ws, drv, lambda t: t == ("stamp", K.SKY))
        assert k.sky() == want
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert k.sky() == K.SKIES[-1] and j.tab == "map" and j.mapview().drawer == K.BACKDROP


def test_paints_drawers_move_a_picture_as_the_maps_do(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    pv = j.paintview()
    _tap(ws, drv, lambda t: t == ("drawer", K.GROUND))
    _tap(ws, drv, lambda t: t == ("pic", 17))
    assert pv.pic == 17 and pv.sprite() == 17
    _shot(ws, "paint-ground")
    _drag_to(ws, drv, lambda t: t == ("pic", 17), lambda t: t == ("drawer", K.BACKDROP))
    assert not ws.run.project.flags[17] & 1 and pv.drawer == K.BACKDROP and pv.pic == 17
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "paint" and pv.drawer == K.GROUND and ws.run.project.flags[17] & 1


# -- the Paint page ------------------------------------------------------------------

@pytest.fixture
def jpaint(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("tab", "paint"))
    return ws, drv


def _pixel(ws, lx, ly):
    """The glass point at the middle of the painted sprite's pixel (lx, ly)."""
    x, y, cell = _j(ws).paintview()._geo
    ox, oy = ws.editor_desk._origin()
    return ox + x + lx * cell + cell // 2, oy + y + ly * cell + cell // 2


def _sprite_px(ws, n, lx, ly):
    sh = ws.run.project.sheet
    ox, oy = sh.tile_origin(n)
    return sh.pget(ox + lx, oy + ly)


def test_the_paint_page_shows_its_tools_the_sprite_the_swatches_and_the_drawers(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    from runtime import junior_paint as P
    kinds = [t for _r, t in j._targets]
    assert [t[1] for t in kinds if t[0] == "ptool"] == ["pen", "fill", "erase"]
    assert ("mirror",) in kinds and ("grid",) in kinds
    assert [t[1] for t in kinds if t[0] == "swatch"] == list(P.SWATCHES)
    assert [t[1] for t in kinds if t[0] == "drawer"] == list(K.DRAWERS)
    assert [t[1] for t in kinds if t[0] == "pic"][:4] == ["moy", "coin", "flag", "critter"]
    assert [r for r, t in j._targets if t == ("ptool", "pen")][0][2] == 80 * j.u
    assert j.paintview()._geo[2] == 36 * j.u
    _shot(ws, "paint")


def test_a_stroke_paints_the_things_sprite_saved_and_the_level_restarted(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    pv = j.paintview()
    n = pv.sprite("moy")
    _tap(ws, drv, lambda t: t == ("swatch", 8))
    before = open(ws.cart["path"] + "/sprites.moygfx").read()
    drv.touch(*_pixel(ws, 0, 0))
    drv.frame(DT)
    drv.touch_drag(*_pixel(ws, 2, 0))
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert [_sprite_px(ws, n, x, 0) for x in range(3)] == [8, 8, 8]
    assert _steps(ws) == [("paint", "moy")] and j.restarted
    assert open(ws.cart["path"] + "/sprites.moygfx").read() != before
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "paint" and pv.flash[0] == "moy" and _sprite_px(ws, n, 1, 0) != 8
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert _sprite_px(ws, n, 1, 0) == 8


def test_the_mirror_bucket_and_eraser_and_a_thing_picks_the_sprite(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    pv = j.paintview()
    _tap(ws, drv, lambda t: t == ("pic", "coin"))
    n = pv.sprite("coin")
    assert n == pv.sprite() and n != pv.sprite("moy")
    _tap(ws, drv, lambda t: t == ("mirror",))
    _tap(ws, drv, lambda t: t == ("swatch", 12))
    drv.touch(*_pixel(ws, 1, 7))
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert _sprite_px(ws, n, 1, 7) == 12 and _sprite_px(ws, n, 6, 7) == 12
    _shot(ws, "paint-mirror")
    _tap(ws, drv, lambda t: t == ("ptool", "erase"))
    drv.touch(*_pixel(ws, 1, 7))
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert _sprite_px(ws, n, 1, 7) == 0 and _sprite_px(ws, n, 6, 7) == 0
    _tap(ws, drv, lambda t: t == ("ptool", "fill"))
    _tap(ws, drv, lambda t: t == ("swatch", 10))
    drv.touch(*_pixel(ws, 1, 7))
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert _sprite_px(ws, n, 1, 7) == 10
    assert len(_steps(ws)) == 3


def test_a_drawers_new_makes_an_empty_picture_of_its_kind_to_paint(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    pv = j.paintview()
    k = j.kinds()
    first = K.NEW_TILES[0]
    _tap(ws, drv, lambda t: t == ("drawer", K.GROUND))
    _tap(ws, drv, lambda t: t == ("new", K.GROUND))
    assert pv.pic == first and pv.sprite() == first and pv.drawer == K.GROUND
    assert k.kind_of(first) == K.GROUND and ("pic", first) in [t for _r, t in j._targets]
    assert ws.run.project.flags[first] & 1
    _tap(ws, drv, lambda t: t == ("swatch", 12))
    drv.touch(*_pixel(ws, 2, 2))
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert _sprite_px(ws, first, 2, 2) == 12
    # a new thing: a kind of its own, its picture the next empty tile; the
    # same one again while it stays empty
    for _ in range(2):
        _tap(ws, drv, lambda t: t == ("drawer", K.THINGS))
        _tap(ws, drv, lambda t: t == ("new", K.THINGS))
        assert pv.pic == K.thing_tag(first + 1)
    _tap(ws, drv, lambda t: t == ("drawer", K.THINGS))
    _tap(ws, drv, lambda t: t == ("new", K.THINGS))
    tag = K.thing_tag(first + 1)
    assert pv.pic == tag and pv.sprite() == first + 1 and not ws.run.project.flags[first + 1] & 1
    assert tag in k.drawer(K.THINGS) and j.mapview().stamp == tag
    # the Map's + new opens Paint on it too, a Backdrop picture with no
    # flag, in the thing's tile, which nothing was painted in
    _tap(ws, drv, lambda t: t == ("tab", "map"))
    _tap(ws, drv, lambda t: t == ("drawer", K.BACKDROP))
    _tap(ws, drv, lambda t: t == ("new", K.BACKDROP))
    assert j.tab == "paint" and pv.pic == first + 1 and pv.drawer == K.BACKDROP
    assert first + 1 in k.drawer(K.BACKDROP) and tag not in k.tags()
    # each of the two is a step, and the stroke before them another
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "map" and tag in k.drawer(K.THINGS) and first + 1 not in k.drawer(K.BACKDROP)
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "paint" and tag not in k.tags() and _sprite_px(ws, first, 2, 2) == 12
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert pv.pic == first and _sprite_px(ws, first, 2, 2) == 0


def _fill(ws, tile, c=8):
    for k in range(64):
        ws.run.project.sheet.tset(tile, k % 8, k // 8, c)


def test_new_pictures_fill_the_sheet_and_then_the_plus_is_dim(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    k = j.kinds()
    for n in range(40):
        assert k.waiting(K.GROUND) is None
        got = k.new(K.GROUND)
        assert got == 32 + n and k.waiting(K.GROUND) == got and k.new(K.GROUND) == got  # empty: the same again
        _fill(ws, got)
    j.paintview().open(40)
    _frames(ws, drv, 2)
    assert k.room() and ("new", K.GROUND) in [t for _r, t in j._targets]
    for t in range(72, 255):
        _fill(ws, t)
    _frames(ws, drv, 2)
    assert not k.room() and k.new(K.THINGS) is None
    assert ("new", K.GROUND) not in [t for _r, t in j._targets]
    _shot(ws, "paint-full")
    j.delete_kind(50)
    assert k.room() and k.new(K.GROUND) == 50


def test_a_picture_nothing_wears_goes_at_once_and_undo_brings_it_back(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    k = j.kinds()
    _tap(ws, drv, lambda t: t == ("drawer", K.GROUND))
    _tap(ws, drv, lambda t: t == ("new", K.GROUND))
    _fill(ws, 32, 9)
    j.did(("paint", 32))
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("pbin",))
    assert j.pick is None and 32 not in k.drawer(K.GROUND) and k.blank(32)
    assert not ws.run.project.flags[32] & 1
    assert j.paintview().pic == k.drawer(K.GROUND)[-1]          # the stamp before it
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.paintview().pic == 32 and _sprite_px(ws, 32, 3, 3) == 9
    assert ws.run.project.flags[32] & 1
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert k.blank(32) and 32 not in k.drawer(K.GROUND)


def test_a_thing_in_use_is_asked_about_and_goes_with_its_rules(jpaint):
    """The coin goes from every level with its rules; the score that shows
    its picture goes too, and one Undo brings all of it back."""
    ws, drv = jpaint
    j = _j(ws)
    k = j.kinds()
    p = ws.run.project
    j.edit(R.add_rule, "moy", "bump:coin", [R.make_action(j.program(), "again")])
    j.mapview().stamp = "coin"
    j.paintview().open("coin")
    _frames(ws, drv, 2)
    tile = k.tile_of("coin")
    prog = lambda: {k: v for k, v in json.loads(json.dumps(j.program())).items()
                    if k not in ("made", "owed")}         # the file's stamps, not the program
    was = (prog(), [j.mapview().scene(n).serialize() for n in range(7)],
           p.sheet.to_hex())
    steps = len(_steps(ws))
    _tap(ws, drv, lambda t: t == ("pbin",))
    assert j.pick["kind"] == "delete" and j.pick["n"] == sum(
        a["tag"] == "coin" for a in k.actors()) > 0
    _shot(ws, "paint-delete")
    _tap(ws, drv, lambda t: t == ("delete", 0))
    assert j.pick is None and k.placed("coin") and len(_steps(ws)) == steps
    _tap(ws, drv, lambda t: t == ("pbin",))
    _tap(ws, drv, lambda t: t == ("delete", 1))
    assert not k.placed("coin") and "coin" not in k.tags() and k.blank(tile)
    assert "bump:coin" not in [s.when for s in R.strips(j.program(), "moy")]
    assert not any(b["p"]["pic"] == tile for b in R.counters(j.program()))
    assert j.paintview().pic in k.drawer(K.THINGS) and j.mapview().stamp != "coin"
    assert len(_steps(ws)) == steps + 1
    _frames(ws, drv, 4)
    assert ws.run.player.cart_error is None
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert (prog(), [j.mapview().scene(n).serialize() for n in range(7)],
            p.sheet.to_hex()) == was
    assert j.tab == "paint" and j.paintview().pic == "coin"


def test_a_map_picture_deleted_leaves_its_cells_empty(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    tm = ws.run.project.tilemap
    cells = bytes(tm.cells)
    t = j.kinds().drawer(K.GROUND)[0]
    j.paintview().open(t)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda got: got == ("pbin",))
    _tap(ws, drv, lambda got: got == ("delete", 1))
    assert t + 1 not in tm.cells and t not in j.kinds().drawer(K.GROUND)
    j.undo()
    assert bytes(ws.run.project.tilemap.cells) == cells


def test_the_heros_picture_deleted_leaves_an_empty_one_to_draw(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    k = j.kinds()
    tile = k.tile_of("moy")
    rules = [s.when for s in R.strips(j.program(), "moy")]
    j.paintview().open("moy")
    j.delete_kind("moy")
    _frames(ws, drv, 2)
    assert not k.placed("moy") and k.tile_of("moy") == tile and k.blank(tile)
    assert j.paintview().pic == "moy" and [s.when for s in R.strips(j.program(), "moy")] == rules
    assert ("pbin",) not in [t for _r, t in j._targets] and not k.can_delete("moy")
    j.undo()
    assert k.placed("moy") and not k.blank(tile)


def test_keys_ask_before_the_bin_and_start_on_keep(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    drv.press("down")
    _frames(ws, drv, 2)
    j.paintview().open("coin")
    _frames(ws, drv, 2)
    assert j._focus_on(("pbin",))
    drv.press("a")
    _frames(ws, drv, 2)
    r, c = j._at_focus()
    assert j._rows[r][c][1] == ("delete", 0)
    drv.press("right")
    _frames(ws, drv, 2)
    drv.press("a")
    _frames(ws, drv, 2)
    assert "coin" not in j.kinds().tags() and j.pick is None


def test_holding_the_mirror_shows_whether_it_is_on(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    x, y, w, h = _rect(ws, lambda t: t == ("mirror",))
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    j._press = (j._press[0], j._press[1], j._press[2] - 1000)
    drv.frame(DT)
    assert j.held[1] == "mirror: off"
    drv.touch_up()
    drv.frame(DT)
    assert not j.paintview().editor().mirror


def _to_grid(ws, drv):
    """The keys on the Paint page's picture."""
    assert _walk(ws, drv, "down", "right")
    j = _j(ws)
    if not j._on_grid():
        _walk(ws, drv, "b")
    assert j._on_grid()


def _stroke(ws, drv, *names):
    """A held while the arrows `names` are pressed, then let go."""
    drv.hold("a", True)
    drv.frame(DT)
    for name in names:
        drv.press(name)
        drv.frame(DT)
        drv.frame(DT)
    drv.hold("a", False)
    _frames(ws, drv, 3)


def test_the_keys_alone_paint_a_sprite_and_take_its_colours_away(jpaint):
    """README "Paint by keys": the arrows move the pixel, A paints it and held draws a line, B is the tools
    and back, X the next tool."""
    ws, drv = jpaint
    j = _j(ws)
    pv = j.paintview()
    n = pv.sprite()
    drv.press("a")                                  # the first press shows the cursor
    _frames(ws, drv, 2)
    assert j.keys and j.tab == "paint"
    assert _walk(ws, drv, "right", "b") == ("grid",)
    assert pv.cursor() == (4, 4) and not _steps(ws)
    _walk(ws, drv, "up", "up", "up", "up", "left", "left", "left", "left")
    assert pv.cursor() == (0, 0) and j._on_grid()
    x, y, cell = pv._geo
    assert pv.cursor_rect() == (x, y, cell, cell)
    _stroke(ws, drv, "right", "right", "down")
    ink = pv.editor().color
    assert [_sprite_px(ws, n, *p) for p in ((0, 0), (1, 0), (2, 0), (2, 1))] == [ink] * 4
    assert _steps(ws) == [("paint", pv.pic)], "one step of Undo"
    _shot(ws, "paint-keys")
    # the eraser by X, twice; it takes the colour away
    class _X:
        typed = 0
        pressed = staticmethod(lambda b: b == "x")
        held = staticmethod(lambda b: False)
        steps = staticmethod(lambda b: 0)
    assert j.handle_input(_X()) and pv.tool == "fill" and j.handle_input(_X()) and pv.tool == "erase"
    _stroke(ws, drv)
    assert _sprite_px(ws, n, 2, 1) == 0 and _sprite_px(ws, n, 2, 0) == ink
    # B to the tools, on the one in use, and back to the picture
    assert _walk(ws, drv, "b") == ("ptool", "erase")
    assert _walk(ws, drv, "right", "a") == ("mirror",) and pv.editor().mirror
    assert _walk(ws, drv, "b") == ("grid",)
    # past the picture's edge the colours are beside it, and back
    assert _walk(ws, drv, *["right"] * 6)[0] == "swatch"
    assert _walk(ws, drv, "right", "a")[0] == "swatch" and pv.tool == "pen"
    assert _walk(ws, drv, "left", "left") == ("grid",)
    # and past its foot the drawers, then their pictures
    for _ in range(8):
        if j._on_grid():
            _walk(ws, drv, "down")
    assert _walk(ws, drv)[0] == "drawer" and _walk(ws, drv, "down")[0] == "pic"
    j._focus_on(("pic", pv.pic))
    assert _walk(ws, drv, "right", "a")[0] == "pic" and pv.pic == "coin"
    assert _walk(ws, drv, "b") == ("grid",)


def test_a_held_arrow_stops_at_the_pictures_edge_and_a_fresh_one_leaves(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    _to_grid(ws, drv)
    drv.hold("down", True)
    for _ in range(60):
        drv.frame(DT)
    drv.hold("down", False)
    _frames(ws, drv, 2)
    assert j._on_grid() and j.paintview().cursor()[1] == 7
    assert _walk(ws, drv, "down")[0] == "drawer"
    assert _walk(ws, drv, "up") == ("grid",)


def test_a_press_of_the_pointer_ends_the_keys_stroke(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    _to_grid(ws, drv)
    drv.hold("a", True)
    drv.frame(DT)
    assert j.paintview().drawing
    _tap(ws, drv, lambda t: t == ("swatch", 8))
    assert not j.paintview().drawing and len(_steps(ws)) == 1
    drv.hold("a", False)
    _frames(ws, drv, 2)
    assert len(_steps(ws)) == 1


def _reached(j):
    """Every target the arrows reach from the rail, over the stops as drawn."""
    seen, todo = set(), [(0, 0)]
    while todo:
        at = todo.pop()
        if at in seen:
            continue
        seen.add(at)
        for d in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            j.focus = at
            j._step(*d)
            todo.append(j._at_focus())
    return {j._rows[r][c][1] for r, c in seen}


@pytest.mark.parametrize("size", [(1024, 600), (1280, 800)])
def test_the_arrows_reach_every_stop_of_every_page(tmp_path, size):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, panel_diagonal_in=10.1,
                                    font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor([c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0])
    drv = host_app.ConsoleDriver(ws)
    _frames(ws, drv)
    j = _j(ws)
    pages = [("rules", None), ("paint", None), ("paint", K.PICTURE), ("map", None), ("music", None)]
    for tab, pic in pages:
        j.tap(("tab", tab))
        if pic is not None:
            j.tap(("drawer", K.BACKDROP))
            j.tap(("pic", pic))
        j.keys = True
        _frames(ws, drv, 2)
        want = {t for row in j._rows for _r, t in row}
        assert _reached(j) == want, (tab, pic, want - _reached(j))
        touch = {t for _r, t in j._targets if t[0] not in ("moy", "hint", "hintx", "goal", "card", "free",
                                                         "pan")}
        assert touch <= want, (tab, pic, touch - want)


# -- the backdrop picture (docs/junior_learning_2026-12.md §6.2) ---------------------

def _bd_pixel(ws, lx, ly):
    """The glass point at the middle of the backdrop picture's pixel (lx, ly)."""
    x, y, s = _j(ws).paintview()._geo
    ox, oy = ws.editor_desk._origin()
    return ox + x + lx * s + s // 2, oy + y + ly * s + s // 2


def _bd_stroke(ws, drv, *pts):
    drv.touch(*_bd_pixel(ws, *pts[0]))
    drv.frame(DT)
    for p in pts[1:]:
        drv.touch_drag(*_bd_pixel(ws, *p))
        drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 3)


@pytest.fixture
def jbackdrop(jpaint):
    ws, drv = jpaint
    _tap(ws, drv, lambda t: t == ("drawer", K.BACKDROP))
    _tap(ws, drv, lambda t: t == ("pic", K.PICTURE))
    return ws, drv


def test_the_backdrop_drawer_offers_the_picture_after_the_sky_on_paint_only(jpaint):
    ws, drv = jpaint
    j = _j(ws)
    k = j.kinds()
    _tap(ws, drv, lambda t: t == ("drawer", K.BACKDROP))
    assert [t[1] for _r, t in j._targets if t[0] == "pic"][:2] == [K.SKY, K.PICTURE]
    assert K.PICTURE not in k.drawer(K.BACKDROP) and k.kind_of(K.PICTURE) == K.BACKDROP
    _shot(ws, "paint-backdrop-drawer")
    # it stays in its drawer: a drag onto Ground moves nothing
    _drag_to(ws, drv, lambda t: t == ("pic", K.PICTURE), lambda t: t == ("drawer", K.GROUND))
    assert _steps(ws) == [] and j.carry is None


def test_the_keys_alone_paint_the_backdrop_picture(jbackdrop):
    """The cursor is the pencil's width; an arrow held goes faster."""
    ws, drv = jbackdrop
    j = _j(ws)
    pv = j.paintview()
    d = pv.backdrop()
    _to_grid(ws, drv)
    assert pv.cursor() == (d.W // 2, d.H // 2)
    _x, _y, s = pv._geo
    assert pv.cursor_rect()[2:] == (3 * s, 3 * s)
    cx, cy = pv.cursor()
    _stroke(ws, drv, "right", "right")
    assert all(d.get(cx + k, cy + e) for k in range(3) for e in (-1, 0, 1))
    assert _steps(ws) == [("paint", K.PICTURE)]
    _shot(ws, "paint-backdrop-keys")
    drv.hold("left", True)
    for _ in range(75):
        drv.frame(DT)
    drv.hold("left", False)
    _frames(ws, drv, 2)
    assert pv.cursor()[0] == 0 and j._on_grid()
    assert _walk(ws, drv, "b") == ("ptool", "pen", 3)
    assert _walk(ws, drv, "right", "a", "b") == ("grid",) and pv.size == 6


def test_the_backdrop_picture_is_painted_saved_and_played_and_undone(jbackdrop):
    ws, drv = jbackdrop
    from runtime import junior_paint as P
    from runtime.moyimg import decode_moyimg
    j = _j(ws)
    pv = j.paintview()
    d = pv.backdrop
    assert pv.pic == K.PICTURE and pv.drawer == K.BACKDROP and (d().W, d().H) == (160, 120)
    kinds = [t for _r, t in j._targets]
    assert [t[1:] for t in kinds if t[0] == "ptool"] == \
        [("pen", 1), ("pen", 3), ("pen", 6), ("fill",), ("erase",)]
    assert ("mirror",) not in kinds and pv._geo[2] == 2      # 320x240 on this desk
    assert not any(d().pix)
    path = ws.cart["path"] + "/images/backdrop.moyimg"
    assert not os.path.exists(path)
    _tap(ws, drv, lambda t: t == ("swatch", 8))
    _tap(ws, drv, lambda t: t == ("ptool", "pen", 3))
    _bd_stroke(ws, drv, (10, 10), (30, 10))
    assert [d().get(x, 10) for x in (10, 20, 30)] == [8, 8, 8]
    assert d().get(20, 11) == 8 and d().get(20, 13) == 0
    assert _steps(ws) == [("paint", K.PICTURE)] and j.restarted
    _shot(ws, "paint-backdrop")
    # saved as the cart's image, and the game draws it over the sky
    got = decode_moyimg(open(path).read())
    assert got[:2] == (160, 120) and bytes(got[2]) == bytes(d().pix)
    assert ws.run.project.images[P.BACKDROP] == open(path).read()
    _frames(ws, drv, 3)
    sky = j.kinds().sky_ink()
    cv = ws.run.canvas
    assert cv.pix(20, 10) == 8 and cv.pix(20, 40) == sky
    # the eraser clears to the sky, in the picture and in the game
    _tap(ws, drv, lambda t: t == ("ptool", "erase"))
    _bd_stroke(ws, drv, (20, 10))
    assert d().get(20, 10) == 0 and d().get(10, 10) == 8
    _frames(ws, drv, 3)
    assert ws.run.canvas.pix(20, 10) == sky and ws.run.canvas.pix(10, 10) == 8
    # the bucket fills the clear round the stroke
    _tap(ws, drv, lambda t: t == ("ptool", "fill"))
    _tap(ws, drv, lambda t: t == ("swatch", 11))
    _bd_stroke(ws, drv, (100, 100))
    assert d().get(100, 100) == 11 and d().get(159, 119) == 11 and d().get(10, 10) == 8
    assert len(_steps(ws)) == 3
    # Undo walks back stroke by stroke from another tab, the picture lit
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert j.tab == "paint" and pv.pic == K.PICTURE and pv.flash[0] == K.PICTURE
    assert d().get(100, 100) == 0
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert d().get(20, 10) == 8
    _frames(ws, drv, 3)
    assert ws.run.canvas.pix(20, 10) == 8
    _tap(ws, drv, lambda t: t == ("undo", True))
    assert d().get(20, 10) == 0
    _tap(ws, drv, lambda t: t == ("undo", False))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert not any(d().pix) and not j.can_undo()
    ws.history.settle()
    assert not os.path.exists(path), "a cart with no picture, as it was"


def test_the_backdrop_pencils_word_and_the_stamp_shows_the_painting(jbackdrop):
    ws, drv = jbackdrop
    j = _j(ws)
    pv = j.paintview()
    _tap(ws, drv, lambda t: t == ("ptool", "pen", 6))
    assert pv.tool == "pen" and pv.size == 6
    x, y, w, h = _rect(ws, lambda t: t == ("ptool", "pen", 1))
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    j._press = (j._press[0], j._press[1], j._press[2] - 1000)
    drv.frame(DT)
    assert j.held[1] == "small pencil"
    drv.touch_up()
    drv.frame(DT)
    assert pv._blank
    _tap(ws, drv, lambda t: t == ("swatch", 10))
    _bd_stroke(ws, drv, (80, 60))
    assert not pv._blank and pv.backdrop().get(80, 60) == 10
    _shot(ws, "paint-backdrop-stamp")


# -- the Music page --------------------------------------------------------------------

def _bank():
    from runtime.audio import AudioBank
    return AudioBank.from_dict(json.loads((CART / "sounds.json").read_text()))


def test_moys_jumps_song_reads_back_unchanged():
    from runtime import junior_music as M
    bank = _bank()
    want = bank.to_dict()
    song = M.read_song(bank, 0)
    assert song == dict(chords=[0, 0, 2, 2, 3, 3, 1, 1], drums=[1, 2] * 4, wave=5, on=True,
                        ids=(4, 5))
    M.write_song(bank, 0, song)
    assert bank.to_dict() == want
    assert M.read_song(bank, 0) == song


def test_a_new_carts_first_phrase_is_a_new_song_to_junior(junior):
    """A cart with no sounds.json starts with the default bank, whose phrase
    is no song of Junior's: the Music page opens on a new song over it."""
    from runtime import junior_music as M
    from runtime.audio import AudioBank
    ws, drv = junior
    m = _j(ws).musicview()
    m.editor().bank.music[:] = AudioBank.default().music
    assert m.song() == M.new_song()
    m.edit(lambda s: s.__setitem__("wave", 1))
    assert m.song()["wave"] == 1
    m.editor().bank.music[m.track()].pattern = [0, 1, 2]    # a phrase someone made
    assert m.song() is None


def test_a_new_song_is_chord_steps_and_drums_on_a_two_lane_row():
    """A chord is one chord step (SPEC.md 8.1), so the song takes two
    channels and leaves the game two."""
    from runtime import junior_music as M
    from runtime.audio import AudioBank, MusicTrack
    bank = AudioBank([], [MusicTrack([-1], 4)])
    song = M.new_song()
    M.write_song(bank, 0, song)
    assert bank.music[0].pattern == [[0, 1]] and song["ids"] == (0, 1)
    assert bank.to_dict()["sfx"][0]["name"] == "chords"
    assert M.read_song(bank, 0)["chords"] == list(M.NEW_CHORDS)
    # C's root, third and fifth at once on one step, the piano's soft
    # pluck, held into the next C (no fade), then faded where G follows
    c = [4, 7]
    assert bank.sfx[0].steps[:8] == [[60, 5, v, e] + c for v, e in
                                     ((3, 0), (3, 0), (2, 0), (2, 0),
                                      (2, 0), (2, 0), (2, 0), (2, 5))]
    assert bank.sfx[0].filters == 72 and bank.sfx[0].speed == M.CHORD_SPEED
    assert max(s[2] for s in bank.sfx[0].steps) <= 3


def test_the_arpeggio_song_reads_and_its_next_edit_voices_it():
    """A song Junior wrote before 2026-12-01: one arpeggio sound and drums."""
    from runtime import junior_music as M
    from runtime.audio import AudioBank, MusicTrack, SFX
    arp = []
    for c in (0, 0, 2, 2, 3, 3, 1, 1):
        _n, root, third = M.CHORDS[c]
        arp += [[p, 0, 3, 6] for p in (root - 12, root, root + third, root + 7)]
    drums = ([[24, 3, 5, 3]] + [[-1, 3, 0]] * 3 + [[72, 3, 2, 5]] + [[-1, 3, 0]] * 3) * 4
    bank = AudioBank([SFX(arp, 8, name="chords"), SFX(drums, 8, name="drums")],
                     [MusicTrack([[0, 1]], 0.25)])
    song = M.read_song(bank, 0)
    assert song["chords"] == list(M.NEW_CHORDS) and song["drums"] == [1, 2] * 4
    assert song["ids"] == (0, 1) and song["wave"] == 0
    M.write_song(bank, 0, song)
    assert bank.music[0].pattern == [[0, 1]] and bank.sfx[1].steps[0] == M.BOOM
    assert len(bank.sfx) == 2 and bank.sfx[0].steps[0][4:] == [4, 7]
    assert M.read_song(bank, 0)["chords"] == list(M.NEW_CHORDS)


def test_the_voiced_song_reads_and_its_next_edit_writes_chord_steps():
    """A song of the three-sound form Junior wrote on 2026-12-01: a voice a
    channel, [low, mid, top, drums]. Its next edit writes the chords as chord
    steps on the low sound, the row two lanes, and leaves the two upper
    voices' sounds in the bank, unplayed."""
    from runtime import junior_music as M
    from runtime.audio import AudioBank, MusicTrack, SFX
    voices = [[] for _ in range(3)]
    for c in M.NEW_CHORDS:
        for v in range(3):
            voices[v] += [[M._pitches(c)[v], 5, 2]] * M.STEPS
    drums = ([[24, 3, 2, 3]] + [[-1, 3, 0]] * 3 + [[72, 3, 1, 5]] + [[-1, 3, 0]] * 3) * 4
    bank = AudioBank([SFX(voices[0], 6, name="chords"), SFX(voices[1], 6, name="chords 2"),
                      SFX(voices[2], 6, name="chords 3"), SFX(drums, 6, name="drums")],
                     [MusicTrack([[0, 1, 2, 3]], 0.1875)])
    song = M.read_song(bank, 0)
    assert song == dict(chords=list(M.NEW_CHORDS), drums=[1, 2] * 4, wave=5, on=True,
                        ids=(0, 3))
    song["chords"][0] = 1
    M.write_song(bank, 0, song)
    assert bank.music[0].pattern == [[0, 3]] and len(bank.sfx) == 4
    assert bank.sfx[0].steps[0][0] == 53 and bank.sfx[0].steps[0][4:] == [4, 7]   # F A C
    assert bank.sfx[1].steps == voices[1]
    assert M.read_song(bank, 0)["chords"] == [1] + list(M.NEW_CHORDS[1:])


@pytest.fixture
def jmusic(junior):
    ws, drv = junior
    _tap(ws, drv, lambda t: t == ("tab", "music"))
    return ws, drv


def _sounds(ws):
    return json.loads(open(ws.cart["path"] + "/sounds.json").read())


def test_the_music_page_shows_moys_jumps_song_and_its_rule(jmusic):
    ws, drv = jmusic
    j = _j(ws)
    kinds = [t for _r, t in j._targets]
    assert [t[1] for t in kinds if t[0] == "chord"] == [0, 1, 2, 3]
    assert [t[1] for t in kinds if t[0] == "beat"] == list(range(8))
    assert [t[1] for t in kinds if t[0] == "inst"] == [0, 1, 2]
    assert ("hear",) in kinds and ("drums",) in kinds and ("mrule",) not in kinds
    _shot(ws, "music")
    ws.ns["music"]                                   # the cart still plays music(0)


def test_a_beat_takes_the_picked_chord_saved_restarted_and_undone(jmusic):
    ws, drv = jmusic
    j = _j(ws)
    mv = j.musicview()
    _tap(ws, drv, lambda t: t == ("chord", 1))
    assert mv.chord == 1 and mv._aud_until
    _tap(ws, drv, lambda t: t == ("beat", 0))
    assert mv.song()["chords"][:2] == [1, 0] and _steps(ws) == [("music",)] and j.restarted
    saved = _sounds(ws)["sfx"]
    st = saved[4]["steps"][0]
    assert st[0] == 53 and st[4:] == [4, 7]                            # F A C
    _tap(ws, drv, lambda t: t == ("beat", 0))           # the same chord again: a rest
    assert mv.song()["chords"][0] == -1
    _tap(ws, drv, lambda t: t == ("inst", 2))
    _tap(ws, drv, lambda t: t == ("drum", 1))
    song = mv.song()
    assert song["wave"] == 1 and song["drums"][:2] == [1, 0]
    _tap(ws, drv, lambda t: t == ("drums",))
    assert ws.run.audio.bank.music[0].pattern == [[4, -1]] and not mv.song()["on"]
    _tap(ws, drv, lambda t: t == ("drums",))
    assert ws.run.audio.bank.music[0].pattern == [[4, 5]]
    for _ in range(6):
        _tap(ws, drv, lambda t: t == ("undo", False))
    assert ws.run.audio.bank.to_dict() == _bank().to_dict()
    assert _sounds(ws) == _bank().to_dict()


def test_hear_plays_the_song_and_its_playhead_moves(jmusic):
    ws, drv = jmusic
    j = _j(ws)
    mv = j.musicview()
    _tap(ws, drv, lambda t: t == ("hear",))
    assert mv.heard and mv.beat() == 0
    mv.heard -= 2100                                    # 2.1 s in: beat 3 at 6 steps a second
    assert mv.beat() == 3
    _frames(ws, drv, 1)
    _tap(ws, drv, lambda t: t == ("hear",))
    assert not mv.heard and mv.beat() == -1


def test_hear_plays_on_through_an_edit_and_its_undo(jmusic):
    """While Hear plays, an edit and an undo are heard in place: the song is
    never started again or stopped (no music verb, no stop on its session),
    the beat clock runs on, both lanes play on, and the kernel holds the
    bank as edited (moy_aud_bank carries the song onto it). A chord picked
    meanwhile is not played over the song."""
    from runtime import audio_session
    from runtime import junior_music as M
    na = audio_session.native()
    if na is None:
        pytest.skip("no host audio (no C compiler)")
    ws, drv = jmusic
    j = _j(ws)
    mv = j.musicview()
    _tap(ws, drv, lambda t: t == ("hear",))
    a = mv._aud
    h, began = a.h, mv.heard
    _frames(ws, drv, 3)
    na.trace(True)
    _tap(ws, drv, lambda t: t == ("chord", 1))
    _tap(ws, drv, lambda t: t == ("beat", 5))
    _tap(ws, drv, lambda t: t == ("drums",))
    assert na.active(h) & 0xF == 0x8                    # the drums' lane let go
    _tap(ws, drv, lambda t: t == ("undo", False))
    kinds = {r[1] for r in na.trace() if r[0] == h & 0xFF}
    na.trace(False)
    assert 2 in kinds and not kinds & {4, 6, 7, 8}      # BANK; no SFX, MUSIC, MUSIC_STOP, STOP
    assert mv._aud is a and a.h == h and mv.heard == began and na.focused() == h
    assert na.active(h) & 0xF == 0xC
    assert a._rev == a.bank.rev and a.bank.to_dict() == mv.editor().bank.to_dict()
    assert M.read_song(a.bank, mv.track())["chords"][5] == 1


def test_without_its_rule_the_page_offers_level_starts_music_on(jmusic):
    ws, drv = jmusic
    j = _j(ws)
    prog = ws.block_ui.blocks_ed.program
    i = [k for k, s in enumerate(R.strips(prog, R.LEVEL)) if s.when == "start"][0]
    j.edit(R.remove_rule, R.LEVEL, i)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("mrule",))
    prog = ws.block_ui.blocks_ed.program
    assert any(s.when == "start" and "music" in [R.action_of(prog, b) for b in s.acts]
               for s in R.strips(prog, R.LEVEL))


# -- the Sounds picker ----------------------------------------------------------------

def _coin_sound(ws, drv):
    """Level 4's coins, a sound tile on their bump strip after the score
    (docs/junior_learning_2026-12.md §3.6)."""
    j = _j(ws)
    j.play_level(3)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("page", "coin"))
    j.edit(lambda p: R.strips(p, "coin")[0].acts.insert(1, R.make_action(p, "sfx")))
    _frames(ws, drv, 2)
    assert _acts(ws, "coin", 0) == ["plus:score", "sfx", "gone"]


@pytest.fixture
def jsounds(junior):
    ws, drv = junior
    j = _j(ws)
    _coin_sound(ws, drv)
    _tap(ws, drv, lambda t: t == ("tile", 0, 1))
    assert j.pick["kind"] == "snd" and j.pick["cur"] == 0
    return ws, drv


def test_a_sound_tile_opens_the_ready_sounds_its_own_lit(jsounds):
    ws, drv = jsounds
    j = _j(ws)
    from runtime import junior_music as M
    assert [t[1] for _r, t in j._targets if t[0] == "ready"] == list(range(len(M.READY)))
    assert ("bin",) in [t for _r, t in j._targets]
    _shot(ws, "sounds")


def test_a_ready_sound_is_copied_into_the_bank_and_taken_by_the_tile(jsounds):
    ws, drv = jsounds
    j = _j(ws)
    n = len(ws.run.audio.bank.sfx)
    _tap(ws, drv, lambda t: t == ("ready", 2))
    bank = ws.run.audio.bank                        # each start reads the bank afresh
    assert len(bank.sfx) == n + 1 and bank.sfx[n].name == "power"
    prog = ws.block_ui.blocks_ed.program
    assert R.number_of(R.strips(prog, "coin")[0].acts[1]) == n and j.pick is None
    assert len(_sounds(ws)["sfx"]) == n + 1
    _tap(ws, drv, lambda t: t == ("tile", 0, 1))
    _tap(ws, drv, lambda t: t == ("ready", 0))          # jump: already the bank's sound 1
    assert len(ws.run.audio.bank.sfx) == n + 1
    assert R.number_of(R.strips(ws.block_ui.blocks_ed.program, "coin")[0].acts[1]) == 1
    for _ in range(2):                                  # a sound and its tile are one step
        _tap(ws, drv, lambda t: t == ("undo", False))
    assert len(ws.run.audio.bank.sfx) == n
    assert R.number_of(R.strips(ws.block_ui.blocks_ed.program, "coin")[0].acts[1]) == 0


def test_record_is_grey_without_a_microphone(jsounds):
    ws, drv = jsounds
    j = _j(ws)
    assert ("rec",) not in [t for _r, t in j._targets]
    _shot(ws, "sounds-nomic")


def test_a_recording_becomes_a_sound_the_tile_plays(junior):
    from runtime.host import mic_sim
    mic_sim.install(44100)
    try:
        ws, drv = junior
        j = _j(ws)
        _coin_sound(ws, drv)
        _tap(ws, drv, lambda t: t == ("tile", 0, 1))
        _tap(ws, drv, lambda t: t == ("rec",))
        mv = j.musicview()
        assert mv.recorder is not None and j.pick["kind"] == "snd"
        _tap(ws, drv, lambda t: t == ("rgo",))
        assert mv.recorder.on, mv.rec_error
        for _ in range(8):
            mic_sim.tone(440, 1470, 12000)
            _frames(ws, drv, 1)
        assert mv.recorder.levels
        _shot(ws, "record")
        _tap(ws, drv, lambda t: t == ("rgo",))
        assert mv.rec_take
        n = len(ws.run.audio.bank.sfx)
        _tap(ws, drv, lambda t: t == ("rkeep",))
        bank = ws.run.audio.bank
        assert len(bank.sfx) == n + 1 and bank.sfx[n].clip and mv.recorder is None
        prog = ws.block_ui.blocks_ed.program
        assert R.number_of(R.strips(prog, "coin")[0].acts[1]) == n
        _tap(ws, drv, lambda t: t == ("tile", 0, 1))
        assert ("clip", n) in [t for _r, t in j._targets]
        _shot(ws, "sounds-recorded")
    finally:
        mic_sim.remove()


def test_the_corner_moy_is_the_system_menus(junior, monkeypatch):
    """Moy in Junior's corner is the one the bar's system button draws
    (`iconsets.moy` over the live icon set, the tile the engine takes),
    never the cart's own sprite, at 4 px a pixel."""
    from runtime import iconsets
    ws, drv = junior
    seen = []
    real = iconsets.moy

    def moy(cv, rect, spec_):
        seen.append((rect[2], rect[3], spec_))
        return real(cv, rect, spec_)

    monkeypatch.setattr(iconsets, "moy", moy)
    _frames(ws, drv)
    assert seen and all(s == (64, 64, ws.icon_spec()) for s in seen)
    assert iconsets.moy_image(ws.icon_spec()) is not None


@pytest.mark.parametrize("touch", [False, True])
@pytest.mark.parametrize("size", [(1010, 540), (860, 500), (1, 1)])
@pytest.mark.parametrize("tab", ["rules", "paint", "map", "music"])
def test_every_page_lays_out_in_a_window_of_any_size(junior, size, tab, touch):
    """In a desk window, not maximised, down to its least size (the window
    stops there, `junior.minimum`): every tap target in the content rect and
    none over another, the game beside the work area where the rect holds
    it and Play alone in its place where it does not; on a touch console
    the touch pad's controls among them, under the game, and no pad where
    the game is not shown."""
    from runtime import junior as J
    ws, drv = junior
    if touch:
        ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    win = ws.wm.windows["menu"]
    if win.saved is not None:
        ws.wm.toggle_max(win)
    ws.wm.resize_window(win, size[0], size[1])
    j = _j(ws)
    j.tab = tab
    if tab == "music":
        # the rule strip's music tile as the dashed + it is with no rule, so
        # the page's last row is a target the rect holds too
        j.musicview()._rule = lambda: None
    _frames(ws, drv)
    lay = ws.editor_desk._drew_in
    mw, mh = J.minimum()
    assert lay.cw >= mw and lay.ch >= mh
    rects = [(r, t) for r, t in j._targets if t[0] != "off"]
    tp = ws.tpad
    assert tp.shows() == (touch and j.full)
    if tp.shows():
        ox, oy = ws.editor_desk._origin()
        stick = (tp.cx - tp.ring, tp.cy - tp.ring, 2 * tp.ring + 1, 2 * tp.ring + 1)
        for name, (x, y, w, h) in (("stick", stick), ("a", tp.a), ("b", tp.b),
                                   ("pause", tp.pause)):
            rects.append(((x - ox, y - oy, w, h), ("pad", name)))
    for r, t in rects:
        assert lay.cx <= r[0] and r[0] + r[2] <= lay.cx + lay.cw, (t, r)
        assert lay.cy <= r[1] and r[1] + r[3] <= lay.cy + lay.ch, (t, r)
    for i, (a, ta) in enumerate(rects):
        for b, tb in rects[i + 1:]:
            apart = (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                     or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])
            assert apart or ta == tb, (ta, a, tb, b)
    kinds = {t[0] for _r, t in rects}
    assert "play" in kinds and ("game" in kinds) == j.full
    assert j.full == (size == (1010, 540))
    if tab == "music":
        assert "mrule" in kinds


@pytest.fixture
def crowded(junior):
    """The least window, and a game with more triggers than it shows: a
    counter each for eighteen of the sheet's pictures."""
    ws, drv = junior
    win = ws.wm.windows["menu"]
    if win.saved is not None:
        ws.wm.toggle_max(win)
    ws.wm.resize_window(win, 1, 1)
    j = _j(ws)
    _frames(ws, drv)
    j.tap(("page", R.LEVEL))
    for k in range(18):
        j.pick = {"kind": "cpic", "strip": -2, "tile": -1}
        j.tap(("cpicked", j.counter_pictures()[0]))
        j.pick = None
    j.tap(("page", "moy"))
    _frames(ws, drv)
    return ws, drv


def _cards_seen(ws):
    j = _j(ws)
    return [(r, t) for r, t in j._targets if t[0] == "pick"]


def test_a_picker_with_more_tiles_than_fit_keeps_in_the_page_and_scrolls(crowded):
    ws, drv = crowded
    j = _j(ws)
    j.tap(("rule", -1, -1))
    _frames(ws, drv)
    legal = [("pick", k) for k in j.legal()]
    lay = ws.editor_desk._drew_in
    seen = _cards_seen(ws)
    for (x, y, w, h), t in seen:
        assert lay.cy <= y and y + h <= lay.cy + lay.ch, (t, y, h)
    assert [t for _r, t in seen] == legal[:len(seen)] and len(seen) < len(legal)
    assert seen[-1][0][3] < seen[0][0][3], "half of the next row says there is more"
    _shot(ws, "cards-scroll")
    # a drag up brings the last ones, and picks nothing
    ox, oy = ws.editor_desk._origin()
    x, y, w, h = seen[-1][0]
    drv.touch(ox + x + 5, oy + y + 5)
    drv.frame(DT)
    for k in range(1, 12):
        drv.touch_drag(ox + x + 5, oy + y + 5 - 40 * k)
        drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert j.pick is not None and _cards_seen(ws)[-1][1] == legal[-1]
    # a held card says its word where the card stands now
    r = [r for r, t in _cards_seen(ws) if t == legal[-1]][0]
    drv.touch(ox + r[0] + 9, oy + r[1] + 9)
    drv.frame(DT)
    j._press = (j._press[0], j._press[1], j._press[2] - 5000)
    drv.frame(DT)
    assert j.held == (r, j.word_of(legal[-1]))
    drv.touch_up()
    _frames(ws, drv, 2)
    n = len(j.strips())
    _tap(ws, drv, lambda t: t == legal[-1])
    assert j.pick is None and len(j.strips()) == n + 1


def test_the_keys_scroll_the_cards_to_the_one_they_are_on(crowded):
    ws, drv = crowded
    j = _j(ws)
    drv.press("down")
    _frames(ws, drv, 2)
    j._focus_on(("rule", -1, -1))
    assert _walk(ws, drv, "a")[0] == "pick"
    legal = [("pick", k) for k in j.legal()]
    for _ in range(9):
        at = _walk(ws, drv, "down")
        r, c = j.focus
        assert (j._rows[r][c][0], at) in _cards_seen(ws), "the focused card is whole"
        assert j._rows[r][c][0][3] == 64
    assert legal.index(at) >= len(legal) - 7
    for _ in range(9):
        at = _walk(ws, drv, "up")
    assert legal.index(at) < 7


def test_the_wheel_scrolls_the_cards_a_row_a_notch(crowded):
    ws, drv = crowded
    j = _j(ws)
    j.tap(("rule", -1, -1))
    _frames(ws, drv)
    drv.wheel(0, 1)
    _frames(ws, drv, 20)
    assert j.cards_view.offset == 74 and j.pick is not None
    drv.wheel(0, -1)
    _frames(ws, drv, 20)
    assert j.cards_view.offset == 0


def test_the_hints_card_is_in_view_as_the_picker_opens_and_the_hand_keeps_to_its_edge(
        crowded, monkeypatch):
    ws, drv = crowded
    j = _j(ws)
    j.tap(("rule", -1, -1))
    last = ("pick", j.legal()[-1])
    j.pick = None
    _frames(ws, drv, 2)
    monkeypatch.setattr(j.hints, "path", lambda: [lambda t: t == last])
    j.tap(("rule", -1, -1))
    _frames(ws, drv, 2)
    rect, ring = j.hints.pointed()
    assert ring and rect[3] == 64
    j.cards_view.offset = 0
    _frames(ws, drv, 2)
    rect, _ring = j.hints.pointed()
    x, y, w, h = j.cards_view.view
    assert rect[1] == y + h and rect[3] == 0
    assert j._at(rect[0] + 5, rect[1])[0] != last, "the edge is no card"


@pytest.mark.parametrize("size", [None, (860, 500), (1, 1)])
def test_moys_hand_points_on_every_tab_with_the_game_beside_it_or_not(junior, monkeypatch, size):
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    if size is not None:
        win = ws.wm.windows["menu"]
        ws.wm.toggle_max(win)
        ws.wm.resize_window(win, size[0], size[1])
    _frames(ws, drv, 3)
    assert j.full == (size is None)
    j.hints._show(Hn.LEVEL, 2)
    real, drawn = j.pic, []
    monkeypatch.setattr(j, "pic", lambda cv, name, r, ink: drawn.append((name, r)) or real(cv, name, r, ink))
    for tab in ("map", "paint", "music", "rules"):
        j.tab = tab
        del drawn[:]
        _frames(ws, drv, 1)
        (x, y, w, h), _ring = j.hints.pointed()
        lay = ws.editor_desk._drew_in
        hand = [r for name, r in drawn if name == "hand" and x <= r[0] <= x + w and y <= r[1] <= y + h]
        assert hand, tab
        assert hand[-1][0] + 48 <= lay.cx + lay.cw and hand[-1][1] + 48 <= lay.cy + lay.ch


# -- the starter: solid things, Moy's hints, the stars (docs/junior_learning_2026-12.md §3-§4)

def test_the_junior_field_names_the_hero_and_the_challenges(junior):
    ws, drv = junior
    j = _j(ws)
    assert j.hero() == "moy" and len(j.hints.challenges()) == 7
    assert not j.hints.earns(0) and all(j.hints.earns(n) for n in range(1, 7))
    # the hero stays a thing and has no solid switch
    assert j.kinds().set_solid("moy") is None
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    assert not [t for _r, t in j._targets if t[0] == "solid"]


def test_a_things_solid_switch_is_its_pictures_flag_one_undo_step(junior):
    ws, drv = junior
    j = _j(ws)
    j.play_level(6)
    _frames(ws, drv, 2)
    _tap(ws, drv, lambda t: t == ("page", "cloud"))
    p = ws.run.project
    assert p.flags[24] & 1 and j.kinds().solid("cloud")
    _shot(ws, "rules-solid")
    _tap(ws, drv, lambda t: t == ("solid", "cloud"))
    assert not p.flags[24] & 1 and j.restarted
    assert not _flags_file(ws, 24) & 1                          # saved
    _tap(ws, drv, lambda t: t == ("page", "moy"))
    _tap(ws, drv, lambda t: t == ("undo", False))
    assert p.flags[24] & 1 and j.tab == "rules" and j.page == "cloud"


def test_the_rules_tabs_are_the_levels_things(junior):
    ws, drv = junior
    j = _j(ws)
    tabs = lambda: [t[1] for _r, t in j._targets if t[0] == "page"]
    assert tabs() == ["moy", R.LEVEL]                            # Level 1: Moy alone
    j.play_level(3)
    _frames(ws, drv, 2)
    assert tabs() == ["moy", "coin", "door", R.LEVEL]            # not the drawer's critter
    assert len(j.pages()) == 9                                   # every kind keeps a page
    m = j.mapview()                                              # the critter stamped
    m.stamp = "critter"                                          # on Level 4 alone
    j.stamp_at((8, 12))
    _frames(ws, drv, 2)
    assert tabs() == ["moy", "coin", "critter", "door", R.LEVEL]
    for n in (0, 1, 4, 6):
        j.play_level(n)
        _frames(ws, drv, 2)
        assert "critter" not in tabs(), n


def _restart(ws, drv, n=1):
    """The level started again `n` times, far enough apart not to rush."""
    for _ in range(n):
        ws.ns["restart"]()
        _frames(ws, drv, 40)


def test_a_stall_shows_hint_one_then_hint_two_whose_hand_follows_the_child(junior):
    """Level 2 (§3.4): Moy into the gap three times with no new furthest
    point is hint 1; a tap on Moy is hint 2, whose hand points pick by pick
    at "+ rule", A pressed, the strip's + and jump; the edit puts the hint
    away, a "?" left."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    assert j.hints.current() is None
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 1, 1)
    _shot(ws, "hint-1")
    _tap(ws, drv, lambda t: t == ("moy",))
    assert j.hints.current() == (Hn.LEVEL, 1, 2)
    _frames(ws, drv, 2)
    _shot(ws, "hint-2")
    pointed = lambda: [t for r, t in j._targets if r == j.hints.pointed()[0]][0]
    assert pointed() == ("rule", -1, -1)
    _tap(ws, drv, lambda t: t == ("rule", -1, -1))
    assert pointed() == ("pick", "press:a") and j.hints.pointed()[1]     # ringed
    _shot(ws, "hint-2-picker")
    _tap(ws, drv, lambda t: t == ("pick", "press:a"))
    assert [s.when for s in j.strips()] == ["held:lr", "press:a", "always"]
    assert pointed() == ("add", 1, -1)                                   # half a rule
    _tap(ws, drv, lambda t: t == ("add", 1, -1))
    assert pointed() == ("pick", "jump")
    _tap(ws, drv, lambda t: t == ("pick", "jump"))
    assert j.hints.current() is None and j.hints.mark                    # the fix is in
    _tap(ws, drv, lambda t: t == ("undo", False))
    # stuck again: the hint comes back, its hand on the strip's +
    _restart(ws, drv, 5)
    _tap(ws, drv, lambda t: t == ("moy",))
    _frames(ws, drv, 2)
    assert pointed() == ("add", 1, -1)


def test_a_level_opens_on_its_goal_and_a_touch_of_what_does_not_work_asks(junior):
    """From a level's start Moy's resting bubble is its goal card (§4.4):
    whose page, the trigger its fix wants, a "?", then Moy at the end; that
    page's tab wears a ring, and a tap on the card opens the page. Moy at
    Level 4's closed door gets a "?" over it, and three touches with no
    progress are hint 1, with no stall waited; a level with its star has no
    card."""
    ws, drv = junior
    j = _j(ws)
    hn = j.hints
    th = ws.theme_colors
    _jump(ws, drv)
    hn.card = False
    j.play_level(3)
    _frames(ws, drv, 3)
    assert hn.current() is None and hn.goal_level() == 3
    _rect(ws, lambda t: t == ("goal", "coin"))
    _shot(ws, "goal-card")
    _tap(ws, drv, lambda t: t == ("goal", "coin"))
    assert (j.tab, j.page) == ("rules", "coin")
    from runtime.host_canvas import make_system_canvas
    ink = make_system_canvas(1, 1)
    ink.rect(0, 0, 1, 1, th["value"])
    cv = ws.glass_canvas
    at = lambda x, y: memoryview(cv._buf).cast("H")[y * cv.w + x]
    x, y, w, h = _rect(ws, lambda t: t == ("page", "coin"))
    assert at(x - 3, y + h // 2) == memoryview(ink._buf).cast("H")[0]   # the ring
    x, y, w, h = _rect(ws, lambda t: t == ("page", "moy"))
    assert at(x - 3, y + h // 2) != memoryview(ink._buf).cast("H")[0]
    door = things(ws, "door")[0]
    things(ws, "moy")[0].x = door.x - 8                                # against the door
    _frames(ws, drv, 2)
    assert hn.asked() == "door" and hn.bumps == 0           # it got further: no stall
    assert _rect(ws, lambda t: t == ("goal", "coin"))       # Moy asks, beside the game
    _shot(ws, "goal-ask")
    _frames(ws, drv, 35)
    assert hn.asked() is None and _rect(ws, lambda t: t == ("goal", "coin"))
    for n in range(3):
        assert hn.current() is None
        things(ws, "moy")[0].x = door.x - 40
        _frames(ws, drv, 2)
        things(ws, "moy")[0].x = door.x - 8
        _frames(ws, drv, 2)
        assert hn.bumps == n + 1
    assert hn.current() == (Hn.LEVEL, 3, 1)
    hn.star(3)
    _frames(ws, drv, 2)
    assert hn.goal_level() is None
    assert not [t for _r, t in j._targets if t[0] == "goal"]


def test_hint_one_shows_where_moy_stopped_getting_further(junior):
    """Hint 1's first picture is the problem (§4.4): a miniature of the
    level where the hero's furthest point is, the hero there."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    things(ws, "moy")[0].x = 160 + 40                  # Moy at the gap's edge
    _frames(ws, drv, 3)
    _restart(ws, drv, 3)
    hn = j.hints
    assert hn.current() == (Hn.LEVEL, 1, 1) and hn.far[1] >= 40
    drawn = []
    real = j._tile_sprite
    j._tile_sprite = lambda cv, t, x, y, s: (drawn.append(t), real(cv, t, x, y, s))
    _frames(ws, drv, 1)
    j._tile_sprite = real
    assert j.kinds().tile_of("moy") in drawn
    _shot(ws, "hint-1-mini")


def _pointed(j):
    got = j.hints.pointed()
    return None if got is None else [t for r, t in j._targets if r == got[0]][0]


def test_a_followed_hint_opens_the_page_its_rule_is_on_and_points_at_the_step(junior):
    """The child on another thing's page or another tab: the hand never
    points at that page's own "+ rule", only at the right page's tab; a tap
    on the bubble (or on Moy) opens the right page and points at the step,
    the strip's + where the rule's trigger has a strip."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    _tap(ws, drv, lambda t: t == ("page", R.LEVEL))
    _restart(ws, drv, 5)
    assert j.hints.current() == (Hn.LEVEL, 1, 2) and j.page == R.LEVEL
    assert _pointed(j) == ("page", "moy")                       # not the level's + rule
    _tap(ws, drv, lambda t: t == ("tab", "map"))
    assert _pointed(j) == ("tab", "rules")
    _tap(ws, drv, lambda t: t == ("hint",))
    assert (j.tab, j.page) == ("rules", "moy")
    assert j.hints.current() == (Hn.LEVEL, 1, 2)
    assert _pointed(j) == ("rule", -1, -1)
    # Level 4's sound goes on the coin's bump strip: Moy's tap opens the coin's page
    _jump(ws, drv)
    j.play_level(3)
    _frames(ws, drv, 3)
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 3, 1) and j.page == "moy"
    assert _pointed(j) is None                                   # hint 1, away from its page
    _tap(ws, drv, lambda t: t == ("moy",))
    assert (j.tab, j.page) == ("rules", "coin")
    bump = [s.when for s in j.strips()].index("bump:moy")
    assert _pointed(j) == ("add", bump, -1)


def test_a_hint_marks_its_spot_where_its_page_is_already_open(junior):
    """On the hint's own page hint 1 points at the step too, and following
    it keeps the page and the hand where they are."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 1, 1) and (j.tab, j.page) == ("rules", "moy")
    assert _pointed(j) == ("rule", -1, -1)
    _tap(ws, drv, lambda t: t == ("rule", -1, -1))               # the picker open
    assert _pointed(j) == ("pick", "press:a")
    _tap(ws, drv, lambda t: t == ("hint",))
    assert j.pick is not None and j.page == "moy"
    assert j.hints.current() == (Hn.LEVEL, 1, 2)
    assert _pointed(j) == ("pick", "press:a")


@pytest.mark.parametrize("key", ["y", "m"])
def test_the_more_key_follows_the_hint_and_the_focus_lands_on_the_step(junior, key):
    """Under keys Moy's bubble is the hint strip's "Hint", on the more key
    of the input in use (M, a pad's Y): it opens the hint's page and puts
    the focus ring on the step the hand points at."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    _tap(ws, drv, lambda t: t == ("tab", "paint"))
    _restart(ws, drv, 3)
    drv.press("down")                               # the first press shows the ring
    _frames(ws, drv, 2)
    assert j.keys and j._hinted()
    if key == "y":                                  # a pad's Y (the host's table has none)
        class _Pad:
            typed = 0
            pressed = staticmethod(lambda n: n == "y")
            held = staticmethod(lambda n: False)
        assert j.handle_input(_Pad())
    else:
        drv.type_char(ord("m"))
    _frames(ws, drv, 2)
    assert (j.tab, j.page) == ("rules", "moy") and j.keys
    assert j._rows[j.focus[0]][j.focus[1]][1] == _pointed(j) == ("rule", -1, -1)
    _shot(ws, "hint-keys")


def test_b_goes_up_or_across_on_every_page_and_never_leaves(junior):
    ws, drv = junior
    j = _j(ws)
    _restart(ws, drv, 3)
    drv.press("down")
    _frames(ws, drv, 2)

    def on():
        return j._rows[j.focus[0]][j.focus[1]][1]

    def back():
        drv.press("b")
        _frames(ws, drv, 2)
        return on()
    j._focus_on(("add", 0, -1))
    assert back() == ("page", "moy")
    assert [back(), back()] == [("tab", "rules")] * 2
    assert ws.wm.input_kind() == "menu", "the Editor's window still has the keys"
    j.tap(("tab", "map"))
    _frames(ws, drv, 2)
    j._focus_on(("grid",))
    assert back() == ("stamp", j.mapview().stamp)
    assert back() == ("grid",)
    j.tap(("tab", "music"))
    _frames(ws, drv, 2)
    j._focus_on(("hear",))
    assert back() == ("tab", "music")


def test_the_letters_do_on_the_big_page_what_they_do_on_the_small(junior):
    """`Junior.page_keys`: X the Map's eraser and back, Z undoes a picture's
    pixel, H hears the song, P plays."""
    ws, drv = junior
    j = _j(ws)

    class _Pad:
        def __init__(self, name="", typed=0):
            self.typed = typed
            self.pressed = lambda n: n == name
            self.held = lambda n: False
    j.tap(("tab", "map"))
    _frames(ws, drv, 2)
    was = j.mapview().stamp
    j.handle_input(_Pad("x"))
    assert j.mapview().stamp == K.ERASE
    j.handle_input(_Pad("x"))
    assert j.mapview().stamp == was
    j.tap(("tab", "paint"))
    _frames(ws, drv, 2)
    tool = j.paintview().tool
    j.handle_input(_Pad("x"))
    assert j.paintview().tool != tool
    j.paintview().tool = "pen"
    n = len(_steps(ws))
    j.paintview().pen_down()
    j._pen_up()
    assert len(_steps(ws)) == n + 1
    j.handle_input(_Pad(typed=ord("z")))
    assert j.can_undo(True)
    j.tap(("tab", "music"))
    _frames(ws, drv, 2)
    j.handle_input(_Pad(typed=ord("h")))
    assert j.musicview().heard
    j.handle_input(_Pad(typed=ord("h")))
    assert not j.musicview().heard


def test_the_bubbles_x_hides_the_levels_hints_and_a_tap_on_moy_brings_them_back(junior):
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    _restart(ws, drv, 3)
    _tap(ws, drv, lambda t: t == ("hintx",))
    assert j.hints.current() is None
    _restart(ws, drv, 6)
    assert j.hints.current() is None
    _tap(ws, drv, lambda t: t == ("moy",))
    assert j.hints.current() is not None


def test_a_level_whose_earlier_fix_is_missing_shows_that_levels_hint_first(junior):
    """§4.3: Level 3 needs Level 2's jump; Level 7 needs Level 6's flag."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(2)
    _frames(ws, drv, 3)
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 1, 1)                 # the jump's, not the wall's
    _jump(ws, drv)
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 2, 1)
    j.play_level(6)
    _frames(ws, drv, 3)
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 5, 1)


def test_catch_the_stars_opens_in_junior_and_its_goal_is_the_score(tmp_path):
    """The second starter (§3.14): Junior opens it on Level 2, its pages
    read whole, its rise of score is progress, and the game moving on
    beats a level wherever Moy stands; all its stars are the badge."""
    import test_catch_the_stars
    test_catch_the_stars.stock(tmp_path)
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    cart = [c for c in ws.carts.all if c.get("title") == "Catch the Stars"][0]
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    _frames(ws, drv)
    j = _j(ws)
    hn = j.hints
    assert ws.editor_app.junior and j.hero() == "moy" and hn.goal() == "score"
    assert j.level == 1                               # a fresh copy: Level 2
    assert R.unreadable(j.program()) is None
    assert [b["p"]["var"] for b in R.counters(j.program())] == ["score", "hearts"]
    hn.stall = 10.0
    ws.ns["score"] += 1
    _frames(ws, drv, 1)
    assert hn.stall < 1.0                             # a point is progress
    awarded = []
    ws.ach.award = lambda a: awarded.append(a)
    for n in (1, 2):
        j.play_level(n)
        _frames(ws, drv, 2)
        things(ws, "moy")[0].x = n * 160 + 40                    # nowhere near the right edge
        ws.ns["next_level"]()
        _frames(ws, drv, 2)
    assert hn.stars() == {1, 2} and awarded == [Hn.BADGE]


def test_restarts_in_a_rush_are_the_runaway_hint_pointing_at_undo(junior):
    ws, drv = junior
    j = _j(ws)
    _jump(ws, drv)                                  # an edit, so Undo is there
    for _ in range(3):
        ws.ns["restart"]()
        _frames(ws, drv, 1)
    assert j.hints.current()[0] == Hn.RUNAWAY_K
    j.hints.stage = 2
    _frames(ws, drv, 1)
    assert [t for r, t in j._targets if r == j.hints.pointed()[0]][0] == ("undo", False)


def test_a_level_beaten_earns_its_star_and_all_six_the_badge(junior):
    ws, drv = junior
    j = _j(ws)
    hn = j.hints
    awarded = []
    ws.ach.award = lambda a: awarded.append(a)
    for n in range(6):
        j.play_level(n)
        _frames(ws, drv, 2)
        # Moy in the level's right quarter as the game moves on
        things(ws, "moy")[0].x = n * 160 + 140
        _frames(ws, drv, 2)
        ws.ns["next_level"]()
        _frames(ws, drv, 2)
    assert hn.stars() == {1, 2, 3, 4, 5}                          # Level 1 earns none
    assert ws.system.get(Hn.STARS)[ws.cart["path"]] == [1, 2, 3, 4, 5]
    # "always -> next level" from the start moves the game on but beats nothing
    j.play_level(6)
    _frames(ws, drv, 2)
    assert not awarded
    things(ws, "moy")[0].x = 140                                             # level 7: the second row of screens
    _frames(ws, drv, 2)
    ws.ns["next_level"]()                                         # the last: YOU WIN
    _frames(ws, drv, 2)
    assert ws.ns["won"] == 1                                      # read as moving on
    assert hn.finished() and awarded == [Hn.BADGE]
    _tap(ws, drv, lambda t: t == ("tab", "map"))
    _shot(ws, "map-stars")


def test_the_first_open_shows_the_card_until_the_first_tap(junior):
    """A copy with no star opens with the card (§4.5): the cart's wrench
    sign and an empty star for each of the six challenges, until the first
    tap anywhere; a copy with a star opens without it."""
    ws, drv = junior
    j = _j(ws)
    assert j.hints.card and j.hints.card_tile() == 15
    _rect(ws, lambda t: t == ("card",))
    _shot(ws, "card")
    _tap(ws, drv, lambda t: t == ("tab", "map"))
    assert not j.hints.card and j.tab == "map"         # the tap did its own thing too
    assert not [t for _r, t in j._targets if t == ("card",)]
    j.hints.star(1)
    j.hints.opened()
    assert not j.hints.card


def test_the_sixth_star_is_you_made_a_game_and_then_the_free_level_pulses(junior):
    """The last star (§4.5): Moy jumps with every star lit, the cover
    becomes the child's Level 1, and then the bubble offers Play and the
    free level, which pulses on the Map until a level is made after the
    ladder (§3.10)."""
    ws, drv = junior
    from runtime import moy_carts
    j = _j(ws)
    hn = j.hints
    path = ws.cart["path"]
    m = j.mapview()
    m.stamp = "coin"
    m.put(0, 3, 12)                         # a coin on Level 1, by Moy's start
    m.commit()
    _tap(ws, drv, lambda t: t == ("tab", "rules"))
    for n in range(1, 7):
        assert not hn.free()
        hn.star(n)
    assert hn.finished() and hn.made > 0 and hn.free()
    _frames(ws, drv, 2)
    _rect(ws, lambda t: t == ("card",))
    _shot(ws, "made")
    w, h, pix = moy_carts.decode_cover(moy_carts.load_cover(path))
    sq = m.snapshot(0, 0, 120 - 64, 64)
    assert bytes(pix[y * 128 + x] for y in range(0, 128, 2) for x in range(0, 128, 2)) \
        == bytes(sq)
    sky = j.kinds().sky_ink()
    assert any(sq[(40 + y) * 64 + 24 + x] != sky for y in range(8) for x in range(8))  # the coin
    hn.made = 0.0
    _frames(ws, drv, 2)
    _shot(ws, "free")
    _tap(ws, drv, lambda t: t == ("free",))
    assert j.tab == "map" and hn.free()
    j.play_level(6)                         # the pages' window at its end
    _frames(ws, drv, 2)
    _shot(ws, "free-map")
    _tap(ws, drv, lambda t: t == ("level", -1))
    assert m.count() == 8 and not hn.free()


def test_play_full_screen_counts_and_a_level_beaten_there_earns_its_star(junior):
    """Junior's Play holds the game full screen, where Junior's frame is not
    drawn: its hints still read the run (§4.1), so a stall there raises the
    hint the child sees on coming back, and a level beaten there has its
    star."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    _tap(ws, drv, lambda t: t == ("play",))
    assert ws.wm.windows["desktop"].own and not ws.editor_app.playing()
    _restart(ws, drv, 3)
    assert j.hints.current() == (Hn.LEVEL, 1, 1)
    things(ws, "moy")[0].x = 160 + 140
    _frames(ws, drv, 2)
    ws.ns["next_level"]()
    _frames(ws, drv, 2)
    assert j.hints.stars() == {1}
    drv.escape()
    _frames(ws, drv, 2)
    assert ws.editor_app.playing() and j.level == 2


def test_the_docked_game_is_watched_while_junior_draws_nothing(junior):
    """Junior's page draws only as something on it changes, so what reads the
    run is a tick's: with nothing marking the page dirty, the hint comes and
    the level the game goes on to is Junior's."""
    ws, drv = junior
    j = _j(ws)
    j.play_level(1)
    _frames(ws, drv, 3)
    ws.wm.move_focus("desktop")
    clock = j.hints.clock
    for _ in range(30):
        drv.frame(DT)
    assert j.hints.clock > clock + 0.9
    ws.ns["next_level"]()
    drv.frame(DT)
    drv.frame(DT)
    assert j.level == 2


def test_play_on_a_desk_with_no_windows_is_watched_too(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1)
    assert not hasattr(ws.wm, "dock")
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Moy's Jump"))
    _frames(ws, drv, 4)
    j = _j(ws)
    ws.editor_app.junior_play()
    _frames(ws, drv, 4)
    assert ws.wm.top_kind() == "desktop" and ws.editor_app.junior_runs()
    clock = j.hints.clock
    _frames(ws, drv, 30)
    assert j.hints.clock > clock + 0.9


def test_every_tile_has_its_picture_and_a_button_wears_the_input_in_use(junior):
    """Every trigger and action a page offers, the rail's tabs and the row's
    marks have a picture in colour (runtime/editors/junior_pics.py). A
    button trigger wears the control of the input in use, and its key cap's
    legend is the key the hints name for that button (`ui_draw.game_key`),
    or under touch the letter the touch pad's button wears."""
    from runtime import junior as J, touch_pad, ui_draw
    from runtime.host_canvas import make_system_canvas
    ws, drv = junior
    j = ws.editor_desk.junior_view()
    prog = ws.block_ui.blocks_ed.program
    pics = j.pics
    for key in R.triggers(prog, "moy", ["coin"]) + ["touch:coin"]:
        kind, _c, _a = key.partition(":")
        if kind != "reach":              # a counter's: its own picture (§2.4)
            assert pics.has(kind if kind in ("bump", "touch") else key), key
    for name in [a for a in R.ACTIONS if not a.startswith("move:")]:
        assert pics.has(name), name
    for name in list(J._PIC.values()) + list(J._MARK):
        assert pics.has(name), name
    th = ws.theme_colors
    was = ui_draw.input_kind()
    faces = {}
    try:
        for i, kind in enumerate(ui_draw.INPUTS):
            ui_draw.input_kind(kind)
            cv = make_system_canvas(64, 64)
            j._when(cv, th, "press:a", (0, 0, 60, 60), 1, words=False)
            faces[kind] = bytes(cv._buf)
            want = ui_draw.game_key("a", kind) or touch_pad.letter("a")
            assert pics._legend_rects(i)["a"] == pics._legends[want], kind
            if kind == "tdeck":
                assert pics._legend_rects(i)["left"] == pics._legends["A"]
    finally:
        ui_draw.input_kind(was)
    assert len(set(faces.values())) == len(faces), "each input its own face"


@pytest.mark.parametrize("slug", ["moybyte.moys_jump", "moybyte.catch_the_stars"])
def test_the_starters_moy_is_the_level_pictures_moy(slug):
    """A starter's standing Moy (sprite 1) is the Map tab picture's Moy
    (junior_art.MOY inside its outline), the black of the picture navy in the
    sprite, whose black is clear: one likeness of the system menu's Moy at
    eight pixels."""
    sys.path.insert(0, str(ROOT / "native" / "moy_ui" / "icons" / "junior"))
    try:
        import junior_art as art
    finally:
        sys.path.pop(0)
    p = art.Px()
    art.moy(p, 1, 1)
    want = ["".join("0" if c is None else "1" if c == 0 else "%x" % c for c in row[:8])
            for row in p.g[:8]]
    rows = (ROOT / "system_carts" / (slug + ".moy") / "sprites.moygfx").read_text().split()
    assert [r[8:16] for r in rows[:8]] == want


def test_a_desks_pause_card_fixes_the_game_in_junior_but_over_its_own_frame(junior):
    ws, drv = junior
    ws.wm.move_focus("desktop")                 # the game in Junior's frame has the keys
    _frames(ws, drv)
    ws.system_key()
    _frames(ws, drv)
    assert ws.pause.open and "Fix in Junior" not in ws.pause.rows
    ws.system_key()
    ws.home.go_home()
    ws.wm.enter_console()
    _frames(ws, drv)
    ws.open(ws.home.starter())
    _frames(ws, drv, 6)
    ws.run.player.ns["level"] = 1
    ws.system_key()
    _frames(ws, drv)
    assert ws.pause.rows[:2] == ("Fix in Junior", "Resume") and ws.pause.pics is None
    ws.pause.choose(0)
    _frames(ws, drv, 6)
    j = _j(ws)
    assert ws.editor_app.junior and j.level == 1 and j.hints.current() == ("level", 1, 2)


def _steps(ws):
    """What each of Junior's steps the open cart's journal keeps lands on."""
    return [tuple(e["note"]) for e in moy_journal.journal_list(ws.cart["path"]) if e.get("note")]


def _whole(ws):
    """What a cart's folder holds, by file."""
    top = Path(ws.cart["path"])
    return {str(p.relative_to(top)): p.read_bytes() for p in sorted(top.rglob("*"))
            if p.is_file() and not p.name.startswith(".")}


def _edited(ws, drv):
    """A step of each kind a page keeps: a cell, a solid switch, a stroke and a rule."""
    j = _j(ws)
    j.stamp_at((3, 10))
    j.solid("coin")
    j.did(j.mapview().put(0, 5, 10))
    _frames(ws, drv)
    assert len(_steps(ws)) >= 3 and _steps(ws)[-2][0] == "kinds"
    j.pick = {"kind": "when", "strip": 0, "tile": -1}
    return j


@pytest.mark.parametrize("how", ["another", "again"])
def test_undo_never_leaves_the_game_it_is_in(junior, how):
    """A step is its cart's: another game opened, Undo, Redo and an open
    picker have nothing of before; the same one again, its steps are there
    still, back to the game as it was first opened, and forward."""
    ws, drv = junior
    first = ws.cart
    level = lambda: (bytes(ws.run.project.flags), bytes(ws.run.project.tilemap.cells), _j(ws).program())
    shipped = json.dumps(level()[2]), level()[:2]
    j = _edited(ws, drv)
    made = level()
    j.undo()                                    # and one to redo
    j.pick = {"kind": "when", "strip": 0, "tile": -1}
    if how == "another":
        ws.home.new_kind("junior")
    else:
        ws.home.go_home()
        _frames(ws, drv)
        ws.open_in_editor(first)
    _frames(ws, drv, 8)
    assert _j(ws) is j and j.pick is None
    assert (ws.cart["path"] == first["path"]) == (how == "again")
    if how == "another":
        assert not j.can_undo() and not j.can_undo(True)
        was, old = _whole(ws), level()
        for redo in (False, True):
            assert not j.undo(redo)
            _frames(ws, drv)
        assert _whole(ws) == was and level() == old
        return
    assert j.undo(True) and level() == made and not j.can_undo(True)
    while j.can_undo():
        assert j.undo()
        _frames(ws, drv, 2)
    assert level()[:2] == shipped[1] and level()[2] == json.loads(shipped[0])


def test_undo_before_the_first_picture_of_another_game_steps_nothing_of_before(junior):
    ws, drv = junior
    j = _edited(ws, drv)
    ws.home.new_kind("junior")
    flags = bytes(ws.run.project.flags)
    j.undo()
    assert bytes(ws.run.project.flags) == flags and not j.can_undo(True)
