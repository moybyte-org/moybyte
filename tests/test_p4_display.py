"""The P4s' compositors, EXECUTED: the Waveshare's -- the kernel's DSI
engine (`native/moy_glass/moy_present.h`) through the host binding
(`runtime/host/glass_binding.py`) -- and the Guition's rotated one
(`moy_glass.RotatedCompositor`, the same host binding).

The Waveshare's is the async-overlap lever (#58) -- the deferred composite,
the drag stamp-defer, the triple-framebuffer rotation and the fences that hold
them together. `tests/test_banded_panel.py` is the sibling for the two S3
boards; this is the same argument for the boards whose panel SCANS. Both run
against the stubbed `moy_dsi`/`moy_ppa` below exactly as they do on glass.
"""

import re
import contextlib
import ctypes
import gc
import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
P4_MODULES = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b" / "modules"
DEVICE = ROOT / "device"

from runtime import device_boot                                    # noqa: E402
from runtime import glass_binding                                  # noqa: E402

# The Guition P4's compositor -- the kernel's rotated engine through the host
# binding -- and the names the tests below read beside it.
ROTATED = types.SimpleNamespace(
    RotatedCompositor=glass_binding.RotatedCompositor,
    rotate_rect=glass_binding.rotate_rect,
    unrotate_rect=glass_binding.unrotate_rect,
    OVERLAP_FIELDS=glass_binding.OVERLAP_FIELDS)
from runtime.dev_channel import _remote_state                      # noqa: E402


# -- the doubles ---------------------------------------------------------------


class FB:
    """A framebuffer with an identity, so a test can say WHICH buffer was
    drawn into and which one reached scan-out."""

    def __init__(self, i):
        self.i = i


class FakeDsi:
    """`moy_dsi`'s shape. `shown` is the scan-out history IN ORDER, which is
    where a deferred-present bug shows up: an older frame after a newer."""

    WIDTH, HEIGHT = 1024, 600

    def __init__(self, n=3):
        self._n = n
        self._fbs = [FB(i) for i in range(n)]
        self.shown = []
        self.flushes = 0
        self.lit = None

    def init(self):
        pass

    def backlight(self, on):
        self.lit = bool(on)

    def nfbs(self):
        return self._n

    def fb(self, i=0):
        return self._fbs[i]

    def show(self, i):
        self.shown.append(i)

    def flush(self):
        self.flushes += 1

    def underruns(self):
        return 0


class FakePpa:
    """`moy_ppa`'s fence surface. `done` is settable so the non-blocking
    "stamp" path can be driven both ways."""

    def __init__(self, done=True):
        self.syncs = 0
        self.kicks = 0
        self.timeouts = 0
        self.done_flag = done

    def sync(self):
        self.syncs += 1

    def done(self):
        return self.done_flag

    def blit_async(self, *a):
        self.kicks += 1
        self.last = a

    def stats(self):
        # (submitted, done, timeouts) -- modmoy_ppa.c
        return (self.kicks, self.kicks, self.timeouts)


class FakeGfx:
    def fill(self, *a):
        pass


class FakeCanvas:
    """Just enough for console.draw_splash -- the same surface
    tests/test_device_boot.py uses."""

    w, h = 1024, 600

    def __init__(self):
        self.syncs = 0

    def sync_back(self):
        self.syncs += 1

    def splash(self, pal, permille=-1, status=""):
        pass


class FakeWM:
    _stack = ["home"]


class _FakeCarts:
    """`ws.carts` narrowed to the one member `_remote_state` reads (#209
    landing C): the roster is a plain attribute on the collaborator now."""

    def __init__(self):
        self.all = []


class FakeWS:
    """The `_remote_state` surface, plus a compositor."""

    def __init__(self, comp=None):
        self.wm = FakeWM()
        self.comp = comp
        self.screen = "home"
        self.wifi = None
        self.carts = _FakeCarts()
        self.app_layers = ()
        self._psave_ms = 0
        self._psave_asleep = False


@contextlib.contextmanager
def p4_display(dsi, ppa, gfx=None):
    """The Waveshare's compositor -- the kernel's DSI engine through the host
    binding (`runtime/host/glass_binding.py`) -- over stubbed native modules, as a
    module with the board runtime's one name, `P4Compositor()`."""
    saved = sys.modules.get("moy_gfx")
    if gfx is None:
        sys.modules.pop("moy_gfx", None)
    else:
        sys.modules["moy_gfx"] = gfx
    try:
        yield types.SimpleNamespace(
            P4Compositor=lambda: glass_binding.DsiCompositor(dsi, ppa),
            set_backlight=dsi.backlight)
    finally:
        if saved is None:
            sys.modules.pop("moy_gfx", None)
        else:
            sys.modules["moy_gfx"] = saved


class StepTicks:
    """A monotonic microsecond clock that advances a fixed step per READ.

    The fences under test wrap a stubbed `moy_ppa.sync()` that costs no real
    time, so a wall clock would record 0us and every "the cost is recorded"
    assertion would pass for the wrong reason.
    """

    def __init__(self, step=1000):
        self.t = 0
        self.step = step

    def us(self):
        self.t += self.step
        return self.t

    @staticmethod
    def diff(a, b):
        return a - b


@pytest.fixture
def stepped(monkeypatch):
    def install(mod, step=1000):
        clock = StepTicks(step)
        # Both engines read the clock through the host binding.
        monkeypatch.setattr(glass_binding, "_ticks_us", clock.us)
        return clock
    return install


def build(n=3, done=True, gfx=True):
    dsi, ppa = FakeDsi(n), FakePpa(done)
    return dsi, ppa, p4_display(dsi, ppa, FakeGfx() if gfx else None)


# -- sync(): the contract fence ------------------------------------------------


def test_sync_is_free_when_nothing_is_in_flight():
    """A full opaque paint leaves no PPA op flying and the DSI needs no drain,
    so `sync()` must cost nothing there -- otherwise the T-Deck's
    session-bracket idiom is unaffordable on this board."""
    dsi, ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        comp.flush()
        before = list(dsi.shown)
        comp.sync()
        assert ppa.syncs == 0
        assert dsi.shown == before


def test_sync_drains_the_pending_composite_and_shows_it():
    """After a deferred composite the board HAS DMA in flight and a frame
    queued, and sync() owes the caller both."""
    dsi, ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        assert comp._busy3 and comp._pend3
        comp.sync()
        assert ppa.syncs == 1
        assert comp._busy3 == [] and comp._pend3 == []
        assert dsi.shown[-1] == 1


def test_sync_fences_a_dropped_show_whose_dma_still_flies():
    """`_pend3` empty is NOT "idle": a full opaque paint drops the queued show
    and leaves `_busy3` armed on purpose, because the DMA is still reading that
    buffer."""
    dsi, ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        comp.flush()                       # obsoletes the queued show
        assert comp._pend3 == [] and comp._busy3
        comp.sync()
        assert ppa.syncs == 1
        assert comp._busy3 == []


def test_sync_drains_the_two_buffer_degrade_too():
    """The `n == 2` lane (an older moy_dsi build) keeps its pending in
    `_pending`, not `_busy3`, so a `_busy3`-only fence answers wrong here."""
    dsi, ppa, ctx = build(n=2)
    with ctx as mod:
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        assert comp._pending is not None
        comp.sync()
        assert ppa.syncs == 1
        assert comp._pending is None


def test_the_backlight_gate_is_a_REAL_caller_of_sync():
    """`device_boot.DeviceBoot.note` fences before lighting the panel (#45), so
    sync() has a real caller. Asserted as an ORDER, not a call count: the fence
    is worth nothing if it lands after the backlight."""
    dsi, ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        seen = []

        def set_backlight(on):
            seen.append((on, ppa.syncs, list(dsi.shown)))

        boot = device_boot.DeviceBoot(FakeCanvas(), comp,
                                      set_backlight=set_backlight,
                                      label="Moybyte P4")
        comp._composite_pending = True
        boot.note("loading")
        assert boot.lit, "the splash never composed -- the gate was not reached"
        on, syncs_at_light, shown_at_light = seen[-1]
        assert on is True
        assert syncs_at_light == 1
        assert shown_at_light[-1] == 1


# -- the meters ----------------------------------------------------------------


def test_a_fresh_compositor_reports_seven_zeroes():
    _dsi, _ppa, ctx = build()
    with ctx as mod:
        assert mod.P4Compositor().overlap_stats() == (0, 0, 0, 0, 0, 0, 0)


def test_every_deferred_frame_is_counted():
    """The denominator: without it, "2 fences" has no scale."""
    _dsi, _ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        for _ in range(3):
            comp._composite_pending = True
            comp.flush()
            comp.present_pending()
        assert comp.overlap_stats()[0] == 3


def test_a_full_paint_that_drops_a_queued_show_counts_it_obsolete():
    """A frame composited and never seen."""
    dsi, _ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        comp.flush()
        assert comp.overlap_stats()[1] == 1
        assert 1 not in dsi.shown, (
            "the dropped frame reached the glass anyway -- an older frame after "
            "a newer one is the flash this drop exists to prevent")


def test_the_blocking_reuse_fence_is_counted_and_timed(stepped):
    """This board's `idle`/`gaps`: the flush blocked because the next paint
    target still had DMA in flight. One per deferred frame means the third
    framebuffer buys nothing."""
    _dsi, ppa, ctx = build()
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        for _ in range(3):                 # three deferrals, no present between
            comp._composite_pending = True
            comp.flush()
        deferred, _obs, fences, fence_us = comp.overlap_stats()[:4]
        assert deferred == 3
        assert fences == 1
        assert fence_us > 0
        assert ppa.syncs == 1


def test_the_reuse_fence_stays_unarmed_while_presents_keep_up():
    """The shipped steady state: a present runs every loop, so the rotation
    hands out a free buffer and the fence is never reached."""
    _dsi, ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        for _ in range(6):
            comp._composite_pending = True
            comp.flush()
            comp.present_pending()
        assert comp.overlap_stats()[2] == 0


def test_the_blocking_game_fence_is_timed(stepped):
    """The blind spot: this runs inside FrameLoop's UNTIMED present() hook --
    outside `ws.flush_ms` and unattributed inside `busy=`."""
    _dsi, ppa, ctx = build()
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        comp.present_pending()
        game_n, game_us = comp.overlap_stats()[4:6]
        assert (game_n, ppa.syncs) == (1, 1)
        assert game_us > 0


def test_the_two_buffer_degrade_times_its_fence_too(stepped):
    _dsi, ppa, ctx = build(n=2)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        comp.present_pending()
        assert comp.overlap_stats()[4] == 1
        assert comp.overlap_stats()[5] > 0


@pytest.mark.parametrize("n", (2, 3))
def test_the_game_fence_waits_out_the_frames_snapshot_too(stepped, n):
    """A compiled cart's frame is read from the cart's memory by the game
    composite AND the GDMA's snapshot beside it: the pre-frame hook's game
    fence waits for both before the cart's next hook (moy_present_dsi.c)."""
    _dsi, ppa, ctx = build(n=n)
    snaps = []
    ppa.snap_wait = lambda: snaps.append(ppa.syncs)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        assert snaps == []
        comp.present_pending()
        assert snaps == [1], "the game fence did not wait the snapshot, after the scale"


def test_a_late_game_show_waits_beside_the_game_and_never_at_the_pre_frame_hook(stepped):
    """A game frame scaled from the compositor's own copy reads no cart memory
    (moy_present.h, A LATE GAME SHOW): the pre-frame hook leaves it queued while
    its scale flies, and the front's show_game waits for it and shows it."""
    dsi, ppa, ctx = build(done=False)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp._game_late = True
        comp.flush()
        shown = list(dsi.shown)
        comp.present_pending()
        assert (ppa.syncs, comp.overlap_stats()[4]) == (0, 0), "the hook fenced a late show"
        assert dsi.shown == shown and comp._pend3
        comp.show_game()
        assert ppa.syncs == 1 and comp._pend3 == [] and dsi.shown[-1] == 1
        assert not comp._game_late
        comp.show_game()                    # nothing late: nothing to wait for
        assert ppa.syncs == 1


def test_a_late_game_show_whose_scale_landed_is_shown_by_the_pre_frame_hook(stepped):
    dsi, ppa, ctx = build(done=True)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp._game_late = True
        comp.flush()
        comp.present_pending()
        assert comp._pend3 == [] and dsi.shown[-1] == 1 and not comp._game_late


def test_a_game_show_that_is_not_late_is_fenced_at_the_hook_whatever_flies(stepped):
    """The frame scaled from the cart's memory: the cart's next draw would
    overwrite the scale's source, so the hook waits."""
    dsi, ppa, ctx = build(done=False)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        comp.present_pending()
        assert ppa.syncs == 1 and comp._pend3 == [] and dsi.shown[-1] == 1


def test_a_stamp_pending_never_blocks_and_is_no_game_fence(stepped):
    """The stamp's SOURCE is frozen for the gesture, so its show can wait for
    the next loop. Billing that wait as a game fence would put the lever's
    cheapest path into the meter that measures its dearest."""
    _dsi, ppa, ctx = build(done=False)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp.flush()
        assert comp._pend3[0][1] == "stamp"
        comp.present_pending()             # DMA still flying
        assert (ppa.syncs, comp.overlap_stats()[4]) == (0, 0)
        ppa.done_flag = True
        comp.present_pending()
        assert ppa.syncs == 1
        assert comp.overlap_stats()[4] == 0, (
            "the ~free done()-gated drain was billed as a blocking fence")


def test_a_wallpaper_s_strokes_go_behind_the_frame_and_nobody_waits_for_them(stepped):
    """moy_ppa.strokes, kicked at the flush behind the frame's own stamp: the
    frame shows once both have landed, and no hook waits for either."""
    dsi, ppa, ctx = build()
    ppa.flies, order = True, []
    ppa.strokes = lambda *a: order.append(a) or True
    ppa.table_done = lambda: not ppa.flies
    ppa.table_sync = lambda: order.append("sync")
    ppa.blit_async = lambda *a: order.append("stamp")
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        shown = list(dsi.shown)
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp._strokes_pending = ("dst", 8, 8)
        comp.flush()
        assert order == ["stamp", ("dst", 8, 8)] and comp._strokes_pending is None
        comp.present_pending()
        assert dsi.shown == shown and "sync" not in order
        ppa.flies = False
        comp.present_pending()
        assert dsi.shown[-1] == 1 and order[-1] == "sync"


def test_a_stamp_off_the_glass_kicks_the_block_on_it(stepped):
    """A window hanging off the glass hands the kick the block of it that
    lies on the glass, landing where that block sits; a whole one, the
    layer as it is."""
    _dsi, ppa, ctx = build()
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        dst, src = FB(9), FB(8)
        comp._stamp_pending = (dst, 8, 8, 0, 0, src, 8, 8)
        comp.flush()
        assert ppa.last == (dst, 8, 8, 0, 0, src, 8, 8, 1)
        comp.present_pending()
        comp._stamp_pending = (dst, 8, 8, 5, -2, src, 8, 8, 0, 2, 3, 6)
        comp.flush()
        assert ppa.last == (dst, 8, 8, 5, 0, src, 8, 8, 1, 0, 2, 3, 6)


class PixDsi(FakeDsi):
    """Scan buffers with pixels, small enough to compare whole."""

    WIDTH, HEIGHT = 8, 4

    def __init__(self, n=3):
        FakeDsi.__init__(self, n)
        self._fbs = [bytearray(8 * 4 * 2) for _ in range(n)]


class CopyPpa(FakePpa):
    """moy_ppa with the GDMA row copy, refusing it on demand."""

    def __init__(self, done=True, takes=True):
        FakePpa.__init__(self, done)
        self.takes = takes
        self.copies = []

    def copy(self, dst, src, off, n):
        self.copies.append((off, n))
        if self.takes:
            dst[off:off + n] = src[off:off + n]
        return self.takes


def test_copy_last_copies_out_of_the_buffer_the_last_frame_drew():
    """copy_last (surface model §14.5): the rect of the buffer the last
    presented frame drew into lands in the one this frame draws into --
    whole rows through moy_ppa.copy, any other rect (or a refused span) a
    row copy on the CPU; nothing before a frame was drawn."""
    for takes in (True, False):
        dsi, ppa = PixDsi(), CopyPpa(takes=takes)
        with p4_display(dsi, ppa) as mod:
            comp = mod.P4Compositor()
            assert comp._last is None and not comp.copy_last(0, 0, 8, 4)
            comp.framebuffer()[:] = bytes(range(64))
            comp.flush()
            assert comp._last == 1 and comp._back == 2
            assert comp.copy_last(0, 1, 8, 2)
            assert comp.framebuffer() == bytes(16) + bytes(range(16, 48)) + bytes(16)
            assert ppa.copies == [(16, 32)]
            assert comp.copy_last(2, -1, 3, 9)          # clipped to the glass
            fb = comp.framebuffer()
            assert all(fb[(y * 8 + x) * 2] == (y * 8 + x) * 2
                       for y in range(4) for x in range(2, 5))
            assert fb[:4] == bytes(4) and ppa.copies == [(16, 32)]


def test_copy_last_fences_a_queued_op_still_writing_that_buffer():
    """A deferred stamp still flying into the last frame's buffer has landed
    before a copy reads it: the queue is fenced and shown, and counted."""
    dsi, ppa = PixDsi(), CopyPpa(done=False)
    with p4_display(dsi, ppa) as mod:
        comp = mod.P4Compositor()
        comp._stamp_pending = (comp.framebuffer(), 8, 4, 0, 0, bytearray(64), 8, 4)
        comp.flush()
        assert comp._busy3 == [1] and comp._last == 1
        fences = comp.overlap_stats()[2]
        assert comp.copy_last(0, 0, 8, 4)
        assert ppa.syncs == 1 and comp._busy3 == [] and dsi.shown[-1] == 1
        assert comp.overlap_stats()[2] == fences + 1


def test_copy_last_on_one_buffer_copies_nothing():
    dsi, ppa = PixDsi(1), CopyPpa()
    with p4_display(dsi, ppa) as mod:
        comp = mod.P4Compositor()
        comp.flush()
        assert comp.copy_last(0, 0, 8, 4) and ppa.copies == []


def test_a_frame_with_both_a_stamp_and_a_game_composite_fences_blocking(stepped):
    """The kind is decided by the frame's WEAKEST guarantee. The stamp kick
    sets the same `_composite_pending` the game composite does, so filing the
    entry on `stamp_kicked` alone downgraded a real game composite to the
    non-blocking done() gate -- and the cart's next _draw overwrites the canvas
    that DMA is reading."""
    _dsi, ppa, ctx = build(done=False)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True                    # blit_game(defer=True)
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp.flush()
        assert comp._pend3[0][1] == "game"
        comp.present_pending()
        assert ppa.syncs == 1, "the game composite got the stamp's free gate"
        game_n, game_us = comp.overlap_stats()[4:6]
        assert (game_n, game_us > 0) == (1, True)


def test_a_game_queued_BEHIND_a_stamp_still_fences_blocking(stepped):
    """`_pend3` grows past one entry exactly when the non-blocking gate held a
    present back, so the head is a "stamp" and the game sits behind it."""
    _dsi, ppa, ctx = build(done=False)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp.flush()
        comp.present_pending()                            # DMA still flying
        assert (ppa.syncs, comp._pend3[0][1]) == (0, "stamp")
        comp._composite_pending = True                    # next frame: a game
        comp.flush()
        assert [k for _fb, k in comp._pend3] == ["stamp", "game"]
        comp.present_pending()
        assert ppa.syncs == 1
        assert comp.overlap_stats()[4] == 1


def test_a_stamp_only_queue_keeps_its_free_gate(stepped):
    """The upgrade is one-way: a frame with no game composite must not start
    paying the blocking GAME fence. A queue that fills every other buffer is
    fenced all the same -- the next frame's buffer is the one on glass -- and
    that is the reuse fence, never the game's."""
    _dsi, ppa, ctx = build(done=False)
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp.flush()
        comp.present_pending()
        assert [k for _fb, k in comp._pend3] == ["stamp"]
        assert (ppa.syncs, comp.overlap_stats()[4]) == (0, 0)
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp.flush()                       # both other buffers queued
        comp.present_pending()
        assert comp._pend3 == []
        fences, _us, game_n = comp.overlap_stats()[2:5]
        assert (ppa.syncs, fences, game_n) == (1, 1, 0)


# -- the buffer drawn into is never the one on glass ---------------------------


class ScanDsi(FakeDsi):
    """`moy_dsi` with a panel that SCANS: a show takes effect at the next
    refresh, so `scan` -- the buffer on glass -- is the last one shown before
    the latest refresh. Time passes only where the test says (`vsync`) or
    while the engine polls the refresh count (every `poll`-th read is a
    refresh): frames as fast as the loop can make them."""

    def __init__(self, n=3, poll=3):
        super().__init__(n)
        self.count = 0
        self.reads = 0
        self.poll = poll
        self.scan = 0

    def refreshes(self):
        self.reads += 1
        if self.reads % self.poll == 0:
            self.vsync()
        return self.count

    def vsync(self):
        self.count += 1
        if self.shown:
            self.scan = self.shown[-1]


def _drag_frames(comp, dsi, ppa, frames, rng):
    """A window drag's frames on the Waveshare: every frame defers its window
    stamp to the PPA, whose DMA outlasts the loop's gap at random, and the
    panel refreshes between frames at random. Answers the frames that drew
    into the buffer on glass, by index."""
    bad = []
    for i in range(frames):
        ppa.done_flag = rng.random() < 0.3
        comp.present_pending()
        if rng.random() < 0.4:
            dsi.vsync()
        if comp._back == dsi.scan:
            bad.append(i)
        comp._stamp_pending = (FB(9), 8, 8, 0, 0, FB(8), 8, 8)
        comp.flush()
    return bad


def test_a_drag_never_draws_into_the_buffer_on_glass():
    """The flicker the owner saw on the Waveshare (2026-10-20): a window
    dragged across the desk vanished for a frame, the desk under it showing
    through. A drag frame defers its window stamp, so with the PPA still busy
    at the next pre-frame hook its show stays queued; two such frames queue
    both other buffers, and the round robin handed the third frame the buffer
    being SCANNED -- its backdrop restore and chrome reached glass before its
    stamp did. Drags at many speeds and timings, none drawn on glass."""
    import random
    for seed in range(40):
        rng = random.Random(seed)
        dsi, ppa = ScanDsi(), FakePpa(done=False)
        with p4_display(dsi, ppa, FakeGfx()) as mod:
            comp = mod.P4Compositor()
            bad = _drag_frames(comp, dsi, ppa, 60, rng)
            assert not bad, "seed %d: frames %s drew into the buffer on glass" % (seed, bad)


def test_the_wait_shows_every_drag_frame_in_order():
    """What the wait must not cost: every frame the drag drew reaches glass,
    in the order it was drawn -- the round robin, no frame dropped, none
    shown twice."""
    import random
    rng = random.Random(7)
    dsi, ppa = ScanDsi(), FakePpa(done=False)
    with p4_display(dsi, ppa, FakeGfx()) as mod:
        comp = mod.P4Compositor()
        _drag_frames(comp, dsi, ppa, 60, rng)
        ppa.done_flag = True
        comp.present_pending()
        drawn = dsi.shown[1:]
        assert len(drawn) == 60
        assert all((drawn[k] + 1) % 3 == drawn[k + 1] for k in range(len(drawn) - 1))


# -- where the numbers are readable --------------------------------------------


def test_state_carries_the_whole_overlap_tuple():
    """`state` is the machine-readable route (the on-glass suite reads
    it), and the only one: the P4 stages no `device_diag`, so it has no PUMP
    line to hang these on."""
    _dsi, _ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        st = _remote_state(FakeWS(comp))
        assert st["ppa"] == list(comp.overlap_stats())
        assert st["ppa"][0] == 1


def test_state_reports_ppa_as_None_on_a_board_with_no_overlap():
    """None, not 0 -- the `fold` rule: all-zeroes is also what a live overlap
    that never deferred looks like."""
    assert _remote_state(FakeWS(None))["ppa"] is None
    assert "pump_err" not in _remote_state(FakeWS(None))


def test_state_with_keys_answers_those_and_reads_no_other_part():
    """`state cart,ppa`: the fields asked for, and a part of the snapshot
    no asked key is in is not read at all (a harness's poll costs the board
    the few fields it waits on), where reading it would have raised."""
    ws = FakeWS(None)
    ws.frame_state = types.SimpleNamespace(frames_drawn=7)
    whole = _remote_state(ws)
    assert "settings_err" in whole and "theme_err" in whole

    class Loud:
        def __getattr__(self, name):
            raise AssertionError("read %s, which no key asked for" % name)

    ws.settings_layer = ws.look = ws.link = ws.leases = Loud()
    st = _remote_state(ws, ["cart", "ppa"])
    assert st == {"cart": None, "ppa": None}, st
    assert _remote_state(ws, ["screen", "frames"]) == {"screen": "home", "frames": 7}


# The PERF line's format, its %-count and its `-`-never-0 marker moved to
# tests/test_device_boot.py with the sampler itself (#206 item 2): the line is
# frame_loop.PerfSampler now, so those assertions can EXECUTE the emitter
# instead of parsing a print out of this board's source. What stays a P4
# question -- that the overlap tuple this file exercises is what the line's
# ppa=/fence_ms= fields carry -- is pinned there against this board's own
# declaration.


# -- the ROTATED compositor: a landscape desk on portrait glass -----------------
#
# The rotated compositor (the Guition P4, 2026-09-06). Executed
# against the same doubles: a portrait FakeDsi, a FakePpa that RECORDS every
# rotate so the tests can say which buffer got which rect, at what angle.


class PortraitDsi(FakeDsi):
    WIDTH, HEIGHT = 800, 1280


class RotatingPpa(FakePpa):
    def __init__(self):
        FakePpa.__init__(self, done=True)
        self.rotates = []          # (dst, dx, dy, src, sx, sy, w, h, angle)
        self.direct = []           # (dst, dx, dy, src, sw, sh, scale, angle)
        self.nbs = []              # the nb flag of every rotate/rotate_scale
        self.wbs = []              # (dst, wb) of every rotate/rotate_scale
        self.waits = []            # every wait(keep)

    def init(self):
        return True

    @staticmethod
    def _out_rows(dw, dy, oh):
        """ESP-IDF's rule for the engine's output (modmoy_ppa.c scopes it to
        the rows the block lands on): they start and end on the P4's 64-byte
        cache line, or the submit fails."""
        if (dy * dw * 2) % 64 or (oh * dw * 2) % 64:
            raise OSError("ppa out rows not cache-line aligned: dw=%d dy=%d oh=%d"
                          % (dw, dy, oh))

    def rotate(self, dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h, angle,
               nb=False, wb=True):
        self._out_rows(dw, dy, w if angle in (90, 270) else h)
        self.rotates.append((dst, dx, dy, src, sx, sy, w, h, angle))
        self.nbs.append(nb)
        self.wbs.append((dst, wb))

    def rotate_scale(self, dst, dw, dh, dx, dy, src, sw, sh, scale, angle,
                     nb=False, wb=True, *block):
        bw, bh = (block[2], block[3]) if block else (sw, sh)
        self._out_rows(dw, dy, (bw if angle in (90, 270) else bh) * scale)
        self.direct.append((dst, dx, dy, src, sw, sh, scale, angle) + block)
        self.nbs.append(nb)
        self.wbs.append((dst, wb))

    snap_waits = 0

    def snap_wait(self):
        self.snap_waits += 1

    def wait(self, keep):
        self.waits.append(keep)
        return True

    # The SRAM-bounce rotate: `bands` transactions per block (1 keeps every
    # older count honest; a test sets more to check the op accounting), 0 for
    # a full queue this once, -1 to say the pipeline is not to be had.
    bands = 1

    stalls = 0

    def rotate_bounce(self, dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h,
                      angle, nb=False):
        self.rotates.append((dst, dx, dy, src, sx, sy, w, h, angle))
        self.nbs.append(nb)
        self.wbs.append((dst, False))
        return self.bands

    def rotate_bounce_stats(self):
        # modmoy_ppa.c's tuple, in its order.
        return (0, 0, 0, 0, 0, 0, self.stalls, 0, False, False)


@contextlib.contextmanager
def rotated(angle=90):
    dsi, ppa = PortraitDsi(3), RotatingPpa()
    keys = ("moy_dsi", "moy_ppa", "moy_gfx", "moy_alloc")
    saved = {k: sys.modules.get(k) for k in keys}
    sys.modules["moy_dsi"] = dsi
    sys.modules["moy_ppa"] = ppa
    sys.modules["moy_gfx"] = FakeGfx()
    sys.modules.pop("moy_alloc", None)          # -> the bytearray fallback
    mod = ROTATED
    try:
        lit = []
        light = dsi.backlight
        dsi.backlight = lambda on: (lit.append(bool(on)), light(on))
        comp = mod.RotatedCompositor(dsi, ppa, angle=angle)
        yield mod, comp, dsi, ppa, lit
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


GAME = bytearray(4)          # the game canvas double (identity is what matters)


def step(comp):
    """One loop frame: flush, then the present the loop runs before the next
    paint -- every frame's show is deferred to it now."""
    comp.flush()
    comp.present_pending()


def game(comp, ox=100, oy=50, quiet=True, direct=True, painted=None):
    """Register a 320x240 game composite at 3x like the canvas does."""
    painted = [] if painted is None else painted
    comp.mark_game(GAME, 320, 240, ox, oy, 2, lambda: painted.append(1),
                   lambda: quiet, direct)
    return painted


def test_rotate_rect_maps_the_landscape_corners_onto_portrait_glass():
    from runtime.glass_binding import rotate_rect
    lw, lh = 1280, 800
    # 90 CCW: landscape top-left -> portrait bottom-left, top-right -> top-left.
    assert rotate_rect(0, 0, 1, 1, 90, lw, lh) == (0, 1279, 1, 1)
    assert rotate_rect(1279, 0, 1, 1, 90, lw, lh) == (0, 0, 1, 1)
    assert rotate_rect(0, 799, 1, 1, 90, lw, lh) == (799, 1279, 1, 1)
    # a rect's width and height swap, and the whole frame maps onto the whole panel
    assert rotate_rect(0, 0, lw, lh, 90, lw, lh) == (0, 0, 800, 1280)
    assert rotate_rect(100, 50, 640, 480, 90, lw, lh) == (50, 1280 - 100 - 640, 480, 640)
    # 270: landscape top-left -> portrait top-right.
    assert rotate_rect(0, 0, 1, 1, 270, lw, lh) == (799, 0, 1, 1)
    assert rotate_rect(0, 0, lw, lh, 270, lw, lh) == (0, 0, 800, 1280)
    with pytest.raises(ValueError):
        rotate_rect(0, 0, 1, 1, 180, lw, lh)


def test_the_rotated_compositor_is_landscape_over_a_portrait_panel():
    with rotated() as (mod, comp, dsi, ppa, lit):
        assert comp.size() == (1280, 800)
        assert comp.framebuffer() is comp.back_buffer()
        assert len(comp.framebuffer()) == 1280 * 800 * 2
        assert comp.rotated is True and comp.retained_frames == 2
        assert lit == [False], "dark until the first composed frame"
        assert dsi.shown == [0]


def test_a_full_frame_rotates_the_whole_paint_buffer_and_ping_pongs():
    with rotated() as (mod, comp, dsi, ppa, lit):
        p0 = comp.framebuffer()
        comp.flush()
        assert dsi.shown == [0], "queued, not shown: the show is the present's"
        assert ppa.rotates == [(dsi.fb(1), 0, 0, p0, 0, 0, 1280, 800, 90)]
        assert ppa.nbs == [True]
        assert comp.framebuffer() is not p0, "the next frame paints the other buffer"
        comp.present_pending()
        assert ppa.waits == [1] and dsi.shown == [0, 1]
        p1 = comp.framebuffer()
        step(comp)
        assert dsi.shown == [0, 1, 0]
        assert ppa.rotates[-1][0] is dsi.fb(0) and ppa.rotates[-1][3] is p1
        assert comp.framebuffer() is p0
        assert comp.rotate_stats()[0] == 2          # two full frames


def test_a_quiet_game_after_a_change_is_full_once_then_direct():
    """Ping-pong: the buffer a rect frame lands in missed the last full frame,
    so the first quiet game frame after a change composites into the paint
    buffer and rotates it whole; the second lands in a buffer whose only
    stale rect IS the game rect -- ONE scale+rotate straight from the game
    canvas, and the paint buffer is not touched."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)                                     # full -> fb1
        painted = game(comp)
        step(comp)                                     # fb0 missed a full: full again
        assert painted == [1]
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)
        assert comp.rotate_stats()[0] == 2 and comp.rotate_stats()[2] == 0
        painted = game(comp)
        comp.flush()                                   # fb1: stale == the rect
        assert painted == [], "a quiet direct frame never touches the paint buffer"
        assert len(ppa.direct) == 1
        dst, dx, dy, src, sw, sh, scale, angle = ppa.direct[0]
        assert dst is dsi.fb(1) and src is comp._scratch
        assert (sw, sh, scale, angle) == (320, 240, 2, 90)
        assert (dx, dy) == (50, 1280 - 100 - 640)
        # ...from a 1:1 copy of the game canvas queued just before it
        gcopy = ppa.rotates[-1]
        assert gcopy[0] is comp._scratch and gcopy[3] is GAME and gcopy[8] == 0
        assert ppa.nbs[-2:] == [True, True]
        assert comp.rotate_stats()[2] == 1 and comp.rotate_stats()[4] == 0
        assert dsi.shown == [0, 1, 0], "the show is deferred to the present"
        comp.present_pending()
        assert ppa.waits[-1] == 1 and dsi.shown == [0, 1, 0, 1]
        painted = game(comp)
        comp.flush()                                   # fb0 likewise
        comp.present_pending()
        assert painted == [] and len(ppa.direct) == 2
        assert comp.rotate_stats()[2] == 2 and comp.rotate_stats()[4] == 0
        assert dsi.shown == [0, 1, 0, 1, 0]
        assert comp.async_stats()[:3] == (4, 4, 0), "every frame defers its show now"


def test_a_quiet_game_of_any_width_writes_whole_cache_lines():
    """A window-bound app's view is its window's content, any width (868 on
    the Guition's desk): the queued copy of it lands in a scratch whose rows
    are a whole number of cache lines, and the rotate reads the game's block
    of it. A copy as wide as the game failed every submit, every frame."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        for _ in range(3):
            comp.mark_game(GAME, 868, 475, 100, 60, 1, lambda: None, lambda: True, True)
            step(comp)
        gcopy = ppa.rotates[-1]
        assert gcopy[0] is comp._scratch and gcopy[3] is GAME
        assert gcopy[6:8] == (868, 475)
        dst, dx, dy, src, sw, sh, scale, angle, bx, by, bw, bh = ppa.direct[-1]
        assert src is comp._scratch and sw == 896 and sh == 475
        assert (bx, by, bw, bh) == (0, 0, 868, 475)


def test_a_frame_that_drew_anything_else_paints_and_rotates_whole():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # now converged: direct
        assert len(ppa.direct) == 1
        painted = game(comp, quiet=False)              # the gates moved
        comp.flush()
        assert painted == [1]
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)
        assert len(ppa.direct) == 1


class CopyScalePpa(RotatingPpa):
    """moy_ppa.copy_scale: the quiet game's copy and scale as one queued job
    of two transactions, the copy's first; `answer` stands in for 0 (this
    frame copies on the engine) and -1 (not to be had)."""
    answer = 2

    def __init__(self):
        RotatingPpa.__init__(self)
        self.jobs = []             # (dst, dx, dy, scr, src, sw, sh, scale, angle)

    def copy_scale(self, dst, dw, dh, dx, dy, scr, src, sw, sh, scale, angle):
        self.jobs.append((dst, dx, dy, scr, src, sw, sh, scale, angle))
        return self.answer


@contextlib.contextmanager
def rotated_copy_scale():
    with rotated() as (mod, comp, dsi, ppa, lit):
        cs = CopyScalePpa()
        sys.modules["moy_ppa"] = cs
        yield mod, mod.RotatedCompositor(dsi, cs, angle=90), dsi, cs


def converge(comp):
    """The frames before a quiet game frame lands direct (see above)."""
    step(comp)
    game(comp)
    step(comp)
    game(comp)


def test_the_copy_of_the_game_is_one_buffer_and_goes_back_on_demand():
    """A quiet game frame copies the game into the scratch; a larger game's
    copy takes the smaller one's place, and drop_scratch (a run's end, the
    canvas's release_fold) gives it back, made again by the next."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        gc.collect()                    # an earlier test's buffers, or their end is counted here
        rows0 = len(glass_binding.rows())
        converge(comp)
        game(comp)
        step(comp)
        first = comp._scratch_buf
        assert first is not None and len(glass_binding.rows()) == rows0 + 1
        for _ in range(3):
            comp.mark_game(GAME, 400, 300, 100, 50, 2, lambda: None, lambda: True, True)
            step(comp)
        assert comp._scratch_buf is not first and not first.live, "the smaller copy went"
        assert len(glass_binding.rows()) == rows0 + 1, "one copy, never two"
        comp.drop_scratch()
        assert comp._scratch_buf is None and comp._scratch is None
        assert len(glass_binding.rows()) == rows0, "the copy outlived its game"
        converge(comp)
        game(comp)
        step(comp)
        assert comp._scratch_buf is not None, "the next game's frame makes it again"


def test_a_quiet_game_is_copied_and_scaled_in_one_queued_job():
    """The game canvas's copy is what the cart's next tick waits for: where
    the pipeline has copy_scale, the copy is its job's first transaction and
    the present fences it alone (wait(1)), the scale still flying."""
    with rotated_copy_scale() as (mod, comp, dsi, ppa):
        converge(comp)
        comp.flush()
        assert ppa.jobs == [(dsi.fb(1), 50, 1280 - 100 - 640, comp._scratch, GAME, 320,
                             240, 2, 90)]
        assert ppa.direct == [] and ppa.rotates[-1][3] is not GAME, \
            "no engine copy or scale of the game beside the job"
        assert comp.rotate_stats()[5] == 1
        comp.present_pending()
        assert ppa.waits[-1] == 1 and dsi.shown[-1] == 1


def test_a_game_whose_rows_are_not_whole_cache_lines_copies_on_the_engine():
    with rotated_copy_scale() as (mod, comp, dsi, ppa):
        step(comp)
        for _ in range(3):
            comp.mark_game(GAME, 868, 475, 100, 60, 1, lambda: None, lambda: True, True)
            step(comp)
        assert ppa.jobs == [] and ppa.direct[-1][3] is comp._scratch
        assert ppa.rotates[-1][3] is GAME


@pytest.mark.parametrize("answer, asked", [(0, 2), (-1, 1)])
def test_a_refused_copy_scale_copies_on_the_engine_that_frame(answer, asked):
    """0: this frame takes the engine's copy and the next asks again; -1: the
    pipeline is not to be had and is never asked again."""
    with rotated_copy_scale() as (mod, comp, dsi, ppa):
        ppa.answer = answer
        converge(comp)
        step(comp)
        game(comp)
        step(comp)
        assert len(ppa.jobs) == asked
        assert len(ppa.direct) == 2 and ppa.direct[-1][3] is comp._scratch
        assert ppa.rotates[-1][3] is GAME and comp.rotate_stats()[5] == 0


def test_crisp_mode_composites_into_the_paint_buffer_then_rotates_the_rect():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.BOUNCE_MIN_PX = 64 * 1024      # the mechanism, on a block this size
        step(comp)
        game(comp, direct=False)
        step(comp)
        painted = game(comp, direct=False)
        src = comp.framebuffer()
        comp.flush()
        assert painted == [1]
        assert ppa.direct == []
        assert ppa.rotates[-1][3] is src
        assert ppa.rotates[-1][4:] == (0, 50, 1280, 480, 90), "bounced: full rows"
        assert comp.rotate_stats()[2] == 1


BAR = (0, 0, 1280, 18)


def _strip_rotates(ppa):
    return [r for r in ppa.rotates if r[4:] == BAR + (90,)]


def test_a_still_strip_rides_no_quiet_frame_and_a_moved_one_rides_the_next():
    """The bar strip is presented when its pixels move, never per frame: a
    full rotate carries it, quiet game frames after it rotate the game alone,
    and a strip_moved puts it on the next frame, once."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.set_strips([BAR])
        assert comp._strip_moved == 1, "a strip set on relayout starts moved"
        step(comp)                                     # full: carries the strip
        assert comp._strip_moved == 0
        for _ in range(4):
            game(comp)
            step(comp)
        assert _strip_rotates(ppa) == [], "a still strip is never rotated"
        comp.strip_moved(1200, 2, 40, 10)              # the clock cell
        game(comp)
        comp.flush()                                   # direct + the strip
        strip = _strip_rotates(ppa)
        assert len(strip) == 1
        assert strip[0][1:3] == (0, 0)                 # 90 CCW: the top bar lands at the panel's left
        comp.present_pending()
        game(comp)
        step(comp)
        assert len(_strip_rotates(ppa)) == 1, "presented once, then still again"
        assert comp.strip_stats() == (1, 0)


def test_a_moved_strip_a_damage_rect_covers_is_not_rotated_twice():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.set_strips([BAR])
        step(comp)
        comp.note_damage(0, 0, 1, 1)
        step(comp)                                     # both buffers current
        comp.strip_moved(0, 0, 1280, 18)
        comp.note_damage(0, 0, 1280, 100)
        step(comp)
        assert _strip_rotates(ppa) == []
        assert comp.strip_stats() == (0, 1)


def test_strip_moved_marks_only_the_strips_it_touches():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.set_strips([BAR, (0, 782, 1280, 18)])     # a top and a bottom bar
        step(comp)
        assert comp._strip_moved == 0
        comp.strip_moved(600, 790, 10, 4)
        assert comp._strip_moved == 2
        comp.strip_moved(-50, -50, 10, 10)             # off the frame: nothing
        assert comp._strip_moved == 2
        comp.strip_moved(0, 0, 1280, 800)
        assert comp._strip_moved == 3


def test_set_strips_clips_drops_the_covered_and_the_empty():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.set_strips([(-10, -4, 1300, 22), (100, 0, 50, 10), (0, 900, 10, 10),
                         (0, 400, 0, 50)])
        assert comp.strips() == [(0, 0, 1280, 18)]


def test_five_bars_coalesce_into_the_strip_budget_and_a_frame_fits_its_rects():
    """MOY_ROT_RECTS is the game, the coalesced damage and every strip: four
    edge bars and a fifth coalesce into MOY_ROT_STRIPS (4) by the cheapest
    merge, and a frame carrying the game, three damage rects and every strip
    moved stays inside the budget -- each rect presented, none dropped."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        top, bottom = (0, 0, 1280, 18), (0, 782, 1280, 18)
        left, right = (0, 18, 24, 764), (1256, 18, 24, 764)
        second_top = (0, 18, 1280, 18)                 # a second bar under the first
        comp.set_strips([top, bottom, left, right, second_top])
        strips = comp.strips()
        assert len(strips) == 4
        assert (0, 0, 1280, 36) in strips, "the two top bars merged: the cheapest pair"
        assert bottom in strips and left in strips and right in strips
        assert comp._strip_moved == 0b1111
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # converged: direct
        n = len(ppa.rotates)
        game(comp, quiet=False)
        comp.note_damage(300, 300, 50, 50)
        comp.note_damage(500, 500, 50, 50)
        comp.note_damage(700, 600, 50, 50)
        comp.strip_moved(0, 0, 1280, 800)              # every strip
        comp.flush()
        rects = sorted(r[4:8] for r in ppa.rotates[n:] if r[8] == 90)
        want = sorted([(100, 50, 640, 480), (300, 300, 50, 50), (500, 500, 50, 50),
                       (700, 600, 50, 50)] + strips)
        assert rects == want, "eight rects: game + three damage + four strips"
        assert comp.strip_stats() == (4, 0)


def test_many_strips_never_overflow_the_list():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.set_strips([(i * 40, 0, 20, 18) for i in range(30)])
        strips = comp.strips()
        assert len(strips) == 4
        x0 = min(s[0] for s in strips)
        x1 = max(s[0] + s[2] for s in strips)
        assert (x0, x1) == (0, 29 * 40 + 20), "every bar is inside some strip"


def test_a_stale_rect_the_new_frame_does_not_cover_is_copied_from_the_front():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)                                     # full -> fb1
        game(comp)
        step(comp)                                     # full -> fb0 (missed one)
        game(comp)
        step(comp)                                     # direct -> fb1
        # The game window MOVED (a windowed drag would be a full frame; a
        # popup-sized change is the shape): fb0 lacks the old rect the last
        # frame put into fb1 -> copied 1:1 from fb1 first.
        game(comp, ox=0, oy=0)
        comp.flush()
        copy = [r for r in ppa.rotates if r[8] == 0 and r[3] is not GAME]
        assert len(copy) == 1
        dst, dx, dy, src, sx, sy, w, h, angle = copy[0]
        assert dst is dsi.fb(0) and src is dsi.fb(1)
        assert (dx, dy, w, h) == (sx, sy, w, h) == (50, 1280 - 100 - 640, 480, 640)
        assert ppa.direct[-1][1:3] == (0, 1280 - 640)
        assert comp.rotate_stats()[4] == 1


def test_a_trail_of_moved_rects_costs_one_copy_a_frame_never_a_full():
    """Ping-pong bounds the bookkeeping by itself: each buffer is visited every
    other frame, so it can only ever lack the ONE rect the frame between
    painted."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp, ox=0)
        step(comp)
        n = comp.STALE_LIMIT + 2
        for i in range(n):
            game(comp, ox=i * 20)
            step(comp)
            assert all(len(st) <= 1 for st in comp._stale if st is not None)
        assert comp.rotate_stats()[0] == 2
        assert comp.rotate_stats()[2] == n
        assert comp.rotate_stats()[4] == n - 1      # the first repeats its predecessor


def test_set_angle_forces_every_buffer_current_the_other_way_up():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # direct
        comp.set_angle(270)
        game(comp)
        step(comp)
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 270)
        game(comp)
        step(comp)
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 270)
        game(comp)
        step(comp)
        assert ppa.direct[-1][7] == 270
        assert ppa.direct[-1][1:3] == (800 - 50 - 480, 100)


def test_present_and_sync_are_inert_once_a_frame_is_shown():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.present_pending()
        comp.sync()
        assert ppa.syncs == 0
        assert len(comp.overlap_stats()) == len(mod.OVERLAP_FIELDS)


# -- damage frames: the WM describes what it painted (the desktop lever) -------


def test_a_described_frame_rotates_its_rects_not_the_whole_buffer():
    """A drag frame: the WM notes the gesture union; the compositor rotates
    that rect (and the bar strip) from the paint buffer instead of 4MB."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.BOUNCE_MIN_PX = 64 * 1024      # the mechanism, on a block this size
        comp.set_strips([BAR])
        step(comp)                                     # full -> fb1
        comp.note_damage(200, 100, 700, 500)
        step(comp)                                     # fb0 missed a full: full
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)
        comp.note_damage(210, 100, 700, 500)
        comp.strip_moved(*BAR)                         # the bar re-rendered too
        comp.flush()                                   # fb1: rect frame
        assert comp._pending == 1 and comp._keep == 2, "two ops may fly: the rect and the strip"
        rot = [r for r in ppa.rotates if r[0] is dsi.fb(1) and r[8] == 90]
        # the sibling owed the first union: the rect GREW 10px to cover it.
        # The strip (a plain rotate) goes first, the bounced block last.
        assert [r[4:8] for r in rot[-2:]] == [(0, 0, 1280, 18), (0, 100, 1280, 500)]
        assert ppa.direct == []
        assert comp.damage_stats() == (2, 2, 0, 1)
        assert comp.rotate_stats()[2] == 1 and comp.rotate_stats()[0] == 2


def test_a_described_frame_with_a_game_paints_the_game_and_rotates_its_rect_too():
    """A drag beside a running game window: the game's composite reaches the
    paint buffer (never direct), and its rect is one of the frame's rects."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.BOUNCE_MIN_PX = 64 * 1024      # the mechanism, on a block this size
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # converged: direct
        assert len(ppa.direct) == 1
        painted = game(comp, quiet=True)               # gates unmoved (blit-only WM)...
        comp.note_damage(900, 300, 300, 200)           # ...but the WM says it drew
        comp.flush()
        assert painted == [1], "noted damage means the game is not the only write"
        assert len(ppa.direct) == 1
        rects = [r[4:8] for r in ppa.rotates if r[0] is dsi.fb(0) and r[8] == 90]
        # the small damage rect is a plain rotate and goes first; the game
        # rect (307K px) is bounced and goes last
        assert rects[-2:] == [(900, 300, 300, 200), (0, 50, 1280, 480)]


def test_rects_written_beside_a_quiet_game_ride_its_direct_frame():
    """The kernel's front draws the touch pad's changes beside the game
    (moy_tpad.h) and names them with note_beside: clear of the game they keep
    the frame quiet -- the game direct, each rect rotated from the paint
    buffer -- and a frame that cannot keep it quiet (one over the game)
    rotates the whole paint buffer, the game painted into it."""
    from runtime import glass_binding as gb

    def beside(comp, x, y, w, h):
        gb._rot_lib().moy_rot_note_beside(ctypes.byref(comp._r), x, y, w, h)

    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # converged: direct
        assert len(ppa.direct) == 1
        painted = game(comp, quiet=True)
        beside(comp, 900, 300, 120, 120)
        comp.flush()
        assert painted == [] and len(ppa.direct) == 2, "the game stays direct"
        rects = [r[4:8] for r in ppa.rotates if r[8] == 90]
        assert rects[-1] == (900, 300, 120, 120), "the pad's rect from the paint buffer"
        comp.present_pending()
        painted = game(comp, quiet=True)
        beside(comp, 700, 300, 120, 120)               # over the game's 100..740
        comp.flush()
        assert painted == [1] and len(ppa.direct) == 2, "over the game: the whole buffer"


def test_a_frames_second_game_leaves_the_first_on_the_glass():
    """Two game windows: the compositor holds one marked game, so marking the
    front's lands the one behind first and notes its rect beside it. Apart,
    the frame stays quiet, the front direct. Over it, each lands under what
    its window draws next, and the frame rotates whole."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # converged: direct
        order = []

        def mark(name, ox, oy):
            comp.mark_game(GAME, 320, 240, ox, oy, 1, lambda: order.append(name),
                           lambda: True, True)

        fulls = comp.rotate_stats()[0]
        mark("back", 800, 50)
        mark("front", 100, 50)
        assert order == ["back"], "the one behind lands as the next is marked"
        comp.flush()
        assert order == ["back"] and len(ppa.direct) == 2, "the front stays direct"
        assert (800, 50, 320, 240) in [r[4:8] for r in ppa.rotates if r[8] == 90]
        assert comp.rotate_stats()[0] == fulls
        comp.present_pending()
        del order[:]
        mark("back", 300, 100)                         # under the front's window
        comp.disarm_scale_fold()
        mark("front", 100, 50)
        comp.disarm_scale_fold()
        assert order == ["back", "front"], "each in turn, before its chrome"
        comp.flush()
        assert order == ["back", "front"] and comp.rotate_stats()[0] == fulls + 1


def test_damage_is_clipped_and_an_empty_rect_is_nothing():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.note_damage(0, 0, 1, 1)
        step(comp)                                     # both buffers current
        comp.note_damage(-50, -20, 100, 60)
        comp.note_damage(1250, 780, 100, 100)
        comp.note_damage(10, 10, 0, 40)
        comp.flush()
        rects = [r[4:8] for r in ppa.rotates if r[8] == 90 and r[7] != 800]
        assert rects == [(0, 0, 50, 40), (1250, 780, 30, 20)]


def test_too_many_rects_take_their_bounding_box_and_a_covered_one_is_dropped():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.note_damage(0, 0, 1, 1)
        step(comp)                                     # both buffers current
        comp.note_damage(0, 0, 100, 100)
        comp.note_damage(10, 10, 20, 20)               # inside the first
        comp.note_damage(300, 300, 50, 50)
        comp.note_damage(600, 600, 50, 50)
        comp.note_damage(800, 100, 50, 50)             # a fourth distinct: bbox
        comp.flush()
        rects = [r[4:8] for r in ppa.rotates if r[8] == 90 and r[7] != 800]
        assert rects == [(0, 0, 1280, 650)]      # bounced: full rows
        assert comp.damage_stats()[:3] == (2, 2, 0)


def test_a_description_dearer_than_the_full_rotate_is_declined():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.note_damage(0, 0, 1, 1)
        step(comp)
        comp.note_damage(0, 0, 1280, 700)              # > 60% of the frame
        comp.flush()
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)
        assert comp.damage_stats()[:3] == (1, 1, 1)
        assert comp.full_px == 1280 * 800 * 6 // 10    # the line it crossed


def test_a_damage_frame_leaves_the_other_buffer_a_stale_rect_it_copies_next():
    """Ping-pong: the buffer that did not get this frame's rect lacks it, and
    the next frame into that buffer copies it 1:1 before its own rects."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)                                     # full -> fb1
        comp.note_damage(100, 100, 200, 200)
        step(comp)                                     # fb0 missed a full: full; fb1 owes the rect
        comp.note_damage(400, 400, 200, 200)
        step(comp)                                     # fb1: copy (100,100) from fb0, rotate (400,400)
        copies = [r for r in ppa.rotates if r[8] == 0]
        assert len(copies) == 1 and copies[0][0] is dsi.fb(1) and copies[0][3] is dsi.fb(0)
        assert copies[0][4:8] == mod.rotate_rect(100, 100, 200, 200, 90, 1280, 800)
        assert comp.rotate_stats()[4] == 1


def test_an_undescribed_frame_after_damage_frames_is_full_and_resets_the_other():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.note_damage(100, 100, 200, 200)
        step(comp)
        comp.note_damage(100, 100, 200, 200)
        step(comp)                                     # -> fb1, a rect frame
        assert comp.rotate_stats()[2] == 1
        step(comp)                                     # -> fb0, nothing noted: full
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)
        assert comp._stale[1] is None                  # the other missed a full
        comp.note_damage(100, 100, 200, 200)
        step(comp)                                     # -> fb1: must be full again
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)


# -- the async quiet frame -----------------------------------------------------


def test_a_quiet_frame_queues_strip_then_copy_then_rotate_and_presents_later():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.set_strips([BAR])
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        comp.strip_moved(*BAR)
        n = len(ppa.rotates)
        comp.flush()                                   # the async direct frame
        tail = ppa.rotates[n:]
        assert [r[4:8] for r in tail][0] == (0, 0, 1280, 18), "the strip first"
        assert tail[-1][3] is GAME and tail[-1][0] is comp._scratch, "then the game copy"
        assert ppa.direct[-1][3] is comp._scratch, "then the rotate from the scratch"
        assert all(ppa.nbs[-3:])
        assert comp._pending == 1 and dsi.shown[-1] == 0
        comp.present_pending()
        assert ppa.waits[-1] == 1 and dsi.shown[-1] == 1 and comp._pending is None


def test_a_flush_that_finds_a_deferred_frame_fences_and_shows_it_first():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        comp.flush()                                   # deferred into fb1
        assert comp._pending == 1
        comp.flush()                                   # a chrome frame, no present between
        assert ppa.syncs == 1
        assert dsi.shown[-1] == 1, "the late show; the full frame into fb0 is queued"
        assert comp._pending == 0
        assert comp.async_stats()[:3] == (4, 2, 1)
        assert ppa.rotates[-1][5:] == (0, 1280, 800, 90)


def test_a_present_whose_rotate_still_flies_leaves_the_show_for_later():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        comp.flush()
        ppa.done_flag = False
        comp.present_pending()
        assert ppa.waits[-1] == 1 and comp._pending == 1 and dsi.shown[-1] == 0
        ppa.done_flag = True
        comp.present_pending()
        assert comp._pending is None and dsi.shown[-1] == 1


def test_sync_drains_a_deferred_frame():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        comp.flush()
        comp.sync()
        assert ppa.syncs == 1 and comp._pending is None and dsi.shown[-1] == 1
        comp.sync()
        assert ppa.syncs == 1


def test_a_ppa_without_wait_keeps_the_blocking_direct_frame():
    with rotated() as (mod, comp, dsi, ppa, lit):
        del RotatingPpa.wait
        try:
            comp._async = hasattr(ppa, "wait")
            assert comp._async is False
            comp.flush()
            game(comp)
            comp.flush()
            game(comp)
            comp.flush()
            assert ppa.direct[-1][3] is GAME and ppa.nbs[-1] is False
            assert comp._pending is None and dsi.shown[-1] == 1
            assert all(nb is False for nb in ppa.nbs), "blocking throughout"
        finally:
            RotatingPpa.wait = lambda self, keep: (self.waits.append(keep), True)[1]


def test_unrotate_rect_inverts_rotate_rect():
    from runtime.glass_binding import rotate_rect, unrotate_rect
    lw, lh = 1280, 800
    for angle in (90, 270):
        for r in ((0, 0, 1, 1), (100, 50, 640, 480), (1279, 799, 1, 1), (0, 0, lw, lh)):
            assert unrotate_rect(*rotate_rect(*r, angle, lw, lh), angle, lw, lh) == r


def test_a_drag_grows_the_union_over_the_stale_one_instead_of_copying_it():
    """Frame N's union lands in fb1; fb0 lacks it. Frame N+1's union overlaps
    it almost entirely, so growing N+1's rect by a few px to cover N's beats
    a copy the size of the whole window."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.BOUNCE_MIN_PX = 64 * 1024      # the mechanism, on a block this size
        step(comp)
        comp.note_damage(200, 100, 700, 500)
        step(comp)                                     # fb0: full
        for i in range(1, 6):
            comp.note_damage(200 + 6 * i, 100, 700, 500)
            step(comp)
        copies = [r for r in ppa.rotates if r[8] == 0]
        assert copies == [], "every stale union was swallowed, none copied"
        assert comp.damage_stats()[3] == 5
        # the last rotate is the grown rect: the union plus ONE frame's 6px
        # trail -- the growth never compounds, the sibling owes only real damage
        # (the engine gets the grown rect's ROWS, full width -- the bounce)
        last = [r for r in ppa.rotates if r[8] == 90 and r[7] != 800][-1]
        assert last[4:8] == (0, 100, 1280, 500)
        assert all(st is None or all(r[2:4] == (500, 700) for r in st) for st in comp._stale)
        assert comp.rotate_stats()[4] == 0


def test_a_far_stale_rect_is_still_copied_not_grown_over():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.note_damage(0, 0, 200, 200)
        step(comp)
        comp.note_damage(0, 0, 200, 200)
        step(comp)                                     # fb1 rect; fb0 owes it
        comp.note_damage(1000, 600, 200, 200)          # far corner
        step(comp)                                     # fb0: copy the old, rotate the new
        copies = [r for r in ppa.rotates if r[8] == 0]
        assert len(copies) == 1 and comp.damage_stats()[3] == 0


# -- the paint ping-pong and the drag stamp (2026-09-08, the desk lever) --------

WIN = bytearray(8)           # a window buffer double


def test_a_frame_is_painted_into_the_other_buffer_while_the_last_one_flies():
    """The pipeline: frame N's ops read paint buffer A; frame N+1 paints B;
    the present before N+2 fences A's readers (everything older than N+1's
    ops) and only then does the console re-point at A."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        a = comp.framebuffer()
        step(comp)                                     # frame 1 from A
        b = comp.framebuffer()
        assert b is not a
        comp.note_damage(10, 10, 100, 100)
        comp.flush()                                   # frame 2 from B: the rect alone
        assert comp.framebuffer() is a
        assert comp._keep == 1, "one op this frame (the fixture sets no strips)"
        comp.present_pending()
        assert ppa.waits[-1] == 1, "wait until at most this frame's ops fly"
        assert dsi.shown[-1] == 0
        # frame 3 paints A while frame 2's rect (from B) may still fly
        comp.note_damage(10, 10, 100, 100)
        comp.flush()
        assert ppa.rotates[-1][3] is a


def test_the_deferred_window_stamp_is_the_frames_first_op_into_the_paint_buffer():
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.BOUNCE_MIN_PX = 64 * 1024      # the mechanism, on a block this size
        comp.set_strips([BAR])
        step(comp)
        comp.note_damage(0, 0, 1, 1)
        step(comp)                                     # both scan buffers current
        comp.strip_moved(*BAR)
        paint = comp.framebuffer()
        comp._stamp_pending = (paint, 1280, 800, 300, 200, WIN, 512, 480)
        comp.note_damage(298, 198, 519, 487)
        n = len(ppa.rotates)
        comp.flush()
        ops = ppa.rotates[n:]
        assert ops[0][:3] == (paint, 300, 200) and ops[0][3] is WIN
        assert ops[0][4:] == (0, 0, 512, 480, 0), "a 1:1 copy, queued"
        assert ppa.nbs[n] is True
        # the strip first (plain), the window rect last (bounced)
        assert [o[4:8] for o in ops[1:]] == [(0, 0, 1280, 18), (0, 198, 1280, 487)]
        assert all(o[3] is paint for o in ops[1:]), "the rotates read the stamped buffer"
        assert comp._keep == 3 and comp._stamp_pending is None
        assert comp.async_stats()[4] == 1


def test_a_deferred_stamp_makes_a_quiet_game_frame_a_painted_one():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        game(comp)
        step(comp)
        game(comp)
        step(comp)                                     # direct
        assert len(ppa.direct) == 1
        paint = comp.framebuffer()
        painted = game(comp, quiet=True)
        comp._stamp_pending = (paint, 1280, 800, 0, 0, WIN, 64, 64)
        comp.flush()
        assert painted == [1] and len(ppa.direct) == 1


def test_the_canvas_hands_the_rotated_compositor_its_stamp():
    """P4SystemCanvas.blit_strip_async registers the stamp on a rotated
    compositor that can queue (has `wait`), and refuses on one that cannot.
    Driven on a stand-in with the verb's own inputs -- the class's
    constructor wants MicroPython's framebuf."""
    import importlib.util as ilu
    import types

    class Comp:
        rotated = True
        _async = True
        _stamp_pending = None
        full_px = 1280 * 800 * 6 // 10

    class Layer:
        w, h = 512, 480
        _buf = WIN

    spec = ilu.spec_from_file_location("p4_canvas_under_test", DEVICE / "p4_canvas.py")
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    verb = mod.P4SystemCanvas.blit_strip_async
    buf = bytearray(16)
    comp = Comp()
    cv = types.SimpleNamespace(_ppa=object(), _comp=comp, w=1280, h=800,
                               _buf=buf, flush_batch=lambda: None)
    assert verb(cv, Layer(), 300, 200) is True
    assert comp._stamp_pending == (buf, 1280, 800, 300, 200, WIN, 512, 480)
    comp2 = Comp()
    comp2._async = False
    cv2 = types.SimpleNamespace(_ppa=object(), _comp=comp2, w=1280, h=800,
                                _buf=buf, flush_batch=lambda: None)
    assert verb(cv2, Layer(), 300, 200) is False
    assert comp2._stamp_pending is None
    cv3 = types.SimpleNamespace(_ppa=object(), _comp=Comp(), w=1280, h=800,
                                _buf=buf, flush_batch=lambda: None)
    assert verb(cv3, Layer(), 900, 200) is False, "a stamp off the edge stays on the CPU"

    class Scrim(Layer):
        w, h = 1280, 760

    cv5 = types.SimpleNamespace(_ppa=object(), _comp=Comp(), w=1280, h=800,
                                _buf=buf, flush_batch=lambda: None)
    assert verb(cv5, Scrim(), 0, 40) is False, "a stamp the frame rotates whole: the CPU's"
    assert cv5._comp._stamp_pending is None
    flat = Comp()
    flat.rotated = False
    cv4 = types.SimpleNamespace(_ppa=object(), _comp=flat, w=1280, h=800,
                                _buf=buf, flush_batch=lambda: None)
    assert verb(cv4, Layer(), 900, -30) is True, "the Waveshare stamps the block on the glass"
    assert flat._stamp_pending == (buf, 1280, 800, 900, -30, WIN, 512, 480,
                                   0, 30, 380, 450)
    assert verb(cv4, Layer(), 1280, 0) is False, "nothing of it on the glass"


@pytest.mark.parametrize("rotated, freed", [(False, 1), (True, 0)])
def test_a_runs_end_gives_the_copy_engine_back_where_the_desk_does_not_copy(rotated, freed):
    """`moy_ppa.copy_release`: only a game's frames use the engine on a flat
    P4; on a rotated one every desk frame's bands do."""
    spec = importlib.util.spec_from_file_location("p4_canvas_under_test",
                                                  DEVICE / "p4_canvas.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls = []
    ppa = types.SimpleNamespace(copy_release=lambda: calls.append(1))
    cv = types.SimpleNamespace(_ppa=ppa, _comp=types.SimpleNamespace(rotated=rotated),
                               _view_crop=None, _snap_scratch=None, _view_scratch=None)
    mod.P4SystemCanvas.release_fold(cv)
    assert calls == [1] * freed


def test_only_the_cpu_painted_destination_gets_the_cache_writeback():
    """`wb` is the op's destination cache writeback, and it costs a walk of
    the rows per submit. Only the PAINT buffer is CPU-painted (the drag stamp
    lands beside this frame's chrome); the scan buffers and the game-copy
    scratch are written by the PPA alone, so they skip it."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        paints = {id(comp.framebuffer()), id(comp._paints[1])}
        scan = {id(dsi.fb(0)), id(dsi.fb(1))}
        step(comp)                                  # full rotate -> scan buffer
        assert ppa.wbs and all(wb is False for (_d, wb) in ppa.wbs)

        # A quiet game frame: scratch copy + scale-rotate, and a stale copy
        # between the scan buffers. None of them is CPU-painted.
        game(comp)
        comp.note_damage(10, 10, 40, 40)
        step(comp)
        game(comp)
        step(comp)
        for (dst, wb) in ppa.wbs:
            assert id(dst) not in paints
            assert wb is False, "no CPU writes these -- do not walk their cache"
        assert any(id(d) in scan for (d, _wb) in ppa.wbs)

        # The deferred window stamp, into the paint buffer beside the chrome.
        n = len(ppa.wbs)
        comp._stamp_pending = (comp.framebuffer(), comp._w, comp._h,
                               20, 30, bytearray(4), 8, 8)
        step(comp)
        stamped = ppa.wbs[n]
        assert id(stamped[0]) in paints and stamped[1] is True
        assert all(wb is False for (d, wb) in ppa.wbs[n + 1:]
                   if id(d) not in paints)


def test_a_refused_queued_submit_fences_and_retries_blocking():
    """The driver fails a submit outright on a full queue; the compositor
    fences and resubmits blocking, and counts it."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        comp.note_damage(0, 0, 1, 1)
        step(comp)
        real = ppa.rotate
        calls = []

        def refusing(*a):
            nb = a[-2]                      # ... rotate(..., angle, nb, wb)
            calls.append(nb)
            if nb is True and len(calls) == 1:
                raise OSError("ppa rotate failed: 1")
            return real(*a)

        ppa.rotate = refusing
        try:
            comp.note_damage(50, 50, 100, 100)
            comp.flush()
        finally:
            ppa.rotate = real
        assert calls[:2] == [True, False], "queued, refused, then blocking"
        assert ppa.syncs == 1
        assert comp.async_stats()[5] == 1


def test_a_clear_is_never_a_quiet_frame():
    """The quiet-frame snapshot (sync_back -> _gates_unchanged) must see a
    cls: it is the one whole-surface write the native gates cannot count --
    moy_ppa.fill on the PPA, a direct moy_gfx.fill on the CPU -- and the
    PLAY world's letterbox is one. Invisible, the bezel frame read as quiet,
    only the game rect reached the scan buffers, and the two of them kept
    different Library pixels in the bezel: the flicker behind a fullscreen
    game (owner, Guition P4, 2026-09-09)."""
    import importlib.util as ilu
    from array import array
    from runtime import host_canvas
    from device.device_canvas import _ST_LEN, _ST_N_FILL, _ST_N_TEXT
    host_canvas.install()
    spec = ilu.spec_from_file_location("p4_canvas_under_test", DEVICE / "p4_canvas.py")
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    comp = host_canvas.HostCompositor(320, 200)
    comp.rotated = True
    cv = mod.P4SystemCanvas(comp, font_scale=1)
    assert cv._ppa is None, "the host has no PPA: cls takes the CPU fill"
    # A fresh state array, so the snapshot's counters start at zero (the
    # canvas row's own counters carry every op the canvas drew so far).
    cv._gate_state = array("i", bytearray(4 * _ST_LEN))
    assert not cv._gates_unchanged(), "no frame yet: never quiet"
    cv.sync_back()
    assert cv._gates_unchanged()
    cv.cls(0)
    assert not cv._gates_unchanged(), "a clear is a paint-buffer write"
    cv.sync_back()
    assert cv._gates_unchanged()
    cv._gate_state[_ST_N_FILL] += 1                  # a gated rect
    assert not cv._gates_unchanged()
    cv.sync_back()
    cv._gate_state[_ST_N_TEXT] += 1                  # a gated print
    assert not cv._gates_unchanged()
    cv.sync_back()
    lay = cv.new_layer(64, 32)
    lay.cls(3)                                       # a LAYER's clear is its own
    assert cv._gates_unchanged()


def test_a_layer_gives_its_off_heap_buffer_back_on_release():
    """A layer's pixel buffer lives outside the gc heap on a board, so nothing
    collects it: release() is the owner's word. It is a BUF row of the glass,
    and the row decides what release means -- a layer lent to a program goes
    back to the pool, anything else is freed, and the view is let go either
    way. Before this the windowed WM leaked ~3.6MB of PSRAM per Library ->
    CHANGE -> home round on the Guition P4."""
    from device import device_canvas as dc
    g = dc._glass_mod

    comp = dc._LayerComp(64, 32, None)
    b = comp._b
    assert b.live and b.origin in (g.ORIGIN_ALLOC, g.ORIGIN_POOL)
    comp.release()
    assert not b.live and comp._buf is None
    comp.release()                                # idempotent

    lent = dc._LayerComp(64, 32, None, dc._owner_h("p4_release"))
    pooled = len(g.rows(-1))
    lent.release()
    assert len(g.rows(-1)) == pooled + 1, "a lent layer waits in the pool"
    dc._owner_done("p4_release")

    # The canvas-level verb reaches the comp; a root (host compositor) ignores it.
    from runtime import host_canvas
    host_canvas.install()
    root = host_canvas.make_canvas(64, 32)
    root.release()                                # no release on HostCompositor
    lay = root.new_layer(64, 32)
    b = lay._comp._b
    lay.release()
    assert lay._comp._buf is None and not b.live


def test_the_view_crop_a_new_view_replaces_is_given_back(monkeypatch):
    """The P4's cart-view crop is an off-heap layer, so the canvas that
    replaces it for a new view gives it back, once no PPA op of the last frame
    still reads it. Dropped instead, every change of view lost the old crop
    for good -- the S3 fold's scratch leak (#224) in the P4's own spelling."""
    import importlib.util as ilu
    from runtime import host_canvas
    log = []

    class FakePPA:
        def sync(self):
            log.append(("sync",))

    host_canvas.install()
    spec = ilu.spec_from_file_location("p4_canvas_under_test", DEVICE / "p4_canvas.py")
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cv = mod.P4SystemCanvas(host_canvas.HostCompositor(320, 200), font_scale=1)
    cv._ppa = FakePPA()
    cv._blit_game_full = lambda *a, **k: None   # the crop's lifecycle only
    gc = cv.new_layer(128, 128)
    cv.blit_game(gc, 0, 0, 1, src=(0, 4, 128, 120))
    assert cv._view_crop._comp._b.nbytes == 128 * 120 * 2
    for crop in ((16, 14, 96, 100), (0, 4, 128, 120)) * 5:
        old = cv._view_crop._comp._b
        log.clear()
        cv.blit_game(gc, 0, 0, 1, src=crop)
        assert log == [("sync",)], "the fence comes before the give-back"
        assert not old.live
        assert cv._view_crop._comp._b.nbytes == crop[2] * crop[3] * 2
    kept = cv._view_crop._comp._b
    log.clear()
    cv.blit_game(gc, 0, 0, 1, src=(0, 4, 128, 120))   # same view: reused
    assert log == [] and cv._view_crop._comp._b is kept and kept.live


def test_a_big_block_rotates_through_the_bounce_and_counts_its_bands():
    """A paint-buffer block of BOUNCE_MIN_PX or more goes through
    moy_ppa.rotate_bounce, whose transaction count is what the present must
    fence by; the bar strip stays a plain rotate. A bounce that has no bands
    (0) is never asked again."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        comp.BOUNCE_MIN_PX = 64 * 1024      # the mechanism, on a block this size
        comp.set_strips([BAR])
        ppa.bands = 5
        step(comp)                                  # full rotate: 5 bands
        assert comp._keep == 5 and comp._bounced == 5
        comp.note_damage(0, 0, 1, 1)
        step(comp)                                  # the sibling's full
        assert comp._bounced == 10
        n = len(ppa.rotates)
        comp.note_damage(10, 20, 400, 300)          # 120K px: bounced
        comp.strip_moved(*BAR)
        step(comp)                                  # a damage frame
        new = ppa.rotates[n:]
        big = [r for r in new if r[6] * r[7] >= comp.BOUNCE_MIN_PX]
        assert big, "the damage rect went through the bounce"
        strip = [r for r in new if r[4:8] == BAR]
        assert strip, "the strip is a plain rotate"
        assert comp.async_stats()[6] == 15
        # five bands plus the strip: the 1px stale rect was grown over, not copied
        assert comp._keep == 5 + 1
        ppa.bands = 0                                # the queue is full this once
        n = len(ppa.rotates)
        comp.note_damage(10, 20, 400, 300)
        step(comp)
        assert comp._bounce is not None and comp.async_stats()[5] == 1
        assert len(ppa.rotates) > n, "rotated the plain way this frame"
        ppa.bands = -1                               # never for this picture
        comp.note_damage(10, 20, 400, 300)
        step(comp)
        assert comp._bounce is None
        comp.note_damage(10, 20, 400, 300)
        step(comp)
        assert comp.async_stats()[6] == 15, "no bounce after a refusal"


# -- one field set, two compositors --------------------------------------------
#
# `runtime/system/perf_line.py` labels the ppa= slots ONCE for every board and
# `tools/p4_perf.py` parses every board with one table, so the two compositors
# must answer the same question in each slot. The
# rotated one used to answer with its rotate meters -- rect frames under
# `deferred`, copies under `obsolete`, full frames under `fences` -- so the
# Guition P4 printed one counter under two labels and its rect-frame count
# arrived at the ledger as a deferral count. These drive both bodies through
# the same event and read the slot by NAME.


def _slot(comp, name):
    from runtime.glass_binding import OVERLAP_FIELDS
    return comp.overlap_stats()[OVERLAP_FIELDS.index(name)]


def test_both_compositors_report_the_same_overlap_field_set():
    from runtime.glass_binding import OVERLAP_FIELDS
    assert OVERLAP_FIELDS == ("deferred", "obsolete", "fences", "fence_us",
                              "game_n", "game_us", "timeouts")
    _dsi, _ppa, ctx = build()
    with ctx as mod:
        assert len(mod.P4Compositor().overlap_stats()) == len(OVERLAP_FIELDS)
    with rotated() as (rmod, comp, _dsi2, _ppa2, _lit):
        assert rmod.OVERLAP_FIELDS == OVERLAP_FIELDS
        assert len(comp.overlap_stats()) == len(OVERLAP_FIELDS)


def test_a_deferred_show_counts_under_deferred_on_both():
    """Slot 0 on both: a frame whose scan-out switch was held a loop."""
    _dsi, _ppa, ctx = build()
    with ctx as mod:
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        assert _slot(comp, "deferred") == 1
    with rotated() as (_rmod, rcomp, _dsi2, _ppa2, _lit):
        rcomp.flush()
        assert _slot(rcomp, "deferred") == 1


def test_the_flush_fence_counts_under_fences_on_both(stepped):
    """Slots 2/3 on both: the blocking fence in flush() that frees the buffer
    the next frame paints, and what it cost."""
    _dsi, ppa, ctx = build()
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        for _ in range(3):                 # three deferrals, no present between
            comp._composite_pending = True
            comp.flush()
        assert (_slot(comp, "fences"), ppa.syncs) == (1, 1)
        assert _slot(comp, "fence_us") > 0
    with rotated() as (rmod, rcomp, _dsi2, rppa, _lit):
        stepped(rmod)
        rcomp.flush()
        rcomp.flush()                      # the first frame's ops outlived a loop
        assert (_slot(rcomp, "fences"), rppa.syncs) == (1, 1)
        assert _slot(rcomp, "fence_us") > 0


def test_the_present_fence_counts_under_game_on_both(stepped):
    """Slots 4/5 on both: the fence inside FrameLoop's UNTIMED present() hook
    -- the one that must land before the cart's tick overwrites the source.
    Nowhere else in the line is it visible."""
    _dsi, _ppa, ctx = build()
    with ctx as mod:
        stepped(mod)
        comp = mod.P4Compositor()
        comp._composite_pending = True
        comp.flush()
        comp.present_pending()
        assert _slot(comp, "game_n") == 1 and _slot(comp, "game_us") > 0
    with rotated() as (rmod, rcomp, _dsi2, _ppa2, _lit):
        stepped(rmod)
        rcomp.flush()
        rcomp.present_pending()
        assert _slot(rcomp, "game_n") == 1 and _slot(rcomp, "game_us") > 0


def test_timeouts_is_the_ppa_counter_on_both():
    """Slot 6 on both: the only sign of a wedged fence, since a fence cannot
    raise where it runs."""
    _dsi, ppa, ctx = build()
    with ctx as mod:
        ppa.timeouts = 4
        assert _slot(mod.P4Compositor(), "timeouts") == 4
    with rotated() as (_rmod, rcomp, _dsi2, rppa, _lit):
        rppa.timeouts = 4
        assert _slot(rcomp, "timeouts") == 4


class RefreshingDsi(PortraitDsi):
    """A portrait panel whose refresh count the test advances by hand: a show
    takes effect only at the next refresh, which is the fact the third scan
    buffer exists for."""

    def __init__(self, n=3):
        PortraitDsi.__init__(self, n)
        self.refresh = 0

    def refreshes(self):
        return self.refresh


@contextlib.contextmanager
def refreshing_rotated(angle=90):
    dsi, ppa = RefreshingDsi(3), RotatingPpa()
    keys = ("moy_dsi", "moy_ppa", "moy_gfx", "moy_alloc")
    saved = {k: sys.modules.get(k) for k in keys}
    sys.modules["moy_dsi"] = dsi
    sys.modules["moy_ppa"] = ppa
    sys.modules["moy_gfx"] = FakeGfx()
    sys.modules.pop("moy_alloc", None)
    mod = ROTATED
    try:
        comp = mod.RotatedCompositor(dsi, ppa, angle=angle)
        yield mod, comp, dsi, ppa
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_a_buffer_still_on_glass_is_never_the_rotate_target():
    """The DPI driver moves the scan-out at the refresh AFTER a show. Until
    that refresh the buffer the show left is still being read by the panel,
    and the ping-pong used to rotate the next frame straight into it -- the
    frame landed on glass mid-scan. With the panel's refresh count the
    compositor knows which buffer is free: the partner once a refresh has
    passed, the third buffer while the partner is still on glass."""
    with refreshing_rotated() as (mod, comp, dsi, ppa):
        dsi.refresh = 1                       # the init show(0) has taken effect
        step(comp)                            # frame A: into the partner
        assert ppa.rotates[-1][0] is dsi.fb(1) and dsi.shown == [0, 1]
        # No refresh since show(1): fb0 is what the panel scans, fb1 is the
        # show waiting for the next refresh -- neither may be written.
        step(comp)                            # frame B
        assert ppa.rotates[-1][0] is dsi.fb(2), "the third buffer, not the one on glass"
        assert dsi.shown == [0, 1, 2] and comp._vsync_waits == 0
        # A refresh passed: show(2) took effect (it superseded show(1), which
        # never reached glass), so fb1 is free again and the ping-pong resumes.
        dsi.refresh = 2
        step(comp)                            # frame C
        assert ppa.rotates[-1][0] is dsi.fb(1) and dsi.shown == [0, 1, 2, 1]
        assert comp._on_glass() == 2
        # Every frame here was a full rotate, and a full frame is a debt the
        # other TWO buffers owe (None: current again only by a full rotate).
        assert comp._stale[0] is None and comp._stale[2] is None


def test_the_rotated_path_reports_obsolete_absent_never_zero():
    """Slot 1 is the one mechanism the rotated path does not have: a deferred
    frame there is fenced and shown LATE, never dropped. None says so; a 0
    would read as a drop counter that is working and quiet."""
    with rotated() as (_rmod, comp, dsi, _ppa, _lit):
        comp.flush()
        comp.flush()
        assert _slot(comp, "obsolete") is None
        assert dsi.shown == [0, 1], "the deferred frame was shown, not dropped"
        assert comp.rotate_stats()[0] == 2, "the rotate meters have their own tuple"


# -- the bounce pipeline's own meters ------------------------------------------


PPA_C = ROOT / "native" / "p4" / "moy_ppa" / "modmoy_ppa.c"

PPA_BOUNCE_FIELDS = ("s_rb_pending", "s_rb_fallbacks", "s_rb_t_fence",
                     "s_rb_t_flag", "s_rb_t_dma", "s_rb_t_submit",
                     "s_rb_stalls", "s_rb_cb_flagged",
                     "s_rb_busy[0]", "s_rb_busy[1]")


def _ppa_verb_body(name):
    src = PPA_C.read_text(encoding="utf-8")
    head = src.index("static mp_obj_t moy_ppa_%s(" % name)
    return src[head:src.index("\n}\n", head)]


def test_the_bounce_meters_report_the_stall_count_that_retires_them():
    """`rotate_bounce` answers -1 for TWO different things: a picture that can
    never bounce, and a pipeline that stalled past RB_MAX_STALLS and retired
    itself for the session. The second is the whole lever going away, and the
    counter that decides it has to be readable or the two are the same
    answer."""
    src = PPA_C.read_text(encoding="utf-8")
    assert "s_rb_stalls > RB_MAX_STALLS" in src, (
        "the retirement gate moved -- this pin names the variable it reads")
    body = _ppa_verb_body("rotate_bounce_stats")
    for field in PPA_BOUNCE_FIELDS:
        assert field in body, "rotate_bounce_stats no longer reports %s" % field
    assert "mp_obj_new_tuple(%d," % len(PPA_BOUNCE_FIELDS) in body


def test_the_ppa_bounce_meters_do_not_collide_with_the_compositor_verb():
    """`bounce_stats` is `BandedCompositor.bounce_stats()` -- the moy_flush
    PUMP 9-tuple, which is what every Python caller and every doc in the tree
    means by the name. A second, different 9-tuple under the same name on a
    native module is a meter nobody can ask for by name and be sure what they
    got."""
    src = PPA_C.read_text(encoding="utf-8")
    assert "MP_QSTR_rotate_bounce_stats" in src
    assert "MP_QSTR_bounce_stats" not in src


# -- a compiled cart's frame (p4_canvas.present_frame) -------------------------
#
# A compiled cart's blit565 frame reaches the glass from the cart's memory:
# the PPA scales it from there (the Waveshare, whose deferred composite is a
# "game" show fenced before the cart's next hook) or from the GDMA snapshot
# (the rotated compositor, whose quiet-frame ops outlive that fence), and the
# snapshot is the copy a frame the cart did not replace is shown again from.
# The canvas is driven on an instance built without its constructor, which
# wants MicroPython's framebuf.


class FramePpa:
    """`moy_ppa`'s frame surface, recording every call in order."""

    def __init__(self):
        self.calls = []
        self.off = 24

    def wait(self, keep):
        self.calls.append(("wait", keep))
        return True

    def snap(self, scratch, frame):
        self.calls.append(("snap", scratch, frame))
        return self.off

    def snap_wait(self):
        self.calls.append(("snap_wait",))

    def sync(self):
        self.calls.append(("sync",))

    def blit_async(self, *a):
        self.calls.append(("blit_async",) + a)

    def blit_scale(self, *a):
        self.calls.append(("blit_scale",) + a)

    def blit_crisp(self, *a):
        self.calls.append(("blit_crisp",) + a)
        return True


class CopyGfx:
    def __init__(self):
        self.copies = []

    def blit565(self, *a):
        self.copies.append(a)


class FrameStub:
    """device/moycore_glue.CartFrame's surface, recording."""

    MAX_PATCHES = 4

    def __init__(self, room=True):
        from array import array
        self.rects = array("h", bytes(2 * 4 * 4))
        self.nrects = 0
        self.room = room
        self.presented_with = None
        self.scr = None

    def patch(self, x, y, w, h):
        r = self.rects
        n = self.nrects
        r[4 * n:4 * n + 4] = __import__("array").array("h", [x, y, w, h])
        self.nrects = n + 1

    def scratch(self, n):
        if not self.room:
            return None
        if self.scr is None or len(self.scr) < n:
            self.scr = bytearray(n)
        return self.scr

    def kept_view(self, s, off, n):
        return ("kept", off, n)

    def presented(self, kept, off):
        self.presented_with = (kept, off)
        self.nrects = 0


def _p4_canvas_class():
    spec = importlib.util.spec_from_file_location(
        "p4_canvas_frame_under_test", DEVICE / "p4_canvas.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.P4SystemCanvas


def _frame_canvas(comp, ppa, w=1024, h=600):
    P = _p4_canvas_class()
    cv = P.__new__(P)
    cv._ppa = ppa
    cv._comp = comp
    cv._gfx = CopyGfx()
    cv._buf = bytearray(8)
    cv.w = w
    cv.h = h
    cv._snap_live = False
    cv._pic = None
    cv._pic_for = None
    cv._fr = None
    cv._fr_patches = [0] * 24
    cv._paint_frame_fn = cv._paint_frame
    cv._gate_state = None
    return P, cv


FGC = types.SimpleNamespace(w=320, h=240, _buf=bytearray(2 * 320 * 240))


def test_the_waveshare_scales_a_565_frame_from_the_carts_memory():
    comp = types.SimpleNamespace(rotated=False, _composite_pending=False)
    ppa = FramePpa()
    P, cv = _frame_canvas(comp, ppa)
    cf = FrameStub()
    view = memoryview(bytearray(2 * 320 * 240))
    assert cv.present_frame(cf, view, FGC, 192, 60, 2, None, True) is True
    scr = cf.scr
    assert ppa.calls == [
        ("wait", 0),                       # nothing reads the last copy
        ("blit_async", cv._buf, 1024, 600, 192, 60, view, 320, 240, 2,
         0, 0, 320, 240),                  # straight from the cart's memory
        ("snap", scr, view),               # the GDMA copy, behind the scale's kick
    ]
    assert comp._composite_pending is True, "a game show: fenced before the tick"
    assert cf.presented_with == (scr, 24)
    assert cv._snap_live is True, "sync_back fences the snapshot"
    # The scratch holds the snapshot's span and, past it, the patch picture.
    assert len(scr) >= 2 * 320 * 240 + 128 + 2 * 320 * P.PATCH_ROWS


def test_a_full_paint_lands_the_frame_and_the_chip_now():
    comp = types.SimpleNamespace(rotated=False, _composite_pending=False)
    ppa = FramePpa()
    P, cv = _frame_canvas(comp, ppa)
    cf = FrameStub()
    cf.patch(289, 229, 28, 10)                   # the FPS chip
    view = memoryview(bytearray(2 * 320 * 240))
    assert cv.present_frame(cf, view, FGC, 100, 40, 2, (8, 4, 304, 232),
                            False) is True
    blits = [c for c in ppa.calls if c[0].startswith("blit")]
    assert blits[0] == ("blit_scale", cv._buf, 1024, 600, 100, 40, view, 320,
                        240, 2, 8, 4, 304, 232)
    # The chip from the game canvas, clipped to the view, over the frame.
    assert blits[1] == ("blit_scale", cv._buf, 1024, 600,
                        100 + (289 - 8) * 2, 40 + (229 - 4) * 2, FGC._buf, 320,
                        240, 2, 289, 229, 23, 7)
    assert comp._composite_pending is False
    assert cv._gfx.copies == [], "the Waveshare reads the chip where it is"


def test_crisp_pixels_leave_a_direct_colour_frame_bilinear():
    comp = types.SimpleNamespace(rotated=False, _composite_pending=False)
    ppa = FramePpa()
    P, cv = _frame_canvas(comp, ppa)
    from runtime import glass_binding
    glass_binding.game_crisp(True)               # CRISP PIXELS on
    try:
        view = memoryview(bytearray(2 * 320 * 240))
        assert cv.present_frame(FrameStub(), view, FGC, 192, 60, 2) is True
    finally:
        glass_binding.game_crisp(False)
    assert [c[0] for c in ppa.calls] == ["wait", "blit_scale", "snap"]


def test_the_p4_declines_what_it_cannot_show_and_touches_nothing():
    comp = types.SimpleNamespace(rotated=False, _composite_pending=False)
    for view, ox, cf in (
            (memoryview(bytearray(320 * 240)), 192, FrameStub()),    # palette
            (memoryview(bytearray(2 * 320 * 240)), 900, FrameStub()),  # off glass
            (memoryview(bytearray(2 * 320 * 240)), 192, FrameStub(room=False))):
        ppa = FramePpa()
        P, cv = _frame_canvas(comp, ppa)
        assert cv.present_frame(cf, view, FGC, ox, 60, 2) is False
        assert ppa.calls == [] and cf.presented_with is None
        assert cv._snap_live is False


def test_the_p4_shows_direct_colour_frames_and_leaves_palette_ones_to_the_blit():
    P = _p4_canvas_class()
    cv = P.__new__(P)
    cv._ppa = FramePpa()
    assert P.presents_frames.fget(cv) is True
    assert cv.presents_palette_frames is False
    cv._ppa = None
    assert P.presents_frames.fget(cv) is False
    cv._ppa = types.SimpleNamespace(blit_scale=None)   # a moy_ppa with no snapshot
    assert P.presents_frames.fget(cv) is False


def test_the_rotated_compositor_scales_the_snapshot_and_its_patches_direct():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)                                   # the full frame first
        fp = FramePpa()
        P, cv = _frame_canvas(comp, fp, 1280, 800)
        cv._buf = comp.framebuffer()
        cv._gates_unchanged = lambda: True
        cf = FrameStub()
        view = memoryview(bytearray(2 * 320 * 240))
        assert cv.present_frame(cf, view, FGC, 160, 50, 2, None, True) is True
        step(comp)                       # the first game frame is full, once
        cf.patch(289, 229, 28, 10)
        assert cv.present_frame(cf, view, FGC, 160, 50, 2, None, True) is True
        # The chip is copied out of the canvas into the patch picture: no op
        # reads the game canvas once the cart's next hook can write it.
        assert cv._gfx.copies == [(cv._pic, 320, P.PATCH_ROWS, 0, -229, FGC._buf,
                                   320, 240, -1, 289, 0, 317, 10)]
        n = len(ppa.rotates)
        comp.flush()
        assert ppa.snap_waits == 1, "the snapshot lands before the PPA reads it"
        assert len(ppa.rotates) == n, "no copy of its own: the snapshot is one"
        frame_op, chip_op = ppa.direct[-2:]
        assert frame_op[3] == ("kept", 24, 2 * 320 * 240)
        assert frame_op[8:] == (0, 0, 320, 240)
        assert chip_op[3] is cv._pic and chip_op[8:] == (289, 0, 28, 10)
        assert ppa.nbs[-2:] == [True, True]
        comp.present_pending()
        assert ppa.waits[-1] == 2, "both read only copies: they may fly on"


def test_the_rotated_paint_route_composites_the_snapshot_blocking():
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        fp = FramePpa()
        P, cv = _frame_canvas(comp, fp, 1280, 800)
        cv._buf = comp.framebuffer()
        cv._gates_unchanged = lambda: False           # something else drew
        view = memoryview(bytearray(2 * 320 * 240))
        assert cv.present_frame(FrameStub(), view, FGC, 160, 50, 2, None,
                                True) is True
        comp.flush()
        assert fp.calls[-2:] == [
            ("snap_wait",),
            ("blit_scale", cv._buf, 1280, 800, 160, 50, ("kept", 24, 2 * 320 * 240),
             320, 240, 2, 0, 0, 320, 240)]


@pytest.mark.parametrize("told", ["console", "window"])
def test_what_the_console_paints_over_a_rotated_frame_shows_over_it(told):
    """A frame the console paints over -- the pause card and its wash over a
    native game -- lands in the paint buffer at its composite, under what
    follows, and the flush composites nothing over that: the windowed WM
    passes defer=False, the console's own overlays say so afterwards
    (`disarm_scale_fold`). The canvas's half is tests/test_rotated_canvas.py."""
    with rotated() as (mod, comp, dsi, ppa, lit):
        step(comp)
        fp = FramePpa()
        P, cv = _frame_canvas(comp, fp, 1280, 800)
        cv._buf = comp.framebuffer()
        cv._gates_unchanged = lambda: False           # the card drew
        cf = FrameStub()
        view = memoryview(bytearray(2 * 320 * 240))
        if told == "window":
            assert cv.present_frame(cf, view, FGC, 160, 50, 2, None, False) is True
        else:
            assert cv.present_frame(cf, view, FGC, 160, 50, 2) is True
            assert not any(c[0].startswith("blit") for c in fp.calls), "the flush's to place"
            comp.disarm_scale_fold()
        assert fp.calls[-2:] == [
            ("snap_wait",),
            ("blit_scale", cv._buf, 1280, 800, 160, 50, ("kept", 24, 2 * 320 * 240),
             320, 240, 2, 0, 0, 320, 240)], "the game is not under the card yet"
        assert cf.presented_with is not None
        n, direct = len(fp.calls), len(ppa.direct)
        comp.flush()                                  # the card is painted by now
        assert len(fp.calls) == n, "the game was composited over the card"
        assert len(ppa.direct) == direct, "the game alone was sent to the glass"


def test_the_frame_snapshot_fences_before_it_reuses_the_scratch():
    """moy_ppa.snap (and the kernel front's moy_ppa_k_snap, one body): the
    last copy has landed before the scratch is written or found to already
    hold the frame, and an engine refusal is a memcpy."""
    src = PPA_C.read_text(encoding="utf-8")
    body = src[src.index("static long snap_do("):src.index("static mp_obj_t moy_ppa_snap(")]
    assert "snap_do(" in _ppa_verb_body("snap")
    assert body.index("snap_wait_inner();") < body.index("dst + off")
    assert "memcpy(dst + off" in body
    assert "& ~MOY_CACHE_MASK" in body, "the line-aligned span the GDMA takes"


def test_a_frames_view_and_patches_are_source_blocks_on_both_scalers():
    src = PPA_C.read_text(encoding="utf-8")
    assert "srm_block(n_args, args, 9," in src          # blit_scale / blit_async
    assert "srm_block(n_args, args, 12," in src         # rotate_scale
    assert "sw, sh, blk, (float)s16 / 16.0f" in _ppa_verb_body("rotate_scale")
    at = src.index("static esp_err_t rs_do(")            # rotate_scale's transaction
    for body in (src[at:src.index("\n}\n", at)],
                 src[src.index("static mp_obj_t srm_blit("):]):
        assert ".block_offset_x = (uint32_t)blk[0]" in body


def test_the_rotated_compositor_hands_the_screenshot_its_scan_buffer():
    """tools/board.py's shot reads `_fbs[_front]` at the panel's portrait
    geometry (`_pw`×`_ph`) and turns it back by `angle`: those are the face's."""
    with rotated() as (_mod, comp, dsi, _ppa, _lit):
        step(comp)
        assert len(comp._fbs) == 3 and 0 <= comp._front < 3
        assert (comp._pw, comp._ph) == (dsi.WIDTH, dsi.HEIGHT)
        assert (comp._w, comp._h) == (comp._ph, comp._pw) == comp.size()


def test_the_rotated_copy_last_copies_the_other_paint_buffer():
    """The rotated compositor's copy_last: the landscape paint buffer the
    last frame drew into, into the one this frame paints; a deferred stamp
    that frame queued into it has landed first."""
    with rotated() as (_mod, comp, _dsi, ppa, _lit):
        assert not comp.copy_last(0, 0, 1280, 800)
        fb = comp.framebuffer()
        fb[:] = bytes(range(256)) * (len(fb) // 256)
        step(comp)
        assert comp.framebuffer() is not fb
        assert comp.copy_last(10, 20, 30, 40)
        now = comp.framebuffer()
        row = 1280 * 2
        for y in (20, 59):
            assert now[y * row + 20:y * row + 80] == fb[y * row + 20:y * row + 80]
        assert now[19 * row + 20:19 * row + 80] == bytes(60)
        comp._stamp_pending = (bytearray(128), 32, 2, 0, 0, bytearray(128), 32, 2)
        comp.flush()                     # the stamp into `now`, deferred
        syncs = ppa.syncs
        assert comp.copy_last(0, 0, 1280, 1)
        assert ppa.syncs == syncs + 1


def _p4_boards():
    """The boards whose sdkconfig.board names an L2 cache."""
    return [cfg.parent.parent.parent.name
            for cfg in sorted(ROOT.glob("firmware/*/boards/*/sdkconfig.board"))
            if "CONFIG_CACHE_L2_" in cfg.read_text()]


def test_every_p4_board_keeps_the_radio_link_s_stacks_in_psram():
    """ESP-Hosted's six stacks are 28 KB of internal SRAM on a board that
    leaves them where they start."""
    boards = _p4_boards()
    assert len(boards) == 3
    for name in boards:
        cfg, = ROOT.glob("firmware/%s/boards/*/sdkconfig.board" % name)
        assert "\nCONFIG_ESP_HOSTED_DFLT_TASK_FROM_SPIRAM=y\n" in cfg.read_text(), name


def test_every_buffer_is_aligned_to_the_line_a_start_has_and_not_the_linked_one():
    """The image is linked for 512 KB of cache and its 128-byte line, and a
    start sets 64 (moy_l2.c). A PPA verb that asked for 128 refused every
    buffer the heap put between two of them, and the CPU did its work."""
    P = _p4_canvas_class()
    line = int(re.search(r"#define MOY_L2_LINE (\d+)",
                         (ROOT / "native/moy_kernel/moy_l2.h").read_text()).group(1))
    start = (ROOT / "native/moy_kernel/moy_l2.c").read_text()
    assert "(CACHE_SIZE_256K, 8, CACHE_LINE_SIZE_%dB)" % line in start and P.CACHE_LINE == line
    header = (ROOT / "native/p4/moy_ppa/moy_ppa.h").read_text()
    assert ("#define MOY_CACHE_LINE (moy_l2_is_game() ? MOY_L2_GAME_LINE : MOY_L2_LINE)"
            in header)
    for src in sorted((ROOT / "native").rglob("*.[ch]")):
        assert "CONFIG_CACHE_L2_CACHE_LINE_SIZE" not in src.read_text(errors="replace"), src
    mod = (ROOT / "native/p4/moy_ppa/modmoy_ppa.c").read_text()
    assert ("{ MP_ROM_QSTR(MP_QSTR_CACHE_LINE), MP_ROM_INT(MOY_L2_LINE) }"
            in mod)


def test_enable_ppa_takes_the_line_from_moy_ppa(monkeypatch):
    P = _p4_canvas_class()
    fake = types.SimpleNamespace(CACHE_LINE=128, init=lambda: False)
    monkeypatch.setitem(sys.modules, "moy_ppa", fake)
    assert P.enable_ppa() is False
    assert P.CACHE_LINE == 128, "a dead engine still names the line snap uses"


@pytest.mark.parametrize("line", [64, 128])
def test_the_frame_scratch_holds_every_span_snap_takes(line):
    P, cv = _frame_canvas(types.SimpleNamespace(rotated=False), FramePpa())
    cv.CACHE_LINE = line
    for n in (2 * 320 * 240, 2 * 128 * 128 + 2, 2 * 7 * 3):
        room = cv._snap_room(n)
        assert room % line == 0
        for off in range(line):
            assert (off + n + line - 1) & -line <= room
        cf = FrameStub()
        cv.frame_scratch(cf, n // 2, 1)
        assert len(cf.scr) == room + 2 * (n // 2) * P.PATCH_ROWS
