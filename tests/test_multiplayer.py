"""The multiplayer cart API (#65): the transport-neutral player-input router
(btn(name, player) / players()), and what a cart is told that says a name that
went (net, on_net, wifi). Player 0 is the local console's own controls; an extra
slot stays empty until a transport registers one. Actual transports (USB
gamepads, ESP-NOW) are hardware and out of scope here.
"""

import json
from pathlib import Path

import pytest

from ws_helpers import shelf, select_on_home  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

from runtime import players as players_mod  # noqa: E402


# -- stubs (mirroring test_wifi's) -----------------------------------------

class _StubInput:
    """A bare InputState-shaped stub: held/pressed, no PlayerRouter attached (the
    make_api probe / layer path)."""

    def __init__(self):
        self._held = set()
        self._pressed = set()

    def held(self, n):
        return n in self._held

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, n):
        return n in self._pressed


class _Stub:
    w = 320
    h = 240

    def __getattr__(self, name):
        return lambda *a, **k: 0


# -- PlayerRouter (input routing) ------------------------------------------

def test_router_single_player_delegates_to_local():
    inp = _StubInput()
    r = players_mod.PlayerRouter(inp)
    inp._held.add("left")
    inp._pressed.add("a")
    # Player 0 reads the local console directly -- byte-for-byte the InputState.
    assert r.held("left", 0) is True
    assert r.held("right", 0) is False
    assert r.pressed("a", 0) is True
    assert r.pressed("b", 0) is False
    # No transport registered -> exactly one player, and slot >0 is always empty.
    assert r.count() == 1
    assert r.held("left", 1) is False
    assert r.pressed("a", 1) is False


def test_router_second_source_counts_and_routes():
    inp = _StubInput()
    r = players_mod.PlayerRouter(inp)
    slot = r.add_player(1)              # a transport registers player 2 (index 1)
    assert r.count() == 2
    slot.set_held("right", True)
    r.begin_frame()                    # aligns the extra slot's press-edge
    assert r.held("right", 1) is True
    assert r.pressed("right", 1) is True     # 0->1 edge this frame
    assert r.held("right", 0) is False       # player 0 is independent
    r.begin_frame()                          # a second frame: still held, no new edge
    assert r.held("right", 1) is True
    assert r.pressed("right", 1) is False
    # Disconnect drops the slot + the count.
    r.remove_player(1)
    assert r.count() == 1
    assert r.held("right", 1) is False


def test_router_add_player_is_idempotent_and_reconnects():
    r = players_mod.PlayerRouter(_StubInput())
    a = r.add_player(2)
    a.set_held("up", True)
    b = r.add_player(2)                # same index -> same slot (state preserved)
    assert a is b
    assert r.held("up", 2) is True


# -- make_api btn(name, player) wired to a real router ----------------------

def test_make_api_btn_reads_router_slots_and_is_regression_free():
    from runtime import host_app
    from runtime.input import InputState

    inp = InputState()
    inp.players = players_mod.PlayerRouter(inp)   # what build_console attaches
    ns = host_app.make_api(_Stub(), inp, {})

    # Player 0 is byte-for-byte the local InputState (zero regression): drive some
    # buttons and assert btn/btnp mirror input.held/pressed for EVERY button.
    inp.set_held("left", True)
    inp.set_held("a", True)
    inp.begin_frame()
    for name in InputState.BUTTONS:
        assert ns["btn"](name) == inp.held(name)
        assert ns["btnp"](name) == inp.pressed(name)
    assert ns["btn"]("left") is True and ns["btn"]("right") is False
    assert ns["players"]() == 1                    # no second controller yet

    # A transport joins player 2 and feeds it; btn(name, 1) reads that slot while
    # player 0 stays independent.
    slot = inp.players.add_player(1)
    slot.set_held("right", True)
    inp.players.begin_frame()
    assert ns["players"]() == 2
    assert ns["btn"]("right", 1) is True
    assert ns["btn"]("right", 0) is False
    assert ns["btn"]("left", 0) is True            # player 0 still holds its own


# -- through the shared console ---------------------------------------------

def test_a_carts_players_are_the_consoles_controllers(tmp_path):
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    moy_carts.create("Plain", carts_dir, type="game",
                     src="def _update(dt):\n    pass\ndef _draw():\n    cls(0)\n")
    ws.launcher.set_items(shelf(carts_dir))
    select_on_home(ws, "Plain")
    ws.open(plan="solo")
    assert ws.screen == "desktop"
    assert ws.ns["players"]() == 1
    ws.input.players.add_player(1).set_held("a", True)
    ws.input.players.begin_frame()
    assert ws.ns["players"]() == 2
    assert ws.ns["btn"]("a", 1) is True


# -- the names that went ----------------------------------------------------

USE = {"net": "players() and moybyte.lobby()", "on_net": 'moybyte.dev_open("net", "port=7")',
       "wifi": "moybyte.http"}
SAYS = {"net": "net.send(1)", "on_net": "on_net(print)", "wifi": "wifi.status()"}


@pytest.mark.parametrize("lua", (False, True))
@pytest.mark.parametrize("name", sorted(USE))
def test_a_cart_that_says_a_name_that_went_is_told_what_to_use(tmp_path, name, lua):
    """On the stop card, whatever it asked for."""
    from runtime import host_app, moy_carts
    root = str(tmp_path / "carts")
    ws = host_app.build_workstation(root)
    if lua and "lua" not in ws.runtimes:
        pytest.skip("no host Lua tier")
    src = "function _draw() cls(0) end\n" if lua else "def _draw():\n    cls(0)\n"
    cart = moy_carts.create("Old", root, src=SAYS[name] + "\n" + src, type="game",
                            **(dict(runtime="lua", main="main.lua") if lua else {}))
    man_path = Path(cart["path"]) / "manifest.json"
    man = json.loads(man_path.read_text())
    man["moybyte"]["permissions"] = ["multiplayer"]
    man_path.write_text(json.dumps(man))
    ws.launcher.set_items(moy_carts.scan(root))
    select_on_home(ws, "Old")
    ws.open(plan="solo")
    said = ws.run.player.cart_error
    assert "%s is gone: " % name in said and USE[name] in said, said


def test_an_extension_that_went_is_told_what_to_use():
    from runtime.moy_store_base import gone_text
    assert USE["net"] in gone_text("needs extension: moybyte.net")
    for said in ("needs extension: moybyte.world9", "NameError: name 'netto' isn't defined",
                 "NameError: name 'x' isn't defined"):
        assert gone_text(said) == said
