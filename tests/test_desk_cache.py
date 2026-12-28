"""The desk's picture of itself (`WindowPaint._capture_backdrop`), a cache of the memory ledger's:
with it a frame in a window draws nothing of the desk. Where it cannot be had the desk paints live,
and takes it on the first frame it can be."""
import pytest

from runtime import moy_mem as mm
from ws_helpers import build_desktop_ws, make_drv, quiesce


@pytest.fixture
def desk(tmp_path):
    ws = build_desktop_ws(tmp_path, sys_size=(800, 1280), panel_diagonal_in=10.1)
    drv = make_drv(ws)
    ws.open_settings()
    quiesce(ws)
    for _ in range(6):
        drv.frame(1 / 30)
    if ws.wm._focus_win().full():
        ws.wm.full_key()
    for _ in range(6):
        drv.frame(1 / 30)
    assert ws.wm._backdrop_valid
    yield ws, drv
    mm.chaos(mm.CHAOS_OFF)


def _swipe(ws, drv, n=8):
    """How many of `n` frames of a finger's drag in Settings painted the desk again."""
    x, y, w, h = ws.wm._focus_win().content_rect()
    drv.touch(x + w // 2, y + h * 3 // 4)
    drv.frame(1 / 30)
    painted = 0
    for k in range(1, n + 1):
        drv.touch_drag(x + w // 2, y + h * 3 // 4 - 12 * k)
        drv.frame(1 / 30)
        painted += ws.wm._desk_painted
    drv.touch_up()
    drv.frame(1 / 30)
    return painted


def _drop_all(ws):
    """A take that has every cache nothing holds dropped."""
    mm.chaos(mm.CHAOS_DROP)
    ws.wm.root_canvas.new_layer(8, 8).release()
    mm.chaos(mm.CHAOS_OFF)


def _live(ws):
    """The desk is to paint itself live on its next frame."""
    ws.wm.drop_backdrop()
    ws.wm._backdrop_valid = False
    ws.wm._desk_streak = 0
    ws.mark_dirty()


def test_a_desk_that_lost_its_picture_takes_it_again(desk):
    """...dropped for a take, as any cache is: the memory is back a moment after."""
    ws, drv = desk
    _drop_all(ws)
    assert not ws.wm._backdrop.live
    ws.wm._desk_streak = 0
    ws.mark_dirty()
    drv.frame(1 / 30)
    _swipe(ws, drv)
    assert ws.wm._backdrop_valid and _swipe(ws, drv) == 0


def test_a_cache_that_goes_while_the_desk_paints_costs_the_desk_one_frame(desk):
    ws, drv = desk
    _swipe(ws, drv)
    assert _swipe(ws, drv) == 0
    draw = ws.wm._backdrop_layer._draw_desktop

    def goes(dt):
        ws.wm._backdrop_layer._draw_desktop = draw
        draw(dt)
        assert mm.cache_raw(mm.STAMP, 4096)
        _drop_all(ws)
    ws.wm._backdrop_layer._draw_desktop = goes
    _live(ws)
    e = mm.epoch()
    drv.frame(1 / 30)
    assert mm.epoch() != e and not ws.wm._backdrop_valid
    drv.frame(1 / 30)
    _swipe(ws, drv)
    assert ws.wm._backdrop_valid and _swipe(ws, drv) == 0


def test_a_desk_without_the_memory_takes_its_picture_when_there_is_some(desk, monkeypatch):
    ws, drv = desk
    n = 2 * ws.wm.root_canvas.w * ws.wm.root_canvas.h
    fits, asked = mm.cache_fits, []

    def short(b):
        asked.append(b)
        return b < n and fits(b)
    mm.chaos(mm.CHAOS_REFUSE)
    monkeypatch.setattr(mm, "cache_fits", short)
    _live(ws)
    refused = mm.stats()[9]
    assert _swipe(ws, drv) == 8, "the desk paints live"
    assert n in asked and mm.stats()[9] == refused, "asked, and no take refused"
    mm.chaos(mm.CHAOS_OFF)
    monkeypatch.setattr(mm, "cache_fits", fits)
    _swipe(ws, drv)
    assert ws.wm._backdrop_valid and _swipe(ws, drv) == 0
