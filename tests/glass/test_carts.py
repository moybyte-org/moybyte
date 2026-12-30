# Map (grep -n a name to jump there):
#   cart_runs_and_exits             a launch through the launcher, left by the tier's door
#   a_front_run_makes_no_crossing   a run in the kernel's front, no Python a frame
#   pause_menu_holds_the_heap       the pause card's PSRAM, caches and heap growth taken out
#   paint_saves_a_stroke_on_leaving  Paint's save on leaving
#   -- a Lua app on the UI tree     a_lua_tree_app_runs_on_the_engine
#   a_lua_run_folds_to_the_glass_in_front  a Lua run folded to banded glass
#   a_small_game_keeps_its_speed_after_a_key  the game sent alone, the touch pad on the glass or not
#   a_pause_card_goes_with_its_run  a paused run left, or started over, from outside its card
#   test_a_cart_runs_and_exits      the tests start here
#   test_a_timer_and_a_thread_keep_their_time_behind_a_run_in_front  Python's due callbacks behind it
#   test_the_crash_record_names_a_python_cart  a hang or a fault in it is its own, not the console's
#   test_a_python_cart_that_hangs_is_stopped  a loop, a swallowed stop, a silent socket, a slow start
#   test_a_thread_and_the_console_print_at_once  the wire and the GIL, never waited for in a ring
#   test_a_carts_own_interrupts_end_with_it  a cart's machine.Timer and Pin.irq at its close
#   test_the_console_s_atan2_is_the_wasm_s  the numbers a match's two sides agree on
"""Python and Lua carts really running: launched through the launcher and
left by the tier's door, the pause menu's heap, the VM-free frames, a run
in front, the Lua tree app, a Lua run folded to banded glass, the numbers a
match's two sides must agree on, and Paint's save on leaving."""

import ast
import os
import shutil
import subprocess
import time

import pytest

import glass
import paint_scratch
import push_cart
from glass import needs, chaos
from on_glass import (a_cart_error_names_its_line, a_held_stick_keeps_the_front, CART_ERRORS, cart_up, KEEPS, ROOT, push_tiny_dash, a_picture_painted_once_stays, a_painted_ground_costs_no_copy, a_lent_canvas_is_the_plain_composite, WASM_RUN_SRAM_MAX, _Keeps, _clear_to_console, _door,
                      _home_desk, _in_the_room, _internal_heap, _runs_clean, run_gone, launched, can_front,
                      a_vm_free_frame_makes_no_crossing, push_fixture, _push_folder, RESCAN,
                      Background, less_service)


def paint_saves_a_stroke_on_leaving(board, budget_ms=3000):
    """One stroke on a blank page, then home: Paint saves it, in time, and the
    console that drew it is the one still running. A blank page is the
    picture encoder's worst case -- every window position matches to the end
    -- and a matcher that walked its whole window per position held the VM
    past the task watchdog there and restarted the console. Every save the
    drawing takes (the leave's, or the idle autosave's if it came first) is
    timed on the board, and the file must read back as the page."""
    _home_desk(board)
    assert board.pyval("ws.spine.open_app(ws.app('artwork'))", strict=True)
    board.drain(2.5)
    try:
        paint_scratch.begin(board)
        board.pyexec(
            "import time\n"
            "a = ws.app('artwork')\n"
            "ws._paint_probe = 1\n"
            "ws._paint_saves = []\n"
            "def _paint_timed(*args, _save=a._art.save):\n"
            "    t = time.ticks_ms()\n"
            "    ok = _save(*args)\n"
            "    ws._paint_saves.append((ok, time.ticks_diff(time.ticks_ms(), t)))\n"
            "    return ok\n"
            "a._art.save = _paint_timed\n"
            "def _paint_leave():\n"
            "    p = ws.app('artwork').doc.pix\n"
            "    ws._paint_pix = (min(p) != max(p), __import__('hashlib').sha256(p).digest())\n"
            "    ws.home.go_home()\n"
            "    return 1\n"
            "def _paint_glass(px, py):\n"
            "    w = getattr(ws.wm, 'windows', {}).get('artwork')\n"
            "    if w is None or w.ctx is None:\n"
            "        return a._to_glass((px, py))\n"
            "    was = a.layout\n"
            "    a.layout = w.ctx.artwork_layout\n"
            "    try:\n"
            "        gx, gy = a._to_glass((px, py))\n"
            "    finally:\n"
            "        a.layout = was\n"
            "    cx, cy, _cw, _ch = w.content_rect()\n"
            "    return (cx + gx, cy + gy)\n"
            "ws.mark_dirty()", strict=True)
        board.drain(1.0)
        # The page read in place (one colour; its digest at the leave): a copy
        # of it is 76 KB the heap a session has run in may not have in one piece.
        assert board.pyval("(lambda p: min(p) == max(p))(ws.app('artwork').doc.pix)",
                           strict=True), "the page is not blank"
        # Where the drawing stands on the glass: a window's layout is
        # installed only around its dispatch, so a probe between frames reads
        # the root's and must put the window's in for the question.
        (x0, y0), (x1, y1) = board.pyval(
            "(lambda a, g: (g(a.doc.W // 3, a.doc.H // 2), g(2 * a.doc.W // 3, a.doc.H // 2)))"
            "(ws.app('artwork'), ws._g['_paint_glass'])", strict=True)
        board.swipe(x0, y0, x1, y1, frames=20)
        board.pyval("ws._g['_paint_leave']()", timeout=60)
        board.drain(1.0)
        assert board.pyval("getattr(ws, '_paint_probe', 0)") == 1, (
            "the console restarted while Paint saved")
        saves = board.pyval("ws._paint_saves", strict=True)
        assert saves and all(ok for ok, _ms in saves), "Paint did not save: %r" % (saves,)
        worst = max(ms for _ok, ms in saves)
        assert worst < budget_ms, "a save held the console %d ms" % worst
        kind, name = board.pyval("(ws.app('artwork')._art.doc_kind(), "
                                 "ws.app('artwork')._art.doc_name())", strict=True)
        assert name, "the stroke was not saved under a name"
        assert board.pyval("ws._paint_pix[0]", strict=True), "the swipe drew nothing"
        same = board.pyval(
            "(lambda f: (lambda d: d is not None"
            " and __import__('hashlib').sha256(d[2]).digest() == ws._paint_pix[1])"
            "(f.decode_image(f.load(%r, %r)[0])))(ws.app('artwork')._art._files)" % (kind, name),
            strict=True)
        assert same, "the saved drawing does not read back as the page"
        return worst
    finally:
        board.pyval("[delattr(o, k) for o, k in ((ws.app('artwork')._art, 'save'), "
                    "(ws, '_paint_pix'), (ws, '_paint_probe'), (ws, '_paint_saves')) "
                    "if k in o.__dict__] and None")
        _home_desk(board)
        paint_scratch.end(board)


def cart_runs_and_exits(board, spec, title=None, door="quit", clear=0):
    """THE test the 2026-08-17 _GATE_SEQ regression bought: a staged-constant
    deletion broke make_spr_gate -- and therefore EVERY cart start -- while
    both boards' suites stayed green, because nothing on glass ever RAN a
    cart. Launch through the real launcher path, assert the cart is ticking,
    then leave by this tier's door.

    `door` is a real difference between the tiers, not a preference. "quit"
    is the kid-facing `cart_quit` flag the Player honors (the same flag the
    cart API's quit() verb sets), and on a fullscreen tier it pops all the way
    to the launcher, which is what those boards pin. "shell" is `ws.spine.exit()`,
    the desk's own close: on the windowed tier a run started from a
    projects/Settings arrangement does not pop through the flag, so those boards
    pin the launch and the close instead. `clear` ws.spine.exit()s that many times
    first, to shut whatever windows the tour above left open, and then enters
    console mode (`_clear_to_console`), so the run is the fullscreen one a
    kid starts from the home.
    """
    _clear_to_console(board, clear)
    # SERVICE and REFUSED from before the launch: a cart's load -- a compiled
    # cart's _init reading its own files -- is in them too.
    before = board.state(keys=("upcall_totals",))["upcall_totals"][3:]
    fronts = can_front(board)
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    launched(board, title, fronts, 2.5 if clear else 2.0)
    st = board.state()
    assert st.get("cart"), "the cart never started: %r" % st
    if title is not None:
        assert st["cart"] == title, st["cart"]
    assert not st.get("cart_error"), st["cart_error"]
    f0 = st["frames"]
    end = time.time() + 1.0
    while board.state(keys=("frames",))["frames"] <= f0 and time.time() < end:
        board.drain(0.1)
    assert board.state(keys=("frames",))["frames"] > f0, "the cart is not ticking"
    if st.get("front"):
        # The kernel drives the run (moy_play's front): the console's frame is
        # not running to read a flag, and the kernel's `end` is the door.
        board.cmd("end", wait_for="REMOTE end")
    elif door == "quit":
        board.cmd("py ws.input.cart_quit = True", wait_for="PY")
    else:
        board.cmd("py ws.spine.exit()", wait_for="PY")
    st = run_gone(board)
    assert not st.get("cart"), "%s did not end the run: %r" % (door, st)
    if door == "quit":
        assert st["stack"][-1] == "launcher", st["stack"]


# The VM-free seed games the zero-crossing check runs -- every seed the
# census gives that verdict: Bullet Storm asks for a colour by name and
# composites a layer every frame (col, draw_layer), Sakura Lua composites the
# static layer whose restore rides the DMA engine, Brick Siege Lua arms the
# radio link (multiplayer), Bench Lua draws every verb family. No image
# carries Bullet Storm (an official cart no store is seeded with), Brick Siege
# Lua or Bench Lua (test fixtures), which `_in_the_room` pushes for the check.
VM_FREE_SEEDS = (("bullet storm", "Bullet Storm"), ("sakura lua", "Sakura Lua"),
                 ("brick siege lua", "Brick Siege Lua"), ("bench lua", "Bench Lua"))


@_in_the_room
def a_front_run_makes_no_crossing(board, spec, title, clear=0, front=True):
    """The cart path's second checkpoint (docs/history/kernel_cartpath_2026-10.md §6):
    a VM-free seed game is the kernel loop's foreground -- its input, ticks,
    chrome and present in C -- so from its launch to its exit the run's own
    books hold NO upcall of any class (CONSOLE, APP, DRIVER, SERVICE,
    REFUSED), with the VM up. `state` and `end` are the kernel's words while
    it runs, so reading it and leaving it cross nothing either; the books
    frozen at the end are read back once the console has the frame again.
    On a console played by touch the console draws the run's first frames,
    painting the touch pad beside the game into every buffer before the
    front takes it (runtime/shell/touch_pad.py): those are CONSOLE
    crossings, and from the front's first frame to the exit there is none.
    `clear` is cart_runs_and_exits's. `front` False: a board whose
    compositor gives the kernel no front, where the console's frame drives
    the same Player -- its CONSOLE crossing a frame is the only one, and the
    run is left by the shell. SERVICE crossings are held to the background
    apps' own (on_glass.Background)."""
    import time
    _clear_to_console(board, clear)
    others = Background(board)
    fronts = can_front(board)
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    launched(board, title, fronts)
    ended = False
    try:
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert bool(st.get("front")) is front, "%s: front %r, expected %r: %r" % (
            title, st.get("front"), front,
            {k: st.get(k) for k in ("screen", "cart", "run", "play")})
        # VM-free, and it keeps the VM: under the `need` policy a Lua cart has
        # no footprint whose fit could fail, and a P4 has no stop at all
        # (docs/history/kernel_cartpath_2026-10.md section 5).
        run = dict(st["run"])
        assert run.pop("fit", None) is None, st["run"]
        assert run == {"runtime": "lua", "vm_free": True, "why": "free",
                       "stop": KEEPS if front else NO_FRONT, "vm_down": False}, st["run"]
        f0, t0 = st["play"]["frames"], st["play"]["ticks"]
        launch = list(st["play"]["upcalls"]) if front else [0] * 6
        assert less_service(launch)[1:] == [0] * 5, \
            "%s crossed into Python before the front: %r" % (title, launch)
        for _ in range(5):
            time.sleep(0.2)
            st = board.state(keys=("upcalls", "play", "front", "cart"))
            frame_up = st["upcalls"] if front else [0] + list(st["upcalls"][1:])
            assert less_service(frame_up) == [0, 0, 0, 0, 0, 0], \
                "a frame of %s crossed into Python: %r" % (title, st["upcalls"])
            run_up = list(st["play"]["upcalls"]) if front else [0] + list(st["play"]["upcalls"][1:])
            assert less_service(run_up) == less_service(launch), st["play"]
        assert st["play"]["frames"] > f0, "%s is not drawing" % title
        assert st["play"]["ticks"] > t0, "%s draws but never ticks" % title
        if front:
            board.cmd("end", wait_for="REMOTE end")
        else:
            board.leave_cart()
        ended = True
        run_gone(board)
        info = board.pyval("__import__('moy_play').info()")
        assert info[6] is True, "the run did not end: %r" % (info,)
        books = list(info[5]) if front else [0] + list(info[5][1:])
        assert less_service(books) == less_service(launch), \
            "%s crossed into Python from launch to exit: %r" % (title, info[5])
        others.made(books[3], title)
        # the console's frames before the front: the touch pad's, where it stood
        assert launch[0] == 0 or board.pyval("ws.tpad.on and ws.tpad.fits", strict=True), \
            "%s crossed into Python before the front with no pad: %r" % (title, launch)
        st = board.state()
        assert not st.get("cart") and not st.get("front"), st.get("screen")
    finally:
        if not ended:
            board.cmd("end", wait_for="REMOTE")
            run_gone(board)
# A board with no kernel front for the run: no stop lever (the P4s), or a
# present that cannot show the canvas.
NO_FRONT = _Keeps("front|lever")


def _psram_heap(board):
    regs = board.pyval("__import__('esp32').idf_heap_info(0x400)", strict=True)
    return sum(r[1] for r in regs), max(r[2] for r in regs)


def _free_heaps(board):
    """(internal SRAM free, PSRAM free, the Python heap's bytes) after a
    collection, so garbage a frame grab left on the Python heap is not read as
    a cost of what is measured. The heap's bytes are what its areas hold
    after the collection (`gc.areas()`, tools/patch_gc_meters.py): an area
    it grows is PSRAM it takes for whatever it next allocates, and a tail
    its sweep cuts (tools/patch_gc_shrink_tail.py) is PSRAM it gives back."""
    held = board.pyval("(lambda g: (g.collect(), g.areas()[1])[1])(__import__('gc'))",
                       strict=True)
    return _internal_heap(board)[0], _psram_heap(board)[0], held


def _cache_bytes(board):
    """The heap bytes the PSRAM ledger's caches hold (moy_mem.stats'
    cache_bytes): room the ledger gives back where a take needs it. A cache
    made of pages counts what its runs keep beside its own bytes, a run's
    front and tail (moy_pages_held), so PSRAM's free bytes and this move
    together when a cache is dropped and made again somewhere else."""
    return board.pyval("__import__('moy_mem').stats()[15]", strict=True)


# The pause menu keeps the paused frame whole in PSRAM (a 320x240 RGB565
# layer, 153,600 bytes) so the scrim can dim it under the card, and its
# washed copy in another: ledger caches (moy_mem.HELD_PAGE), made on an idle
# frame and kept until the ledger drops them (`PauseMenu.prealloc`). What it
# may take beyond the caches it holds: a layer an idle frame had not made
# yet, and the card's own widgets. Under the chaos lever's `refuse` the bar's
# strip over the card is a layer the bar keeps where its cache was refused
# (`BarLayer._draw_bar`), the cache it stands in for counted out as a cache is
# (`_pause_strips`).
PAUSE_PSRAM_MAX = 160 * 1024
# What a resume may leave behind in PSRAM, against the run before the menu,
# and the shadow blend's tables (moy_shape.c `lut_get`: 4,096 B and the
# heap's 4-byte header), minted at a boot's first shadow and kept since
# 94beb3d51 -- the card's own shadow, when the suite starts at this test.
PAUSE_PSRAM_LEAK_MAX = 4096 + 4100


def _pause_strips(board):
    """The bytes of the pause bar's strips. One the card's open makes under
    the chaos lever's `refuse` is a layer: the lever refuses every cache, and
    the bar keeps a layer where its strip's cache was refused."""
    return board.pyval(
        "sum(s[0].w * s[0].h * 2 for b in ws.bar_layer._bar_strips.get('pause', ()) "
        "for s in b if s and s[0] is not None)", strict=True)


def pause_menu_holds_the_heap(board, spec="Star Catcher"):
    """A running game's pause menu opens, pauses the game and closes back to
    it, on the heap the suite already guards: internal SRAM stays at or above
    moycore's floor and within WASM_RUN_SRAM_MAX of the run before the menu,
    and PSRAM gives back what the card took (its layers are kept from
    before the run, and the desk has warmed its covers before it: a walk
    still owed runs on the first idle frames it meets, the pause's, and
    keeps what it warmed, which is the shelf's and not the card's). Opened
    and closed by the console's one key (`ws.system_key`, the T-Deck's Mic).
    The dim over the paused game is the host's to check
    (tests/test_modal_scrim.py). Returns the heap numbers,
    {"sram": (before, during, after), "psram": (before, during, after)}."""
    end = time.time() + 60
    while board.pyval("ws.covers._seen", strict=True):
        assert time.time() < end, "the desk never finished warming its covers"
        board.drain(0.5)
    paused = False
    try:
        line = board.cmd("run %s" % spec, wait_for="REMOTE run")
        assert line is not None and "no cart match" not in line, line
        st = cart_up(board)
        assert st.get("cart") and not st.get("cart_error"), st
        title = st["cart"]
        floor = board.pyval("__import__('moycore').sram_report()[2]", strict=True)
        sram0, psram0, gc0 = _free_heaps(board)
        cache0 = _cache_bytes(board)
        strips0 = _pause_strips(board) if glass.CHAOS == "refuse" else 0

        board.pyexec("ws.system_key()", strict=True)
        paused = True
        board.drain(1.0)
        assert board.pyval("ws.pause.open", strict=True) is True
        assert board.pyval("ws.run.player.pace.paused", strict=True) is True
        sram1, psram1, gc1 = _free_heaps(board)
        cache1 = _cache_bytes(board)
        stand = _pause_strips(board) - strips0 if glass.CHAOS == "refuse" else 0

        board.pyexec("ws.system_key()", strict=True)
        paused = False
        board.drain(1.0)
        assert board.pyval("ws.pause.open", strict=True) is False
        assert board.pyval("ws.run.player.pace.paused", strict=True) is False
        st = board.state()
        assert st.get("cart") == title and not st.get("cart_error"), st
        f0 = st["frames"]
        board.drain(1.0)
        assert board.state(keys=("frames",))["frames"] > f0, "the game is not ticking after resume"
        sram2, psram2, gc2 = _free_heaps(board)
        cache2 = _cache_bytes(board)
    finally:
        if paused:
            board.pyexec("ws.pause.close()")
        board.leave_cart()
    print("\nPAUSE internal SRAM free %d -> %d (open) -> %d, floor %d; "
          "PSRAM free %d -> %d (open) -> %d; caches %d -> %d (open) -> %d; "
          "Python heap %d -> %d (open) -> %d"
          % (sram0, sram1, sram2, floor, psram0, psram1, psram2, cache0, cache1, cache2,
             gc0, gc1, gc2))
    assert min(sram0, sram1, sram2) >= floor, (sram0, sram1, sram2, floor)
    assert sram0 - sram1 <= WASM_RUN_SRAM_MAX, (sram0, sram1)
    # what the card took and left, less what the ledger's caches took and left,
    # the Python heap's growth (an area grown for the card's widgets where the
    # run's live blocks filled the heap, which the drift checks hold: one
    # area grown or not is the heap's, test_perf_drift_gc_heap) and, under
    # `refuse`, the strip layers standing in for its cache
    assert (psram0 - psram1) - (cache1 - cache0) - (gc1 - gc0) - stand <= PAUSE_PSRAM_MAX, \
        (psram0, psram1, cache0, cache1, gc0, gc1, stand)
    assert (psram0 - psram2) - (cache2 - cache0) - (gc2 - gc0) <= PAUSE_PSRAM_LEAK_MAX, \
        (psram0, psram2, cache0, cache2, gc0, gc2)
    return {"sram": (sram0, sram1, sram2), "psram": (psram0, psram1, psram2)}


# -- a Lua app on the UI tree (runtime/run/uitree.lua, native/moy_uitree) ------
#
# Tree Form (tests/fixtures/uitree_lua/form.moy): the layer the image freezes
# (uitree_lua.py, tools/uitree_lua_freeze.py) lowers its page of rows, a field
# and an action into the C engine; A on the focused Add one fires the action
# in the engine, and its Lua handler counts the presses in pmem cell 0, which
# the run holds in its C (moycore_run.h) and `pmem_cells` reads, as board.py's
# `pmem` does: the console's Pmem is built from pmem.bin at its first read,
# once, so it is no view of the run's cells.

TREE_FORM = "Tree Form"
_TREE_FORM_PMEM = "ws.run.player.lua.pmem_cells()[0]"


def a_lua_tree_app_runs_on_the_engine(board, presses=3):
    """Tree Form runs from the launcher with no error, and each A it is given
    fires Add one: pmem cell 0 counts `presses`."""
    def press(b):
        assert b.pyval(_TREE_FORM_PMEM, strict=True) == 0
        for _ in range(presses):
            b.pyval("ws.input.set_held('a', True)", strict=True)
            b.drain(0.4)
            b.pyval("ws.input.set_held('a', False)", strict=True)
            b.drain(0.4)
        assert not b.state().get("cart_error")
        got = b.pyval(_TREE_FORM_PMEM, strict=True)
        assert got == presses, "%d presses of Add one counted %r" % (presses, got)
    _runs_clean(board, TREE_FORM, press)


# A VM-free Lua run in the kernel's front on a banded panel larger than its
# game canvas (the Guition S3, moy_glass.front): every present arms the fold
# over the game canvas and the scratch the binder hands it. The proof, between
# two front frames: the fold over those same arguments synthesizes the bands
# of the composite the console's blit_game makes of the same snapshot -- 0
# differing bytes -- and the composite one pixel off does not. A board whose
# system canvas is the game's (the S3 handhelds' one 320x240 canvas) has no
# such fold: a run in front draws the system canvas and the front presents
# it as it is (`front_bind`, device/desktop_spine.py), and a cart declaring a
# smaller canvas runs on the console's frames, folded by blit_game.
_FRONT_FOLD_PROOF = """
def _front_proof(shift):
    comp = ws.comp
    gc = ws.run.canvas
    gw, gh = gc.w, gc.h
    ox, oy, scale = ws.wm.viewport()
    assert scale == 1, scale
    fbw, fbh = comp.size()
    scr = ws.sys_canvas.front_scratch(gw, gh)
    comp.fold_fence()
    comp.snap_fence()
    back = comp._back
    fb = comp._fbs[back]
    try:
        comp.snap_scale_fold(gc._buf, 0, scr, gw, gh, 0, gw, ox, oy, scale)
        comp.snap_fence()
        bz = ws.sys_canvas.bezel_wire()
        z = bytes((bz & 0xFF, bz >> 8)) * fbw
        for y in range(fbh):
            fb[2 * fbw * y:2 * fbw * (y + 1)] = z
        src = memoryview(scr)
        for y in range(gh):
            a = 2 * ((oy + y) * fbw + ox + shift)
            fb[a:a + 2 * gw] = src[2 * gw * y:2 * gw * (y + 1)]
        return comp._lcd.fold_test(back)
    finally:
        comp.disarm_scale_fold()
"""


def a_lua_run_folds_to_the_glass_in_front(board, title="Brick Siege Lua", seconds=4.0):
    """`title` runs in the kernel's front, its frames folded through the
    flush (the fold's count climbs), and the proof above reads 0 -- and not 0
    for the composite one pixel off. Returns the folds counted. A test
    fixture is pushed for the check (`push_fixture`)."""
    push_fixture(board, title)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(3.0)
        assert board.pyval("__import__('moy_play').front_live()", strict=True), \
            "the run did not take the front"
        f0 = board.pyval("ws.comp.fold_count", strict=True)
        board.drain(seconds)
        f1 = board.pyval("ws.comp.fold_count", strict=True)
        assert board.pyexec(_FRONT_FOLD_PROOF, strict=True)
        bad = board.pyval("ws._g['_front_proof'](0)", timeout=120, strict=True)
        off = board.pyval("ws._g['_front_proof'](1)", timeout=120, strict=True)
        live = board.pyval("__import__('moy_play').front_live()", strict=True)
    finally:
        board.leave_cart()
    print("\nFRONT FOLD %s: %d folds in %.0fs, proof %r, one pixel off %r"
          % (title, f1 - f0, seconds, bad, off))
    assert f1 - f0 > 20 * seconds, "the front's frames were not folded"
    assert bad == 0, "the front's fold differs from its composite: %d bytes" % bad
    assert off > 0, "the proof cannot see a one-pixel shift"
    assert live, "the proof took the run out of the front"
    return f1 - f0


# (the board's clock in ms, frames folded, those sent as the game's window)
_FOLDS = "(lambda s: (__import__('time').ticks_ms(), s[0], s[3]))(ws.comp._lcd.fold_stats())"
SPEED_KEPT = 0.85


def a_small_game_keeps_its_speed_after_a_key(board, tmp_path, seconds=3.0):
    """A 128x128 game uncapped, started after a touch (the touch pad beside
    it, where the glass has one), after a key on the desk took the pad away,
    and after a touch again: as fast each time, every frame sent as the
    game's window. A place the window cannot start on sends the whole glass,
    a third of the speed on the Guition S3. A run in front keeps the pad it
    started with, so each is a start of its own."""
    folder = "after_a_key.moy"
    title = push_tiny_dash(board, glass.BOARD_DIR, str(tmp_path), folder)
    board.pyval("len(ws.carts.synced() or ())", timeout=60)
    pad = board.pyval("ws.tpad.available()", strict=True)
    keys = board.pyval("ws.tpad.keys_seen", strict=True)
    got = {}

    def play(name, shows):
        line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            board.drain(3.0)            # the start, and the frames that lay the bezel
            on, at = board.pyval("(ws.tpad.on, ws.wm.viewport())", strict=True)
            t0, n0, w0 = board.pyval(_FOLDS, strict=True)
            board.drain(seconds)
            t1, n1, w1 = board.pyval(_FOLDS, strict=True)
            assert not board.state().get("cart_error")
        finally:
            board.leave_cart()
        got[name] = 1000.0 * (n1 - n0) / (t1 - t0), n1 - n0, w1 - w0
        print("\nAFTER A KEY %-6s %5.1f fps, %d of %d frames the game's window, at %r"
              % (name, got[name][0], w1 - w0, n1 - n0, at))
        assert not pad or on == shows, "%s: the pad is %s" % (name, "there" if on else "away")
    board.cmd("uncap 1", wait_for="REMOTE uncap")
    try:
        board.pyexec("ws.input_used('touch')", strict=True)
        play("touch", True)
        board.pyexec("ws.input.source('ble').set_button('left', True)", strict=True)
        board.drain(0.3)
        board.pyexec("ws.input.source('ble').set_button('left', False)", strict=True)
        board.drain(0.3)
        play("key", False)
        board.pyexec("ws.input_used('touch')", strict=True)
        play("again", True)
    finally:
        board.pyexec("ws.input.source('ble').set_button('left', False)")
        board.cmd("uncap 0", wait_for="REMOTE uncap")
        board.pyexec("ws.tpad.keys_seen = %r; ws.tpad.sync()" % keys)
        push_cart.drop_folders(board, [folder])
    for name, (fps, n, w) in got.items():
        assert n > 20 * seconds, (name, got)
        assert w >= n - 1, "%s: %d of %d frames sent the whole glass" % (name, n - w, n)
        assert fps >= SPEED_KEPT * got["touch"][0], (name, got)


def a_pause_card_goes_with_its_run(board, title="Star Catcher", other="Tap Only Red"):
    """`title` paused, then left and started over from outside the card (the
    dev channel's `leave`, Home, `run`): the card is off the console's state
    and off the glass, where the screen is what a run left unpaused leaves,
    and the run that comes next is not held."""
    import board as tool

    def run(name):
        line = board.cmd("run %s" % name.lower(), wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        board.drain(2.0)

    def picture(rect):
        px, w, h = tool.grab(board, "screen", rect=rect)
        return [px[r * w + c] for r in range(0, h, 3) for c in range(0, w, 3)]

    ways = {"leave": board.leave_cart,
            "Home": lambda: board.pyexec("ws.home.go_home()", strict=True)}
    try:
        for way, go in ways.items():
            run(title)
            assert board.pyexec("ws.pause.show()"), board.last_error
            board.drain(1.0)
            rect = board.pyval("ws.pause.open and tuple(map(int, ws.pause.card_rect()))",
                               strict=True)
            assert rect, "the pause card did not open"
            card = picture(rect)
            assert board.pyexec("ws.pause.close()"), board.last_error
            board.drain(0.5)
            go()
            board.drain(2.0)
            plain = picture(rect)                       # as an unpaused run leaves it
            assert sum(a != b for a, b in zip(card, plain)) > len(card) // 10, (
                "%s: the card's place looks alike with and without it" % way)
            run(title)
            assert board.pyexec("ws.pause.show()"), board.last_error
            board.drain(1.0)
            go()
            board.drain(2.0)
            assert not board.pyval("ws.pause.open", strict=True), (
                "%s: the pause card outlived its run" % way)
            off = sum(a != b for a, b in zip(picture(rect), plain))
            assert off <= len(plain) // 20, (
                "%s: %d of %d pixels read in the card's place are not the screen's"
                % (way, off, len(plain)))
        run(title)
        assert board.pyexec("ws.pause.show()"), board.last_error
        board.drain(1.0)
        run(other)
        got = board.pyval("(ws.cart['title'], ws.pause.open, ws.run.player.pace.paused)",
                          strict=True)
        assert tuple(got) == (other, False, False), "run over a paused game: %r" % (got,)
    finally:
        board.leave_cart()
        board.pyexec("[ws.procs.close(p) for p in list(ws.procs.list)]")


@needs("console")
def test_a_cart_runs_and_exits(board):
    cart_runs_and_exits(board, "Star Catcher", title="Star Catcher", **_door())


@needs("console")
def test_a_pause_card_goes_with_its_run(board):
    a_pause_card_goes_with_its_run(board)


# More runs started over a live one than the code area has holds
# (MOY_CODE_PINS), and what they may leave of PSRAM: under one load of the
# cart's machine code (5.8 KB on an S3).
OVER_RUNS = 18
OVER_PSRAM_LEAK_MAX = 4096


def runs_over_a_live_one_hold_one_code(board, title="Star Catcher"):
    """The pause card's Restart, again and again: each run lets go of the
    code of the one it replaces, so the last still runs from the code area
    where the first did, and PSRAM is what it was."""
    def restart():
        board.pyexec("ws.pause.show()", strict=True)
        board.pyexec("ws.pause.choose(ws.pause.rows.index('Restart'))", strict=True, timeout=30)
        board.drain(0.5)
        return board.pyval("getattr(ws.run.player.code, 'where', None)", strict=True)

    def room():
        _sram, psram, held = _free_heaps(board)
        return psram + held + _cache_bytes(board)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    board.drain(2.0)
    try:
        first = restart()
        restart()
        before = room()
        where = [restart() for _ in range(OVER_RUNS)]
        left = before - room()
        print("RESTARTS %d: code %s, PSRAM kept %d B" % (OVER_RUNS, where[-1], left))
        assert where == [first] * OVER_RUNS, where
        assert left <= OVER_PSRAM_LEAK_MAX, "%d B of PSRAM kept by %d restarts" % (left, OVER_RUNS)
    finally:
        board.leave_cart()


@needs("console")
def test_runs_over_a_live_one_hold_one_code(board):
    runs_over_a_live_one_hold_one_code(board)


@needs("console", "lua")
def test_a_lua_cart_runs_and_exits(board):
    cart_runs_and_exits(board, "sakura lua", title="Sakura Lua", **_door())


@needs("console")
@chaos
def test_the_pause_menu_holds_the_heap(board):
    pause_menu_holds_the_heap(board)


@needs("console", "lua")
@pytest.mark.parametrize("spec,title", VM_FREE_SEEDS)
def test_a_vm_free_frame_makes_no_crossing(board, spec, title):
    a_vm_free_frame_makes_no_crossing(board, spec, title, **_door())


@needs("console", "lua")
@pytest.mark.parametrize("spec,title", VM_FREE_SEEDS)
def test_a_front_run_makes_no_crossing(board, spec, title):
    a_front_run_makes_no_crossing(board, spec, title, clear=_door()["clear"])


# A one-shot timer 700 ms into a silent game, and a thread asleep as long:
# when each came, in ms from the ask. A `py` word is a console frame, which
# runs what is held whatever the loop's sleep does, so nothing is sent until
# both are long due.
LATE = """def _late():
    import machine, time, _thread
    t0 = time.ticks_ms(); at = ws._g['_late_at'] = {}
    def mark(k):
        at[k] = time.ticks_diff(time.ticks_ms(), t0)
    def nap():
        time.sleep_ms(700)
        mark('thread')
    ws._g['_late_t'] = machine.Timer(2)
    if THREAD:
        _thread.start_new_thread(nap, ())
    else:
        ws._g['_late_t'].init(mode=machine.Timer.ONE_SHOT, period=700, callback=lambda t: mark('timer'))
ws._g['_late'] = _late"""


@needs("console", "lua")
def test_a_timer_and_a_thread_keep_their_time_behind_a_run_in_front(board):
    """What Python has due while the kernel drives a game (moy_front_wait.h):
    asked one at a time, since a thread awake runs the timer's callback."""
    if not can_front(board):
        pytest.skip("no kernel front: Python runs every frame")
    _clear_to_console(board, _door()["clear"])
    line = board.cmd("run sakura lua", wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        launched(board, "Sakura Lua", True)
        for what in ("timer", "thread"):
            assert board.pyval("exec(%r, dict(ws=ws)) or 1" % LATE.replace(
                "THREAD", str(what == "thread")), strict=True) == 1
            board.pyexec("ws._g['_late']()")
            board.drain(2.0)
            at = board.pyval("ws._g['_late_at']", strict=True)
            board.pyexec("ws._g['_late_t'].deinit()")
            assert 690 <= at.get(what, 0) <= 800, "%s due at 700 ms came at %r" % (what, at)
        assert board.state().get("front"), "the game was not in front"
    finally:
        board.cmd("end", wait_for="REMOTE")
        run_gone(board)


@needs("console", "lua", "check:touch")
def test_a_held_stick_keeps_the_front(board):
    a_held_stick_keeps_the_front(board, "brick siege lua", "Brick Siege Lua",
                                 clear=_door()["clear"])


@needs("console", "lua", "uitree")
def test_a_lua_tree_app_runs_on_the_engine(board, tree_form):
    a_lua_tree_app_runs_on_the_engine(board)


# A cart with interrupts and a thread of its own, counting into a list the
# test keeps past the cart's close. `own_part` is a module of the
# cart's own folder.
TICKER = {
    "manifest.json": """{"format": "moy-4", "title": "Ticker", "id": "local.ticker", "runtime": "python",
 "main": "main.py", "canvas": "320x240"}""",
    "main.py": """import machine, time, _thread
import own_part
at = [0] * 6
def tick(t):
    at[0] += 1
class Called:
    def __init__(self, n):
        self.n = n
        self.at = at
    def __call__(self, t):
        self.at[self.n] += 1
def edge(p):
    at[3] += 1
def nap():
    while 1:
        time.sleep_ms(50)
        at[4] += 1
timers = [machine.Timer(n) for n in range(3)]
for t, fn in zip(timers, (tick, own_part.counter(at, 1), Called(2))):
    t.init(mode=machine.Timer.PERIODIC, period=50, callback=fn)
if PIN >= 0:
    pin = machine.Pin(PIN, machine.Pin.OUT, value=0)
    pin.irq(edge, machine.Pin.IRQ_RISING)
_thread.start_new_thread(nap, ())
def _draw():
    cls(1)
""",
    "lib/own_part.py": """def counter(at, n):
    def tick(t):
        at[n] += 1
    return tick
"""}
SHELLS = """def _shells():
    import machine
    at = ws._g['_ticker_at']
    t = ws._g['_ticker_t'] = machine.Timer(3)
    def tick(t):
        at[5] += 1
    t.init(mode=machine.Timer.PERIODIC, period=50, callback=tick)
_shells()"""


@needs("console")
def test_a_carts_own_interrupts_end_with_it(board, tmp_path):
    """moy_kernel.end_irqs: the timer and the pin of a closed cart, of its
    main and of a module it brought, a function's and an object's, end; its
    thread stops at the first name gone, and the shell's timer goes on."""
    _clear_to_console(board, _door()["clear"])
    from tools import board_config
    free = sorted(p for r in board_config.hardware(board.board_dir)[2]
                  if r["name"] == "gpio" and r["class"] == "lease" for p in r["pins"])
    pin = free[0] if free else -1
    for name, text in TICKER.items():
        path = tmp_path / "ticker.moy" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace("PIN", str(pin)))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(tmp_path / "ticker.moy"), root + "/ticker.moy")
    board.pyval(RESCAN, timeout=60)
    pulse = "[__import__('machine').Pin(%d).value(v) for v in (1, 0) * 5]" % pin
    try:
        # A source cart's first run saves the compiled copy whose runs have its
        # folder's modules on their path (code_area.run_at).
        for _ in range(2):
            line = board.cmd("run ticker", wait_for="REMOTE run")
            assert line is not None and "no cart match" not in line, line
            board.drain(2.0)
            said = board.pyval("ws.run.player.cart_error or ''", strict=True)
            if "own_part" not in said:
                break
            board.leave_cart()
        assert not said
        board.pyexec("ws._g['_ticker_at'] = ws.run.player.ns['at']")
        assert board.pyval("exec(%r, dict(ws=ws)) or 1" % SHELLS, strict=True) == 1
        if pin >= 0:
            board.pyval(pulse, strict=True)
        board.drain(1.0)
        on = board.pyval("list(ws._g['_ticker_at'])", strict=True)
        assert all(n > 3 for i, n in enumerate(on) if pin >= 0 or i != 3), on
        board.leave_cart()
        board.drain(1.0)
        then = board.pyval("list(ws._g['_ticker_at'])", strict=True)
        seen = len(board.lines)
        if pin >= 0:
            board.pyval(pulse, strict=True)
        board.drain(1.0)
        now = board.pyval("list(ws._g['_ticker_at'])", strict=True)
        moved = [b - a for a, b in zip(then, now)]
        assert moved[:5] == [0] * 5 and moved[5] > 5, moved
        assert not [ln for ln in board.lines[seen:] if "NameError" in ln]
    finally:
        board.leave_cart()
        board.pyexec("[__import__('machine').Timer(n).deinit() for n in range(4)]")
        board.pyexec("ws._g.pop('_ticker_at', None)")
        if pin >= 0:
            board.pyexec("__import__('machine').Pin(%d, 0)" % pin)


@needs("console")
def test_the_crash_record_names_a_python_cart(board, tmp_path):
    """moy_play.h, THE CRASH RECORD: while a Python cart runs, a hang or a
    fault names it, and nothing once it is closed."""
    _clear_to_console(board, _door()["clear"])
    cart = tmp_path / "named.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(
        '{"format": "moy-4", "title": "Named", "id": "local.named", "runtime": "python",'
        ' "main": "main.py", "canvas": "320x240"}')
    (cart / "main.py").write_text("def _draw():\n    cls(1)\n")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(cart), root + "/named.moy")
    board.pyval(RESCAN, timeout=60)
    armed = "__import__('moy_crash').armed()"
    try:
        line = board.cmd("run named", wait_for="REMOTE run")
        assert line is not None and "no cart match" not in line, line
        board.drain(1.0)
        role, cid, pid = board.pyval(armed, strict=True)
        assert (role, cid) == ("game", "local.named")
        assert pid == board.pyval("ws.run.player.pid", strict=True)
        board.leave_cart()
        board.drain(0.5)
        assert board.pyval(armed, strict=True) is None
    finally:
        board.leave_cart()
        push_cart.remove_folders(board, ["named.moy"])


HANGS = {
    # name: (main.py, its error's head, its line)
    "loop": ("""n = 0
def _update(dt):
    global n
    n += 1
    while n > 30:
        try:
            n += 1
        except Exception:
            pass
""", "stuck: one frame ran over", (5, 6, 7, 8)),
    "swallowed": ("""n = 0
def _update(dt):
    global n
    n += 1
    while n > 30:
        try:
            while True:
                pass
        except:
            pass
""", "stuck: one frame ran over", (7, 8)),
    "network": ("""n = 0
def _update(dt):
    global n
    n += 1
    if n == 30:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 47123))
        s.recv(10)
""", "stuck: waited over", (9,)),
    "start": ("def _init():\n    while True:\n        pass\n", "stuck: one frame ran over", (2, 3)),
}


@needs("console")
@pytest.mark.parametrize("name", sorted(HANGS))
def test_a_python_cart_that_hangs_is_stopped(board, tmp_path, name):
    """moy_play.h, A PYTHON RUN IS A GUEST: the console stops it on its line
    and goes on, the same boot."""
    src, error, lines = HANGS[name]
    _clear_to_console(board, _door()["clear"])
    board.pyexec("ws._g['_same_boot'] = 1")
    cart = tmp_path / "hang.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(
        '{"format": "moy-4", "title": "Hang", "id": "local.hang", "runtime": "python",'
        ' "main": "main.py", "canvas": "320x240"}')
    (cart / "main.py").write_text(src + "def _draw():\n    cls(1)\n")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(cart), root + "/hang.moy")
    board.pyval(RESCAN, timeout=60)
    try:
        board.cmd("run hang", wait_for="REMOTE run", timeout=30)
        board.drain(7.0 if name != "start" else 1.0)
        err, line = board.pyval("(ws.run.player.cart_error, ws.run.player.crash_line)",
                                timeout=20, strict=True)
        assert err is not None and err.startswith(error) and line in lines, (err, line)
        assert board.pyval("ws._g.get('_same_boot')", strict=True) == 1
    finally:
        board.leave_cart()
        push_cart.remove_folders(board, ["hang.moy"])


EXITS = {
    "init": ("import sys\ndef _init():\n    sys.exit()\n", None),
    "update": ("import sys\ndef _update(dt):\n    sys.exit()\n", None),
    "handler": ("import sys, moybyte\ndef _init():\n    moybyte.after(0, sys.exit)\n", None),
    "words": ("import sys\ndef _update(dt):\n    sys.exit('no map here')\n", "no map here"),
}


@needs("console")
@pytest.mark.parametrize("name", sorted(EXITS))
def test_a_python_carts_sys_exit_ends_that_cart_alone(board, tmp_path, name):
    """A cart's SystemExit is its own end (Player.left), not the VM's reset:
    the console goes on, the same boot."""
    src, error = EXITS[name]
    _clear_to_console(board, _door()["clear"])
    board.pyexec("ws._g['_same_boot'] = 1")
    cart = tmp_path / "leave.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(
        '{"format": "moy-4", "title": "Leave", "id": "local.leave", "runtime": "python",'
        ' "main": "main.py", "canvas": "320x240"}')
    (cart / "main.py").write_text(src + "def _draw():\n    cls(1)\n")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(cart), root + "/leave.moy")
    board.pyval(RESCAN, timeout=60)
    try:
        board.cmd("run leave", wait_for="REMOTE run", timeout=30)
        board.drain(2.0)
        assert board.pyval("ws._g.get('_same_boot')", timeout=20, strict=True) == 1
        err, plays = board.pyval("(ws.run.player.cart_error, ws.wm.top_is_player())",
                                 timeout=20, strict=True)
        assert err == error and bool(plays) is (error is not None), (err, plays)
    finally:
        board.leave_cart()
        push_cart.remove_folders(board, ["leave.moy"])


PRINTERS = """def _printers():
    import _thread, time, machine
    n = ws._g['_printed'] = [0, 0]
    t0 = time.ticks_ms()
    def th():
        while time.ticks_diff(time.ticks_ms(), t0) < 2000:
            print('a line of a thread, longer than twenty bytes')
            n[0] += 1
            time.sleep_ms(3)
    def tick(t):
        print('a line of the console, longer than twenty bytes')
        n[1] += 1
    t = ws._g['_printer'] = machine.Timer(2)
    t.init(mode=machine.Timer.PERIODIC, period=10, callback=tick)
    _thread.start_new_thread(th, ())
_printers()"""


@needs("console")
def test_a_thread_and_the_console_print_at_once(board):
    """moy_conline.h, THE GIL: a thread's print waits for the wire and the
    console's for the GIL, and neither for good (a hang the watchdog ends)."""
    _clear_to_console(board, _door()["clear"])
    board.pyval("exec(%r, dict(ws=ws)) or 1" % PRINTERS, strict=True)
    board.drain(3.0)
    board.pyexec("ws._g['_printer'].deinit()")
    board.drain(0.5)
    n = board.pyval("ws._g.pop('_printed')", strict=True)
    assert n[0] > 50 and n[1] > 50, n


# Banded glass: the panel is fed by moy_flush's bands, and a small game
# canvas folds into them.
@needs("console", "lua", "flush")
def test_a_lua_run_in_front_folds_to_the_glass(board):
    if glass.fact("panel", "canvas") == [320, 240]:
        pytest.skip("the system canvas is the game's: a run in front presents it unfolded")
    a_lua_run_folds_to_the_glass_in_front(board)


@needs("console", "lua", "flush")
def test_a_small_game_keeps_its_speed_after_a_key(board, tmp_path):
    a_small_game_keeps_its_speed_after_a_key(board, tmp_path)


@needs("console")
@pytest.mark.parametrize("lang", ("python", "lua", "blocks"))
def test_a_picture_painted_once_stays(board, tmp_path, lang):
    a_picture_painted_once_stays(board, glass.BOARD_DIR, tmp_path, lang)


# Only the S3's fold takes a game's canvas (moy_fold.h).
@needs("console", "flush")
def test_a_lent_canvas_is_the_plain_composite(board, tmp_path):
    a_lent_canvas_is_the_plain_composite(board, glass.BOARD_DIR, tmp_path)


@needs("console")
def test_a_painted_ground_costs_no_copy(board, tmp_path):
    a_painted_ground_costs_no_copy(board, glass.BOARD_DIR, tmp_path)


@needs("console")
@pytest.mark.parametrize("title,words,line", [e[1:] for e in CART_ERRORS])
def test_a_cart_error_names_its_line(board, cart_errors, title, words, line):
    a_cart_error_names_its_line(board, title, words, line)


@needs("console")
@chaos
def test_leaving_paint_saves_a_stroke(board):
    paint_saves_a_stroke_on_leaving(board)


@needs("console")
@chaos
def test_files_opens_a_note_in_notes(board):
    """Files' Open on a note starts Notes on that document. Run inside Files'
    handler, the open went past the T-Deck's 16 KB VM stack and reset the
    console; it runs at the frame's start (runtime/system/front.py)."""
    _home_desk(board)
    name = board.pyval("(lambda c: c.save('docs', 'glass note', c.encode_text('from glass'))[0])"
                       "(ws.app_context('glass', ('files',)).files)", strict=True)
    assert name, "the note was not saved"
    try:
        board.pyexec("ws._notes_probe = 1\n"
                     "ws.spine.open_app(ws.app('files'))", strict=True)
        board.drain(2.0)
        board.pyexec("a = ws.app('files')\n"
                     "a.open_place('documents')\n"
                     "a._act('OPEN', %r)" % name, strict=True)
        board.drain(3.0)
        assert board.pyval("getattr(ws, '_notes_probe', 0)") == 1, "the console restarted"
        st = board.state()
        assert st.get("cart") == "Notes" and not st.get("cart_error"), st
        assert board.pyval("ws.run.player.ns['ed'].name()", strict=True) == name
    finally:
        board.leave_cart()
        # removed, not deleted: Files' delete would fill the card's Trash, a note a run
        board.pyexec("import os as _os\n"
                     "for _f in (ws.carts_store.file_path, ws.carts_store.history_path):\n"
                     "    _p = _f('docs', %r, ws.carts_root)\n"
                     "    try:\n        _os.remove(_p)\n    except OSError:\n        pass\n"
                     "    __import__('moy_store').forget_bak(_p)" % name)
        board.pyexec("if hasattr(ws, '_notes_probe'):\n    del ws._notes_probe")
        _home_desk(board)


ATAN2_ARGS = [(y, x) for y in (-7.5, -1.0, -0.3, 0.0, 0.2, 1.0, 3.25, 100.0)
              for x in (-9.0, -1.0, -0.05, 0.0, 0.4, 1.0, 2.5, 1e-3)]
ATAN2 = ("[__import__('binascii').hexlify(__import__('struct').pack('<f', "
         "__import__('math').atan2(y, x))).decode() for (y, x) in %r]" % (ATAN2_ARGS,))
RUN_WASM = """
import { pathToFileURL } from "node:url";
const { MOY_DIST: dist, MOY_CODE: code } = process.env;
const { loadMicroPython } = await import(pathToFileURL(dist + "/micropython.mjs").href);
const out = [];
const mp = await loadMicroPython({ heapsize: 8 << 20, stdout: (l) => out.push(l) });
mp.runPython(code);
process.stdout.write(out.join("\\n") + "\\n");
"""


@needs("console")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_console_s_atan2_is_the_wasm_s(board, tmp_path):
    """math.atan2 over every quadrant and both axes, as the single the VM
    keeps, on this console and in the browser's wasm: one answer, or a Python
    cart that steers by it parts the two sides of a match."""
    dist = ROOT / "firmware" / "web_runner" / "dist"
    if not (dist / "micropython.mjs").exists():
        pytest.skip("web_runner dist/ not built")
    deck = board.pyval(ATAN2, timeout=60, strict=True)
    script = tmp_path / "atan2.mjs"
    script.write_text(RUN_WASM)
    run = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120,
                         env=dict(os.environ, MOY_DIST=str(dist),
                                  MOY_CODE="print(repr(%s))" % ATAN2))
    assert run.returncode == 0, run.stderr[-1500:]
    wasm = ast.literal_eval(run.stdout.strip().splitlines()[-1])
    apart = [(a, d, w) for a, d, w in zip(ATAN2_ARGS, deck, wasm) if d != w]
    print("atan2: %d of %d agree between the %s and the wasm; apart: %s"
          % (len(ATAN2_ARGS) - len(apart), len(ATAN2_ARGS), glass.BOARD, apart))
    assert len(deck) == len(wasm) == len(ATAN2_ARGS)
    assert not apart, apart


# An imported PICO-8 cart reads its sheet as memory: 0x0000-0x1fff is the
# sprite sheet, its upper half doubling as map rows 32-63, as on PICO-8. The
# machine packs those bytes from the sheet when it opens, and a board run's
# own sheet is filled from its file after that (device/moycore_glue.py's
# _sheet_file), so the run packs them again once it is
# (moycore_lua_p8_sheet). Sheet row 64 begins with pixels 2, 1: the byte at
# 0x1000 is 0x12, and map cell (0, 32) is that byte.
P8_SHEET_TITLE = "P8 Sheet Probe"
P8_SHEET_SRC = ("pico-8 cartridge // http://www.pico-8.com\nversion 42\n__lua__\n"
                "-- " + P8_SHEET_TITLE + "\n"
                "byte, cell, low = peek(0x1000), mget(0, 32), peek(0x0000)\n"
                "function _update() end\n"
                "function _draw() cls(0) end\n"
                "__gfx__\n"
                + "".join(("21" if y == 64 else "70" if y == 0 else "00") + "0" * 126 + "\n"
                          for y in range(128)))


@needs("console", "lua")
def test_an_imported_p8_cart_reads_its_sheet_as_memory(board, tmp_path):
    import import_p8
    src = tmp_path / "sheet_probe.p8"
    src.write_text(P8_SHEET_SRC, encoding="utf-8")
    local = tmp_path / "p8_sheet_probe.moy"
    import_p8.import_p8(str(src), str(local))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_folder(board, board.board_dir, str(local), root.rstrip("/") + "/p8_sheet_probe.moy")
    board.pyval(RESCAN, timeout=60)

    def read(b):
        got = b.pyval("[ws.run.player.lua.get_global(k) for k in ('byte', 'cell', 'low')]",
                      timeout=10, strict=True)
        assert got == [0x12, 0x12, 0x07], got
    _runs_clean(board, P8_SHEET_TITLE, read)
