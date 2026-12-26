"""Where a game stands on a glass whose narrow window starts on a step
(wm.window_line): the upright Guition S3's driver sends the game alone only
from a rectangle that is a whole window (moy_axs_game_window), and the whole
glass otherwise."""

import os
import re

import pytest

import wm
from ws_helpers import build_ws

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AXS = os.path.join(ROOT, "firmware/guition_jc3248w535/native/moy_axs/modmoy_axs.c")
with open(AXS, encoding="utf-8") as _f:
    STEP = int(re.search(r"#define MOY_AXS_WINDOW_STEP (\d+)", _f.read()).group(1))
# Every canvas a cart may declare, a PICO-8 port's view, and the emulators'.
SIZES = ((320, 240), (160, 120), (128, 128), (128, 120), (240, 160), (240, 240),
         (256, 240), (256, 224), (256, 192), (160, 144), (240, 136), (320, 200),
         (320, 224))


class _Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h


class _Osk:
    def __init__(self, top=None):
        self.shown = top is not None
        self.rect = (0, top or 0, 320, 480 - (top or 0))


def _places(ws, monkeypatch):
    """{(size, pad, the keyboard's top): the game's rectangle}."""
    got = {}
    for size in SIZES:
        gc = _Canvas(*size)
        monkeypatch.setattr(ws.run, "canvas", gc)
        for pad in (True, False):
            monkeypatch.setattr(ws.tpad, "on", pad)
            for top in (None, 300, 271, 250):
                monkeypatch.setattr(ws, "osk", _Osk(top))
                x, y, scale = wm.FullscreenStackWM.viewport(ws.wm)
                got[size, pad, top] = (x, y, gc.w * scale, gc.h * scale)
    return got


@pytest.fixture
def upright(tmp_path):
    return build_ws(tmp_path, sys_size=(320, 480), panel_diagonal_in=3.5)


def test_every_game_stands_where_the_window_starts(upright, monkeypatch):
    free = _places(upright, monkeypatch)
    assert free[(128, 128), False, None][1] % STEP, "a place off the step, to move"
    upright.wm._vp_gc = None
    monkeypatch.setattr(upright.sys_canvas, "window_step", STEP)
    for where, rect in _places(upright, monkeypatch).items():
        assert not any(v % STEP for v in rect), (where, rect)
        x, y, w, h = free[where]
        assert rect == (x, y - y % STEP, w, h), where
        foot = 480 if where[2] is None else where[2]
        assert rect[1] >= 0 and rect[1] + rect[3] <= max(foot, y + h), where


def test_a_glass_with_no_step_keeps_the_place(upright):
    assert upright.sys_canvas.window_step is None
    assert [wm.window_line(upright.sys_canvas, y) for y in (0, 7, 56, 140)] == [0, 7, 56, 140]


def test_the_canvas_takes_the_step_its_compositor_names():
    from runtime.host import host_canvas
    host_canvas.install()
    from device_canvas import DeviceCanvas

    class Comp(host_canvas.HostCompositor):
        window_step = 8
    assert DeviceCanvas(Comp(320, 480)).window_step == 8
    assert wm.window_line(DeviceCanvas(Comp(320, 480)), 140) == 136
