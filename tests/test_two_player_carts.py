"""Brick Siege and Harpoon Pop, played by two (#65).

Both carts were written with a multiplayer hook and this is it being used. They
are driven through the SHARED console -- the same path the boards run -- once
with nobody joined and once with a second controller, so the two claims that
matter are checked rather than asserted:

  1. a console nobody joined plays the single-player game VERBATIM. This is the
     regression that would matter most and be noticed least, because a kid
     playing alone never reads a release note.
  2. each tank / each harpooner answers to ITS OWN pad, and to no other.

Where the second player comes from is deliberately not modelled here: the carts
read `btn(name, i)` and a PlayerRouter slot is a PlayerRouter slot, whether it is
half a T-Deck keyboard or another console over the radio.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

from ws_helpers import build_ws as _ws          # noqa: E402
from ws_helpers import open_cart as _open_cart  # noqa: E402

TWO_PLAYER_CARTS = ("Brick Siege", "Harpoon Pop")


def _run(ws, frames, dt=1 / 30):
    for _ in range(frames):
        ws.input.begin_frame()
        ws.frame(dt)


def _join(ws, index=1):
    """A second controller appears. This is all it takes -- no transport, no
    session, no netcode: a router slot IS a player."""
    return ws.input.players.add_player(index)


def _hold(slot, *names):
    for n in ("left", "right", "up", "down", "a", "b", "run"):
        slot.set_held(n, n in names)


# -- nobody joined: the single-player game, unchanged -----------------------

def test_one_player_is_still_one_player(tmp_path):
    ws = _ws(tmp_path)
    for title in TWO_PLAYER_CARTS:
        _open_cart(ws, title)
        _run(ws, 4)
        assert ws.cart_error is None, "%s: %s" % (title, ws.cart_error)
        assert ws.ns["players"]() == 1


def test_a_cart_roster_must_not_shadow_the_players_verb(tmp_path):
    """Brick Siege used to keep its tank list in a global called `players`,
    which is the NAME OF THE API VERB that reports how many there are -- so the
    moment the cart asked, it called a list and the run died. Caught here, and
    worth keeping: it is the kind of collision a kid will hit too."""
    ws = _ws(tmp_path)
    for title in TWO_PLAYER_CARTS:
        _open_cart(ws, title)
        _run(ws, 2)
        assert callable(ws.ns["players"]), "%s shadowed players()" % title


def test_brick_siege_alone_fields_one_tank(tmp_path):
    ws = _ws(tmp_path)
    _open_cart(ws, "Brick Siege")
    _run(ws, 4)
    assert ws.cart_error is None
    assert len(ws.ns["tanks"]) == 1
    assert ws.ns["tanks"][0].player == 0, "the one tank is player one's"


def test_harpoon_pop_alone_fields_one_hunter(tmp_path):
    ws = _ws(tmp_path)
    _open_cart(ws, "Harpoon Pop")
    _run(ws, 4)
    assert ws.cart_error is None
    assert len(ws.ns["stage"].hunters) == 1
    hu = ws.ns["stage"].hunters[0]
    assert hu.player == 0
    # Alone, you start in the middle -- exactly where you always did.
    assert abs(hu.x - (320 / 2 - ws.ns["PW"] / 2)) < 0.01


# -- a second controller joins ---------------------------------------------

def test_brick_siege_fields_a_second_tank_when_somebody_joins(tmp_path):
    ws = _ws(tmp_path)
    _join(ws)
    _open_cart(ws, "Brick Siege")
    _run(ws, 4)
    assert ws.cart_error is None
    tanks = ws.ns["tanks"]
    assert len(tanks) == 2
    assert [t.player for t in tanks] == [0, 1]
    assert tanks[0].x != tanks[1].x, "two kids must not start on one square"
    # Player two is drawn in the blue tank set, which had to be generated --
    # the sheet only ever carried the one blue tile.
    assert ws.ns["LOOK"][1] == ws.ns["BLUE_TANK"] == 15


def test_each_brick_siege_tank_answers_only_its_own_pad(tmp_path):
    ws = _ws(tmp_path)
    slot = _join(ws)
    _open_cart(ws, "Brick Siege")
    _run(ws, 2)
    tanks = ws.ns["tanks"]
    p1x, p2x = tanks[0].x, tanks[1].x

    # Player two drives LEFT; player one is not touched.
    _hold(slot, "left")
    _run(ws, 6)
    assert tanks[1].x < p2x, "player two moved"
    assert tanks[0].x == p1x, "and player one did NOT"

    # Now player one drives RIGHT off the local console's own controls.
    _hold(slot)
    ws.input.set_held("right", True)
    _run(ws, 6)
    assert tanks[0].x > p1x, "player one moved"


def test_brick_siege_gives_each_kid_their_own_bullet(tmp_path):
    """Sharing one shot between two players makes each of them feel like their
    own trigger is broken, because the other one's bullet eats it."""
    ws = _ws(tmp_path)
    slot = _join(ws)
    _open_cart(ws, "Brick Siege")
    _run(ws, 2)
    bullets = ws.ns["bullets"]
    del bullets[:]
    tanks = ws.ns["tanks"]
    ws.ns["shoot"](tanks[0])
    ws.ns["shoot"](tanks[1])
    mine = [b for b in bullets if b.player != ws.ns["ENEMY"]]
    assert len(mine) == 2, "both players got their shot off"
    assert sorted(b.player for b in mine) == [0, 1]
    assert slot is not None


def test_harpoon_pop_fields_a_second_hunter_who_starts_apart(tmp_path):
    ws = _ws(tmp_path)
    _join(ws)
    _open_cart(ws, "Harpoon Pop")
    _run(ws, 4)
    assert ws.cart_error is None
    hunters = ws.ns["stage"].hunters
    assert len(hunters) == 2
    assert hunters[0].x < hunters[1].x, "one third in from each wall"
    assert ws.ns["BODY"][0] != ws.ns["BODY"][1], "and told apart by colour"


def test_each_harpoon_pop_hunter_answers_only_its_own_pad(tmp_path):
    ws = _ws(tmp_path)
    slot = _join(ws)
    _open_cart(ws, "Harpoon Pop")
    _run(ws, 2)
    hunters = ws.ns["stage"].hunters
    a0, b0 = hunters[0].x, hunters[1].x

    _hold(slot, "left")
    _run(ws, 6)
    assert hunters[1].x < b0
    assert hunters[0].x == a0

    _hold(slot)
    ws.input.set_held("right", True)
    _run(ws, 6)
    assert hunters[0].x > a0


def test_each_harpoon_pop_hunter_has_their_own_rope(tmp_path):
    ws = _ws(tmp_path)
    _join(ws)
    _open_cart(ws, "Harpoon Pop")
    _run(ws, 2)
    hunters = ws.ns["stage"].hunters
    ws.ns["shoot"](hunters[0])
    shooting = ws.ns["shooting"]
    assert shooting(hunters[0])
    assert not shooting(hunters[1]), "one kid firing must not spend the other's shot"
    ws.ns["shoot"](hunters[1])
    assert shooting(hunters[1])


def test_harpoon_pop_is_co_op_and_ends_only_when_everybody_is_out(tmp_path):
    ws = _ws(tmp_path)
    _join(ws)
    _open_cart(ws, "Harpoon Pop")
    _run(ws, 2)
    hunters = ws.ns["stage"].hunters

    hunters[0].lives = 1
    ws.ns["hurt"](hunters[0])
    assert hunters[0].lives == 0
    assert ws.ns["stage"].mode == "play", "one player down is not game over"

    hunters[1].lives = 1
    ws.ns["hurt"](hunters[1])
    _run(ws, 1)
    assert ws.ns["stage"].mode == "over", "both down IS"


def test_the_carts_run_a_two_player_frame_without_error(tmp_path):
    """The whole point, end to end: open each cart with a second controller
    joined and drive real frames, drawing included."""
    ws = _ws(tmp_path)
    slot = _join(ws)
    for title in TWO_PLAYER_CARTS:
        _open_cart(ws, title)
        assert ws.ns["players"]() == 2, title
        _hold(slot, "right", "a")
        _run(ws, 20)
        assert ws.cart_error is None, "%s: %s" % (title, ws.cart_error)
        _hold(slot)


def test_both_carts_declare_the_multiplayer_permission(tmp_path):
    """Two-console play is gated on it, and a cart that forgot it would link
    with nobody while looking perfectly fine on one console."""
    import json
    for folder in ("moybyte.brick_siege", "moybyte.harpoon_pop"):
        man = json.loads(
            (ROOT / "system_carts" / (folder + ".moy") / "manifest.json")
            .read_text(encoding="utf-8"))
        assert "multiplayer" in man["moybyte"]["permissions"], folder


def test_a_linked_match_reports_no_pointer(tmp_path):
    """Only BUTTONS cross the radio, so a touch read during a match would move
    this screen's player and not the other's -- a divergence the lockstep
    exchange can neither see nor heal. touch() answers None for the duration,
    and a touch-driven cart falls back to its button path."""
    ws = _ws(tmp_path)
    _open_cart(ws, "Harpoon Pop")
    _run(ws, 2)

    class _P:
        x, y, click, down = 100, 50, True, True
    ws.input.pointer = _P()
    _run(ws, 1)
    assert ws.ns["touch"]() is not None, "solo, the pointer is a pointer"

    ws.input.netplay_live = True
    assert ws.ns["touch"]() is None, "linked, there is no pointer"
    ws.input.netplay_live = False
    assert ws.ns["touch"]() is not None


def test_the_world_check_reads_the_fields_of_a_carts_own_objects(tmp_path):
    """Brick Siege keeps its tanks as Tank objects. The desync check's world
    digest reads the fields of an object of a class the cart wrote, so a tank
    two consoles put on different squares is a world that differs; the
    console's own objects (`net`, `prefs`) and classes stay out of it."""
    from runtime.players import world_text
    from runtime.run import cart_api
    ws = _ws(tmp_path)
    _open_cart(ws, "Brick Siege")
    _run(ws, 2)
    api = set(cart_api.make_api(ws.run.canvas, ws.input, {}))
    world = world_text(ws.ns, api)
    tank = ws.ns["tanks"][0]
    assert "tanks=[{'alive':True," in world and "'x':%r" % tank.x in world
    assert "net=" not in world and "prefs=" not in world
    tank.x += 1
    assert world_text(ws.ns, api) != world


def _match_state(ws):
    import moy_world
    moy_world.use(ws.run.player.world.w)        # this console's, of the two in the process
    st = ws.ns["stage"]
    return (st.mode, st.score, st.level, [(h.x, h.lives) for h in st.hunters],
            [(b.x, b.y) for b in ws.ns["world"].each("bubble")])


def test_harpoon_pop_starts_again_on_both_consoles(tmp_path, monkeypatch):
    """After a game over either kid's button starts the next game on both
    consoles of a match, in the same tick, and the two are one game throughout."""
    import test_espnow_link as link
    seen, over = ({}, {}), []

    def watch(_k, wss):
        for i, ws in enumerate(wss):
            np = ws.run.player.netplay
            if np is not None and ws.ns is not None and hasattr(ws.ns.get("stage"), "hunters"):
                assert not ws.run.player.game_ui.pausing(), "no menu stands before a match"
                seen[i].setdefault(np.frame, _match_state(ws))
    link._two_consoles(tmp_path, monkeypatch, "Harpoon Pop", 0.2, 2500, tamper=watch, step=22)
    both = sorted(set(seen[0]) & set(seen[1]))
    over = [f for f in both if seen[0][f][0] == "over"]
    assert over and seen[0][both[-1]][0] != "over", "the premise: a game ended, and another began"
    apart = [f for f in both if seen[0][f] != seen[1][f]]
    assert not apart, (apart[0], seen[0][apart[0]], seen[1][apart[0]])
