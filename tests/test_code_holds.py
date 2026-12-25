"""What a run holds of its compiled code (runtime/carts/code_area.py) goes
when the run does, a start over a live run included: the Editor's Play and
the pause card's Restart. The code area has a hold for MOY_CODE_PINS runs, and
a cart that finds none is read into RAM, its machine code committed to an
arena only `player._reclaim_code` gives back."""

import types

import pytest

import code_area
import player
from runtime import host_app
from test_code_area import _mpy, _run

DT = 1 / 30
SRC = "N = %d\n\ndef _update(dt):\n    pass\n\ndef _draw():\n    cls(1)\n"


class Board:
    """The code area and the port's exec arena, counted: `room` is whether a
    cart finds a place in the area."""

    def __init__(self, room):
        self.room, self.pins, self.most, self.blobs, self.loads = room, 0, 0, 0, 0

    def run(self, cart, ns, sig=None):
        exec(SRC % (1 if cart["title"] == "One" else 2), ns)
        self.loads += 1
        if not self.room:
            self.blobs += 1
            self.most = max(self.most, self.blobs)
            return code_area.Running(None, "ram").ran()
        self.pins += 1
        self.most = max(self.most, self.pins)
        run = code_area.Running(None, "area").ran()
        let_go = run.release

        def release():
            self.pins -= 1
            let_go()
        run.release = release
        return run

    def free(self):
        self.blobs = 0
        return True


@pytest.fixture
def desk(tmp_path, monkeypatch):
    def make(room):
        carts = str(tmp_path / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        for n, title in ((1, "One"), (2, "Two")):
            host_app.moy_carts.create(title, carts, type="game", src=SRC % n)
        board = Board(room)
        monkeypatch.setattr(player, "_code_area", types.SimpleNamespace(
            run=board.run, runs=lambda c: True, current=lambda c: True,
            signature=lambda c: 1, saves=lambda: False, abandon=lambda: None,
            Running=code_area.Running))
        monkeypatch.setattr(player, "_free_native_code", board.free)
        monkeypatch.setattr(player, "_CODE_RUNS", set())
        ws = host_app.build_workstation(carts)
        return ws, host_app.ConsoleDriver(ws), board
    return make


def _cart(ws, title):
    return next(c for c in ws.carts.all if c["title"] == title)


@pytest.mark.parametrize("room", [True, False])
def test_forty_plays_from_the_editor_hold_what_one_does(desk, room):
    ws, drv, board = desk(room)
    for n in range(40):
        cart = _cart(ws, ("One", "Two")[n % 2])
        ws.open_in_editor(cart)
        drv.frame(DT)
        ws.editor_app.open_zone_tab("play")
        drv.frame(DT)
        assert ws.run.player.ns["N"] == n % 2 + 1 and not ws.run.player.cart_error
        ws.spine.exit_to_caller()
        drv.frame(DT)
        ws.home.go_home()
        drv.frame(DT)
    assert board.loads >= 80, "the Editor's open and its Play each load the cart"
    assert (board.pins, board.blobs) == (0, 0) and board.most == 1


@pytest.mark.parametrize("room", [True, False])
def test_forty_restarts_hold_what_one_does(desk, room):
    ws, drv, board = desk(room)
    ws.open(_cart(ws, "One"))
    drv.frame(DT)
    for _ in range(40):
        ws.pause.show()
        ws.pause.choose(ws.pause.rows.index("Restart"))
        drv.frame(DT)
        assert ws.run.player.ns["N"] == 1 and not ws.run.player.cart_error
    assert board.loads == 41 and board.most == 1
    ws.spine.exit_to_caller()
    assert (board.pins, board.blobs) == (0, 0)


def test_a_cart_with_no_place_in_the_area_gives_its_code_back_each_time(desk):
    ws, drv, board = desk(False)
    for _ in range(10):
        ws.open(_cart(ws, "One"))
        drv.frame(DT)
        assert board.blobs == 1
        ws.spine.exit_to_caller()
        assert board.blobs == 0
        drv.frame(DT)


def test_a_full_table_of_holds_is_said_and_a_released_one_is_used_again(tmp_path):
    cart = tmp_path / "c.moy"
    cart.mkdir()
    (cart / "main.mpy").write_bytes(_mpy(tmp_path).read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_code
import code_area
moy_store.kvol_load(None, 4000)
cart = {"id": "moybyte.c", "path": %r, "version": 1, "main": "main.mpy"}
for _ in range(40):
    r = code_area.run(cart, {"add": 1})
    assert r.where == "area"
    r.release()
runs = [code_area.run(cart, {"add": 1}) for _ in range(17)]
print("WHERE", [r.where for r in runs].count("area"), runs[-1].where)
for r in runs:
    r.release()
print("AGAIN", code_area.run(cart, {"add": 1}).where)
''' % str(cart))
    assert out == ["Moybyte code: moybyte.c is read into RAM: the code area's holds are all taken",
                   "WHERE 16 ram", "AGAIN area"]
