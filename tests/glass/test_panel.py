# Map (grep -n a name to jump there):
#   a_leaked_session_leaves_the_panel_flushing  the card's session and the panel's bus
#   draw_gates_are_installed        and draw_gates_take_the_traffic: the C canvas's gates
#   idle_blank_and_wake             and idle_saver_and_wake: the idle ladder
#   -- the windowed tier's three PERF columns  wm_meters_answer_for_the_frame_they_measured
#   a_drag_touches_no_storage_and_rebuilds_no_cache  a window's drag
#   test_the_panel_is_its_declared_glass  the tests start here
#   test_a_window_opened_under_a_banner_leaves_no_banner_and_its_first_tap_no_desk  a banner and the desk under it
#   test_a_wallpapers_saver_moves_and_gives_its_memory_back  the saver's PSRAM
#   test_a_clear_begun_ahead_is_whole_when_it_lands  the S3's DMA fill
#   test_no_refresh_is_lost_after_eight_openings  and test_no_display_underruns: a DSI scan
#   test_a_minute_draws_only_the_clocks_on_the_glass  what a minute's turn draws
"""The panel and its flush: the declared glass, the draw gates, a card
session that leaks, a DSI scan's underruns, the windowed tier's meters and a
drag, the PPA, and the idle ladder's blank, wake and saver."""

import contextlib
import json
import time

import pytest

import glass
from glass import needs, check, chaos
from on_glass import ROOT, display_underruns_are_zero, perf_diag


@contextlib.contextmanager
def a_window_up(board, kind="settings"):
    """A window over the desk for the block: `kind`'s, opened where the desk
    has none (`open` toggles) and closed after it."""
    mine = not (board.state().get("order") or ())
    if mine:
        board.open(kind)
        board.drain(1.0)
    try:
        yield
    finally:
        if mine:
            board.pyexec("ws.wm.close_window_kind(%r)" % kind)
            board.drain(0.5)


def a_leaked_session_leaves_the_panel_flushing(board):
    """The bus rule of the app ABI's sessions (native/moy_app/README.md): on the T-Deck the card shares the panel's SPI host, and the
    gate that drains the flush is held only around one store op, never by a
    session. A files session begun and never ended, with a store op inside it,
    must leave the panel presenting every repaint, and the next frame ends it."""
    import time
    files = "ws.app('files').ctx.files"
    assert board.pyval(files + ".begin()", strict=True) == (True, None)
    n, err = board.pyval(files + ".count('drawings')", strict=True)
    assert err is None and isinstance(n, int), (n, err)
    d0 = board.pyval("ws.frame_state.frames_drawn", strict=True)
    for _ in range(4):
        board.pyval("ws.mark_dirty()", strict=True)
        time.sleep(0.25)
    d1 = board.pyval("ws.frame_state.frames_drawn", strict=True)
    assert d1 >= d0 + 3, "the panel stopped presenting: %d -> %d" % (d0, d1)
    assert board.pyval("ws.store.open", strict=True) == 0, "a frame left the session open"


def draw_gates_are_installed(board, windowed=False):
    """(#155) rect/rectb/print/pix must be the NATIVE moy_gfx callables on the
    root system canvas -- and, on the windowed tier, on every window content
    buffer too. Measured on P4 glass 2026-07-26: the Python wrapper cost
    50.2us against 5.2us for the fill_rect kernel it ends in, so an un-gated
    canvas silently pays ~10x per chrome call.

    Every board installs the gates through the ONE `DeviceCanvas` body, which
    is exactly why every board asks: the failure they catch is a staged
    constant or a kernel signature drifting under a board nobody re-measured.
    """
    assert board.pyval("str(type(ws.sys_canvas.rect))") == "<class 'draw_gate'>"
    assert board.pyval("ws.sys_canvas._gate_ctx is not None") is True
    if windowed:
        with a_window_up(board):
            gated = board.pyval(
                "[(k, w.buf._gate_ctx is not None) for k, w in ws.wm.windows.items()]")
        assert gated and all(ok for _k, ok in gated), gated


def draw_gates_take_the_traffic(board, windowed=False):
    """The gates must actually be drawing -- a fallback that quietly swallowed
    every call would look installed and measure fast.

    Asked on SETTINGS, not on the home screen, and that is a tier difference
    worth naming: a fullscreen board at rest re-presents its captured launcher
    frame as ONE blit (launcher_layer's retained stamp, #66), so a home repaint
    there legitimately moves no gated verb at all. The first draft asked on the
    home screen, which is a desk board's shape, and read (0, 0) on the Guition
    S3 -- a green light on the P4s for a check that could not fail on the S3s.
    Settings draws real chrome on every tier. On the windowed tier its page
    draws into its window's buffer, whose gates are its own, while a theme
    with depth draws the window's frame in C: the root alone may read no
    fill there, so the count is the root's and every window buffer's.
    Restored before the assert, so a failure does not leave the next test on
    the wrong screen."""
    bufs = "[ws.sys_canvas]" + (
        " + [w.buf for w in ws.wm.windows.values()]" if windowed else "")
    # Counted from before the open: a page's first frame draws whole, while a
    # repaint of an unchanged verbs page is a rows frame that may draw nothing.
    board.pyexec("for _c in [ws.sys_canvas]: _c.gate_counts_reset()")
    board.open("settings")
    board.drain(1.5)
    fills, texts = board.pyval(
        "[sum(c.gate_counts()[i] for c in %s) for i in (0, 1)]" % bufs)
    board.cmd("py ws.spine.exit()", wait_for="PY")
    board.drain(0.5)
    assert fills > 0 and texts > 0, (fills, texts)


def idle_blank_and_wake(board):
    """The idle blank (shared IdleBlank + shared power verb): blank on silence,
    wake on the next serial command, `power off` outranking its own arrival.

    Retuned to a few seconds here, restored by the caller -- the shipped
    default is 5 minutes. Silence is the actual stimulus, so the wait must send
    nothing."""
    board.cmd("power 3", wait_for="REMOTE power")
    board.drain(0.3)
    board.drain(6.0)                       # say nothing; let the timer expire
    assert board.state()["psave"][0] is True, "the panel never blanked"
    # ...and that state query was serial traffic, which counts as activity, so
    # the panel is already awake again by the following frame.
    board.drain(0.5)
    assert board.state()["psave"][0] is False, "input did not wake the panel"

    # `power off` blanks immediately. It arrives ON the serial channel, which is
    # itself activity -- the explicit blank has to outrank that or it wakes in
    # the same iteration (it did, before _ps_force).
    board.cmd("power off", wait_for="REMOTE power")
    board.drain(1.0)
    assert board.state()["psave"][0] is True, "`power off` did not blank"


def idle_saver_and_wake(board):
    """The ladder's SAVER rung (the kernel's, native/moy_kernel/moy_idle.c):
    after its seconds of silence the console shows the saver -- a cover cycle
    fullscreen, the desk's wallpaper on a desk -- and the input that wakes it
    is swallowed and moves the kernel epoch, so the console repaints every
    buffer the saver held (`frame_state.frames_drawn` advances by at least the backend's
    RETAINED_FRAMES) and comes back on the stack it left."""
    stack = board.state(keys=("stack",))["stack"]
    board.cmd("power blank 0", wait_for="REMOTE power")
    board.cmd("power saver 2", wait_for="REMOTE power")
    board.drain(4.0)                       # say nothing: silence is the stimulus
    st = board.state()                     # read before this line's wake
    try:
        assert st["idle"]["state"] == 2, st["idle"]
        board.drain(1.0)
        after = board.state()
        assert after["idle"]["state"] == 0, after["idle"]
        assert after["stack"] == stack
        retained = board.pyval("getattr(ws.sys_canvas or ws.run.canvas, "
                               "'RETAINED_FRAMES', 1)", strict=True)
        assert board.pyval("ws.saver is None", strict=True) is True
        assert after["frames"] >= st["frames"] + retained, (st["frames"], after["frames"])
    finally:
        board.cmd("power saver 0", wait_for="REMOTE power")
        board.cmd("power blank 300", wait_for="REMOTE power")


def idle_timeout_restored(board):
    """Put the shipped default back, and prove it took."""
    board.cmd("power 300", wait_for="REMOTE power")
    board.drain(0.5)
    assert board.state()["psave"][0] is False
    assert board.state()["psave"][1] == 300


# -- the windowed tier's three PERF columns ----------------------------------

_WM_METERS = ("wmr", "wmw", "wms")


def wm_meters_answer_for_the_frame_they_measured(board, win="settings"):
    """`wmr`/`wmw`/`wms` say what THIS sample measured, and nothing when no
    frame measured them.

    They were READ rather than taken until `c95bf89`, so the layer stopped
    writing the moment a cart opened while the attribute kept its last desktop
    value forever: both P4s reported `wmw=46` under every cart, identical across
    carts whose whole frames differed by 8x, and that constant was taken for a
    fixed window-manager tax every cart paid. Absence is spelled `-` now.

    BOTH HALVES, because either one alone passes for the wrong reason. At REST
    all three must be ABSENT -- a number there is the stale constant back. Under
    a window DRAG all three must carry one -- absence everywhere would equally
    satisfy a column that is simply dead, which is the hole the old assertion
    sat in: it only ever sampled an idle desk, so it could not tell "nothing ran"
    from "nothing works", and it read the honest `-` as a regression.

    A window DRAG rather than a content scroll, because the scroll takes the
    #155 restore skip once the cache is in both ping-pong buffers and so stops
    writing `wmr` BY DESIGN. A moving window uncovers genuinely damaged backdrop
    every frame, which is the comment at the skip.

    Leaves the desk as it found it -- these suites are one ordered tour.
    Returns {column: the first number it carried}.
    """
    # These three are gated on `perf_capture`, and the line on PERF DIAG, so
    # with diag off nothing is written and BOTH halves below would read `-` --
    # the rest half passing for the wrong reason and the drag half failing for
    # it. Armed here rather than inherited from suite order, and asserted so a
    # board that cannot arm says so instead of quietly measuring nothing.
    with perf_diag(board):
        assert board.state()["diag"] is True, \
            "the deep meters would not be written"
        with a_window_up(board, win):
            board.drain(0.5)
            return _wm_meters_measured(board)


def _wm_meters_measured(board):
    """The rest half and the drag half, under a PERF DIAG already armed."""
    from runtime.perf_line import parse_perf

    n0 = len(board.lines)
    board.drain(4.0)
    lines = board.perf_lines(n0)
    assert lines, "no PERF lines in 4s -- is diag on?"
    rest = parse_perf(lines[-1])
    for name in _WM_METERS:
        assert rest[name] is None, (
            "%s= carries %r on an IDLE desk, where the windowed WM drew "
            "nothing: the meter is being read rather than taken (c95bf89)"
            % (name, rest[name]))

    # The board's OWN drag verb, which exists for exactly this: it grabs the
    # TOP window's title strip and oscillates it "so the PERF sampler reports
    # DRAG-time fps", whichever window that is. Oscillating also returns the
    # window to where it started, so nothing has to be put back.
    # 80 frames: two of its 40-frame swings, several PERF samples (one each
    # ~2 s) at a P4's drag rate.
    n0 = len(board.lines)
    started = board.cmd("drag 80", wait_for="REMOTE drag ", timeout=15.0)
    assert started and "no window open" not in started, \
        "the drag verb declined: %r" % (started,)
    if not any("drag done" in ln for ln in board.lines[n0:]):
        board.wait_line("drag done", 51)
    # the sample the drag's end fell in
    board.wait_line("PERF ", 3.0)
    seen = {}
    for ln in board.perf_lines(n0):
        got = parse_perf(ln)
        for name in _WM_METERS:
            if got.get(name) is not None:
                seen.setdefault(name, got[name])

    # The drag backdrop is a ledger cache (moy_mem.BACKDROP), and under the
    # chaos lever there is none to restore from: under `drop` every take
    # drops it before a frame's paint ends, and under `refuse` none is made
    # (one made before the lever survives only on a board the session
    # resets, and the drop stage before it took the attached boards'). The WM
    # then draws the desk live through the drag (wm_paint._capture_backdrop)
    # and restores nothing: `wmr` has no frame to measure.
    want = [n for n in _WM_METERS if not (n == "wmr" and glass.CHAOS in ("drop", "refuse"))]
    missing = [n for n in want if n not in seen]
    assert not missing, (
        "%s never carried a number across a whole window drag (saw %r) -- "
        "the column is dead, not merely quiet" % (missing, seen))
    return seen


def prefetched(board, most=16.0):
    """Wait for the idle prefetch to finish the store: its arm
    (`ws.covers._seen`, runtime/shell/cover_cache.py) latches off once every
    cart's cover file is known and the grids' first screenful is decoded, and
    a surface drawing covers arms it again, so it reads off twice in a row
    only once the open window has stopped asking. At `most` seconds, as it
    then is."""
    import time
    end = time.time() + most
    off = 0
    while off < 2 and time.time() < end:
        board.drain(0.5)
        off = off + 1 if not board.pyval("ws.covers._seen", strict=True) else 0


def a_drag_touches_no_storage_and_rebuilds_no_cache(board):
    """The two invariants this board's UI perf now rests on, asserted on the real
    console via ws.perf.note_cost (reported in `state` as "costs").

    Both were bugs found the slow way on 2026-07-26, each costing a day because
    neither produced any signal -- they just made two frames per gesture 5x
    slower:

      * cover blob reads (58ms each on this flash, 22ms even when the file is
        absent) landed on DRAG frames, because a cover was only loaded when its
        card first scrolled into view. Now prefetched on idle frames, so a drag
        must read nothing at all.
      * the bar's strip cache rebuilt on every switch between the WM's two draw
        destinations (root canvas via viewport / window buffer) -- 72ms of an 86ms
        frame. Now cached per destination, so a long drag must build ~once, not
        once per frame.

    Counted on the build/read side only, so this net costs nothing when healthy."""
    board.open("projects")
    prefetched(board)
    g = board.pyval("ws.wm.windows['projects'].ctx.layout.lib_grid")
    assert g is not None, "the projects window did not open"
    w = board.state()["wins"]["projects"]
    ox, oy = w[0] + 1, w[1] + 1 + w[4]
    gx, gy, gw, gh = g
    cy = oy + gy + gh // 2
    board.pyexec("ws.costs.clear()")
    f0 = board.state(keys=("frames",))["frames"]
    for _ in range(3):
        board.swipe(ox + gx + gw - 40, cy, ox + gx + 60, cy, 30)
    st = board.state()
    costs = st.get("costs") or {}
    painted = st["frames"] - f0
    assert painted > 60, "the drags painted only %d frames" % painted
    assert costs.get("cover.blob.read", 0) == 0, (
        "a drag read %d cover blobs from flash -- the idle prefetch is not "
        "covering the store (costs=%r)" % (costs.get("cover.blob.read"), costs))
    # A handful over ~135 frames is the healthy shape; one per frame is the bug.
    assert costs.get("bar.strip.render", 0) <= 4, (
        "the bar strip rebuilt %d times across %d frames (costs=%r)"
        % (costs.get("bar.strip.render"), painted, costs))


@needs("console")
@check("panel")
def test_the_panel_is_its_declared_glass(board):
    """The system canvas is the glass the board's panel row declares
    (`check_canvas`, or turned: `check_viewport_turned`), over the one
    320x240 game canvas; a fullscreen tier
    whose glass is bigger places the game at the declared viewport, and a
    desk that is not the glass's own way up is painted in buffers of its own,
    which the compositor turns onto the panel at the declared angle."""
    w, h = glass.fact("panel", "canvas")
    viewport = glass.fact("panel", "viewport")
    screen = board.pyval("ws.toggles.screen()", strict=True)
    if screen is not None and not screen[0].startswith("portrait" if h > w else "landscape"):
        # Turned this start (board.toml [panel] orientations, Settings' Screen).
        w, h, viewport = h, w, glass.fact("panel", "viewport_turned")
    got = board.pyval("(ws.sys_canvas.w, ws.sys_canvas.h, ws.run.canvas.w, ws.run.canvas.h)",
                      strict=True)
    assert list(got) == [w, h, 320, 240], got
    if viewport:
        got = list(board.pyval("ws.wm.viewport()", strict=True))
        if h > w and got[1]:
            # upright, lower by a share of the rows the pad under it leaves
            assert 0 < got[1] <= (h - 240 * viewport[2]) * 2 // 5, got
            got[1] = viewport[1]
        assert got == viewport
    turned = screen is not None and [w, h] != glass.fact("panel", "canvas")
    angle = glass.fact("panel", "rotated_turned" if turned else "rotated")
    if angle:
        got = board.pyval("(comp.rotated, comp.angle, comp._pw, comp._ph, "
                          "ws.sys_canvas.RETAINED_FRAMES)", strict=True)
        assert list(got) == [True, angle, h, w, glass.fact("panel", "retained", 2)], got


# The card shares the panel's SPI host (moy_lcd's boards): a session left
# open must not stop the panel's flush.
@needs("console", "lcd", "sd")
def test_a_leaked_session_leaves_the_panel_flushing(board):
    a_leaked_session_leaves_the_panel_flushing(board)


@needs("console")
def test_draw_gates_are_installed(board):
    draw_gates_are_installed(board, windowed=glass.has("windowed"))


@needs("console")
def test_draw_gates_take_the_traffic(board):
    draw_gates_take_the_traffic(board, windowed=glass.has("windowed"))


@needs("console", "ppa")
def test_the_ppa_composite_is_live(board):
    """The shared P4 silicon tier (device/p4_canvas.py over native/p4/moy_ppa):
    the game composite runs on the DMA engine, not the CPU kernel."""
    assert board.pyval("ws.sys_canvas._ppa is not None", strict=True) is True


@needs("console", "windowed")
@chaos
def test_the_wm_meters_answer_for_the_frame_they_measured(board):
    wm_meters_answer_for_the_frame_they_measured(board)


@needs("console", "windowed")
def test_a_drag_touches_no_storage_and_rebuilds_no_cache(board):
    try:
        a_drag_touches_no_storage_and_rebuilds_no_cache(board)
    finally:
        board.pyexec("ws.wm.close_window_kind('projects')")
        board.drain(0.5)


# Calc, a cart, opens in the run window (kind "desktop") whatever this
# board remembers of it (`win_full`, `_places`), over a desk no window covers: a full-screen one covers the
# desk, which then draws nothing and holds no cache in any buffer
# (`WindowedWM.full_cover`).
_BANNER_OPEN = """
import time
_wm = ws.wm
for _k in [k for k in _wm.z_order if _wm.windows[k].saved is not None]:
    _wm.close_window_kind(_k)
_wm._places.pop('desktop', None)
_wm._opens_full = lambda kind, f=_wm._opens_full: kind != 'desktop' and f(kind)
ws.ach.toast = ('You found a badge!', 'First Steps', 'trophy', False)
ws.toast_at = time.ticks_ms()
ws.toast_until = ws.toast_at + 2600
ws.open([c for c in ws.carts.all if c.get('title') == 'Calc'][0])
"""

_DESK_COUNT = """
import ui_draw as _ud
_wm = ws.wm
_n = [0, 0]
_restore = _wm._blit_backdrop_cache
_frame = _ud.frame
def _r():
    _n[0] += 1
    return _restore()
def _f(*a):
    _n[1] += 1
    return _frame(*a)
_wm._blit_backdrop_cache = _r
_ud.frame = _f
ws._glass_desk = (_n, _frame)
"""


@needs("console", "windowed")
@chaos
def test_a_window_opened_under_a_banner_leaves_no_banner_and_its_first_tap_no_desk(board):
    """A window opens under an unlock's banner (an app's first open on a
    fresh console): once the banner's time is up, every buffer holds the
    desk without it and the desk's cache, chrome and all (the frame after
    a desk that moved is a change, never a repeat of it, surface model
    §14.6), so the first tap on the window's content restores no desk and
    draws no frame -- its frames are the content's alone."""
    had = board.pyval("'desktop' in ws.wm.windows", strict=True)
    if had:
        board.pyexec("ws.wm.close_window_kind('desktop')", strict=True)
        board.drain(1.0)
    try:
        board.pyexec(_BANNER_OPEN, strict=True)
        board.drain(4.5)                    # its 2.6 s, and the frames after it
        assert board.pyval("ws.wm.full_cover()", strict=True) == -1, "calc opened full screen"
        held = board.pyval("(lambda wm: (wm._backdrop_valid, wm._desk_streak >= wm.retained_n(),"
                           " wm.windows['desktop']._chrome_streak >= wm.retained_n()))(ws.wm)",
                           strict=True)
        assert list(held) == [True, True, True], "cache, desk streak, chrome streak: %r" % (held,)
        cx, cy, cw, ch = board.pyval("ws.wm.windows['desktop'].content_rect()", strict=True)
        board.pyexec(_DESK_COUNT, strict=True)
        try:
            board.tap(cx + cw // 2, cy + ch - 4, settle=1.2)     # the window's empty foot
            restores, frames = board.pyval("ws._glass_desk[0]", strict=True)
        finally:
            board.pyexec("del ws.wm._blit_backdrop_cache\n"
                         "__import__('ui_draw').frame = ws._glass_desk[1]\n"
                         "del ws._glass_desk", strict=True)
        assert (restores, frames) == (0, 0), \
            "the tap restored the desk %d times and drew the chrome %d" % (restores, frames)
    finally:
        board.pyexec("try:\n    del ws.wm._opens_full\nexcept AttributeError:\n    pass",
                     strict=True)
        if not had:
            board.pyexec("ws.wm.close_window_kind('desktop')", strict=True)
            board.drain(1.0)


@needs("console")
@check("backlight")
def test_idle_screen_blank_and_wake(board):
    """The idle blank (the backlight off and on) and its wake; then 0
    disables the timer outright -- no blank, however long the silence -- and
    the shipped default goes back."""
    idle_blank_and_wake(board)
    board.cmd("power 0", wait_for="REMOTE power")
    board.drain(6.0)
    line = board.cmd("power", wait_for="REMOTE power")
    assert "asleep=False" in line, "a disabled timer still blanked: %r" % line
    idle_timeout_restored(board)


@needs("console")
@chaos
def test_the_saver_comes_and_its_wake_repaints(board):
    idle_saver_and_wake(board)


GORGE = "moybyte.emerald_gorge.moy"
# PSRAM's free bytes with what the caches hold, which they give back (a push
# drops the home's pictures, and it makes them again one by one), and its
# largest piece as the heap says it: rounded down to one of 32 steps between two
# powers of two, 128 KB each from 4 MB to 8 (ESP-IDF's tlsf_fit_size), so a few
# bytes can take a whole step off it.
_ROOM = "(lambda s: (s[0] + s[15], s[1]))(__import__('moy_mem').stats())"


@needs("console")
def test_a_wallpapers_saver_moves_and_gives_its_memory_back(board):
    """Emerald Gorge on the glass its saver is drawn for (idle_ladder.Moving):
    its pictures come at their pace, a wake ends it, and ten starts more
    leave PSRAM what it was, free and in one piece."""
    has = json.loads((ROOT / "system_carts" / GORGE / "manifest.json").read_text())["moybyte"]["saver"]
    if "%dx%d" % tuple(board.pyval("(ws.glass_canvas.w, ws.glass_canvas.h)", strict=True)) not in has:
        pytest.skip("no wallpaper has a saver for this glass")
    import push_cart
    had = board.pyval("any((c.get('path') or '').endswith('/%s') for c in ws.carts.all)" % GORGE, strict=True)
    if not had:
        push_cart.push_folder(board, glass.BOARD_DIR, str(ROOT / "system_carts" / GORGE), GORGE)
    pick = board.pyval("ws.system.get('saver')", strict=True)
    try:
        board.pyexec("ws.system.set('saver', %r)" % GORGE[:-4])

        def on(yes):
            board.pyexec("ws.saver_state(%r)" % yes)
        on(True)
        assert board.pyval("ws.saver.moving is not None", strict=True) is True
        pace = board.pyval("ws.saver.moving.PERIOD_MS", strict=True)
        n = board.state()["frames"]
        board.drain(4.0)
        shown = board.state()["frames"] - n         # (each at the first look after its time, 16 ms apart)
        assert 3600 // (pace + 16) <= shown <= 4600 // pace, "%d pictures in 4 s and the reads round them" % shown
        on(False)

        def starts():
            for _ in range(10):
                on(True)
                board.drain(0.5)
                on(False)
            board.drain(0.5)
            board.pyval("__import__('gc').collect()")
            return board.pyval(_ROOM, strict=True)
        import perf_pass
        perf_pass.covers_warmed(board)      # (the push's rescan: the home keeps the cover files it reads then)
        free, big = starts()
        room = starts()
        print("SAVER ten starts and ten more: free, largest %r, %r" % ([free, big], room))
        assert room[0] >= free - 4096
        assert room[1] >= big - (1 << big.bit_length() - 1) // 32
        assert board.pyval("ws.saver is None", strict=True) is True
    finally:
        board.pyexec("ws.saver_state(False)")
        board.pyexec("ws.system.set('saver', %r)" % (pick,))
        if not had:
            push_cart.remove_folders(board, [GORGE])


# Each colour's clear of a layer begun and landed, then every row read, the
# last one first: [taken by the engine, rows with another colour in them].
CLEARS = """def _f():
    import moy_gfx
    lay = ws.sys_canvas.new_layer(320, 240)
    out = []
    try:
        lay.cls(7)
        for c in (0, 5, 5, 12, 0, 9):
            went = moy_gfx.fill_start(lay._buf, 320 * 240, 0x1234 + c)
            moy_gfx.fill_land()
            px = memoryview(lay._buf)
            row = bytes((0x34 + c, 0x12)) * 320
            bad = sum(1 for y in range(239, -1, -1) if bytes(px[y * 640:y * 640 + 640]) != row)
            out.append((went, bad))
    finally:
        lay.release()
    ws._g['_clears'] = out
_f()"""


@needs("console")
def test_a_clear_begun_ahead_is_whole_when_it_lands(board):
    """The S3's DMA fill (native/moy_gfx/moy_gfx_dma.h) is taken and has
    written every pixel when it is landed; elsewhere the CPU did."""
    from on_glass import _wasm_chip
    try:
        board.pyexec(CLEARS, strict=True)
        got = board.pyval("ws._g['_clears']", strict=True)
    finally:
        board.pyexec("ws._g.pop('_clears', None)")
    s3 = _wasm_chip(glass.BOARD_DIR) == "esp32s3"
    assert got == [(s3, 0)] * 6, got


COLD_ASKS = """
def _asks():
    import moy_mem, time
    turn = bytearray(700000)            # turns the data cache over
    for _ in range(150):
        turn[:350000] = turn[350000:]
        moy_mem.stats()
        time.sleep_us(700)
_asks()"""


@needs("console", "dsi")
def test_no_refresh_is_lost_after_eight_openings(board):
    """A refresh whose restart comes past the panel's blanking never starts, and
    the glass shows one frame of the panel's own colour (moy_dsi.lost). What holds
    the interrupts off that long grows with the heap's blocks: the console at rest,
    then the largest free block asked for with the cache cold."""
    def lost():
        return board.pyval("__import__('moy_dsi').lost()", strict=True)

    for n in range(8):
        kind = ("artwork", "myart")[n % 2]
        assert board.pyval("ws.spine.open_app(ws.app(%r))" % kind, strict=True)
        time.sleep(1.5)
        board.pyval("ws.wm.close_window_kind(%r)" % kind, strict=True)
        time.sleep(1.5)
    was = lost()
    time.sleep(15)
    assert lost() == was
    board.pyexec(COLD_ASKS, strict=True)
    assert lost() == was


@needs("console", "dsi")
def test_no_display_underruns(board):
    display_underruns_are_zero(board)


_MINUTE = """
import time
def _mt(whole=False):
    # The frames drawn for a minute's turn, each [ms, what it drew whole]:
    # the clock's kept text made another, as `clock_text` makes it at the
    # minute, and held (a clock with no time looks again each second).
    # `whole`, a frame that makes its bar again and draws all it holds.
    b, fs, wm, out, drew = ws.bar_layer, ws.frame_state, ws.wm, [], []
    real, surf, cost = ws.frame, b.draw_surface, ws.perf.note_cost
    def draw_surface(layer, dt, app=False):
        drew.append(layer.id)
        return surf(layer, dt, app)
    def note_cost(name, *a):
        if name.startswith('bar.strip.'):
            drew.append(name)
        return cost(name, *a)
    def frame(dt):
        n, t = fs.frames_drawn, time.ticks_us()
        real(dt)
        if fs.frames_drawn != n:
            out.append([time.ticks_diff(time.ticks_us(), t) / 1000, list(drew)])
        del drew[:]
    b.draw_surface, ws.perf.note_cost, ws.frame = draw_surface, note_cost, frame
    ws._mt_out, ws._mt_was = out, (b._clock_cache, b.clock_at, b._clock_hold)
    b._clock_cache = "12:3" + str(time.ticks_ms() % 10)
    b.clock_at, b._clock_hold = time.ticks_ms(), 60000
    if whole:
        for w in list(b._bar_strips):
            b.drop_strips(w)
        ws.mark_dirty()
ws._mt = _mt
def _mt_end():
    b = ws.bar_layer
    del ws.frame, b.draw_surface, ws.perf.note_cost
    b._clock_cache, b.clock_at, b._clock_hold = ws._mt_was
    return ws._mt_out
ws._mt_end = _mt_end
"""


def _minute(board, name):
    """The frames a minute's turn draws on the surface as it stands, three
    turns, and a whole one's (`_mt`)."""
    got = []
    for whole in (False, False, False, True):
        _until_still(board)
        board.pyexec("ws._mt(%r)" % whole, strict=True)
        board.drain(0.8)
        got.append(board.pyval("ws._mt_end()", strict=True))
        print("MINUTE %s, %s: %r" % (name, "whole" if whole else "the clock", got[-1]))
    return got


def _until_still(board):
    end = time.monotonic() + 20
    had = None
    while True:
        now = board.pyval("ws.frame_state.frames_drawn", strict=True)
        if now == had:
            return
        assert time.monotonic() < end, "never still"
        had = now
        board.drain(0.6)


@needs("console")
def test_a_minute_draws_only_the_clocks_on_the_glass(board):
    """The home and a page under the bar show the minute in one frame a
    buffer. On a full-screen tier it draws the clock's part of the bar's
    strip, in less than a whole frame. On the desk it draws no window's page
    (its frames' ms say nothing: one after another waits for the panel's
    refresh, and a desk marked dirty comes out of the same cache). Small
    Junior, which has no bar, draws nothing."""
    board.pyexec(_MINUTE, strict=True)
    desk, n = board.pyval("(bool(ws.windowed_chrome), ws.wm.retained_n())", strict=True)
    try:
        for name, code in (("the home", "ws.home.go_home()"), ("Settings", "ws.open_settings()")):
            board.pyexec(code, timeout=20, strict=True)
            *turns, whole = _minute(board, name)
            for frames in turns:
                drew = [d for _ms, f in frames for d in f]
                assert 1 <= len(frames) <= (n if desk else 1), (name, frames)
                assert "bar.strip.render" not in drew, (name, frames)
                assert not desk or "settings" not in drew, (name, frames)
            if not desk:
                assert min(f[0][0] for f in turns) < sum(ms for ms, _f in whole), name
        board.pyexec("ws.home.go_home()", timeout=20, strict=True)
        board.pyexec("ws.open_in_editor(ws.home.starter()); ws.run.project.read_only = True", timeout=30, strict=True)
        if board.pyval("ws.content_layer().id", strict=True) == "junior" and not desk:
            assert _minute(board, "small Junior")[:3] == [[], [], []]
    finally:
        board.pyexec("ws._mt = ws._mt_end = ws._mt_out = ws._mt_was = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
