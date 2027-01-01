"""An idle frame does no work that only a drawn frame reads (the 2026-12-07
board pass: the desk's idle loop a sixth to a third slower on every board).
The bar's screens indicator (`Screens.tick`) and the T-Deck's back hint
(`InputPolicy.hints`, `takes_backspace`, the page's `takes_char`) are brought
up to date on a frame that draws, before it draws; the bar swipe
(`Screens.swipe`) is asked on a frame with a press, and Backspace's back
(`InputRouter._backspace`) on a frame that typed it. What each frame asks it
asks once: the keyboard's mode (`InputPolicy.sync`) and the status icons
(`BarLayer.status_stamp`)."""

import sys

import pytest

import wallclock
from runtime import bar_layer, console_input, input_policy, layers, moybyte, project_store, screens
from test_wallclock import _at, _kernel
from ws_helpers import build_desktop_ws, build_ws, make_drv, no_unlock_banner, open_calc, quiesce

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


def _at_rest(ws, drv):
    """Idle, and the home's covers warm: reading and decoding them is an idle
    frame's work too, a slice of time each, so a loaded machine is longer at
    it. The count the console has drawn."""
    for _ in range(5000):
        if not ws.covers._seen:
            return _idle(ws, drv)
        drv.frame(_DT)
    raise AssertionError("the covers never got warm")


def _handheld(tmp_path):
    ws = build_ws(tmp_path)
    return ws


def _handheld_calc(tmp_path):
    ws = build_ws(tmp_path)
    open_calc(ws)
    return ws


def _desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    return ws


def _desk_calc(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    open_calc(ws)
    return ws


def _edited(ws):
    """The Editor was open on a game, and is left."""
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Coin Quest"))
    drv = make_drv(ws)
    for _ in range(20):
        drv.frame(_DT)
    ws.home.go_home()
    return ws


def _handheld_edited(tmp_path):
    return _edited(_handheld(tmp_path))


def _desk_edited(tmp_path):
    return _edited(_desk(tmp_path))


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


def _calls(drv, n):
    """The console's own functions each of `n` frames calls: [{code: count}],
    what the host does in a board's C (runtime/host) aside."""
    out = []

    def prof(frame, event, _arg):
        if event == "call":
            c = frame.f_code
            if "/runtime/" in c.co_filename and "/runtime/host/" not in c.co_filename:
                out[-1][c] = out[-1].get(c, 0) + 1

    for _ in range(n):
        out.append({})
        sys.setprofile(prof)
        try:
            drv.frame(_DT)
        finally:
            sys.setprofile(None)
    return out


# The console calls of an idle frame at rest: every one makes these, one in some
# twelve the heap's look (`_heap_idle`) besides. Each costs a CoreS3 some 20 us
# of every turn of its loop. What would raise one belongs on an input or a
# change, or in place of another look.
CALLS = {"handheld": 173, "handheld-calc": 141, "desk": 163, "desk-calc": 194,
         "handheld-edited": 176, "desk-edited": 165}


@pytest.mark.parametrize("name,make", [("handheld", _handheld), ("handheld-calc", _handheld_calc),
                                       ("desk", _desk), ("desk-calc", _desk_calc),
                                       ("handheld-edited", _handheld_edited), ("desk-edited", _desk_edited)])
def test_an_idle_frame_asks_each_thing_once_and_no_more_than_it_did(tmp_path, monkeypatch, name, make):
    _kernel(1)
    noon = _at(2026, 12, 30, 12, 0)
    monkeypatch.setattr(wallclock, "_now", lambda: noon)
    # (a wake an earlier test's console left, the Code tab's warm-up, is four calls a frame)
    monkeypatch.setattr(moybyte.WAKES, "list", [])
    # (a save an earlier test's console left on its way is one)
    monkeypatch.setattr(project_store, "_OUT", [])
    ws = make(tmp_path)
    no_unlock_banner(ws)
    quiesce(ws)
    drv = make_drv(ws)
    drawn = _at_rest(ws, drv)
    ws.run.player.app_new = False      # past its first seconds (`Player.stood`)
    frames = _calls(drv, 60)
    assert ws.frame_state.frames_drawn == drawn, "the frames were idle"
    for once in (input_policy.InputPolicy.sync, bar_layer.BarLayer.status_stamp):
        assert {f.get(once.__code__) for f in frames} == {1}, once
    each = [sum(f.values()) for f in frames]
    assert max(each) - min(each) <= 2, each
    assert min(each) <= CALLS[name], (
        min(each), sorted((v, c.co_name) for c, v in frames[each.index(min(each))].items())[::-1])


@pytest.mark.parametrize("make", [_handheld, _desk], ids=["handheld", "desk"])
def test_a_game_in_front_of_the_editor_asks_it_nothing(tmp_path, make):
    """Its cart was saved as the game came, and a frame that finds nothing
    owed is the last to look: the keys moving to the Editor ask it again."""
    ws = make(tmp_path)
    no_unlock_banner(ws)
    drv = make_drv(ws)
    game = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Coin Quest"))
    drv.frame(_DT)
    ws.open(game)
    for _ in range(60):
        drv.frame(_DT)
    assert ws.editor_app.strayed() and ws.cart["title"] == "Star Catcher"
    asked = {c.co_name for f in _calls(drv, 30) for c in f}
    assert not asked & {"strayed", "come_back", "_save_behind", "served", "sheet_edits"}, asked


@pytest.mark.parametrize("make", [_handheld, _desk], ids=["handheld", "desk"])
def test_a_kept_picture_the_ledger_drops_is_made_again_on_an_idle_frame(tmp_path, make):
    """Once the home's kept frame is made an idle frame only looks whether it
    is still there, and it is made again with no frame drawn between."""
    ws = make(tmp_path)
    no_unlock_banner(ws)
    quiesce(ws)
    drv = make_drv(ws)
    drawn = _idle(ws, drv)
    home = ws.launcher_layer
    for _ in range(60):
        drv.frame(_DT)
    assert home._lib_cache.live
    asked = []
    real = home._frame_cache
    home._frame_cache = lambda cv: (asked.append(1), real(cv))[1]
    drv.frame(_DT)
    assert not asked, "made, and asked for again"
    home._lib_cache.release()
    for _ in range(3):
        drv.frame(_DT)
    assert home._lib_cache.live and len(asked) == 1
    assert ws.frame_state.frames_drawn == drawn
