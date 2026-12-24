"""The 2D event world on a board (native/moy_world, docs/future/world2d_2026-12.md):
its digest is the host's, in Python, Lua and C, through the Player; and the
seed games of the world against their classics. `tools/board.py pass BOARD -k
world2d` is the whole of it, and prints the numbers."""

import json
import tempfile
import time

import pytest

import glass
import p4_perf
import world2d_ports
from glass import needs, perf
from on_glass import RESCAN, _push_folder, _wasm_chip, cart_up, push_fixture, wasm_signing_key

WORLD = "__import__('moy_world')"
DIGEST = {"python": WORLD + ".digest(ws.run.player.world.w)",
          "lua": "__import__('moycore').world2d_digest()",
          "wasm": "ws.run.player.lua.pmem_cells()[0] & 0xffffffff"}
# The parity cart's ticks a sample may come from: the reads end before them.
TICKS = 3000


def push(board, make):
    """`make(folder)`'s cart folders onto the store, rescanned."""
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    with tempfile.TemporaryDirectory() as tmp:
        for out in make(tmp):
            _push_folder(board, glass.BOARD_DIR, str(out), root + "/" + out.name)
    board.pyval(RESCAN, timeout=60)


@needs("console", "lua")
@pytest.mark.parametrize("lang", ("python", "lua", pytest.param("wasm", marks=needs("wasm"))))
def test_world2d_digest_is_the_hosts(board, say, lang):
    """The parity cart run by the board's own Player, its world read now and
    then for fifteen seconds: each digest is the host's after some tick, a
    later one each time."""
    host = {}
    for t, d in enumerate(world2d_ports.digests(lang, TICKS)):
        host.setdefault(d, t + 1)
    chips = ()
    if lang == "wasm":
        wasm_signing_key()
        chips = (_wasm_chip(glass.BOARD_DIR),)
    push(board, lambda tmp: [world2d_ports.parity(lang, tmp, chips)])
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
            # past Harpoon Pop's title, and into play in either of its carts
            board.pyexec("c = ws.run.project.config\nif 'autoplay' in c: c['autoplay'] = 1", strict=True)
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


@needs("console", "lua")
def test_world2d_games_play_as_their_classics(board, say):
    """Each seed game of the world after the classic cart it was, on the same
    board in the same minutes, and Star Catcher's twin in Lua."""
    push(board, lambda tmp: [world2d_ports.classic(n, tmp) for n in world2d_ports.CLASSICS]
         + [world2d_ports.lua_twin(tmp)])
    for name in world2d_ports.CLASSICS:
        title = world2d_ports.seed_title(name)
        push_fixture(board, title)
        old, new = played(board, "Classic " + title), played(board, title)
        say(_shown("Classic " + title, old), _shown(title, new))
        rate = json.loads((world2d_ports.ROOT / "system_carts" / ("moybyte.%s.moy" % name) / "manifest.json")
                          .read_text()).get("fps", 30)
        assert new[0] > min(old[0], rate) * 0.92, "the world cart draws fewer frames than its classic"
    with perf.lock("Star Catcher Lua"):         # it ticks and draws in C: the console's own count
        try:
            got = p4_perf.measure(board, "star catcher lua", 6.0, lambda *_a: None)
            error = board.pyval("ws.run.player.cart_error", timeout=10, strict=True)
        finally:
            board.leave_cart()
    say("%-20s %5.1f fps" % (got["title"], got["fps"]))
    assert error is None and got["title"] == "Star Catcher Lua" and got["fps"] > 30, (got, error)
