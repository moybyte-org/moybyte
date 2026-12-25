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
    empty Junior, its card worded for what it makes."""
    ws, _drv = _ws(tmp_path, "p4")
    ws.toggles.set_kids_desk(True)
    ws.home.set_home_tab("make")
    new = ws.launcher.items[0]
    assert new["type"] == "new" and new["title"] == "New game"
    ws.home.new_cart_and_edit()
    assert ws.cart["title"] == "New Game" and ws.carts.is_own(ws.cart)
    assert ws.editor_app.junior_for(), "it opens in Editor Junior"
    tree = moy_carts.load_blocks(ws.cart)
    assert tree.pop("made") and tree == blocks.empty_program()
    assert moy_carts.junior_of(ws.cart["path"]) == {}, "no challenges"
    j = ws.editor_desk.junior_view()
    assert j.hero() is None and j.mapview().count() == 0
    ws.toggles.set_kids_desk(False)
    ws.home.set_home_tab("make")
    assert ws.launcher.items[0]["title"] == "New"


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
