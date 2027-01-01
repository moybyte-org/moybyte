"""A native game's seats (sdk/include/moybyte/frame.h, THE SEATS;
runtime/run/elf_run.py): its frame message carries the run's players and
every player's buttons, a match hands it one tick a message and waits for
it to take each, and a module built before the seats still plays.

tests/fixtures/elf/elf_seats.moy folds every frame it reads into a hash
shown in its screen's first pixels; a copy whose id is "elf.slow" falls
behind, one whose is "elf.hang" stops taking frames.
tests/fixtures/elf/elf_game16.moy is elf_game built against the frame
header as it was before the seats.
"""

import json
import os
import random
import shutil

import pytest

from tests.test_espnow_link import _Air, _Clock, _FakeRadio, _FakeWlan
from ws_helpers import frames_until, open_cart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "elf")
NAMES = ("left", "right", "up", "down", "a", "b")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from tools import elf_cart
    out = {}
    for name in ("elf_seats", "elf_game16"):
        dst = str(tmp_path_factory.mktemp(name) / (name + ".moy"))
        elf_cart.build(os.path.join(FIX, name + ".moy"), dst, ["host"], signed=False)
        out[name] = dst
    return out


_OPEN = []


@pytest.fixture(autouse=True)
def _games_closed():
    """Every console a test built has its game closed after it: the native
    tier's process table is the host's."""
    yield
    while _OPEN:
        lua = _OPEN.pop().run.player.lua
        if lua is not None:
            lua.close()


def _console(path):
    from ws_helpers import build_ws
    ws = build_ws(path)
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    _OPEN.append(ws)
    return ws


def _install(ws, src, cid=None, fields=None):
    """Cart `src` into console `ws`'s store, its id `cid` where given and
    `fields` over its manifest's."""
    dst = os.path.join(ws.carts_root, os.path.basename(src))
    shutil.copytree(src, dst)
    if cid is not None or fields:
        mp = os.path.join(dst, "manifest.json")
        with open(mp) as f:
            m = json.load(f)
        m["id"] = cid or m["id"]
        m.update(fields or {})
        with open(mp, "w") as f:
            json.dump(m, f)
    ws.carts.rescan()


def _watch(ws):
    """{frames read: hash} of every frame the seats game shows from here on.
    Read as the console takes each (`ElfGame._took`): between two, the screen
    is the game's to write."""
    lua, seen = ws.run.player.lua, {}
    was = lua._took

    def took(got):
        was(got)
        px = bytes(lua._px[:8])
        seen.setdefault(int.from_bytes(px[4:8], "little"), int.from_bytes(px[:4], "little"))
    lua._took = took
    return seen


def _match(tmp_path, monkeypatch, built, ids, fields=None):
    """Two consoles over a fake air, each with the seats game under its id in
    `ids`, in a match the first hosted through the lobby."""
    import runtime.player as player_mod
    from runtime import players as link_mod

    air, clock = _Air(), _Clock()
    monkeypatch.setattr(player_mod, "_ticks_ms", clock)
    wss = []
    for i, mac in enumerate((b"\x01" * 6, b"\x02" * 6)):
        ws = _console(tmp_path / ("c%d" % i))
        radio = _FakeRadio(air, mac)
        radio.wlan = _FakeWlan(mac)
        ws.link = link_mod.EspNowLink(board="b%d" % i, name="n%d" % i, ticks_ms=clock,
                                      radio=radio, wlan=radio.wlan,
                                      launch=link_mod.launch_cart)
        _install(ws, built["elf_seats"], ids[i], fields)
        if fields:                  # a wasm cart's native module is the user's choice
            import app_perms
            aid = app_perms.app_id({"id": ids[i] or "elf.seats"})
            ws.consent.record(aid, ["full_access", "multiplayer"])
            ws.consent.opt(aid, "full_access", True)
        ws.spine.wifi_hold("link")
        wss.append(ws)
    a, b = wss
    item = next(c for c in a.carts.all if c.get("title") == "Seats Native")
    a.link.lobby_host(a, "Seats Native", cart_id="", cart=item)
    b.link.looking("Seats Native")
    joined = started = False
    for _ in range(250):
        clock.advance(160)
        a.link.poll(a)
        b.link.poll(b)
        if not joined:
            found = b.link.sessions_for("", "Seats Native")
            if found:
                p = found[0]
                b.link.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
                joined = True
        elif not started:
            lob = a.link.lobby_info()
            if lob is not None and lob.has_guest and lob.guest_ready:
                a.link.lobby_start(a)
                open_cart(a, "Seats Native", plan="nearby")
                started = True
        elif b.run.player.netplay is not None:
            break
    assert a.run.player.netplay is not None and b.run.player.netplay is not None, \
        "the match formed through the lobby: %r %r" % (a.cart_error, b.cart_error)
    return clock, wss


def _play(clock, wss, frames, step=17, until=None, real=False):
    """`frames` loop frames of `step` ms on both consoles, the kids changing
    buttons; each frame also `step` ms of the wall clock where `real` (a
    game's thread runs on it). With `until`, more of them until it answers
    true: how many ticks the games have taken is the machine's."""
    import time
    kids = random.Random(7)
    held = [set(), set()]

    def frame():
        clock.advance(step)
        for i, ws in enumerate(wss):
            if kids.random() < 0.15:
                held[i] = set(kids.sample(NAMES, kids.randint(0, 2)))
            ws.input.begin_frame()
            for n in NAMES:
                ws.input.set_held(n, n in held[i])
            ws.link._m.poll(clock())
            ws.frame(step / 1000)
            assert ws.cart_error is None, ws.cart_error
        if real:
            time.sleep(step / 1000)

    for _ in range(frames):
        frame()
    if until is not None:
        frames_until(frame, until)


@pytest.mark.serial  # its games run on the wall clock
def test_two_native_games_one_slow_read_the_same_frames(tmp_path, monkeypatch, built):
    """The guest's copy sleeps 80 ms every tenth frame, longer than a frame call waits for its present: each console's game
    still reads exactly the match's ticks, one a message, and the hash of
    every frame each has read agrees with the other's."""
    from runtime.elf_run import ElfGame
    clock, wss = _match(tmp_path, monkeypatch, built, (None, "elf.slow"))
    for ws in wss:
        assert isinstance(ws.run.player.lua, ElfGame)
    seen = [_watch(ws) for ws in wss]
    slow = wss[1].run.player.netplay
    _play(clock, wss, 240, step=33, real=True,
          until=lambda: len(set(seen[0]) & set(seen[1])) > 100 and slow.stall_ticks > 0)
    both = sorted(set(seen[0]) & set(seen[1]))
    assert len(both) > 100, "the premise: the games read many ticks (%d)" % len(both)
    bad = [k for k in both if seen[0][k] != seen[1][k]]
    assert bad == [], "the games' frames parted at frame %r" % (bad[:1],)
    assert slow.stall_ticks > 0, "the premise: the slow game held the match"
    assert max(both) <= min(ws.run.player.netplay.frame for ws in wss) + 1


@pytest.mark.serial  # its games run on the wall clock
def test_two_native_games_hear_a_row_of_the_pause_card_in_the_same_tick(
        tmp_path, monkeypatch, built):
    """The guest, then the host choose the game's row on the pause card
    mid-match: both games fold it in, at the same frame, so the hash of every
    frame each has read still agrees."""
    from ws_helpers import own_calls
    clock, wss = own_calls(lambda: _match(tmp_path, monkeypatch, built, (None, "elf.slow"),
                                          {"runtime": "wasm", "memory": 2,
                                           "extensions": ["moybyte.app"]}))
    seen = [_watch(ws) for ws in wss]
    heard = []
    for ws in wss:
        pl = ws.run.player
        pl.menu_item(1, "Fold")     # the game's moy_menuitem
        monkeypatch.setattr(pl, "menu_hear", lambda i, pl=pl, was=pl.menu_hear:
                            (heard.append((pl.netplay.index, pl.netplay.frame, i)), was(i)))
    for i in (1, 0):
        _play(clock, wss, 60, step=33, real=True)
        card = wss[i].pause
        card.show()
        if card._more:
            card.choose(card.rows.index(card.GAME_MENU))
        card.choose(card.rows.index("Fold"))
    _play(clock, wss, 60, step=33, real=True,
          until=lambda: len(heard) >= 4 and len(set(seen[0]) & set(seen[1])) > 60)
    assert len(heard) == 4 and sorted(h[1:] for h in heard if h[0]) == sorted(
        h[1:] for h in heard if not h[0])
    both = sorted(set(seen[0]) & set(seen[1]))
    assert len(both) > 60, "the premise: the games read many ticks (%d)" % len(both)
    assert [k for k in both if seen[0][k] != seen[1][k]] == []


@pytest.mark.serial  # its games run on the wall clock
@pytest.mark.parametrize("ids, parted", (((None, "elf.slow"), None), ((None, "elf.parted"), 128)))
def test_two_native_games_worlds_are_compared_and_one_that_parted_is_said(
        tmp_path, monkeypatch, built, ids, parted):
    """Each game says its world for the 28th of every 32 ticks
    (moy_match_digest), with no check asked for: every checkpoint compares
    the two, a slow game's too, and the first after one differs (its
    hundredth frame, so checkpoint 128) names the frame on both consoles."""
    # A compiled cart that declares the app extension holds an app run, which
    # the OS rows answer under (Player._app_run).
    from ws_helpers import own_calls
    # A machine busy enough to hold the slow game back past a checkpoint leaves
    # that one with no world to compare, so such a match is played again.
    for go in range(3):
        clock, wss = own_calls(lambda: _match(tmp_path / str(go), monkeypatch, built, ids,
                                              {"runtime": "wasm", "memory": 2, "extensions": ["moybyte.app"]}))
        nps = [ws.run.player.netplay for ws in wss]
        assert not any(ws.link._m.world_check for ws in wss)
        _play(clock, wss, 260, step=33, real=True)
        if all(all(np._m._m.s.ck_w) for np in nps):
            break
        for ws in wss:
            ws.spine.exit()
    for np in nps:
        assert np.frame > 192 and all(np._m._m.s.ck_w), "the premise: every checkpoint holds a world"
        if parted is None:
            assert np.checks >= 4 and np.desync < 0, (np.checks, np.desync)
        else:
            assert (np.desync, np.desync_kind) == (parted, 2)


def test_a_game_that_stops_taking_its_ticks_ends_the_match_on_both_consoles(
        tmp_path, monkeypatch, built):
    """The guest's game takes thirty frames and then none: its console waits
    for it as for a missing input, the frame loop going on (its pause and
    its stop stay live), until the match gives up on both consoles."""
    clock, wss = _match(tmp_path, monkeypatch, built, (None, "elf.hang"))
    nps = [ws.run.player.netplay for ws in wss]
    _play(clock, wss, 1200)
    assert all(np.dead for np in nps), [(np.frame, np.stalls, np.dead) for np in nps]
    assert nps[1].frame <= 32
    b = wss[1]
    b.spine.exit()
    assert b.run.player.lua is None, "the stop ended the hung game"


def test_outside_a_match_a_busy_game_s_ticks_still_merge(tmp_path, monkeypatch, built):
    """One console, no match: the slow copy's frames carry the ticks it was
    busy for (their milliseconds added), as every native game's do."""
    ws = _console(tmp_path / "solo")
    _install(ws, built["elf_seats"], "elf.slow")
    open_cart(ws, "Seats Native")
    assert ws.run.player._np_ready is None
    import time
    seen, ticks = _watch(ws), []

    def frame():
        ws.input.begin_frame()
        ws.frame(1 / 60)
        ticks.append(1)
        time.sleep(0.004)
    assert frames_until(frame, lambda: len(ticks) >= 60 and max(seen, default=0) > 10)
    assert max(seen) < len(ticks), "the busy game read fewer messages than ticks"


def test_two_consoles_running_one_module_run_two_games(tmp_path, built):
    """Two live loads of one module are two instances, each with its own
    data (runtime/host/moyhost_elf.c): the seats game keeps its frame count
    in a global, and each console's counts only its own frames."""
    wss = [_console(tmp_path / ("c%d" % i)) for i in (0, 1)]
    for ws in wss:
        _install(ws, built["elf_seats"])
        open_cart(ws, "Seats Native")
    seen, sent = [_watch(ws) for ws in wss], []

    def frame():
        sent.append(1)
        for ws in wss:
            ws.input.begin_frame()
            ws.frame(1 / 30)
    assert frames_until(frame, lambda: len(sent) >= 20 and all(seen))
    counts = [max(s) for s in seen]
    assert all(0 < k <= len(sent) for k in counts), (counts, len(sent))


def test_a_module_built_before_the_seats_takes_its_buttons_beside_them(tmp_path, built):
    """elf_game16 parses sixteen input words: a frame carrying two players'
    seats after them moves its square as any frame does."""
    from runtime.players import PlayerRouter
    ws = _console(tmp_path / "old")
    _install(ws, built["elf_game16"])
    two = ws.input.players.add_player(1)
    assert ws.input.players.count() == 2 and isinstance(ws.input.players, PlayerRouter)
    open_cart(ws, "Game Sixteen")
    p = ws.run.player
    assert p.cart_error is None, p.cart_error

    def frame():
        ws.input.begin_frame()
        ws.frame(1 / 30)

    def left():
        cv = ws.run.canvas
        return next((x for x in range(cv.w) if cv.pix(x, 16) == 8), None)
    assert frames_until(frame, lambda: left() is not None) and left() == 16
    src = ws.input.source("kbd")
    src.set_button("right", True)
    two.set_mask(0, NAMES)
    assert frames_until(frame, lambda: left() >= 16 + 4 * 2), left()
    assert p.lua._words[16] == 2, "the frames carried the seats"
