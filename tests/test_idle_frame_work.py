"""An idle frame does no work that only a drawn frame reads (the 2026-12-07
board pass: the desk's idle loop a sixth to a third slower on every board).
The bar's screens indicator (`Screens.tick`) and the T-Deck's back hint
(`InputPolicy.hints`, `takes_backspace`, the page's `takes_char`) are brought
up to date on a frame that draws, before it draws; the bar swipe
(`Screens.swipe`) is asked on a frame with a press, and Backspace's back
(`InputRouter._backspace`) on a frame that typed it."""

import sys

import pytest

from runtime import console_input, input_policy, layers, screens
from ws_helpers import build_desktop_ws, build_ws, make_drv, no_unlock_banner, quiesce

_DT = 1 / 30

# What an idle frame must not ask: each answers a drawn frame or an input.
DRAWN_ONLY = {
    "Screens.tick": screens.Screens.tick,
    "Screens.swipe": screens.Screens.swipe,
    "InputPolicy.hints": input_policy.InputPolicy.hints,
    "InputPolicy.takes_backspace": input_policy.InputPolicy.takes_backspace,
    "InputRouter._backspace": console_input.InputRouter._backspace,
    "Layer.takes_char": layers.Layer.takes_char,
    "_PlayerLayer.takes_char": layers._PlayerLayer.takes_char,
}


def _asked(drv, n):
    """The DRAWN_ONLY functions `n` frames of `drv` call, by name."""
    codes = {f.__code__: name for name, f in DRAWN_ONLY.items()}
    got = []

    def prof(frame, event, _arg):
        if event == "call":
            name = codes.get(frame.f_code)
            if name is not None:
                got.append(name)

    sys.setprofile(prof)
    try:
        for _ in range(n):
            drv.frame(_DT)
    finally:
        sys.setprofile(None)
    return got


def _idle(ws, drv):
    """Frames until one draws nothing; the count the console has drawn."""
    fs = ws.frame_state
    for _ in range(120):
        n = fs.frames_drawn
        drv.frame(_DT)
        if fs.frames_drawn == n:
            drv.frame(_DT)
            if fs.frames_drawn == n:
                return n
    raise AssertionError("the console never went idle")


def _handheld(tmp_path):
    ws = build_ws(tmp_path)
    return ws


def _handheld_calc(tmp_path):
    ws = build_ws(tmp_path)
    ws.spine.open_app(ws.app("calc"))
    return ws


def _desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    return ws


def _desk_calc(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    ws.spine.open_app(ws.app("calc"))
    return ws


@pytest.mark.parametrize("make", [_handheld, _handheld_calc, _desk, _desk_calc],
                         ids=["handheld", "handheld-calc", "desk", "desk-calc"])
def test_an_idle_frame_asks_nothing_only_a_drawn_frame_reads(tmp_path, make):
    ws = make(tmp_path)
    no_unlock_banner(ws)
    quiesce(ws)
    drv = make_drv(ws)
    drawn = _idle(ws, drv)
    asked = _asked(drv, 30)
    assert ws.frame_state.frames_drawn == drawn, "the frames were idle"
    assert asked == [], "an idle frame asked %s" % sorted(set(asked))
    # ...and a drawn frame asks the two it draws from, once
    ws.mark_dirty()
    asked = _asked(drv, 1)
    assert ws.frame_state.frames_drawn > drawn
    assert asked.count("Screens.tick") == 1 and asked.count("InputPolicy.hints") == 1, asked


def test_every_app_answers_what_the_idle_frame_asks_it(tmp_path):
    """The idle frame asks each app in `ws.app_layers` whether a picture or
    a step is owed (`view_owed`, `idle_owed`), through `getattr` with a
    default: an app without the attribute pays a missed lookup, on a board
    an AttributeError raised and caught, every idle frame. Each app answers,
    the slot of one not built yet (`AppSlot`) and every built one."""
    ws = build_ws(tmp_path)
    for a in ws.app_layers:
        assert a.view_owed is False and a.idle_owed is False, a.id
    for a in list(ws.app_layers):
        ws.app(a.id)
    for a in ws.app_layers:
        for name in ("view_owed", "idle_owed"):
            assert hasattr(a, name), "%s has no %s" % (type(a).__name__, name)
