"""THE SOAK (#389): a session's long life on a board just booted, every heap's
room held to its after-boot reading.

    tools/board.py tdeck soak --rounds 12

Collected only where MOYBYTE_GLASS_SOAK names the rounds (tests/glass's
docstring); a board pass skips it. The board is booted first, so the reading
the rounds are held to is the one a boot gives. Each round launches a Python
cart, a Lua cart, the compiled carts, a PICO-8 cart and the native one where
the board runs them, opens the Editor, listens for a beam and brings Wi-Fi
up and down, then reads every heap at the idle desk: PSRAM, internal SRAM,
the gc heap, the Lua heap and the code area (perf_pass.ROOM_SPEC and the
HEAPCAPS, CODE and OWNERS lines), the PSRAM ledger's caches dropped first:
the room a load finds. A table row a round shows the curve, and in the
first round a row a step shows which step takes what. The check fails where
a figure ends the last round past its allowance of the first round's reading
(perf_drift.SOAK): the session's reading once the boot has run every step
once, whose own cost over the boot's reading is the pass's drift checks'
(perf_drift.ALLOWANCE). It fails too where a compiled cart that fit beside
the VM after the boot no longer does (the launch verdict would stop the VM
for it: native/moy_play/moy_play_stop.c). After the rounds, the store fills
over the code area and empties, and the give-back the mount runs
(`moy_code.give`) returns the area to within a step of where it was.
"""

import os
import shutil
import tempfile
import time

import pytest

import glass
import on_glass
import perf_drift
import perf_pass
from glass import needs, perf

SECS = 3.0
# moy_wasm.fit's (need, block, free, largest) for the cart titled %r, the
# caches its load would drop dropped first: what the launch's VM-stop verdict
# reads (native/moy_play/moy_play_stop.c).
FIT = ("(lambda c: c and __import__('moy_wasm').fit(c['path'], c.get('main', 'main.wasm'), "
       "c['memory'], True))(next((c for c in ws.carts.all if c.get('title') == %r), None))")


def _fits(fit):
    return fit is None or (fit[0] <= fit[2] and fit[1] <= fit[3])


# Every unheld cache of the PSRAM ledger dropped: the room its fit check
# makes (moy_mem.room) for PSRAM's free bytes and every cache's, which the
# drops reach only once each unheld one is gone. A cache is the ledger's
# headroom, given back to the take that needs it (memory_budget.md section
# 2), so the room a load finds is the room with them gone.
DROP = "(lambda s: __import__('moy_mem').room(s[0] + s[15], 0))(__import__('moy_mem').stats())"


def read(st):
    """{name: KiB or None} of every figure SOAK holds, at the idle desk, the
    ledger's caches dropped first (DROP)."""
    b = st.b
    if glass.has("caches"):
        b.pyval(DROP, strict=True, timeout=30)
    got = {}
    for word, parse in (("heapcaps", perf_pass.heap_metrics),
                        ("room", perf_pass.room_metrics),
                        ("code", perf_pass.code_metrics),
                        ("owners", perf_pass.owners_metrics)):
        got.update(parse(b.cmd(word, wait_for=word.upper(), timeout=20.0)))
    return {name: (got.get(name) or {}).get("value") for name in perf_drift.SOAK}


def _row(label, figures, fits):
    cells = ["%8s" % ("-" if figures.get(n) is None else "%.0f" % figures[n])
             for n in perf_drift.SOAK]
    return "%-6s %s  %s" % (label, " ".join(cells),
                            " ".join("%s:%s" % (t.split()[0], "fits" if f else "STOPS")
                                     for t, f in fits.items()))


def _push_p8(b, work):
    """tiny_dash imported and pushed; its title."""
    import json
    import import_p8
    import p8_fixture
    out = os.path.join(work, "soak_p8.moy")
    import_p8.import_p8(p8_fixture.TINY_DASH_P8, out)
    with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
        title = json.load(f)["title"]
    root = str(b.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    on_glass._push_folder(b, glass.BOARD_DIR, out, root + "/soak_p8.moy")
    return title


def _push_jet(b, work):
    from tools import board_config, jet_cart
    import push_cart
    chip = board_config.load(glass.BOARD_DIR)["board"]["chip"]
    push_cart.push_folder(b, glass.BOARD_DIR, jet_cart.build(work, chips=(chip,)),
                          perf_pass.COMPILED_FOLDER)
    on_glass.mark_pushed(b, str(b.pyval("str(ws.carts_root)", timeout=20, strict=True))
                         .rstrip("/") + "/" + perf_pass.COMPILED_FOLDER)
    return perf_pass.COMPILED


def _pushed(push, *args):
    """`push(*args)`, or None where the board's store has no room for the
    cart (an Elecrow with no card runs on its small internal store): the
    soak goes on without it, and says so."""
    import push_cart
    try:
        return push(*args)
    except push_cart.StoreFull as exc:
        print("\nSOAK without a cart the store has no room for: %s" % exc)
        return None


def _editor(b, title):
    b.pyexec("ws._g['_soak_c'] = [c for c in ws.carts.all if c['title'] == %r][0]\n"
             "ws.open_in_editor(ws._g['_soak_c'])" % title, strict=True, timeout=30)
    b.drain(SECS)
    on_glass._home_desk(b)


def _beam(b):
    """The beam's receive state opened, listened in and stopped."""
    if not b.pyval("ws.link.beam_receive(ws)", timeout=20):
        raise RuntimeError("the beam's receive state did not open")
    b.drain(SECS)
    b.pyval("ws.link.beam_stop(ws)", timeout=20)
    b.drain(1.0)


def _wifi(b):
    """Wi-Fi held up until the station runs, then let go and stopped."""
    b.cmd("py ws.spine.wifi_hold('dev')", wait_for="PY", timeout=20)
    try:
        end = time.monotonic() + 20.0
        while on_glass.station_up(b) is False and time.monotonic() < end:
            b.drain(0.5)
        b.drain(SECS)
    finally:
        b.cmd("py ws.spine.wifi_release('dev')", wait_for="PY", timeout=20)
    end = time.monotonic() + 20.0
    while on_glass.station_up(b) and time.monotonic() < end:
        b.drain(0.5)


@needs("console")
def test_every_heaps_room_comes_back_round_after_round(board, wasm_carts):
    st = perf.stage(board)
    b = board
    rounds = glass.SOAK
    work = tempfile.mkdtemp(prefix="moy_soak_")
    carts = [("python", "Star Catcher")]
    compiled = []
    try:
        if glass.has("lua"):
            carts.append(("lua", "Sakura Lua"))
            carts.append(("p8", _pushed(_push_p8, b, work)))
        if glass.has("wasm"):
            compiled = [wasm_carts["hello"], _pushed(_push_jet, b, os.path.join(work, "jet"))]
            carts += [("wasm", t) for t in compiled]
        carts = [(r, t) for r, t in carts if t is not None]
        compiled = [t for t in compiled if t is not None]
        b.pyval(on_glass.RESCAN, timeout=60)
        st.put_back([t for r, t in carts if r in ("python", "lua")])
        on_glass.reboot(b, glass.BOARD_DIR)
        glass.arm(b)
        boot = read(st)
        boot_fits = {t: _fits(b.pyval(FIT % t, timeout=20, strict=True)) for t in compiled}
        print("\nSOAK %s, %d rounds; KiB: %s" % (glass.BOARD, rounds, " ".join(
            "%s" % n for n in perf_drift.SOAK)))
        print(_row("boot", boot, boot_fits))
        reads = []
        lost = []
        steps = [(title, lambda t=title: st.open_close(t, secs=SECS)) for _r, title in carts]
        steps.append(("Editor", lambda: _editor(b, "Star Catcher")))
        if glass.has("radio"):
            steps.append(("beam", lambda: _beam(b)))
        if glass.has("http"):
            steps.append(("Wi-Fi", lambda: _wifi(b)))
        for i in range(rounds):
            fits = {}
            for label, step in steps:
                if label in compiled:
                    fits[label] = _fits(b.pyval(FIT % label, timeout=20, strict=True))
                step()
                if i == 0:
                    # the first round a row a step: which one takes the room
                    print(_row(label.split()[0][:6], read(st), {}))
            reads.append(read(st))
            print(_row("r%d" % (i + 1), reads[-1], fits))
            lost += ["round %d: %s" % (i + 1, t) for t, f in fits.items()
                     if boot_fits.get(t) and not f]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    over = perf_drift.soak_over(reads[0], reads[-1]) if reads else []
    assert not lost, ("a compiled cart that fit beside the VM after the boot no longer "
                      "does: " + "; ".join(lost))
    assert not over, perf_drift.soak_text(over)


# The store grown over the code area and emptied, then the give-back run as
# the mount runs it (moy_code.give, native/moy_store/code_area.md section 1):
# files of 256 KiB under one folder until LittleFS has taken two steps of the
# area or `cap` files are written, all removed, then given back. (area's low
# end before, after the filling, files written, given()'s tuple, low end
# after); None where the store has no area.
GIVE = '''
import moy_code, os
def _give_check(cap=24):
    if moy_code.area() is None:
        return None
    step = 64 * 4096
    lo0 = moy_code.area()[0]
    buf = bytes(4096)
    os.mkdir("/glass_give")
    n = 0
    try:
        while moy_code.area()[0] < lo0 + 2 * step and n < cap:
            with open("/glass_give/%d" % n, "wb") as f:
                for _ in range(64):
                    f.write(buf)
            n += 1
        grown = moy_code.area()[0]
    finally:
        for name in os.listdir("/glass_give"):
            os.remove("/glass_give/" + name)
        os.rmdir("/glass_give")
    return (lo0, grown, n, moy_code.give(), moy_code.area()[0])
ws._g["_give_check"] = _give_check
'''


@needs("console", "code_area")
def test_an_emptied_store_gives_the_code_area_back(board):
    """After the rounds, the store fills over the code area and empties, and
    the give-back returns the area to within a step of where it was, with no
    reformat (#389)."""
    board.pyexec(GIVE, strict=True)
    try:
        got = board.pyval("ws._g['_give_check']()", strict=True, timeout=600)
    finally:
        board.pyexec("del ws._g['_give_check']", strict=True)
    if got is None:
        pytest.skip("this board's store predates the code area (an older image formatted it)")
    lo0, grown, n, given, lo = got
    step = 64 * 4096
    print("\nGIVE %s: area from %d KiB, %d KiB after %d files, %d KiB after the give-back; "
          "given %r" % (glass.BOARD, lo0 // 1024, grown // 1024, n, lo // 1024, given))
    assert grown >= lo0 + 2 * step, (
        "%d files of 256 KiB did not grow the store two steps over the area" % n)
    assert given[0] == 2, "the give-back gave nothing back: given() %r" % (given,)
    assert lo <= lo0 + step, (
        "the area came back to %d KiB from %d KiB, more than a step short of the %d KiB "
        "it started at" % (lo // 1024, grown // 1024, lo0 // 1024))
