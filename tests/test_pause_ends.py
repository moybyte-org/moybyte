"""The pause card belongs to its run (`PauseMenu`): whichever way the run ends,
or another takes its place, the card goes with it, and the run that comes next
plays."""

import pytest

import test_menuitem as _menu
from ws_helpers import boot_on_fixture, build_desktop_ws, build_ws, make_drv, open_cart

DT = 1 / 30
GAME, OTHER = "Star Catcher", "Brick Siege"


@pytest.fixture(autouse=True)
def _night(monkeypatch):
    boot_on_fixture(monkeypatch)


@pytest.fixture(params=("hand", "desk", "window"))
def paused(request, tmp_path):
    """A console with GAME paused, its card open: full screen on a handheld and
    on the desk, and in a desk window."""
    if request.param == "hand":
        ws = build_ws(tmp_path)
    else:
        ws = build_desktop_ws(tmp_path)
        ws.home.open_desk()
    drv = make_drv(ws)
    ws.shape = request.param
    ws.frames = lambda n=4: [drv.frame(DT) for _ in range(n)]
    ws.frames()
    open_cart(ws, GAME)
    ws.frames()
    if request.param == "window":
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        ws.frames()
    ws.pause.show()
    ws.frames(2)
    assert ws.pause.open and ws.run.player.pace.paused
    return ws


def _cart(ws, title):
    return next(c for c in ws.carts.all if c["title"] == title)


def _tasks_close(ws):
    ws.open_tasks()
    ws.frames(2)
    ws.tasks_layer._do("Close", next(r for r in ws.procs.rows() if r[0] == "desktop"))


def _window_x(ws):
    if ws.shape == "hand":
        pytest.skip("no windows")
    ws.wm.close_window_kind("desktop")


def _to_console(ws):
    if ws.shape == "hand":
        pytest.skip("no desk")
    ws.wm.enter_console()


ENDS = {
    "the task manager's Close": _tasks_close,
    "a close by its key": lambda ws: ws.tasks_close("desktop"),
    "the running set's close": lambda ws: ws.procs.close_key("desktop"),
    "Home": lambda ws: ws.home.go_home(),
    "leave (dev channel)": lambda ws: ws.spine.exit(),
    "exit to its caller": lambda ws: ws.spine.exit_to_caller(),
    "its own quit()": lambda ws: ws.spine.end_run(),
    "its window's X": _window_x,
    "the desk's PLAY": _to_console,
}
STARTS = {
    "run by name (page, dev channel)": lambda ws: ws.home.launch_named(OTHER),
    "a notification's cart": lambda ws: ws.open(_cart(ws, OTHER)),
    "the same cart again": lambda ws: ws.home.launch_named(GAME),
    "started again": lambda ws: ws.start(),
}


@pytest.mark.parametrize("way", ENDS)
def test_the_card_ends_with_its_run(paused, way):
    ws = paused
    pl = ws.run.player
    ENDS[way](ws)
    ws.frames()
    assert pl.ns is None, "the run did not end"
    assert not ws.pause.open, "the pause card outlived its run"
    open_cart(ws, OTHER)
    ws.frames()
    assert not ws.pause.open
    _plays(ws, OTHER)


@pytest.mark.parametrize("way", STARTS)
def test_a_run_that_takes_its_place_has_no_card_and_plays(paused, way):
    ws = paused
    STARTS[way](ws)
    ws.frames()
    assert not ws.pause.open, "the last run's card is over this one"
    _plays(ws, GAME if "gain" in way else OTHER)


def _plays(ws, title):
    assert ws.cart["title"] == title
    pl = ws.run.player
    assert pl.cart_error is None and not pl.pace.paused, "the run that came next is held"
    ups = [0]
    real = pl.update
    pl.update = lambda *a: (ups.__setitem__(0, ups[0] + 1), real(*a))[1]
    ws.frames(3)
    assert ups[0] > 0, "the run that came next does not move"


@pytest.mark.parametrize("way", ("leave (dev channel)", "Home", "run by name (page, dev channel)"))
@pytest.mark.parametrize("tier", ("lua", "wasm", "native"))
def test_the_card_ends_with_its_run_on_every_tier(tmp_path, tier, way):
    if tier == "lua":
        ws = build_ws(tmp_path)
        drv = make_drv(ws)
        open_cart(ws, "Brick Siege Lua")
    else:
        ws, drv, _pl = _menu._compiled(tmp_path, tier == "native")
    ws.frames = lambda n=4: [drv.frame(DT) for _ in range(n)]
    ws.frames()
    first = ws.run.player.lua
    assert first is not None and ws.run.player.cart_error is None
    ws.pause.show()
    ws.frames(2)
    assert ws.pause.open and ws.run.player.pace.paused
    (ENDS.get(way) or STARTS[way])(ws)
    ws.frames()
    assert not ws.pause.open, "the pause card outlived its run"
    title = OTHER if way in STARTS else GAME
    if way in ENDS:
        open_cart(ws, title)
        ws.frames()
        assert not ws.pause.open
    assert ws.run.player.lua is not first
    _plays(ws, title)


def test_a_run_closed_behind_the_paused_one_leaves_its_card(tmp_path):
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    for title in (OTHER, GAME):
        open_cart(ws, title)
        drv.frame(DT)
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        drv.frame(DT)
    behind = ws.procs.list[0]
    ws.pause.show()
    drv.frame(DT)
    ws.procs.close(behind)
    drv.frame(DT)
    assert ws.pause.open and ws.run.player.pace.paused and ws.cart["title"] == GAME


@pytest.mark.parametrize("way", ("a launch", "the focus"))
def test_a_paused_game_sent_behind_another_goes_on(tmp_path, way):
    """On the desk: a cart started from outside opens beside the paused game,
    and the focus put on another game's window brings that one in front."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    for title in (GAME,) if way == "a launch" else (OTHER, GAME):
        open_cart(ws, title)
        drv.frame(DT)
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        drv.frame(DT)
    game = ws.run.player
    ws.pause.show()
    drv.frame(DT)
    if way == "a launch":
        ws.home.launch_named(OTHER)
        drv.frame(DT)
        ws.wm.toggle_max(ws.wm.windows["desktop"])     # off the one behind: covered, it is held
    else:
        ws.wm.move_focus(ws.procs.list[0].key)
    for _ in range(3):
        drv.frame(DT)
    assert not ws.pause.open and ws.cart["title"] == OTHER
    behind = ws.procs.list[0]
    assert behind.player is game and not game.pace.paused
    ups = behind.ups
    for _ in range(12):
        drv.frame(DT)
    assert behind.ups > ups, "the game behind is held with no card to resume it"


def test_a_minimised_game_a_handheld_switches_from_stays_held(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    drv.frame(DT)
    open_cart(ws, OTHER)
    drv.frame(DT)
    assert ws.procs.minimise()
    drv.frame(DT)
    open_cart(ws, GAME)
    drv.frame(DT)
    game = ws.run.player
    ws.pause.show()
    drv.frame(DT)
    ws.procs.switch(ws.procs.list[0])
    drv.frame(DT)
    assert not ws.pause.open and ws.cart["title"] == OTHER
    _plays_with(ws, drv)
    p = next(p for p in ws.procs.list if p.player is game)
    assert p.state == "minimised" and game.pace.paused
    ws.procs.switch(p)
    drv.frame(DT)
    assert ws.run.player is game and not game.pace.paused


def _plays_with(ws, drv):
    ws.frames = lambda n=4: [drv.frame(DT) for _ in range(n)]
    _plays(ws, ws.cart["title"])


def test_a_stop_card_goes_with_its_run_too(paused):
    ws = paused
    ws.pause.close()

    def boom(*a):
        raise ValueError("boom")
    ws.run.player.update = boom
    ws.frames()
    assert ws.pause.open and ws.pause.stopped
    ws.home.launch_named(OTHER)
    ws.frames()
    assert not ws.pause.open
    _plays(ws, OTHER)


@pytest.mark.parametrize("way", (*ENDS, *STARTS))
def test_the_multiplayer_screen_a_game_opened_goes_with_it(paused, way):
    ws = paused
    ws.pause.close()
    assert ws.play_sheet.open_lobby()
    ws.frames()
    assert ws.play_sheet.open and ws.run.player.pace.paused
    (ENDS.get(way) or STARTS[way])(ws)
    ws.frames()
    assert not ws.play_sheet.open, "the Multiplayer screen outlived its game"
    if way in ENDS:
        open_cart(ws, OTHER)
        ws.frames()
    _plays(ws, GAME if "gain" in way else OTHER)


def test_the_card_stands_clear_of_the_bar(paused):
    """Where the bar lies over the glass and the card, in its middle, would reach under it."""
    ws = paused
    if ws.shape != "hand":
        return
    ws.pause._bar_over = lambda: True
    ws.pause.rows = ws.pause.rows + ("One more", "And one")
    ws.frames(3)
    y = ws.pause.surface()[1]
    assert (y == ws.layout.cy) == ((ws.sys_canvas.h - ws.pause.card_h(len(ws.pause.rows))) // 2 < ws.layout.cy)
    assert y == ws.layout.cy
