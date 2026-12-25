"""The 2D event world on a board (native/moy_world, docs/future/world2d_2026-12.md):
its digest is the host's, in Python, Lua and C, through the Player. The seed
games' frame rates are the perf roster's (tests/glass/test_perf.py)."""

import json
import tempfile
import time

import pytest

import glass
import world2d_ports
from glass import needs
from on_glass import RESCAN, _push_folder, _wasm_chip, cart_up, wasm_signing_key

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
