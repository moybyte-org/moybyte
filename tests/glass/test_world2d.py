"""The 2D event world on a board (native/moy_world, docs/future/world2d_2026-12.md):
its digest is the host's, in both languages, through the Player; the seed
games ported by hand against their classics; and what a full world's step
costs. `tools/board.py pass BOARD -k world2d` is the whole of it, and prints
the numbers."""

import shutil
import tempfile
import time

import pytest

import glass
import world2d_ports
from glass import needs, perf
from on_glass import RESCAN, _push_folder, cart_up, push_fixture

WORLD = "__import__('moy_world')"
DIGEST = {"python": WORLD + ".digest(ws.run.player.world.w)",
          "lua": "__import__('moycore').world2d_digest()"}
# The parity cart's ticks a sample may come from: the reads end before them.
TICKS = 3000


def push(board, make):
    """`make(folder)`'s cart folders onto the store, rescanned."""
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    with tempfile.TemporaryDirectory() as tmp:
        for out in make(tmp):
            _push_folder(board, glass.BOARD_DIR, str(out), root + "/" + out.name)
    board.pyval(RESCAN, timeout=60)


def crowd(dest):
    out = world2d_ports.Path(dest) / "moybyte.world_crowd.moy"
    shutil.copytree(world2d_ports.ROOT / "tests" / "fixtures" / "world2d" / "crowd.moy", out)
    return out


@needs("console", "lua")
@pytest.mark.parametrize("lang", ("python", "lua"))
def test_world2d_digest_is_the_hosts(board, say, lang):
    """The parity cart run by the board's own Player, its world read now and
    then for fifteen seconds: each digest is the host's after some tick, a
    later one each time."""
    host = {}
    for t, d in enumerate(world2d_ports.digests(lang, TICKS)):
        host.setdefault(d, t + 1)
    push(board, lambda tmp: [world2d_ports.parity(lang, tmp)])
    title = world2d_ports.parity_title(lang)
    reply = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert reply is not None and "no cart match" not in reply, reply
    cart_up(board, title)
    ticks = []
    try:
        for _ in range(20):
            got = board.pyval(DIGEST[lang], timeout=10, strict=True)
            assert got in host, "after tick %s the board's digest %x is no tick's of the host" % (ticks[-1:], got)
            ticks.append(host[got])
            time.sleep(0.5)
    finally:
        board.leave_cart()
    say("%s digest equal to the host's at ticks %s" % (lang, ticks))
    assert ticks == sorted(ticks) and ticks[-1] > 300, ticks


@pytest.fixture
def say(capsys):
    """Prints past pytest's capture: a check that passes shows its numbers."""
    def out(*lines):
        with capsys.disabled():
            print("".join("\nworld2d: " + line for line in lines))
    return out


# The running cart's logic tick and its draw, each timed around the Player's
# own call: [µs, times] of each, and when the counts began.
TIMES = """
import time
def _w2d_time():
    us, diff = time.ticks_us, time.ticks_diff
    pl = ws.run.player
    t = ws._g['_w2d_t'] = [0, 0, 0, 0, time.ticks_ms()]
    def timed(f, i):
        def g(*a):
            t0 = us()
            f(*a)
            t[i] += diff(us(), t0)
            t[i + 1] += 1
        return g
    pl.update = timed(pl.update, 0)
    pl.draw = timed(pl.draw, 2)
    return True
def _w2d_read():
    t = ws._g['_w2d_t']
    pl = ws.run.player
    return t[:4] + [time.ticks_diff(time.ticks_ms(), t[4]), None if pl.cart_error is None else str(pl.cart_error)]
"""


def played(board, title, secs=6.0):
    """`title` run for `secs` past its first three seconds: (fps, a logic
    tick's µs, a draw's µs)."""
    board.pyexec(TIMES, strict=True)
    with perf.lock(title):
        reply = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
        assert reply is not None and "no cart match" not in reply, reply
        try:
            cart_up(board, title)
            time.sleep(3.0)
            assert board.pyval("ws._g['_w2d_time']()", timeout=10, strict=True) is True
            time.sleep(secs)
            up, ups, draw, draws, ms, error = board.pyval("ws._g['_w2d_read']()", timeout=10, strict=True)
        finally:
            board.leave_cart()
    assert error is None and ups and draws, (title, error, ups, draws)
    return draws * 1000.0 / ms, up / ups, draw / draws


def _shown(label, got):
    return "%-20s %5.1f fps, a tick %6.0f us, a draw %6.0f us" % ((label,) + got)


@needs("console")
def test_world2d_ports_play_as_their_classics(board, say):
    """Coin Quest and Star Catcher, each classic and then its world cart, on
    the same board in the same minutes."""
    push(board, lambda tmp: [world2d_ports.build(n, tmp) for n in world2d_ports.PORTS])
    for port, classic in world2d_ports.PORTS.values():
        push_fixture(board, classic)
        old, new = played(board, classic), played(board, port)
        say(_shown(classic, old), _shown(port, new))
        rate = 60 if port == "World Star Catcher" else 30
        assert new[0] > min(old[0], rate) * 0.95, "the port draws fewer frames than its classic"


@needs("console")
def test_world2d_step_by_where_its_fields_live(board, say):
    """A full world (World Crowd: 240 actors on a map) with the fields its
    step walks in internal SRAM and in PSRAM, turn about: the tick's
    difference is what the 6 KB buy."""
    push(board, lambda tmp: [crowd(tmp)])
    try:
        for _turn in range(3):
            for psram in (False, True):
                board.pyval(WORLD + ".hot_psram(%r)" % psram, timeout=10, strict=True)
                say(_shown("crowd, " + ("PSRAM" if psram else "internal"), played(board, "World Crowd")))
    finally:
        board.pyval(WORLD + ".hot_psram(False)", timeout=10)
