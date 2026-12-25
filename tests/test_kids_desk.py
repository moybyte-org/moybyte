"""The kids desk (#354 step 3, owner 2026-11-30): a preset, not a policy.

Offered at the end of the setup (runtime/system/setup_ui.py's `kids` step)
and turned off by Settings' plain Grown-up desk row: Paint, Music, My Art and the
Handbook (on Start here) on the home and the desk, Make where Editor Junior is (owner, 2026-12-01: a
player-style board's kids desk plays, the browser makes), a new make an
empty game in Junior, and Settings' harmless rows alone (owner, 2026-12-04). Every test
drives the console's own verbs on the P4's desk and the T-Deck's 320x240."""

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
    apps, tabs, games = _titles(ws, "apps"), ws.home.home_tabs(), _titles(ws, "games")
    assert len(apps) > len(KIDS) and "My Art" not in apps
    ws.toggles.set_kids_desk(True)
    assert ws.kids_desk and ws.system.get("kids_desk")
    assert _titles(ws, "apps") == KIDS
    assert _titles(ws, "games") == games, "Play keeps every game"
    # Make where Editor Junior is: the desk's; the T-Deck's kids desk plays
    want = tabs if board == "p4" else tabs[:-1]
    assert ws.home.home_tabs() == want
    ws.toggles.set_kids_desk(False)
    assert not ws.kids_desk and ws.system.get("kids_desk") is None
    assert _titles(ws, "apps") == apps and ws.home.home_tabs() == tabs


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
    tree = moy_carts.load_blocks(ws.cart)
    assert tree.pop("made") and tree == blocks.level_program(160, 120)
    assert moy_carts.junior_of(ws.cart["path"]) == {}, "no challenges"
    j = ws.editor_desk.junior_view()
    assert j.hero() is None and j.mapview().count() == 1 and j.mapview().scene(0).rows == []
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
        assert m.add_level() == n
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
    tree = moy_carts.load_blocks(ws.cart)
    assert tree.pop("made") and tree == blocks.level_program(320, 240)
    assert ws.editor_desk.junior_view().mapview().count() == 1
    assert ws.run.player.cart_error is None and "level_x" in ws.run.player.ns


def test_a_new_make_on_the_full_desk_is_a_fresh_game(tmp_path):
    ws, _drv = _ws(tmp_path, "p4")
    ws.home.new_cart_and_edit()
    assert new_rows(ws) == ["Junior game", "Python game", "Lua game"]
    pick_new(ws)
    assert ws.cart["title"] == "New Cart"


def test_the_tdeck_kids_desk_offers_no_make(tmp_path):
    """No Make tab, no empty Mine's "+ New", and a home on Make moves to
    Games as the desk turns on."""
    ws, _drv = _ws(tmp_path, "tdeck")
    ws.home.set_home_tab("make")
    ws.toggles.set_kids_desk(True)
    assert ws.launcher.tab == "games"
    ws.home.set_home_tab("make")
    assert ws.launcher.tab == "games"
    ws.home.step_home_tab(1)
    ws.home.step_home_tab(1)
    ws.home.step_home_tab(1)
    assert ws.launcher.tab == "apps"
    mine = ws.home.launcher_items(ws.carts.all, "mine")
    assert all(c.get("path") for c in mine), "an empty Mine holds no + New"


class _Put:
    """What a home's band page is put (`Launcher.band_put`)."""


@pytest.mark.parametrize("board", ["tdeck", "p4"])
def test_an_empty_mine_without_make_says_where_games_come_from(tmp_path, board):
    """Owner, 2026-12-04: an empty My Games on a board without Make shows
    one line, "Games you make show up here"; where Make is, its "+ New"."""
    ws, drv = _ws(tmp_path, board)
    ws.toggles.set_kids_desk(True)
    ws.home.set_home_tab("mine")
    put = _Put()
    ws.launcher.band_put(put)
    if board == "tdeck":
        assert put.cards == [] and put.empty == "Games you make show up here"
    else:
        assert [c["name"] for c in put.cards] == ["New game"] and put.empty == ""
    ws.home.set_home_tab("games")
    ws.launcher.band_put(put)
    assert put.cards and put.empty == ""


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
    if board == "p4":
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
    assert again.kids_desk and _titles(again, "apps") == KIDS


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
    assert "kids_on" in full and "grown_up" not in full and "password" in full
    ws.toggles.set_kids_desk(True)
    kids = _stops(ws, drv)
    assert "grown_up" in kids and "appearance" in kids and "volume" in kids
    for row in ("wifi", "password", "services", "update_online", "permissions", "log",
                "setup", "kids_on", "tz", "name", "home_style"):
        assert row not in kids, row
    ws.toggles.set_kids_desk(False)
    assert _stops(ws, drv) == full


@pytest.mark.parametrize("board", ["p4", "tdeck"])
def test_settings_rows_on_the_kids_desk_are_a_fingers(tmp_path, board):
    """Owner, 2026-12-04: taller rows on the kids desk's Settings, the rows
    a board's tap floor gives (moy_ui.h's MOY_UI_TAP_ROW, 36 px)."""
    ws, drv = _ws(tmp_path, board)
    ws.open_settings()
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
    assert ws.kids_desk and sl.setup.order == order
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
    assert ws.kids_desk and sl.setup.order[-2:] == ["kids", "make"]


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


@pytest.mark.parametrize("board", ["tdeck", "guition_s3"])
def test_a_handhelds_kids_home_plays_every_game_and_changes_none(tmp_path, board):
    ws, drv = _ws(tmp_path, board)
    jump = ws.home.starter()
    own = ws.carts.dup(jump)
    quest = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.coin_quest.moy"))
    layer = ws.launcher_layer

    def at(cart):
        ws.home.select_cart(cart)
        grid = ws.launcher
        return layer.zone_verbs(), layer.card_verbs(), " ".join(grid._meta(grid.selected()))

    assert "change" in at(jump)[0] and "browser" not in at(jump)[2], "the grown-up home changes it"
    ws.toggles.set_kids_desk(True)
    for c in (jump, own, quest):
        zone, card, words = at(c)
        assert zone[0] == "play" and not {"change", "inside", "copy", "new"} & set(zone + tuple(card))
        assert (words == "Finish in a PC browser") == (c is not quest), "a Junior game's line alone"
        drv.key_down(ord("c"))
        drv.frame(DT)
        drv.key_up(ord("c"))
        for _ in range(4):
            drv.frame(DT)
        assert ws.screen == "launcher", "C opens no Editor on it"
    ws.toggles.set_kids_desk(False)
    assert "change" in at(jump)[0] and "change" in at(quest)[0]


def test_the_p4s_kids_desk_still_changes_a_junior_game(tmp_path):
    ws, _drv = _ws(tmp_path, "p4")
    ws.toggles.set_kids_desk(True)
    ws.home.select_cart(ws.home.starter())
    assert "change" in ws.launcher_layer.zone_verbs()


def test_the_kids_desk_takes_make_off_a_handhelds_bar_at_once(tmp_path):
    ws, drv = _ws(tmp_path, "tdeck")
    ws.bar_layer.clock_text = lambda: "10:30"

    def bar():
        drv.frame(DT)
        return bytes(ws.sys_canvas._buf)[:ws.sys_canvas.w * 2 * ws.layout.cy]
    before = bar()
    ws.toggles.set_kids_desk(True)
    now = bar()
    assert "make" not in ws.home.home_tabs() and now != before
    ws.home.set_home_tab("mine")
    bar()
    ws.home.set_home_tab("games")
    assert bar() == now, "what a turn of the tabs draws"


def test_no_way_from_a_handhelds_kids_home_leads_to_the_editor(tmp_path):
    """No New by its key, a broken cart's card and an app's door (the
    Handbook's Open the example) refused with a notice, and a stopped game
    with no See why."""
    from runtime import console_home, shell_servers
    ws, drv = _ws(tmp_path, "tdeck")
    ws.toggles.set_kids_desk(True)
    drv.frame(DT)
    for tab in ws.home.home_tabs():
        ws.home.set_home_tab(tab)
        for ch in "ncm":
            drv.key_down(ord(ch))
            drv.frame(DT)
            drv.key_up(ord(ch))
            for _ in range(3):
                drv.frame(DT)
            assert not any("Change" in str(r) or "New" in str(r) for r in ws.sysmenu.items)
            ws.close_popover()
        assert ws.screen == "launcher"

    def refused():
        assert ws.screen == "launcher" and ws.notice_up[0] == console_home.NO_MAKING
        ws.notices.withdraw(console_home.NO_MAKING)
    quest = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.coin_quest.moy"))
    ws.open(dict(quest, broken=True))
    refused()
    ws.open_in_editor(quest)
    refused()
    nav = shell_servers.NavServer(ws)
    assert nav.edit(None, quest) is False
    refused()
    assert nav.edit_file(None, quest, "main.py") is False
    refused()
    theme = ws.look.theme_name
    assert ws.look.edit_file() is False and ws.look.theme_name == theme
    refused()

    ws.home.launch_named("Coin Quest")
    for _ in range(4):
        drv.frame(DT)
    ws.run.player.ns["_update"] = None
    ws.cart_error = "boom"
    ws.pause.show()
    assert ws.pause.rows == (ws.pause.RESTART, ws.pause.HOME, ws.pause.DETAILS)


@pytest.mark.parametrize("board, there", [("tdeck", False), ("guition_s3", False), ("p4", True)])
def test_the_kids_desks_appearance_edits_a_theme_only_where_it_makes(tmp_path, board, there):
    ws, drv = _ws(tmp_path, board)

    def row():
        ws.spine.open_app(ws.app("appearance"))
        for _ in range(4):
            drv.frame(DT)
        return ws.app("appearance").engine.s.can_edit
    assert row(), "the grown-up desk's"
    ws.spine.exit()
    ws.toggles.set_kids_desk(True)
    drv.frame(DT)
    assert row() is there
