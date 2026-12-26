"""THE TWO WRITERS on the glass (runtime/system/open_guard.py): the Editor's
doors refuse a cart the page this console serves holds open, the Editor's
cart is held against the page while it is open, a page's install waits for
the glass to let go, and the page's side keeps the board's holds."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "device"))

import moy_webhost as wh                                       # noqa: E402
from runtime import host_app                                    # noqa: E402
from runtime import net_binding as nb                           # noqa: E402
from runtime import open_guard                                  # noqa: E402
from seal_client import split                                   # noqa: E402


@pytest.fixture(autouse=True)
def _fresh():
    nb._bake({})
    open_guard._held.update(mine=(), board=(), cart=None)
    yield
    for p in open_guard._held["mine"]:
        nb.web_open(p, False)
    open_guard._held.update(mine=(), board=(), cart=None)
    nb._skew_clock(20000)                    # the page's opens go quiet
    nb.web_stop()
    nb.web_events()


def _ws(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    h = wh.WebHost(str(tmp_path / "carts"), port=0)
    h.handle_http("GET", "/sync", b"")       # the kernel host configured
    return ws, h


def _cart(ws, title="Star Catcher"):
    return next(c for c in ws.launcher.items if c.get("title") == title and c.get("path"))


def _page_opens(h, *paths):
    status, _h, body = split(h.handle_http("POST", "/open",
                                           json.dumps({"open": list(paths)}).encode()))
    assert status == 200, body
    return json.loads(body)


def _frame(ws):
    ws.mark_dirty()
    ws.frame(1 / 30)


def test_the_editor_door_refuses_a_cart_the_page_holds(tmp_path):
    ws, h = _ws(tmp_path)
    cart = _cart(ws)
    path = open_guard.path_of(cart)
    assert _page_opens(h, path)["refused"] == []
    said = []
    ws.notices.notice = lambda title, sub="", kind="ok", ms=6000: said.append((title, sub))
    ws.open_in_editor(cart)
    assert ws.wm.top_kind() != "menu", "the Editor opened what the page edits"
    assert said == [(open_guard.ON_PAGE, open_guard.READ_ONLY)]
    nb._skew_clock(20000)                    # the page let go (went quiet)
    ws.open_in_editor(cart)
    assert ws.spine.editor_holds()


def test_the_editors_cart_is_held_against_the_page(tmp_path):
    ws, h = _ws(tmp_path)
    cart = _cart(ws)
    path = open_guard.path_of(cart)
    ws.open_in_editor(cart)
    open_guard.tick(ws)
    assert open_guard._held["mine"] == (path,)
    doc = _page_opens(h, path)
    assert doc["refused"] == [path] and path in doc["board"]
    folder = path.split("/", 1)[1]
    status, _h, body = split(h.handle_http("POST", "/sync", json.dumps(
        {"v": 1, "ops": [{"p": folder + "/main.py", "t": "x = 1\n"}]}).encode()))
    assert status == 200 and json.loads(body)["err"] == [[0, "open on the board"]]
    assert open_guard.held_here(folder)
    ws.home.go_home()                        # the Editor let go
    open_guard.tick(ws)
    assert open_guard._held["mine"] == () and not open_guard.held_here(folder)
    assert _page_opens(h, path)["refused"] == []


def test_the_tick_allocates_nothing_while_nothing_changed(tmp_path):
    """The frame's web service ticks it: the same cart, or none, costs an
    identity check."""
    ws, _h = _ws(tmp_path)
    open_guard.tick(ws)
    held = open_guard._held["mine"]
    open_guard.tick(ws)
    assert open_guard._held["mine"] is held


def test_a_page_install_over_a_cart_the_glass_holds_is_refused(tmp_path):
    import web_addon

    class Inst:
        def root(self):
            return str(tmp_path / "carts")

        def op(self, fn):
            return fn()

    oc = web_addon.OfficialCarts(Inst(), None, held=open_guard.held_here)
    open_guard._held["mine"] = ("carts/hop.moy",)
    ok, why = oc.request("install", "hop.moy", {"index": "x"})
    assert not ok and "open on the console" in why


def test_the_page_keeps_the_boards_holds_and_says_its_own(tmp_path, monkeypatch):
    """In the page (no webhost: MOY_NET_SERVE=0) the worker carries both
    lists: its POST /open body from page_holds, the answer into board_said."""
    monkeypatch.setattr(open_guard, "_web_open", None)
    monkeypatch.setattr(open_guard, "_web_opens", None)
    ws, _h = _ws(tmp_path)
    cart = _cart(ws)
    path = open_guard.path_of(cart)
    open_guard.board_said(json.dumps({"board": [path], "refused": []}))
    assert open_guard.held_elsewhere(ws, cart) == open_guard.ON_BOARD
    other = _cart(ws, "Brick Siege")
    ws.open_in_editor(other)
    mine = open_guard.path_of(other)
    assert json.loads(open_guard.page_holds(ws)) == {"open": [mine]}
    open_guard.board_said(json.dumps({"board": [path], "refused": [mine]}))
    assert open_guard._held["mine"] == ()


def test_small_junior_holds_its_game_through_its_own_play_and_fix_waits_for_the_page(tmp_path):
    """Junior on a handheld is the Editor: its game is this side's while it is up and while its own
    Play runs, free once home; the pause card's Fix in Junior, on a game the page holds, opens nothing."""
    ws, h = _ws(tmp_path)
    ws.home.edit(_cart(ws, "Moy's Jump"))        # the user's own copy
    cart, path = ws.cart, open_guard.path_of(ws.cart)
    _frame(ws)
    assert ws.editor_app.junior
    open_guard.tick(ws)
    assert _page_opens(h, path)["refused"] == [path]
    ws.junior_layer.take(("play",))
    for _ in range(4):
        _frame(ws)
    open_guard.tick(ws)
    assert _page_opens(h, path)["refused"] == [path]
    ws.home.go_home()
    open_guard.tick(ws)
    assert _page_opens(h, path)["refused"] == []
    ws.open(next(c for c in ws.carts.all if c["path"] == cart["path"]))
    _frame(ws)
    said = []
    ws.notices.notice = lambda title, sub="", kind="ok", ms=6000: said.append(title)
    ws.home.fix_in_junior()
    _frame(ws)
    assert said == [open_guard.ON_PAGE] and not ws.spine.editor_holds()
