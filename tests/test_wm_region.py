"""The desk's window region (#96): one run of pixel memory every window buffer
is carved from (native/moy_glass/moy_buf.h, `WindowedWM._carve`), lent to a
program running full screen (`WindowedWM.lend_region`).

The host stands in for the Waveshare P4: its 1024x600 desk and its region,
three desks of RGB565 (MOY_GLASS_REGION_BYTES).
"""

import gc

import pytest

from runtime import glass_binding as g, host_app, host_canvas
from tests.ws_helpers import build_desktop_ws, select_on_home

host_canvas.install()
import device_canvas as dc                                      # noqa: E402

REGION = 3712 * 1024


def _region_rows():
    out = []
    for ref in list(g._HELD.values()):
        b = ref()
        if b is not None and b.live and b.origin == g.ORIGIN_REGION:
            out.append(b)
    return out


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for b in _region_rows():            # what an earlier console left carved
        b.release()
    g.region(0)
    monkeypatch.setattr(dc.DeviceCanvas, "REGION_BYTES", REGION)
    ws = build_desktop_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    yield ws, drv
    ws.wm.drop_windows()
    for b in _region_rows():
        b.release()
    g.region(0)


def _frames(drv, n=3):
    for _ in range(n):
        drv.frame(1 / 30)


def _open(ws, drv, kind):
    if kind == "settings":
        ws.open_settings()
    else:
        ws.spine.open_app(ws.app(kind))
    _frames(drv)
    return ws.wm.windows[kind]


def _session(ws, drv):
    """A desk's day in small: three windows open, each maximised and back,
    one closed and opened again, all closed."""
    wm = ws.wm
    for kind in ("settings", "files", "calc"):
        _open(ws, drv, kind)
    for kind in ("settings", "files", "calc"):
        win = wm.windows[kind]
        wm.toggle_max(win)
        _frames(drv, 1)
        wm.toggle_max(win)
        _frames(drv, 1)
    wm.close_window_kind("files")
    _frames(drv)
    _open(ws, drv, "files")
    for kind in ("calc", "files", "settings"):
        wm.close_window_kind(kind)
        _frames(drv)


def test_the_desk_holds_its_region_and_carves_every_window_from_it(desk):
    ws, drv = desk
    assert ws.wm._region == REGION and g.region_stats()[0] == REGION
    win = _open(ws, drv, "settings")
    assert win.carved and g.region_stats()[3] == 1
    assert REGION - g.region_stats()[1] >= win.buf.w * win.buf.h * 2


def test_window_churn_never_touches_the_allocator_outside_the_region(desk):
    """Windows opening, maximising and closing all day call the pixel
    allocator not once once the desk is warm: its free blocks -- the
    largest among them -- stand as they were, and the region is whole
    again when the windows have gone."""
    ws, drv = desk
    _session(ws, drv)                   # the caches a first session mints
    ops, live = g.px_ops(), g.live_bytes()
    for _ in range(3):
        _session(ws, drv)
    assert g.px_ops() == ops, "a window buffer came from the allocator"
    assert g.live_bytes() == live
    assert g.region_stats() == (REGION, REGION, REGION, 0)


def test_a_maximise_the_region_cannot_hold_is_refused_and_keeps_the_window(desk):
    """The fit is asked before anything is freed: a maximise that does not
    fit leaves the window at its rect with its buffer and its content, and
    says so once."""
    ws, drv = desk
    wm = ws.wm
    told = []
    say = ws.notices.notice
    ws.notices.notice = lambda title, sub="", kind="ok", ms=6000: (told.append(title),
                                                                  say(title, sub, kind, ms))
    win = _open(ws, drv, "settings")
    rect, buf = (win.x, win.y, win.w, win.h), win.buf
    _frames(drv)
    assert not win._buf_stale
    # The rest of the region taken: what is free is less than a desk.
    _size, free, _big, _n = g.region_stats()
    hog = g.carve(free - wm.root_canvas.w * wm.root_canvas.h)
    try:
        wm.toggle_max(win)
        assert not win.full() and (win.x, win.y, win.w, win.h) == rect
        assert win.buf is buf and not win._buf_stale, "its content stands"
        _frames(drv)
        assert told == ["Not enough memory"]
        assert ws.wm.windows.get("settings") is win and not win.minimized
    finally:
        hog.release()
    wm.toggle_max(win)
    _frames(drv)
    assert win.full() and win.buf.w == wm.root_canvas.w


def test_a_buffer_no_gap_holds_repacks_the_region_and_redraws_the_rest(desk):
    """Where the region's free bytes hold a buffer but no gap between the
    windows' does, the other windows' buffers are carved again back to
    back after it and drawn: the maximise lands, nobody is told."""
    ws, drv = desk
    wm = ws.wm
    root = wm.root_canvas
    kinds = ("settings", "files", "calc")
    span = lambda win: (win.buf.w * win.buf.h * 2 + 63) & ~63     # noqa: E731
    a, b, c = (span(_open(ws, drv, k)) for k in kinds)
    for k in kinds:
        wm.close_window_kind(k)
        _frames(drv)
    # The region cut down, in front, to the three windows and a tail x past
    # them: with files closed, its gap cannot hold calc full screen, nor
    # can calc's own bytes and the tail, but the two together can.
    most = root.w * root.h * 2
    least = root.w * (root.h - 64) * 2
    x = (most - b - c + 4095) & ~63
    assert b < least and c + x < least
    hog = g.carve(REGION - (a + b + c + x))
    told = []
    say = ws.notices.notice
    ws.notices.notice = lambda title, sub="", kind="ok", ms=6000: (told.append(title),
                                                                  say(title, sub, kind, ms))
    try:
        for k in kinds:
            _open(ws, drv, k)          # carved back to back in this order
        wm.close_window_kind("files")
        _frames(drv)
        calc = wm.windows["calc"]
        assert g.region_stats()[2] < least, "no gap holds it"
        wm.toggle_max(calc)
        assert calc.full() and calc.carved
        settings = wm.windows["settings"]
        assert settings.carved and settings.buf is not None
        _frames(drv)
        assert not settings._buf_stale, "the repacked window was drawn again"
        assert told == []
    finally:
        wm.drop_windows()
        hog.release()


def test_a_full_screen_run_is_lent_the_region_and_the_desk_comes_back(desk):
    """The desk's PLAY and a cart from the home: the windows' buffers go and
    the region's memory goes back to the allocator for the run; the run's
    end takes it back, and leaving console mode draws every window into it
    at the rect it had."""
    ws, drv = desk
    wm = ws.wm
    for kind in ("settings", "calc"):
        _open(ws, drv, kind)
    rects = {k: (w.x, w.y, w.w, w.h) for k, w in wm.windows.items()}
    lent = []
    lend = wm.lend_region

    def counted():
        was = g.live_bytes()
        lend()
        lent.append(was - g.live_bytes())
    wm.lend_region = counted
    wm.enter_console()
    _frames(drv, 2)
    assert select_on_home(ws, "Star Catcher") is not None
    ws.open()
    _frames(drv)
    assert wm.mode == "console" and ws.wm.stack.top() == "desktop"
    assert wm._region == 0 and g.region_stats()[0] == 0
    assert lent == [REGION], "the run has the region's bytes"
    ws.home.go_home()
    _frames(drv)
    assert wm._region == REGION and g.region_stats()[0] == REGION
    wm.leave_console()
    _frames(drv)
    assert wm.mode == "desktop"
    for kind, rect in rects.items():
        win = wm.windows[kind]
        assert (win.x, win.y, win.w, win.h) == rect
        assert win.carved and win.buf is not None and not win._buf_stale


def test_a_desk_with_no_room_for_its_region_mints_as_before(tmp_path, monkeypatch):
    """A board whose allocator has no run that big keeps a working desk:
    every window buffer is the allocator's, as with no region."""
    for b in _region_rows():
        b.release()
    g.region(0)
    monkeypatch.setattr(dc.DeviceCanvas, "REGION_BYTES", REGION)
    real = g.region

    def no_run(n):
        if n:
            raise MemoryError("no run of %d bytes" % n)
        real(n)

    monkeypatch.setattr(g, "region", no_run)
    ws = build_desktop_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    try:
        assert ws.wm._region == 0
        win = _open(ws, drv, "settings")
        assert not win.carved and win.buf is not None
    finally:
        ws.wm.drop_windows()


def _desk_held_in_a_run(tmp_path, monkeypatch, region):
    """The pixel bytes the desk holds while a cart runs full screen (the
    kernel's buffers, and the region if it is held) after a day's windows:
    open, maximised, closed, two left open when the desk's PLAY parks them."""
    for b in _region_rows():
        b.release()
    g.region(0)
    monkeypatch.setattr(dc.DeviceCanvas, "REGION_BYTES", region)
    ws = build_desktop_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    try:
        _session(ws, drv)
        for kind in ("settings", "files"):
            _open(ws, drv, kind)
        ws.wm.enter_console()
        _frames(drv, 2)
        assert select_on_home(ws, "Star Catcher") is not None
        ws.open()
        _frames(drv)
        assert ws.wm.stack.top() == "desktop"
        gc.collect()                    # what earlier consoles left goes first
        return g.stats()[7] + g.region_stats()[0]
    finally:
        ws.home.go_home()
        _frames(drv)
        ws.wm.drop_windows()
        for b in _region_rows():
            b.release()
        g.region(0)


def test_a_full_screen_run_has_what_it_had_with_no_region(tmp_path, monkeypatch):
    """The owner's bar (2026-12-03): the region costs a program running full
    screen nothing. While it runs the desk holds no more pixel memory than
    a desk with no region does after the same day."""
    without = _desk_held_in_a_run(tmp_path / "a", monkeypatch, 0)
    held = _desk_held_in_a_run(tmp_path / "b", monkeypatch, REGION)
    assert held <= without, "the region's desk holds %d bytes more" % (held - without)
