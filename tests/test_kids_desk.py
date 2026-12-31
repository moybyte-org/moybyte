"""The kids desk (#354 step 3, owner 2026-11-30): a preset, not a policy.

Offered at the end of the setup (runtime/system/setup_ui.py's `kids` step)
and turned off by Settings' plain Grown-up desk row: Paint, Music, My Art and the
Handbook (on Start here) on the home and the desk, Make where Editor Junior is (owner, 2026-12-01: a
player-style board's kids desk plays, the browser makes), a new make an
empty game in Junior, and Settings' harmless rows alone (owner, 2026-12-04). Every test
drives the console's own verbs on the P4's desk and the T-Deck's 320x240."""

import json
import os

import pytest

from runtime import blocks
from runtime import host_app
from runtime import moy_carts
from runtime import setup_ui
from runtime import uitree as ui
from ws_helpers import ship_shelf
from new_picker import new_rows, pick_new

DT = 1 / 30
KIDS = ["Paint", "Music", "My Art", "Handbook"]


def _ws(tmp_path, board, setup=False):
    if board == "p4":
        ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600), font_scale=1,
                                        windowed=True, panel_diagonal_in=7.0, setup=setup)
    elif board == "guition_p4":
        ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(800, 1280), font_scale=1,
                                        windowed=True, panel_diagonal_in=10.1, setup=setup)
    elif board == "guition_s3":
        ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(320, 480),
                                        panel_diagonal_in=3.5, setup=setup)
    else:
        ws = host_app.build_workstation(str(tmp_path / "carts"), setup=setup)
    ship_shelf(ws, "device")
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    return ws, drv


def _titles(ws, tab):
    return [c.get("title") for c in ws.home.launcher_items(ws.carts.all, tab) if c.get("path")]


@pytest.mark.parametrize("board", ["p4", "tdeck"])
def test_the_kids_desk_shows_its_apps_and_the_grown_up_desk_gives_back_the_rest(tmp_path, board):
    ws, _drv = _ws(tmp_path, board)
    apps, games = _titles(ws, "apps"), _titles(ws, "games")
    assert len(apps) > len(KIDS) and "My Art" not in apps
    ws.toggles.set_kids_desk(True)
    assert ws.who.kids and ws.system.get("kids_desk")
    assert _titles(ws, "apps") == KIDS
    assert _titles(ws, "games") == games, "Play keeps every game"
    ws.toggles.set_kids_desk(False)
    assert not ws.who.kids and ws.system.get("kids_desk") is None
    assert _titles(ws, "apps") == apps


def test_the_desk_column_holds_play_projects_and_the_kids_apps(tmp_path):
    ws, drv = _ws(tmp_path, "p4")
    ws.home.open_desk()
    desk = ws.wm._backdrop_layer
    before = [k for k, _l, _c in desk._icon_catalog()]
    ws.toggles.set_kids_desk(True)
    drv.frame(DT)
    assert [k for k, _l, _c in desk._icon_catalog()] == ["play", "projects", "artwork", "jukebox", "myart", "handbook"]
    assert [r[0] for r in desk._icon_rects()][-1] == "handbook", "the column was laid out again"
    ws.toggles.set_kids_desk(False)
    assert [k for k, _l, _c in desk._icon_catalog()] == before


@pytest.mark.parametrize("board", ["p4", "tdeck"])
def test_the_kids_desk_opens_the_handbook_on_start_here(tmp_path, board):
    """Owner, 2026-12-12: kids have the Handbook too. Its tile (the desk's
    column on the P4, the home's Apps tab on the T-Deck) opens it on Start
    here's first page, wherever a grown-up left it."""
    import handbook_app as H
    ws, drv = _ws(tmp_path, board)
    book = ws.app("handbook")
    assert ws.spine.open_app(book)
    book.show("v.circ", deep=False)                      # left on the Verb reference
    drv.frame(DT)
    assert H.s.part == "lookup"
    if board == "p4":
        ws.wm.close_window_kind("handbook")
    else:
        ws.leave_surface("handbook")
    ws.toggles.set_kids_desk(True)
    if board == "p4":
        ws.home.open_desk()
        drv.frame(DT)
        ws.wm._backdrop_layer._open_icon("handbook")
    else:
        ws.home.set_home_tab("apps")
        drv.frame(DT)
        ws.open(next(c for c in ws.launcher.items if c.get("title") == "Handbook"))
    for _ in range(3):
        drv.frame(DT)
    assert ws.wm.input_kind() == "handbook"
    assert H.s.part == "learn" and H.s.pid == H.book().pages("start")[0] and H.s.title == "Hello!"


def test_make_on_the_kids_desk_lists_games_and_what_the_kid_made(tmp_path):
    """Not Calc, Notes or Wallpaper; the kid's own copy of one stays."""
    ws, _drv = _ws(tmp_path, "p4")
    rest = {"Calc", "Notes", "Wallpaper"}
    assert rest <= set(_titles(ws, "make"))
    ws.home.open_projects()
    ws.toggles.set_kids_desk(True)
    got = _titles(ws, "make")
    assert got[0] == "Moy's Jump" and "Brick Siege" in got and not rest & set(got)
    assert not rest & {c.get("title") for c in ws.projects_grid.items}, "the open Projects follows"
    ws.carts.dup(next(c for c in ws.carts.all if c.get("title") == "Calc"))
    assert "Calc copy" in _titles(ws, "make")


def test_a_new_make_on_the_kids_desk_is_an_empty_game_in_junior(tmp_path):
    """Owner, 2026-12-04: "+ New" makes a new, empty project that opens in an
    empty Junior, its card worded for what it makes: one level of plain sky,
    and the blocks that show what the kid puts there."""
    ws, _drv = _ws(tmp_path, "p4")
    ws.toggles.set_kids_desk(True)
    ws.home.set_home_tab("make")
    new = ws.launcher.items[0]
    assert new["type"] == "new" and new["title"] == "New game"
    ws.home.new_cart_and_edit()
    assert ws.cart["title"] == "New Game" and ws.carts.is_own(ws.cart)
    assert ws.editor_app.junior_for(), "it opens in Editor Junior"
    tree = moy_carts.load(ws.cart["path"])["blocks"]
    assert tree.pop("made") and tree == blocks.level_program(160, 120)
    assert moy_carts.junior_of(ws.cart["path"]) == {"hero": "hero", "screens": 3}, "no challenges"
    j = ws.editor_desk.junior_view()
    assert j.mapview().count() == 1 and j.mapview().scene(0).rows == []
    assert j.tags() == [] and all(j.shown_pages()) and j.strips() == [], "no things, no rules"
    ws.toggles.set_kids_desk(False)
    ws.home.set_home_tab("make")
    assert ws.launcher.items[0]["title"] == "New"


def _open_game(tmp_path):
    """A new empty game open in Junior: (console, driver, its Junior)."""
    ws, drv = _ws(tmp_path, "p4")
    ws.toggles.set_kids_desk(True)
    ws.home.new_cart_and_edit()
    for _ in range(6):
        drv.frame(DT)
    return ws, drv, ws.editor_desk.junior_view()


def test_moys_first_step_goes_when_tapped_away_and_never_comes_back(tmp_path):
    ws, drv, j = _open_game(tmp_path)
    path = ws.cart["path"]
    assert j.hints.current() == ("first", 0, 2)
    j.tap(("hintx",))
    drv.frame(DT)
    assert j.hints.current() is None, "nobody is drawn to put on the level"
    ws.home.go_home()
    ws.open_in_editor(next(c for c in ws.carts.all if c["path"] == path))
    for _ in range(6):
        drv.frame(DT)
    assert ws.editor_desk.junior_view().hints.current() is None
    from runtime import junior_hints
    junior_hints.forget(ws.system, path)
    ws.mark_dirty()
    drv.frame(DT)
    assert ws.editor_desk.junior_view().hints.current() == ("first", 0, 2)


def test_the_first_steps_come_back_when_nobody_is_left_on_a_level(tmp_path):
    """Placed and then rubbed out, deleted or undone: the steps say again
    what is missing, though they were done or tapped away before."""
    from runtime import junior_kinds as K
    from test_level_body import Game
    g = Game(tmp_path)
    hn = g.j.hints
    g.j.tap(("hintx",))
    g.frames(2)
    assert hn.step is None and hn.current() is None
    g.stamp(K.ERASE, [(2, 12)])
    g.frames(2)
    assert hn.step == 1, "the hero is drawn, and stands nowhere"
    g.stamp("hero", [(2, 12)])
    g.rule("hero", "held:lr", "walk")
    g.frames(2)
    assert hn.step is None
    g.j.delete_kind("hero")
    g.j.tap(("tab", "paint"))
    g.frames(2)
    assert hn.step == 0, "nobody is drawn"
    g.j.tap(("hintx",))
    g.frames(4)
    assert hn.step is None


def test_the_first_steps_stay_out_of_a_game_with_challenges(tmp_path):
    ws, drv, j = _open_game(tmp_path)
    assert j.hints.current() == ("first", 0, 2)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Moy's Jump"))
    for _ in range(6):
        drv.frame(DT)
    j = ws.editor_desk.junior_view()
    assert j.hints.challenges() and j.hints.step is None


def test_every_level_of_a_new_game_plays_its_own_screen(tmp_path):
    """A level is added with what the kid has made, so with nothing; the
    frame shows its screen of the map, past the first row of six too."""
    ws, drv, j = _open_game(tmp_path)
    m = j.mapview()
    for n in range(1, 8):
        assert m.add_level()[:2] == ("map", n)
        assert m.scene(n).rows == [] and m.tiles(n) == set(), "no blank ground, no blank flag"
    for n in (0, 5, 6, 7):
        j.play_level(n)
        for _ in range(4):
            drv.frame(DT)
        ns = ws.run.player.ns
        ox, oy = m.origin(n)
        assert (ns["level"], ns["level_x"], ns["level_y"]) == (n, ox * 8, oy * 8)
        assert ws.run.player.cart_error is None


def test_an_empty_junior_game_made_before_gets_the_blocks_that_show_it(tmp_path):
    ws, drv = _ws(tmp_path, "p4")
    old = moy_carts.create("Old Game", ws.carts_root, src="", type="game",
                           vendor_kept={"editor": "junior"})
    moy_carts.save_blocks(old, blocks.empty_program())
    ws.carts.rescan()
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Old Game"))
    for _ in range(6):
        drv.frame(DT)
    tree = moy_carts.load(ws.cart["path"])["blocks"]
    assert tree.pop("made") and tree == blocks.level_program(320, 240)
    assert ws.editor_desk.junior_view().mapview().count() == 1
    assert ws.run.player.cart_error is None and "level_x" in ws.run.player.ns


def _small_game(ws, hero="t32"):
    """A Junior game made while a new one had only the blocks that draw a
    level (before 2026-12-25), a child's thing, rules, sky and counter in it."""
    def b(t, *body, **p):
        return blocks.make_block(t, p, body)
    level = b("var", var="level")
    prog = {
        "vars": ["level", "started", "level_x", "level_y", "counter"],
        "scripts": [
            b("on_start"),
            b("on_update", b("call", name="open_level")),
            b("on_draw", b("see_through", color="black"), b("cls", color="pink"),
              b("draw_image", name="backdrop", x=0, y=0),
              b("set_var", var="level_x", value=b("op_mul", a=level, b=160)),
              b("camera", x=b("var", var="level_x"), y=0), b("draw_map"), b("draw_scene"),
              b("camera", x=0, y=0),
              b("counter", var="counter", pic=32, show="number", x=2, y=2, start=0))],
        "procs": [b("proc_def", b("if", b("set_var", var="started", value=1),
                                  cond=b("op_eq", a=b("var", var="started"), b=0)),
                    name="open_level")],
        "objects": [{"tag": hero, "scripts": [b("on_start"), b(
            "on_update", b("if", b("actor_move", dir="right", n=2), cond=b("btn", dir="right")))]}],
    }
    old = moy_carts.create("Old Game", ws.carts_root, src="", type="game", canvas=(160, 120),
                           scenes={"level1": '[{"tag": "%s", "tile": 32, "x": 8, "y": 64, "flip": 0}]'
                                   % hero}, vendor_kept={"editor": "junior"})
    assert moy_carts.save_blocks(old, prog)[0] == moy_carts.SAVE_OK
    ws.carts.rescan()
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Old Game"))


def test_a_junior_game_with_only_a_level_gets_the_blocks_behind_the_tiles(tmp_path):
    """What the child made stays: the thing and its rule, the sky and the
    counter. The thing a key moves is the hero."""
    from runtime import junior_rules as R
    ws, drv = _ws(tmp_path, "p4")
    _small_game(ws)
    for _ in range(6):
        drv.frame(DT)
    j = ws.editor_desk.junior_view()
    prog = j.program()
    assert j.hero() == "t32" and moy_carts.junior_of(ws.cart["path"]) == {"hero": "t32", "screens": 3}
    assert ws.cart["fps"] == 60
    assert [R.action_of(prog, a) for s in R.strips(prog, "t32") for a in s.acts] == ["move:right"]
    assert {"walk", "jump", "fall", "again", "next", "plus:counter"} <= set(R.actions(prog, "t32", "t32"))
    assert j.kinds().sky() == "pink" and R.unreadable(prog) is None
    draw = next(s for s in prog["scripts"] if s["t"] == "on_draw")["c"]
    assert [b["t"] for b in draw] == ["see_through", "cls", "call", "call", "counter"]
    a = next(iter(ws.run.player.world.each("t32")))
    was = a.x
    ws.wm.move_focus("desktop")
    for _ in range(12):
        drv.hold("right", True)
        drv.frame(DT)
    assert a.x > was and ws.run.player.cart_error is None
    assert j._give_blocks() is None and j.program() is prog, "once"


def test_a_new_make_on_the_full_desk_is_a_fresh_game(tmp_path):
    ws, _drv = _ws(tmp_path, "p4")
    ws.home.new_cart_and_edit()
    assert new_rows(ws) == ["Junior game", "Python game", "Lua game"]
    pick_new(ws)
    assert ws.cart["title"] == "New Cart"


@pytest.mark.parametrize("board", ["guition_p4", "p4"])
def test_the_kids_desk_scales_nothing(tmp_path, board):
    """Owner, 2026-12-04: no larger text size on the kids desk; its row is
    the preset alone."""
    ws, _drv = _ws(tmp_path, board)
    fs, cs, cls = ws.look.font_scale, ws.look.chrome_scale, ws.metric_class
    ws.toggles.set_kids_desk(True)
    assert ws.system.get("kids_desk") is True
    assert (ws.look.font_scale, ws.look.chrome_scale, ws.metric_class) == (fs, cs, cls)
    ws.toggles.set_kids_desk(False)
    assert ws.system.get("kids_desk") is None and ws.look.font_scale == fs


@pytest.mark.parametrize("board", ["p4", "tdeck", "guition_p4"])
def test_the_kids_desk_home_is_its_big_tiles_filling_the_home(tmp_path, board):
    """Owner, 2026-12-04: larger touch targets, the kids desk's few apps as
    big tiles on the home -- its own arrangement, not a scale: the icons as
    big as the home's band holds its four apps across: four on the P4's wide
    glass, three on the T-Deck's (the fourth a row of its own) and two on the
    Guition P4's tall one."""
    ws, drv = _ws(tmp_path, board)
    before = type(ws.launcher)
    ws.toggles.set_kids_desk(True)
    if board != "tdeck":
        ws.home.open_library()          # the desk's full-screen home
    ws.home.set_home_tab("apps")
    for _ in range(3):
        drv.frame(DT)
    lw = ws.launcher
    assert type(lw).__name__ == "KidsHome" and lw.tab == "apps"
    c = lw._cells()
    band = c.band
    cols = {"p4": 4, "tdeck": 3, "guition_p4": 2}[board]
    assert c.cols == cols and len(lw.items) == 4
    # the tiles fill the band across, and a whole row shows in it
    assert cols * c.px >= band[2] * 3 // 4 and c.side < band[3]
    for i in range(cols):
        r = lw.tile_rect(i)
        assert r is not None and r[2] == r[3] >= c.side and band[1] <= r[1]
    # Home style is not the kids desk's to change, and the layout's pick leaves its home
    ws.look.apply_layout()
    assert type(ws.launcher).__name__ == "KidsHome"
    ws.toggles.set_kids_desk(False)
    assert type(ws.launcher) is before


def test_the_kids_desk_boots_into_its_home(tmp_path):
    ws, _drv = _ws(tmp_path, "tdeck")
    ws.toggles.set_kids_desk(True)
    ws.prefs.write_now()                    # the reboot's way out
    again, _drv2 = _ws(tmp_path, "tdeck")
    assert type(again.launcher).__name__ == "KidsHome"


def test_the_kids_desk_is_kept_across_a_boot(tmp_path):
    ws, _drv = _ws(tmp_path, "tdeck")
    ws.toggles.set_kids_desk(True)
    ws.prefs.write_now()                    # the reboot's way out
    again, _drv2 = _ws(tmp_path, "tdeck")
    assert again.who.kids and _titles(again, "apps") == KIDS


def _stops(ws, drv):
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    return set(ws.settings_layer.rows.engine.stop_kinds())


@pytest.mark.parametrize("board", ["p4", "tdeck"])
def test_settings_on_the_kids_desk_shows_its_harmless_rows_and_the_grown_up_desk(tmp_path, board):
    """Owner, 2026-12-04: "it still needs non destructive settings eg
    appearance". One Settings, its rows filtered by the preset."""
    ws, drv = _ws(tmp_path, board)
    ws.open_settings()
    full = _stops(ws, drv)
    assert "access/section" in full and "dev/section" in full and "grown_up" not in full
    ws.settings_layer.show_row("password")
    access_stops = _stops(ws, drv)
    assert "kids_on" in access_stops and "password" in access_stops
    ws.settings_layer.rows.back()
    ws.toggles.set_kids_desk(True)
    kids = _stops(ws, drv)
    assert "grown_up" in kids and "volume" in kids and "look/section" in kids
    for row in ("wifi", "access/section", "updates/section", "dev/section", "kids_on"):
        assert row not in kids, row
    ws.settings_layer.show_row("appearance")
    look_kids = _stops(ws, drv)
    assert "appearance" in look_kids and "home_style" not in look_kids
    ws.settings_layer.rows.back()
    ws.toggles.set_kids_desk(False)
    if ws.settings_layer.rows.two:
        ws.settings_layer.show_row("volume")
    assert _stops(ws, drv) == full


@pytest.mark.parametrize("board", ["p4", "tdeck"])
def test_settings_rows_on_the_kids_desk_are_a_fingers(tmp_path, board):
    """Owner, 2026-12-04: taller rows on the kids desk's Settings, the rows
    a board's tap floor gives (moy_ui.h's MOY_UI_TAP_ROW, 36 px)."""
    ws, drv = _ws(tmp_path, board)
    ws.open_settings()
    ws.settings_layer.show_row("appearance")
    _stops(ws, drv)
    host = ws.settings_layer._host
    before = host.box("appearance")[3]
    ws.toggles.set_kids_desk(True)
    _stops(ws, drv)
    assert before < 36 <= host.box("appearance")[3]
    ws.toggles.set_kids_desk(False)
    _stops(ws, drv)
    assert host.box("appearance")[3] == before


def test_setup_offers_the_kids_desk_and_ends_on_moys_jump_played(tmp_path):
    ws, drv = _ws(tmp_path, "tdeck", setup=True)
    for _ in range(5):
        drv.frame(DT)
    sl = ws.settings_layer
    order = sl.setup.order
    assert order[-2:] == ["kids", "make"]
    eng = sl.setup.engine

    def kids(on):
        def run():
            setup_ui.s.kids = on
            setup_ui.kids_set()
        eng.run(run)
        ui.commit(eng)
    kids(True)
    assert ws.who.kids and sl.setup.order == order
    eng.run(setup_ui.play)
    ui.commit(eng)
    for _ in range(5):
        drv.frame(DT)
    assert ws.screen == "desktop" and ws.cart["path"] == ws.home.starter()["path"]
    assert not any(ws.carts.is_own(c) for c in ws.carts.all), "played, no copy made"


def test_setup_on_the_desk_keeps_make_with_the_kids_desk(tmp_path):
    ws, drv = _ws(tmp_path, "p4", setup=True)
    for _ in range(5):
        drv.frame(DT)
    sl = ws.settings_layer
    eng = sl.setup.engine

    def run():
        setup_ui.s.kids = True
        setup_ui.kids_set()
    eng.run(run)
    ui.commit(eng)
    assert ws.who.kids and sl.setup.order[-2:] == ["kids", "make"]


def test_the_kids_desk_deletes_what_the_kid_made_and_no_built_in(tmp_path):
    """Get Carts, which brings a built-in back, is hidden on the kids desk:
    Make offers Delete on the kid's own alone, and it asks first."""
    ws, drv = _ws(tmp_path, "p4")
    ws.cart_own = "cart-index.json"             # a console whose Get Carts can bring one back
    quest = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.coin_quest.moy"))
    mine = ws.carts.dup(quest)
    assert ws.carts.deletable(quest) and ws.carts.deletable(mine)
    ws.toggles.set_kids_desk(True)
    built_in = [c["title"] for c in ws.carts.all if not ws.carts.is_own(c) and ws.carts.deletable(c)]
    assert built_in == []
    ws.home.set_home_tab("make")
    grid, layer = ws.launcher, ws.launcher_layer
    verbs = {}
    for i, it in enumerate(grid.items):
        grid.sel = i
        verbs[it.get("path")] = layer.zone_verbs()
    assert "delete" not in verbs[quest["path"]] and "delete" in verbs[mine["path"]]
    ws.home.select_cart(mine)
    layer._do_verb("delete")
    drv.frame(DT)
    assert ws.confirm.open and any(c["path"] == mine["path"] for c in ws.carts.all), "it asks"


BOARDS = ["tdeck", "guition_s3", "p4"]


@pytest.mark.parametrize("board", BOARDS)
def test_the_kids_home_changes_every_game_the_grown_up_home_does(tmp_path, board):
    ws, _drv = _ws(tmp_path, board)
    jump = ws.home.starter()
    own = ws.carts.dup(jump)
    quest = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.coin_quest.moy"))
    layer = ws.launcher_layer

    def offered():
        got = []
        for c in (jump, own, quest):
            ws.home.select_cart(c)
            grid = ws.launcher
            got.append((layer.zone_verbs(), layer.card_verbs(), grid._meta(grid.selected())))
        return got
    grown_up = offered()
    ws.toggles.set_kids_desk(True)
    kids = offered()
    assert kids == grown_up and all("change" in zone for zone, _card, _words in kids)


@pytest.mark.parametrize("board", BOARDS)
def test_the_kids_home_has_make_and_an_empty_mines_new(tmp_path, board):
    ws, _drv = _ws(tmp_path, board)
    ws.home.set_home_tab("make")
    ws.toggles.set_kids_desk(True)
    assert ws.launcher.tab == "make" and ws.launcher.items[0]["type"] == "new"
    ws.home.set_home_tab("mine")
    assert [c["title"] for c in ws.launcher.items] == ["New game"]


@pytest.mark.parametrize("board", ["tdeck", "guition_s3"])
def test_a_kids_handhelds_change_and_new_open_junior(tmp_path, board):
    ws, drv = _ws(tmp_path, board)
    ws.toggles.set_kids_desk(True)

    def in_junior():
        for _ in range(6):
            drv.frame(DT)
        ed = ws.editor_app
        return ws.screen == "menu" and ed.junior and ws.cart_error is None
    ws.home.select_cart(ws.home.starter())
    ws.home.change_selected()
    assert in_junior() and ws.carts.is_own(ws.cart), "the kid's own copy of Moy's Jump"
    ws.home.go_home()
    ws.home.new_cart_and_edit()
    assert in_junior() and ws.cart["title"] == "New Game"


def test_every_other_way_to_the_editor_is_open_on_a_kids_handheld(tmp_path):
    """The C key, the Handbook's example, a broken cart's card, a
    stopped game's See why and Edit theme."""
    ws, drv = _ws(tmp_path, "tdeck")
    ws.toggles.set_kids_desk(True)
    quest = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.coin_quest.moy"))

    def app(name, go):
        def way():
            app = ws.app(name)
            ws.spine.open_app(app)
            for _ in range(3):
                drv.frame(DT)
            app.engine.run(go)
        return way

    def example():
        import handbook_app
        handbook_app._example_id[0] = "moybyte.coin_quest"
        handbook_app.open_example()

    def key():
        ws.home.select_cart(quest)
        drv.frame(DT)
        drv.key_down(ord("c"))
        drv.frame(DT)
        drv.key_up(ord("c"))
    for way, where in ((key, "menu"), (app("handbook", example), "menu"),
                       (lambda: ws.open(dict(quest, broken="bad json")), "menu"),
                       (ws.look.edit_file, "menu")):
        ws.home.go_home()
        way()
        for _ in range(6):
            drv.frame(DT)
        assert ws.screen == where, way
    ws.home.go_home()
    ws.home.launch_named("Coin Quest")
    for _ in range(4):
        drv.frame(DT)
    ws.run.player.ns["_update"] = None
    ws.cart_error = "boom"
    ws.pause.show()
    assert ws.pause.SEE_WHY in ws.pause.rows


@pytest.mark.parametrize("tab", ["games", "mine", "apps", "make"])
def test_the_kids_desk_turned_on_draws_a_handhelds_bar_at_once(tmp_path, tab):
    ws, drv = _ws(tmp_path, "tdeck")
    ws.bar_layer.clock_text = lambda: "10:30"
    ws.home.set_home_tab(tab)

    def bar():
        drv.frame(DT)
        return bytes(ws.sys_canvas._buf)[:ws.sys_canvas.w * 2 * ws.layout.cy]
    bar()
    ws.toggles.set_kids_desk(True)
    now = bar()
    ws.bar_layer.invalidate()
    assert bar() == now


def _game_app(ws, **man):
    """A game typed as an app for the whole glass, put in the store as Get Carts puts one."""
    folder = os.path.join(str(ws.carts_root), "puzzles.moy")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "title": "Puzzles", "id": "puzzles", "runtime": "python", "main": "main.py",
                   "moybyte": {"type": "app", "permissions": []}, **man}, f)
    with open(os.path.join(folder, "main.py"), "w") as f:
        f.write("def _draw():\n    cls(3)\n")
    ws.carts.rescan()
    return next(c for c in ws.carts.all if c.get("title") == "Puzzles")


@pytest.mark.parametrize("board", ["p4", "tdeck"])
@pytest.mark.parametrize("kids", [False, True])
def test_an_app_with_a_genre_is_a_game_wherever_a_person_looks(tmp_path, board, kids):
    ws, drv = _ws(tmp_path, board)
    ws.toggles.set_kids_desk(kids)
    cart = _game_app(ws, genre="puzzle")
    assert {t: "Puzzles" in _titles(ws, t) for t in ("games", "mine", "apps", "make")} == {
        "games": True, "mine": False, "apps": False, "make": True}
    assert cart not in ws.home.unclaimed_apps(ws.carts.all), "no icon in the desk's column"
    assert [kind for _i, kind, c in ws.home.installed() if c is cart] == ["game"]
    ws.open(cart)
    drv.frame(DT)
    assert ws.run.player.cart_error is None and ws.run.player.is_app(), "it runs as the app it is"
    assert ws.procs.screen_icon(ws.run) == "game"


@pytest.mark.parametrize("genre", [None, "calculators"])
def test_an_app_that_names_no_genre_stays_an_app(tmp_path, genre):
    ws, drv = _ws(tmp_path, "tdeck")
    cart = _game_app(ws, **({"genre": genre} if genre else {}))
    assert "Puzzles" in _titles(ws, "apps") and "Puzzles" not in _titles(ws, "games")
    assert [kind for _i, kind, c in ws.home.installed() if c is cart] == ["app"]
    ws.open(cart)
    drv.frame(DT)
    assert ws.procs.screen_icon(ws.run) == "app"
    ws.home.go_home()
    ws.toggles.set_kids_desk(True)
    assert not any("Puzzles" in _titles(ws, t) for t in ("games", "mine", "apps", "make"))


def test_a_kids_own_copy_of_such_a_game_is_in_mine(tmp_path, monkeypatch):
    ws, _drv = _ws(tmp_path, "p4")
    cart = _game_app(ws, genre="puzzle")
    monkeypatch.setattr(ws.carts, "is_own", lambda c: c is cart)
    assert "Puzzles" in _titles(ws, "mine") and "Puzzles" not in _titles(ws, "games") + _titles(ws, "apps")
