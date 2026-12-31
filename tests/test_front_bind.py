"""The device spine's front binder (`device/desktop_spine._front_binder`),
run on the host as each board shape runs it.

Which branch of the binder a board takes is chosen by its shape and the
run's canvas: the 320x240 tier's game canvas IS the glass (the T-Deck, the
CoreS3), unless the run has a small canvas of its own, which the banded
panels fold into console mode's rect as the Guition S3's larger panel folds
its game (their compositors have `snap_scale_fold`), and a DSI board scales
the game into that rect (the P4s). A shared change that broke the fold's
branch (the touch pad, 7f8351bed: the full-screen tier's `play_viewport`
answered None beside the pad and no run took the front) went red on the
Guition S3's glass alone, two days later.
Here every shape runs the binder's real Python over the console's real
Player and WM, with the host's front (`runtime.moy_play.front_ops`) standing
in for the board's compositor, and the glass a bind keeps around the game
is checked to be this play's (its touch pad standing there), never the
launcher an earlier play left there.
"""

import ctypes
import os
import shutil
from types import SimpleNamespace

import pytest

from runtime import host_canvas, layout_base, touch_pad, ui_draw
from test_touch_pad import _pad_px as _pad_squares
from ws_helpers import build_ws, make_drv, open_cart

DT = 1 / 30
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOUCH = (("touch", "touch"), ("ble", "keys"))

# The board shapes: build_workstation's arguments, and whether the board's
# compositor folds (`snap_scale_fold`).
SHAPES = {
    # the T-Deck and the CoreS3: the game canvas is the glass, folded
    "320x240": ({}, True),
    # the Guition S3: 320x480 banded glass, the 320x240 game folded at 1x
    "guition_s3": ({"sys_size": (320, 480), "panel_diagonal_in": 3.5}, True),
    # the P4s: a 7" desk in console mode, the game scaled by the DSI path
    "p4": ({"sys_size": (1024, 600), "windowed": True, "panel_diagonal_in": 7.0},
           False),
}


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")
    ui_draw.hint_kind("keys")
    layout_base.dock_keys(0)


class _Comp:
    """The board's compositor as the binder sees it: whether it folds."""

    def __init__(self, fold):
        if fold:
            self.snap_scale_fold = lambda *a: False


class _Loop:
    """moy_loop's PERF half, which a bind that took pushes once."""

    def __init__(self):
        self.lines = {}

    def perf_cart(self, title):
        self.lines["cart"] = title

    def perf(self, name, value):
        self.lines[name] = value


class _Glass:
    """moy_glass.front over the host's front: records what each bind handed
    it, with the touch pad on the glass as it stood at the bind, and gives
    the kernel the run's frame."""

    def __init__(self, mp, ws, buf):
        self.mp = mp
        self.ws = ws
        self.buf = buf
        self.binds = []

    def front(self, comp, g, frames):
        sc = self.ws.sys_canvas
        self.binds.append((comp, g, frames, _pad_px(sc, self.ws.tpad)))
        if g is None:
            return self.mp.front_ops(self.buf, 320, 240)
        view = tuple(g[9:13]) if len(g) == 13 else (g[8], g[9], 0, g[2])
        self.buf = (ctypes.c_uint16 * (g[1] * g[2])).from_buffer(g[0])
        return self.mp.front_ops(self.buf, g[1], g[2],
                                 glass=(sc._buf, sc._stride, sc._bh, g[3], g[4], g[5]),
                                 view=view)


def _pad_px(sc, tp):
    """What a bind keeps of the glass: the touch pad's stick, B and A
    squares (None where no pad shows). They are the same in every play; the
    band's other contents (a hint under the game) are not."""
    return _pad_squares(sc, tp) if tp.shows() else None


def _frames(ws, drv, n=3):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


def _until_front(ws, drv, n=6):
    pl = ws.run.player
    for _ in range(n):
        if pl.front:
            break
        ws.mark_dirty()
        drv.frame(DT)
    return pl


# A PICO-8 import's shape: a 128x128 canvas of its own that trims itself to
# 128x120 (view), so a 240-row glass shows it at 2x.
TRIM_MANIFEST = ('{"format": "moy-1", "title": "Trim", "main": "main.lua", '
                 '"canvas": "128x128", "fps": 30, "input": ["buttons"]}')
TRIM_MAIN = ("function _init() view(128, 120) end\n"
             "function _update() end\n"
             "function _draw() cls(1) end\n")
# ...and one whose ticks and pictures count: its colour is the count's.
SMALL_MAIN = ("n = 0\n"
              "function _init() view(128, 120) end\n"
              "function _update() n = n + 1 end\n"
              "function _draw() cls(1 + n % 15) end\n")


def _console(shape, tmp_path, mp, desk=False):
    """A console of `shape` (`desk`: a windowed one on its desk, not in
    console mode) played by touch, Bullet Storm (Lua, VM-free) and
    Trim (a p8 import's canvas and view) on its shelf, the board's binder
    over the host's front: (ws, drv, glass)."""
    host_canvas.install()
    import desktop_spine
    kw, fold = SHAPES[shape]
    carts = tmp_path / "carts"
    carts.mkdir(parents=True, exist_ok=True)
    shutil.copytree(os.path.join(ROOT, "system_carts", "moybyte.bullet_storm.moy"),
                    str(carts / "moybyte.bullet_storm.moy"))
    trim = carts / "trim.moy"
    trim.mkdir()
    (trim / "manifest.json").write_text(TRIM_MANIFEST)
    (trim / "main.lua").write_text(TRIM_MAIN)
    for name, main, keys in (("Whole", TRIM_MAIN.replace("view(128, 120)", ""), False),
                             ("Small", SMALL_MAIN, False), ("Typed", SMALL_MAIN, True)):
        d = carts / (name.lower() + ".moy")
        d.mkdir()
        (d / "manifest.json").write_text(TRIM_MANIFEST.replace("Trim", name).replace(
            '"buttons"', '"keyboard", "buttons"' if keys else '"buttons"'))
        (d / "main.lua").write_text(main + ("textmode(true)\n" if keys else ""))
    ws = build_ws(tmp_path, font_scale=1, **kw)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    # a badge's banner slides in over the bottom of the glass, which on the
    # upright S3 is the stick's square: no badges, so the pad is all it holds
    ws.ach.award = lambda *a, **k: None
    sc = ws.sys_canvas
    # the fold's fence (moy_fold.h) the scratch is taken after: the host's
    # compositor has no fold, so nothing reads the scratch
    sc._comp.fold_fence = lambda: None
    glass = _Glass(mp, ws, (ctypes.c_uint16 * (320 * 240))())
    ws.front_bind = desktop_spine._front_binder(ws, _Comp(fold), ws.run.canvas, sc,
                                                glass, _Loop())
    if kw.get("windowed") and not desk:
        ws.wm.enter_console()
    _frames(ws, drv)
    return ws, drv, glass


def _console_pad(ws, drv):
    """The pad on the glass as the console's own frames of this play draw
    it, the front withheld."""
    bind = ws.front_bind
    ws.front_bind = lambda: False
    try:
        _frames(ws, drv, 4)
        return _pad_px(ws.sys_canvas, ws.tpad)
    finally:
        ws.front_bind = bind


@pytest.fixture
def mp():
    mp = pytest.importorskip("runtime.moy_play")
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    yield mp
    if mp.front_live():
        mp.front_end(mp.END_MENU)
    mp.front_ops(None, 0, 0)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_a_vm_free_game_takes_the_front_through_the_boards_binder(tmp_path, mp, shape):
    """Each shape's binder hands its compositor what its branch says: the
    whole canvas on the 320x240 tier, the game's buffer with the fold's
    scratch and `keep` on the Guition S3 (the touch pad standing in its
    bands), the game's buffer with no bezel to clear on a P4 whose pad stands
    in them. The run takes the front, beside the pad where one shows."""
    ws, drv, glass = _console(shape, tmp_path, mp)
    open_cart(ws, "Bullet Storm")
    pl = _until_front(ws, drv)
    assert pl.front and mp.front_live(), "the run did not take the front"
    comp, g, frames, _ = glass.binds[-1]
    assert frames is None, "a Lua run has no CartFrame"
    sc = ws.sys_canvas
    tp = ws.tpad
    if shape == "320x240":
        assert ws.run.canvas is sc and g is None
        assert not tp.shows(), "the T-Deck's game fills its glass"
        return
    assert tp.shows(), "the pad stands beside the game"
    gc = ws.run.canvas
    ox, oy, scale = ws.wm.viewport()
    assert g[:6] == (gc._buf, gc.w, gc.h, ox, oy, scale)
    # the letterbox the console paints around the game, as the glass holds it
    from wm import bezel
    bz = sc._col(bezel(ws))
    if shape == "guition_s3":
        assert hasattr(comp, "snap_scale_fold")
        assert len(g) == 13 and g[6] is not None and g[7:9] == (bz, True), \
            "the fold keeps the glass the pad stands in, the bezel its fallback"
        assert g[9:] == (0, 0, 0, gc.h), "no view: every row of the canvas"
    else:
        assert len(g) == 10 and g[6:] == (bz, True, 0, 0), \
            "the bands hold the pad: no bezel cleared, no view declared"


@pytest.mark.parametrize("over", ("Star Catcher", "Brick Siege Lua"))
def test_a_cart_opened_over_a_run_in_the_front_plays(tmp_path, mp, over):
    """A launch with no pause before it (a link's, the cable's `run`): the
    run the kernel had in front ends, and the next one, Python's with no run
    of the kernel's or a VM-free one, is what plays."""
    ws, drv, _glass = _console("320x240", tmp_path, mp)
    open_cart(ws, "Bullet Storm")
    assert _until_front(ws, drv).front and mp.front_live()
    open_cart(ws, over)
    _frames(ws, drv, 4)
    assert (ws.cart or {}).get("title") == over and ws.wm.top_is_player()
    assert ws.run.player.cart_error is None


@pytest.mark.parametrize("shape", ("guition_s3", "p4"))
def test_the_glass_a_bind_keeps_is_this_plays(tmp_path, mp, shape):
    """The front keeps the glass around the game as the console last drew
    it, so a bind waits for this play's bands and pad to stand there: on a
    second play the launcher the first one ended to is still on the glass,
    and a front taken then shows the launcher beside the game until the pad
    next moves."""
    ws, drv, glass = _console(shape, tmp_path, mp)
    open_cart(ws, "Bullet Storm")
    assert not ws.run.player.front
    want = _console_pad(ws, drv)
    assert want is not None, "the pad stands beside the game"
    pl = _until_front(ws, drv)
    assert pl.front and glass.binds, "the first play did not take the front"
    assert glass.binds[-1][3] == want, "the first play's front kept another glass"
    mp.front_end(mp.END_MENU)
    _frames(ws, drv, 4)
    assert ws.run.player is None or not ws.run.player.front
    n = len(glass.binds)
    open_cart(ws, "Bullet Storm")
    pl = _until_front(ws, drv)
    assert pl.front and mp.front_live(), "the second play did not take the front"
    for _comp, _g, _f, bands in glass.binds[n:]:
        assert bands == want, "a bind kept the glass an earlier frame left"


@pytest.mark.parametrize("room", (True, False))
def test_a_frame_past_the_scratch_gets_its_room_at_the_next_bind(room):
    """A game's own frame larger than the run's copy gives the run back with
    the bytes it takes (moy_glass.front_want): the next bind hands the front
    a copy that large, or, where there is none to be had, the one it had. A
    run that shows none never asks for more, and the next run starts small."""
    import desktop_spine
    asked, binds, want = [], [], [0]

    def front_want(begins):
        n, want[0] = want[0], 0
        return 0 if begins else n

    def scratch(cf, w, h, n=0):
        asked.append(n)
        return None if n and not room else bytearray(max(n, 1000))

    glass = SimpleNamespace(front=lambda comp, g, fr: binds.append(len(fr)) or True,
                            front_want=front_want)
    game = SimpleNamespace(_buf=b"", w=320, h=240)
    ws = SimpleNamespace(run=None, tpad=SimpleNamespace(shows=lambda: False),
                         wm=SimpleNamespace(play_viewport=lambda fold: (0, 0, 2), mode="console"),
                         theme_colors={}, perf=SimpleNamespace(perf_push=lambda *a, **k: None))
    comp = SimpleNamespace(_fbs=(1, 2, 3))
    sc = SimpleNamespace(frame_scratch=scratch, bezel_wire=lambda: 0)

    def run():
        ws.run = SimpleNamespace(canvas=game, view=None, cart_frame=SimpleNamespace(
            wide=None, still=lambda comp: None))

    bind = desktop_spine._front_binder(ws, comp, game, sc, glass, None)
    want[0] = 5000                      # what an earlier run left
    run()
    assert bind() and binds == [1000] and not ws.front_wider()
    want[0] = 5000
    assert ws.front_wider() and not ws.front_wider()
    assert bind() and binds[1:] == [5000 if room else 1000]
    assert bind() and binds[2:] == [5000 if room else 1000]     # after a pause: kept
    assert asked == ([0, 5000, 5000] if room else [0, 5000, 0, 0])
    run()
    assert bind() and binds[3:] == [1000]
    comp._fbs = (1, 2)
    desktop_spine._front_binder(ws, comp, game, sc, glass, None)
    assert ws.front_wider is None, "a board with two buffers scales none itself"


@pytest.mark.parametrize("shape", ("320x240", "p4"))
def test_a_front_given_back_for_room_is_asked_for_it_and_taken_again(tmp_path, mp, shape):
    """With the touch pad beside the game (the P4) and with none."""
    ws, drv, _glass = _console(shape, tmp_path, mp)
    open_cart(ws, "Bullet Storm")
    assert _until_front(ws, drv).front and mp.front_live()
    assert ws.tpad.shows() == (shape == "p4")
    asked = []
    ws.front_wider = lambda: asked.append(1) or True
    assert mp.front_back()
    assert mp.front_frame(33, 33333) == -1
    drv.frame(DT)
    assert asked == [1], "the room was never asked for"
    assert _until_front(ws, drv, 12).front and mp.front_live()


def test_what_a_run_in_front_asks_for_takes_its_frame_from_the_kernel(tmp_path, mp):
    """A run in front that opens an item (Retro's library picking a ROM, a
    native module: moybyte.open_with) is answered at the console's next
    frame, and the kernel gives it one: with none asked for, the open waited
    until the run was left."""
    from front import FRONT
    ws, drv, _glass = _console("320x240", tmp_path, mp)
    open_cart(ws, "Bullet Storm")
    assert _until_front(ws, drv).front and mp.front_live()
    assert mp.front_frame(0, 33333) >= 0, "the kernel drives the run"
    ran = []
    assert FRONT.take(mp.front_pid(), "Wants to open a file", lambda: ran.append(1))
    assert not ran, "run inside the call, not at a frame"
    assert mp.front_frame(33, 33333) == -1, "the kernel kept the frame"
    drv.frame(DT)
    assert ran == [1]
    assert _until_front(ws, drv, 12).front, "the run left standing has its front again"


def _pause_card(ws, drv):
    ws.pause.show()
    _frames(ws, drv, 4)
    assert ws.pause.open
    ws.pause.close()


def _confirm(ws, drv):
    ws.run.player.pace.pause()
    ws.confirm.ask_lines("Over?", ["a line"], lambda *a: None)
    _frames(ws, drv, 4)
    assert ws.confirm.open
    ws.confirm.cancel()
    ws.run.player.pace.resume()


@pytest.mark.parametrize("over", (_pause_card, _confirm))
@pytest.mark.parametrize("shape,desk", (("guition_s3", False), ("p4", False), ("p4", True)))
def test_a_resume_waits_for_the_glass_a_card_washed(tmp_path, mp, shape, desk, over):
    """A card's wash lies over the glass around the game in every buffer it
    was drawn in: the resume hands the kernel no frame until the console has
    painted that glass again into each, or the front keeps the washed touch
    pad beside the game."""
    ws, drv, glass = _console(shape, tmp_path, mp, desk)
    open_cart(ws, "Bullet Storm")
    want = _console_pad(ws, drv)
    assert want is not None, "the pad stands beside the game"
    pl = _until_front(ws, drv, 12)
    assert pl.front, "the play did not take the front"
    n = len(glass.binds)
    mp.front_back()                             # Super's press in front
    drv.frame(DT)
    over(ws, drv)
    clean = ws.frame_state.frames_drawn
    pl = _until_front(ws, drv, 16)
    assert pl.front and mp.front_live(), "the resumed play did not take the front"
    assert glass.binds[n:], "the resume bound nothing"
    for _comp, _g, _f, bands in glass.binds[n:]:
        assert bands == want, "the resume kept the washed glass"
    if shape == "p4":
        assert ws.frame_state.frames_drawn - clean >= ws.wm.retained_n(), \
            "a retained buffer still holds the wash"


def test_a_trimmed_small_canvas_takes_the_front_on_the_320x240_tier(tmp_path, mp):
    """A PICO-8 import on the T-Deck and the CoreS3: its 128x128 canvas,
    trimmed to 128x120, which the console folds at 2x. The binder hands the
    fold the run's own canvas and the rows the console shows, with the view
    they were bound for, and a finger on the glass lands in those rows."""
    ws, drv, glass = _console("320x240", tmp_path, mp)
    open_cart(ws, "Trim")
    pl = _until_front(ws, drv)
    assert pl.front and mp.front_live(), "the trimmed run did not take the front"
    _comp, g, _frames_, _ = glass.binds[-1]
    gc = ws.run.canvas
    assert gc is not ws.sys_canvas and (gc.w, gc.h) == (128, 128)
    ox, oy, scale = ws.wm.viewport()
    assert (ox, oy, scale) == (32, 0, 2)
    assert g[:6] == (gc._buf, 128, 128, 32, 0, 2)
    assert g[9:] == (128, 120, 4, 120), "the view and the rows the console shows"
    assert mp.front_frame(0, 33333) >= 0, "the front kept the run it was bound for"


# A glass each: what builds its console, whether its compositor folds, and
# whether its canvas takes sixteenths.
REST = {
    "cores3": ({"pad": True}, True, False),
    "guition_s3": (SHAPES["guition_s3"][0], True, False),
    "guition_s3 sideways": ({"sys_size": (480, 320), "panel_diagonal_in": 3.5}, True, False),
    "p4": (SHAPES["p4"][0], False, True),
    "guition_p4": ({"sys_size": (1280, 800), "windowed": True, "panel_diagonal_in": 10.1},
                   False, True),
    "p4 upright": ({"sys_size": (600, 1024), "windowed": True, "panel_diagonal_in": 7.0},
                   False, True),
    "guition_p4 upright": ({"sys_size": (800, 1280), "windowed": True,
                            "panel_diagonal_in": 10.1}, False, True),
}


@pytest.mark.parametrize("shape, top", [
    pytest.param(shape, top, id=shape + (" on top" if top else " beside"))
    for shape in sorted(REST) for top in (True, False)
    if top or shape != "cores3"])       # whose games leave it no room beside
def test_a_pad_at_rest_is_laid_out_once_and_leaves_a_game_to_the_front(
        tmp_path, mp, monkeypatch, shape, top):
    """A game with the pad shown and no finger on it, on each glass: every
    caller names the pad one place, so it is laid out once and comes to rest,
    and the kernel's front takes a VM-free game: a PICO-8 import that trims
    itself, a whole one, and one of the console's own size. A Python game has
    the same rest."""
    kw, fold, s16 = REST[shape]
    monkeypatch.setitem(SHAPES, shape, (kw, fold))
    ws, drv, _glass = _console(shape, tmp_path, mp)
    if s16:
        ws.sys_canvas.SCALE_16THS = True
    ws.toggles._set_toggle("pad_top", top, False)
    clock, frame = [1000], drv.frame
    monkeypatch.setattr(touch_pad, "_ticks_ms", lambda: clock[0])

    def ticking(dt):
        clock[0] += 33
        return frame(dt)

    drv.frame = ticking
    bind, tp = ws.front_bind, ws.tpad
    for title, lua in (("Trim", True), ("Whole", True), ("Bullet Storm", True),
                       ("Moy's Jump", False)):
        ws.front_bind = lambda: False
        open_cart(ws, title)
        ws.cart["input"] = ["buttons"]
        _frames(ws, drv, 80)            # past the ring a game starts with (HINT_MS)
        assert tp.shows(), (shape, title)
        laid = tp._laid
        for _ in range(30):
            _frames(ws, drv, 1)
            ws.wm.play_viewport(True)   # what the binder asks each frame it may take
        assert tp._laid == laid, "%s: laid out again %d times at rest" % (title, tp._laid - laid)
        assert tp.still(), "%s: the pad never comes to rest" % title
        ws.front_bind = bind
        if lua:
            pl = _until_front(ws, drv)
            assert pl.front and mp.front_live(), "%s: not in the front" % title
            mp.front_end(mp.END_MENU)
            _frames(ws, drv, 4)


def _count(ws):
    return int(ws.run.player.lua.get_global("n"))


def _shown(ws):
    """The game's picture stands on the glass, its canvas's pixels in the
    rect the WM names, and nowhere left of it."""
    gc, sc = ws.run.canvas, ws.sys_canvas
    own = memoryview(gc._buf).cast("B").cast("H")
    ox, oy, s = ws.wm.viewport()
    vx, vy, w, h = ws.wm._view_src() or (0, 0, gc.w, gc.h)
    s = int(s)                          # the host's canvas draws whole steps
    px = memoryview(sc._buf).cast("B").cast("H")
    return (all(px[int(oy + (y + .5) * s) * sc._stride + int(ox + (x + .5) * s)]
                == own[(vy + y) * gc.w + vx + x]
                for x in (w // 3, w // 2, w * 2 // 3) for y in (h // 4, h // 3, h // 2))
            and (ox < 2 or px[sc._stride * (sc._bh // 2) + ox - 2] != own[gc.w * (gc.h // 2)]))


def _console_shows(ws, drv):
    """The console's own frames, the front withheld, show the game."""
    bind = ws.front_bind
    ws.front_bind = lambda: False
    try:
        _frames(ws, drv, 4)
        assert _shown(ws), "the console's frame shows another picture"
    finally:
        ws.front_bind = bind


def _small(shape, top, tmp_path, mp, monkeypatch, title="Small", desk=False):
    """`title`, a small canvas with a view, in the front of `shape`'s console."""
    kw, fold, s16 = REST[shape]
    monkeypatch.setitem(SHAPES, shape, (kw, fold))
    ws, drv, glass = _console(shape, tmp_path, mp, desk)
    if s16:
        ws.sys_canvas.SCALE_16THS = True
    ws.toggles._set_toggle("pad_top", top, False)
    ws.pointer.visible = False          # a desk's mouse, resting on the picture
    ui_draw.input_kind("touch")
    clock, frame = [1000], drv.frame
    monkeypatch.setattr(touch_pad, "_ticks_ms", lambda: clock[0])

    def ticking(dt):
        clock[0] += 33
        return frame(dt)

    drv.frame = ticking
    open_cart(ws, title)
    assert _until_front(ws, drv, 90).front and mp.front_live(), "not in the front"
    return ws, drv, glass


def _front_runs(ws, mp, n=6):
    """The kernel's frames move the game on."""
    was = _count(ws)
    for i in range(n):
        assert mp.front_frame(33 * (i + 1), 33333) >= 0, "the front gave the run back"
    assert _count(ws) > was
    return _count(ws)


WAYS = [pytest.param(shape, top, id=shape + (" on top" if top else " beside"))
        for shape in sorted(REST) for top in (True, False) if top or shape != "cores3"]


@pytest.mark.parametrize("shape, top", WAYS)
def test_a_small_canvas_comes_back_from_the_front_for_a_pause(tmp_path, mp, monkeypatch,
                                                              shape, top):
    """Super's press: the console has the game's last picture under the card,
    the game stands while it is up, and goes on in the front after it."""
    ws, drv, _glass = _small(shape, top, tmp_path, mp, monkeypatch)
    n = _front_runs(ws, mp)
    assert mp.front_back()
    drv.frame(DT)
    assert not ws.run.player.front and not mp.front_live()
    _console_shows(ws, drv)
    ws.pause.show()
    _frames(ws, drv, 4)
    held = _count(ws)
    _frames(ws, drv, 6)
    assert ws.pause.open and _count(ws) == held >= n
    ws.pause.close()
    assert _until_front(ws, drv, 90).front and mp.front_live(), "the resume took no front"
    assert _front_runs(ws, mp) > held


@pytest.mark.parametrize("shape, top", WAYS)
def test_a_small_canvas_leaves_the_front_for_the_home(tmp_path, mp, monkeypatch, shape, top):
    """A run that ends in the front leaves the home on the glass, and the
    next play starts over in it."""
    ws, drv, _glass = _small(shape, top, tmp_path, mp, monkeypatch)
    _front_runs(ws, mp, 20)
    assert mp.front_end(mp.END_MENU)
    _frames(ws, drv, 6)
    assert not ws.wm.top_is_player() and not mp.front_live()
    open_cart(ws, "Small")
    _frames(ws, drv, 1)
    assert _until_front(ws, drv, 90).front and mp.front_live()
    assert ws.run.player.cart_error is None


@pytest.mark.parametrize("shape, top", WAYS)
def test_a_notice_over_a_small_canvas_in_the_front(tmp_path, mp, monkeypatch, shape, top):
    """The kernel draws the banner over the game's frame and leaves none of
    it; a press on it gives the console the frame."""
    ws, drv, _glass = _small(shape, top, tmp_path, mp, monkeypatch)
    _front_runs(ws, mp)
    px = memoryview(ws.run.canvas._buf).cast("B").cast("H")
    mp.chrome_note("Files", "Copied", "", 60000)
    try:
        at = mp.kernel_ms()                     # the frames on the kernel's clock
        assert mp.front_frame(at, 33333) == 1
        assert len(set(px)) > 1, "no banner over the game"
        gc, finger = ws.run.canvas, ws.input.source("glass")
        ox, oy, s = ws.wm.viewport()
        sy = (ws.wm._view_src() or (0, 0))[1]
        # a finger under the banner's first row
        y = next(y for y in range(sy, gc.h)
                 if len(set(px[y * gc.w:(y + 1) * gc.w])) > 2) + 8 - sy
        finger.point(int(ox + gc.w * s / 2), int(oy + (y + .5) * s), True, edge=True)
        ws.input.begin_frame()
        assert mp.front_frame(at + 40, 33333) == -1, "a press on the banner stayed the game's"
        finger.point(0, 0, False)
    finally:
        mp.chrome_note("", "", "", 0)
    drv.frame(DT)
    _console_shows(ws, drv)
    assert len(set(px)) == 1, "the banner is still in the picture"
    assert _until_front(ws, drv, 90).front and mp.front_live()
    _front_runs(ws, mp)


@pytest.mark.parametrize("shape, top", WAYS)
def test_a_small_canvas_minimised_from_the_front_comes_back(tmp_path, mp, monkeypatch,
                                                            shape, top):
    """Held while it is away, whole when it is back, and in the front again:
    a handheld's pause card's Minimise, a desk's window."""
    desk = bool(REST[shape][0].get("windowed"))
    ws, drv, _glass = _small(shape, top, tmp_path, mp, monkeypatch, desk=desk)
    n = _front_runs(ws, mp)
    assert mp.front_back()
    drv.frame(DT)
    if desk:
        win = ws.wm.windows["desktop"]
        ws.wm.minimize(win, True)
        _frames(ws, drv, 6)
        assert win.minimized and not mp.front_live()
        ws.wm.minimize(win, False)
    else:
        ws.pause.show()
        _frames(ws, drv, 2)
        assert ws.procs.minimise()
        _frames(ws, drv, 6)
        assert not ws.wm.top_is_player() and not mp.front_live()
        open_cart(ws, "Small")          # its tile brings the run back
    _frames(ws, drv, 1)
    assert _until_front(ws, drv, 90).front and mp.front_live(), "back, but not in the front"
    assert n <= _count(ws) < n + 100, "the run started over, or ran on while it was away"
    _front_runs(ws, mp)
    assert mp.front_back()
    drv.frame(DT)
    _console_shows(ws, drv)


@pytest.mark.parametrize("shape", [n for n in sorted(REST) if REST[n][2]])
def test_the_keyboard_beside_a_small_canvas_in_the_front(tmp_path, mp, monkeypatch, shape):
    """A game that types: the front draws it in the room the keyboard leaves
    and none of the keys; the keyboard away, it has the whole room. A P4's:
    a glass that folds keeps such a game in the console's frames."""
    ws, drv, glass = _small(shape, True, tmp_path, mp, monkeypatch, "Typed")
    osk = ws.osk
    assert osk.shown, "the keyboard is up with a game that types"
    ox, oy, s = ws.wm.viewport()
    assert oy + 128 * s <= osk.rect[1]
    assert glass.binds[-1][1][3:6] == (ox, oy, s)
    _front_runs(ws, mp)
    assert mp.front_back()
    drv.frame(DT)
    _console_shows(ws, drv)
    osk.hide()
    _frames(ws, drv, 2)
    assert not osk.shown and _until_front(ws, drv, 90).front
    assert glass.binds[-1][1][3:6] == ws.wm.viewport()
    _front_runs(ws, mp)


def test_a_wake_made_as_a_service_s_end_is_taken_keeps_the_scheduler_called(monkeypatch):
    """The board's loop asks for what the answer names. A crashed service's
    restart is the first wake there is, made inside `woken`, after the bits
    of this upcall were read."""
    import types
    import desktop_spine as d
    made = types.SimpleNamespace(list=[], queued=0, added=None, reading=lambda: bool(made.list))
    ran = []
    monkeypatch.setattr(d, "moybyte", types.SimpleNamespace(WAKES=made))
    monkeypatch.setattr(d, "scheduler", types.SimpleNamespace(SCHED=types.SimpleNamespace(
        tick=lambda us: ran.append(us), woken=lambda: made.list.append("restart"),
        kernel_woken=lambda: None, pausing=lambda: False)))
    service = d.make_service(types.SimpleNamespace(), types.SimpleNamespace(slack=lambda: 500))
    assert service(d.SVC_TASKS) == d.SVC_SCHED
    assert service(d.SVC_SCHED) == d.SVC_SCHED and ran == [500]
    del made.list[:]
    assert service(d.SVC_SCHED) == 0
