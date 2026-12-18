"""The Guition P4's canvas over its compositor, both EXECUTED on the host.

`device/p4_canvas.py` takes a branch of its own over a ROTATED compositor
(the landscape desk on portrait glass, `moy_glass.RotatedCompositor`): the
game is not composited by the canvas but registered with the compositor
(`mark_game`), which composites it into the paint buffer itself or, on a
quiet frame, rotates the game's rows alone, and the quiet frame is the
canvas's verdict (`sync_back`'s gate snapshot, `_gates_unchanged`). The
Guition P4 alone runs it. tests/test_p4_display.py drives the compositor's C
with the canvas stood in; here the REAL P4SystemCanvas draws over the host
binding of that compositor (`runtime/host/glass_binding.py`), its panel and
PPA the doubles test_p4_display.py holds them to, and what lands in the paint
buffer is held to what the canvas composites over a flat compositor.
"""

import importlib.util as ilu
from pathlib import Path

import pytest

from runtime import host_canvas

host_canvas.install()
from runtime import glass_binding                                 # noqa: E402
from test_p4_display import PortraitDsi, RotatingPpa              # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LW, LH = 1280, 800                         # the landscape desk


def _p4_canvas():
    spec = ilu.spec_from_file_location("p4_canvas_rotated", ROOT / "device" / "p4_canvas.py")
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PanelDsi(PortraitDsi):
    """The portrait panel with scan buffers of real pixels."""

    def __init__(self):
        PortraitDsi.__init__(self, 3)
        self._fbs = [bytearray(2 * self.WIDTH * self.HEIGHT) for _ in range(3)]


class Glass:
    """The Guition P4's canvas over its compositor, frame by frame."""

    def __init__(self):
        self.mod = _p4_canvas()
        self.dsi, self.ppa = PanelDsi(), RotatingPpa()
        self.comp = glass_binding.RotatedCompositor(self.dsi, self.ppa)
        self.cv = self.mod.P4SystemCanvas(self.comp, font_scale=1)

    def frame(self, draw):
        """One loop frame: the canvas re-pointed, `draw`, the flush and the
        present. Returns the paint buffer it drew into and the (sx, sy, w, h)
        of every rotate the frame queued."""
        self.cv.sync_back()
        paint = self.comp.framebuffer()
        n = len(self.ppa.rotates)
        draw(self.cv)
        self.comp.flush()
        self.comp.present_pending()
        return paint, [r[4:8] for r in self.ppa.rotates[n:]]


def _game(w=320, h=240):
    gc = host_canvas.make_canvas(w, h)
    for i in range(0, w, 7):
        gc.rect(i, (i * 3) % h, 5, 9, 1 + (i // 7) % 15)
    gc.rect(0, 0, w, 1, 7)
    gc.rect(0, h - 1, w, 1, 8)
    return gc


def _flat(gc, ox, oy, scale, src=None):
    """The same canvas class over a flat compositor: the composite the
    Waveshare and the Elecrow draw."""
    cv = _p4_canvas().P4SystemCanvas(host_canvas.HostCompositor(LW, LH), font_scale=1)
    cv.cls(3)
    cv.blit_game(gc, ox, oy, scale, src=src)
    return bytes(cv._buf)


def test_the_canvas_takes_the_rotated_compositors_horizon_and_verbs():
    g = Glass()
    cv, comp = g.cv, g.comp
    assert (cv.w, cv.h) == (LW, LH)
    assert cv.RETAINED_FRAMES == 2, "one persistent buffer, two rotated copies"
    assert cv.note_damage == comp.note_damage
    assert cv.set_strips == comp.set_strips and cv.strip_moved == comp.strip_moved
    assert getattr(cv, "show_landed", None) is None, "the DSI compositor's alone"


@pytest.mark.parametrize("ox,oy,scale,src", [
    (160, 40, 3, None),
    (0, 0, 2, None),
    (190, 70, 3, (8, 8, 300, 220)),        # a cart's view, cropped first
])
def test_the_game_lands_in_the_paint_buffer_as_the_flat_composite(ox, oy, scale, src):
    g = Glass()
    gc = _game()
    paint, rotates = g.frame(lambda cv: (cv.cls(3), cv.blit_game(gc, ox, oy, scale, src=src)))
    assert rotates == [(0, 0, LW, LH)], "a frame that drew more than the game: whole"
    assert bytes(paint) == _flat(gc, ox, oy, scale, src)


@pytest.mark.parametrize("src", [None, (8, 8, 300, 220)])
def test_a_frame_that_draws_only_the_game_rotates_only_its_rows(src):
    """The canvas's gate snapshot is the quiet verdict: a frame whose native
    gates and clears did not move since sync_back rotates the game's rows
    alone; a rect, a print or a clear makes it whole again."""
    g = Glass()
    gc = _game()
    rows = (0, 40, LW, 720 if src is None else 660)

    def game(cv):
        cv.blit_game(gc, 160, 40, 3, src=src)

    g.frame(lambda cv: (cv.cls(3), game(cv)))
    _, first = g.frame(game)
    assert first == [(0, 0, LW, LH)], "the other buffer missed the change: whole once"
    for _ in range(3):
        assert g.frame(game)[1] == [rows]
    for other in (lambda cv: cv.rect(0, 0, 10, 10, 4),
                  lambda cv: cv.print("hi", 0, 0, 7),
                  lambda cv: cv.cls(3)):
        assert g.frame(lambda cv: (other(cv), game(cv)))[1] == [(0, 0, LW, LH)]
        g.frame(game)                        # the other buffer, once
        assert g.frame(game)[1] == [rows]


def test_a_runs_end_gives_back_the_copies_sized_to_its_game():
    """The canvas's view crop and the compositor's copy of the game are the
    game's: a run's end (release_fold) gives both back, and the next game
    frame makes the crop again and draws as before."""
    g = Glass()
    gc, src = _game(), (8, 8, 300, 220)
    dropped = []
    drop = g.comp.drop_scratch
    g.comp.drop_scratch = lambda: (dropped.append(1), drop())
    g.frame(lambda cv: (cv.cls(3), cv.blit_game(gc, 160, 40, 3, src=src)))
    assert g.cv._view_crop is not None
    held = glass_binding.live_bytes()
    g.cv.release_fold()
    assert g.cv._view_crop is None, "the crop went with the run"
    assert glass_binding.live_bytes() <= held - 300 * 220 * 2, "and its pixels"
    assert dropped == [1], "the compositor's copy went with it"
    paint, _ = g.frame(lambda cv: (cv.cls(3), cv.blit_game(gc, 160, 40, 3, src=src)))
    assert bytes(paint) == _flat(gc, 160, 40, 3, src)


@pytest.mark.parametrize("told", ["console", "window"])
def test_what_is_painted_over_the_game_shows_over_it(told):
    """A frame that paints over the game it composited -- the pause card over
    a fullscreen game, a window or the card over the game's window -- tells
    the compositor: the console's overlays call `disarm_scale_fold` (as the
    S3 fold is told, console.py's overlay span), the windowed WM passes
    defer=False where chrome follows. The game lands in the paint buffer
    then, under what follows, and the flush rotates the buffer whole, never
    the game composited over the card, nor the game alone."""
    g = Glass()
    gc = _game()

    def over(cv):
        cv.cls(3)
        if told == "console":
            cv.blit_game(gc, 160, 40, 3)
            g.comp.disarm_scale_fold()
        else:
            cv.blit_game(gc, 160, 40, 3, False)
        cv.rect(560, 340, 160, 120, 4)

    want = _p4_canvas().P4SystemCanvas(host_canvas.HostCompositor(LW, LH), font_scale=1)
    want.cls(3)
    want.blit_game(gc, 160, 40, 3)
    want.rect(560, 340, 160, 120, 4)
    for _ in range(3):                      # every buffer
        paint, rotates = g.frame(over)
        assert rotates == [(0, 0, LW, LH)]
        assert bytes(paint) == bytes(want._buf), "the game was composited over the card"
    for _ in range(3):
        g.frame(lambda cv: cv.blit_game(gc, 160, 40, 3))
    assert g.frame(lambda cv: cv.blit_game(gc, 160, 40, 3))[1] == [(0, 40, LW, 720)], \
        "the game alone is quiet again"


def test_a_window_stamp_rides_the_rotated_queue_whole_or_not_at_all():
    g = Glass()
    g.cv._ppa = g.ppa                        # the canvas's moy_ppa, as enable_ppa binds it
    win = g.cv.new_layer(512, 480)
    assert g.comp._async, "a PPA that can wait: the stamp may queue"
    assert g.cv.blit_strip_async(win, 300, 200) is True
    assert g.comp._stamp_pending == (g.cv._buf, LW, LH, 300, 200, win._buf, 512, 480)
    g.comp._stamp_pending = None
    assert g.cv.blit_strip_async(win, 900, 200) is False, "off the edge: the CPU stamps it"
    assert g.comp._stamp_pending is None
    scrim = g.cv.new_layer(LW, LH - 40)
    assert scrim.w * scrim.h > g.comp.full_px
    assert g.cv.blit_strip_async(scrim, 0, 40) is False, \
        "a stamp the frame rotates whole: the CPU copies it beside the last rotate"
    assert g.comp._stamp_pending is None
