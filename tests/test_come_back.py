"""`moybyte.idle` and `moybyte.front`: how long nobody has touched the console,
and a program that comes back over what is there -- which waits as it is and is
never ended for it (Moy Home, back after ten minutes)."""

import pytest

import moybyte
from runtime import devices
from runtime.host import host_app
from runtime import notifications as N
from test_front import _as, _behind, _frames, _on_screen, _ws, _fresh  # noqa: F401

# every game a console is seeded with, and an app of files
KEEPS = ("Star Catcher", "Letter Blitz", "Harpoon Pop", "Brick Siege", "Coin Quest", "Moy's Jump", "Pin Light",
         "Sakura Lua", "Tap Only Red", "Notes")


def test_idle_is_the_ladder_s_own_clock_and_music_is_company(monkeypatch):
    import moy_loop
    monkeypatch.setattr(moy_loop, "idle_secs", lambda: 612)
    assert moybyte.idle() == 612
    monkeypatch.setattr(devices, "MEDIA", [7])
    assert moybyte.idle() == 0


def test_the_ladder_counts_from_the_last_touch():
    import ctypes
    from runtime.host import moy_loop as L
    d = L._Idle()
    out = ctypes.create_string_buffer(64)
    tick, secs = L._lib().moy_idle_tick, L._lib().moy_idle_secs
    tick.argtypes = [ctypes.POINTER(L._Idle), ctypes.c_uint32, ctypes.c_bool, ctypes.c_void_p]
    for now, active, want in ((5000, True, 0), (6500, False, 1), (605000, False, 600), (605100, True, 0)):
        tick(ctypes.byref(d), now, active, out)
        assert secs(ctypes.byref(d)) == want


def test_a_harness_s_console_is_touched_by_what_it_is_fed(tmp_path):
    """The loop is one a process, and so is its clock: a console begins as one
    just touched, however long the ones before it stood."""
    ws, drv = _ws(tmp_path, ["front"])
    for feed in (lambda: drv.touch(5, 5), lambda: drv.press("a"), lambda: drv.type_char(ord("x")),
                 lambda: ws.input.source("pad").set_button("a", True)):
        drv.frame(700)
        drv.frame(700)
        assert moybyte.idle() >= 700
        feed()
        drv.frame(0.1)
        assert moybyte.idle() == 0
        drv.touch_up()
        drv.frame(0.1)
    drv.frame(700)
    host_app.ConsoleDriver(ws).frame(0.1)
    assert moybyte.idle() == 0


def test_a_program_comes_back_over_a_game_which_waits_as_it_is(tmp_path):
    ws, drv = _ws(tmp_path, ["front"])
    asker = _behind(ws, drv)
    game = ws.run.player
    assert _as(asker.pid, moybyte.front) is True
    _frames(drv)
    assert ws.run.player is asker
    assert game in [p.player for p in ws.procs.list] and game.pace.paused
    assert _as(asker.pid, moybyte.front) is True, "already there"
    ws.notices._bring(game.pid)
    _frames(drv)
    assert ws.run.player is game and ws.cart["title"] == "Star Catcher"


def test_without_the_permission_the_person_is_asked(tmp_path):
    ws, drv = _ws(tmp_path)
    asker = _behind(ws, drv)
    for _ in range(5):                          # (Moy Home tries every few seconds, left alone)
        assert _as(asker.pid, moybyte.front) is False, "asked is not come"
        _frames(drv)
    assert ws.cart["title"] == "Star Catcher"
    assert N.NOTES.up().summary == "Wants to come to the front"
    N.NOTES.clear_all()
    assert _as(asker.pid, moybyte.front) is False and N.NOTES.list == [], "asked once"
    from ws_helpers import open_cart
    ws.home.go_home()
    open_cart(ws, "Letter Blitz")
    _frames(drv)
    assert _as(asker.pid, moybyte.front) is False
    assert N.NOTES.up().summary == "Wants to come to the front", "over another game it is asked again"


def test_the_asking_covers_no_notification(tmp_path):
    ws, drv = _ws(tmp_path)
    asker = _behind(ws, drv)
    N.NOTES.post(1, "Smoke: Hall")
    assert _as(asker.pid, moybyte.front) is False
    assert N.NOTES.up().summary == "Smoke: Hall" and len(N.NOTES.list) == 1


def test_a_game_that_could_not_be_picked_up_stays(tmp_path, monkeypatch):
    ws, drv = _ws(tmp_path, ["front"])
    asker = _behind(ws, drv)
    game = ws.run.player
    monkeypatch.setattr(type(ws.procs), "_detachable", lambda self: False)      # a linked match, a compiled game
    assert _as(asker.pid, moybyte.front) is False
    _frames(drv)
    assert ws.run.player is game and N.NOTES.list == []


@pytest.mark.parametrize("title", KEEPS)
def test_a_game_goes_on_where_it_was(tmp_path, title):
    from ws_helpers import open_cart
    ws, drv = _ws(tmp_path, ["front"])
    asker = _on_screen(ws, drv)
    assert ws.procs.detach()
    ws.home.go_home()
    open_cart(ws, title)
    _frames(drv, 40)
    game = ws.run.player
    assert ws.procs.keeps(), "it can be put aside"
    before = game.pid
    assert _as(asker.pid, moybyte.front) is True
    _frames(drv, 30)
    assert ws.run.player is asker
    ws.notices._bring(before)
    _frames(drv)
    assert ws.run.player is game and game.pid == before and game.cart_error is None
