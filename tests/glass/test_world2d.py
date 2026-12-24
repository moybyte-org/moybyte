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
from on_glass import RESCAN, _push_folder, cart_up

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
def test_world2d_digest_is_the_hosts(board, lang):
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
    print("world2d: %s digest equal to the host's at ticks %s" % (lang, ticks))
    assert ticks == sorted(ticks) and ticks[-1] > 300, ticks


def _shown(st, label):
    fps, frame = st.metrics.get(label + " fps"), st.metrics.get(label + " frame")
    return "%-26s fps %s  frame ms %s  %s" % (
        label, fps and fps["value"], frame and frame["value"],
        st.conditions.get("split", {}).get(label))


@needs("console")
def test_world2d_ports_play_as_their_classics(board):
    """Coin Quest and Star Catcher, each classic and then its world cart, on
    the same board in the same minutes."""
    push(board, lambda tmp: [world2d_ports.build(n, tmp) for n in world2d_ports.PORTS])
    st = perf.stage(board)
    st.begin()
    pushed = []
    try:
        for name, (port, classic) in world2d_ports.PORTS.items():
            pushed += st.push_fixtures([classic])
            for title in (classic, port):
                with perf.lock(title):
                    st.cart(title, split=True)
    finally:
        st.end(pushed)
    print("\n".join("world2d: " + _shown(st, t) for pair in world2d_ports.PORTS.values() for t in reversed(pair)))
    for port, _classic in world2d_ports.PORTS.values():
        assert port + " fps" in st.metrics, st.errors


@needs("console")
def test_world2d_step_by_where_its_fields_live(board):
    """A full world (World Crowd: 240 actors on a map) with the fields its
    step walks in internal SRAM and in PSRAM, turn about: PERF's logic time
    is what the 6 KB buy."""
    push(board, lambda tmp: [crowd(tmp)])
    st = perf.stage(board)
    st.begin()
    labels = []
    try:
        for turn in (1, 2):
            for psram in (False, True):
                board.pyval(WORLD + ".hot_psram(%r)" % psram, timeout=10, strict=True)
                label = "crowd %s %d" % ("psram" if psram else "internal", turn)
                labels.append(label)
                with perf.lock("World Crowd"):
                    st.cart("World Crowd", label=label, split=True)
    finally:
        board.pyval(WORLD + ".hot_psram(False)", timeout=10)
        st.end()
    print("\n".join("world2d: " + _shown(st, label) for label in labels))
    assert all(label + " fps" in st.metrics for label in labels), st.errors
