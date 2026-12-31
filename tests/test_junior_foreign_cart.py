"""Editor Junior and a cart that is not its own: a game started after a game
Junior ran is played as its files are, once, and nothing of its folder moves.

Junior reads the run it makes each tick (`Player.watch`), and that reader is
the one run's it was set for."""

import json
from pathlib import Path

import pytest

from runtime import moy_carts, moybyte
from test_kids_desk import _ws

DT = 1 / 30.0
FILES = {
    "python": ("main.py", "n = 0\ndef _init():\n    sset(8, 0, 5)\n"
                          "def _update(dt):\n    global n\n    n += 1\n"
                          "def _draw():\n    cls(1)\n"),
    "lua": ("main.lua", "n = 0\nfunction _init() sset(8, 0, 5) end\n"
                        "function _update(dt) n = n + 1 end\n"
                        "function _draw() cls(1) end\n"),
}


@pytest.fixture(autouse=True)
def _wakes_end():
    yield
    for wid in list(moybyte.WAKES.by_id):
        moybyte.WAKES.cancel(wid)


def _frames(drv, n):
    for _ in range(n):
        drv.frame(DT)


def _foreign(ws, runtime, kind="game"):
    """A game (or an app) of the user's own at 30 fps, no block in it, on the shelf."""
    main, src = FILES[runtime]
    d = Path(ws.carts_root) / "local.foreign.moy"
    d.mkdir()
    (d / main).write_text(src, encoding="utf-8")
    (d / "sprites.moygfx").write_text(("0" * 128 + "\n") * 128, encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Foreign", "id": "local.foreign", "version": 1,
        "main": main, "runtime": runtime, "fps": 30,
        "moybyte": {"type": kind, "permissions": ["graphics", "input"]}}), encoding="utf-8")
    ws.consent.made("local.foreign")
    ws.carts.rescan()
    return d, next(c for c in ws.carts.all if c.get("title") == "Foreign")


def _held(d):
    """Every file of folder `d` but the compiled copy a run may leave."""
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*"))
            if p.is_file() and p.suffix not in (".mpy", ".luac")}


def _junior_played(ws, drv):
    """Moy's Jump open in Junior and played, its reader on the run."""
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Moy's Jump"))
    _frames(drv, 6)
    app = ws.editor_app
    assert app.junior
    if not app.playing():
        app.junior_play()
        _frames(drv, 3)
    assert ws.run.player.watch == app._junior_watch
    return app


def _need_lua(runtime):
    if runtime == "lua":
        from runtime import lua_binding
        if not lua_binding.HostLuaRun.available():
            pytest.skip("host lua binding not built (needs a C compiler)")


@pytest.mark.parametrize("runtime", ["python", "lua"])
@pytest.mark.parametrize("board", ["p4", "guition_s3", "tdeck"])
@pytest.mark.parametrize("home", [True, False], ids=["from_home", "over_it"])
@pytest.mark.parametrize("kind", ["game", "app"])
def test_a_cart_started_after_a_junior_run_is_left_as_it_is(tmp_path, board, runtime, home, kind):
    _need_lua(runtime)
    ws, drv = _ws(tmp_path, board)
    d, cart = _foreign(ws, runtime, kind)
    was = _held(d)
    _junior_played(ws, drv)
    if home:
        ws.home.go_home()
        assert ws.run.player.watch is None, "the run Junior made has ended"
        _frames(drv, 3)
    starts = ws.run.player._run_seq
    ws.open(cart)
    pl = ws.run.player
    _frames(drv, 40)
    assert pl.cart_error is None and ws.cart["path"] == str(d)
    assert pl.watch is None
    assert pl._run_seq == starts + 1, "started once"
    ws.home.go_home()
    _frames(drv, 40)
    assert _held(d) == was


@pytest.mark.parametrize("board", ["p4", "guition_s3"])
def test_reading_a_carts_junior_field_writes_nothing(tmp_path, board):
    """Asked about a cart nobody opened in Junior, it answers and gives no
    blocks: an opening is what gives them (`Junior.opened`)."""
    ws, drv = _ws(tmp_path, board)
    d, cart = _foreign(ws, "python")
    j = _junior_played(ws, drv)._junior()
    ws.home.go_home()
    ws.open(cart)
    _frames(drv, 3)
    was = _held(d)
    assert j.field() == {} and j.hints.challenges() == []
    _frames(drv, 40)
    assert _held(d) == was and moy_carts.junior_of(str(d)) == {}


def test_the_cards_restart_keeps_juniors_reader_on_its_own_game(tmp_path):
    """Restart is the same cart from its top: its hints go on."""
    ws, drv = _ws(tmp_path, "guition_s3")
    app = _junior_played(ws, drv)
    assert ws.restart()
    _frames(drv, 2)
    assert ws.run.player.watch == app._junior_watch and ws.run.player.cart_error is None
    assert ws.start()
    assert ws.run.player.watch is None, "a start that asked for no reader has none"
