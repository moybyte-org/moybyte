"""The console over a compositor that carries the pointer as its own plane
(native/moy_glass/moy_cursor.h, the P4s'): the console draws no cursor and
repaints nothing for a move, binds the plane and hands it the shape the
pointer's place asks."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from runtime import host_app, pointers  # noqa: E402
from ws_helpers import build_desktop_ws, quiesce  # noqa: E402

DT = 1 / 30


class Plane:
    """A compositor's plane verbs, recorded."""

    def __init__(self, ws):
        self.size_wh = (ws.sys_canvas.w, ws.sys_canvas.h)
        self.bound = []
        self.sprites = []

    def size(self):
        return self.size_wh

    def cursor_on(self, p):
        self.bound.append(p)

    def cursor_sprite(self, *a):
        self.sprites.append(a)


def _desk(tmp_path, plane=True):
    ws = build_desktop_ws(tmp_path)
    pl = Plane(ws)
    if plane:
        ws._plane = pl
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    return ws, d, pl


def _full_stack_frames(ws, monkeypatch):
    """How many frames from here take the WM's full stack."""
    wm = ws.wm
    n = [0]
    pick = wm.draw_stack

    def counted():
        got = pick()
        if got is wm.full_stack():
            n[0] += 1
        return got

    monkeypatch.setattr(wm, "draw_stack", counted)
    return n


def test_a_move_over_a_desk_window_repaints_nothing_where_the_plane_carries_it(
        tmp_path, monkeypatch):
    from test_files_app import _open_app
    ws, d, pl = _desk(tmp_path)
    _open_app(ws, "Files")
    for _ in range(6):
        d.frame(DT)
    quiesce(ws)
    win = ws.wm.windows[ws.wm.focus_key]
    x, y = win.x + win.w // 2, win.y + win.title_h // 2       # its title strip's middle
    d.hover(x, y)
    for _ in range(8):
        d.frame(DT)
    full = _full_stack_frames(ws, monkeypatch)
    drawn = ws.frame_state.frames_drawn
    for i in range(1, 20):
        d.hover(x + (i % 5) * 3, y)
        d.frame(DT)
    assert full[0] == 0
    assert ws.frame_state.frames_drawn == drawn
    assert pl.bound and pl.bound[-1] is ws.pointer
    assert ws.pointer_box() is None and not ws.pointer_owes() and not ws.cursor_drawn()


def test_without_the_plane_a_visible_cursor_still_draws_and_repaints(tmp_path):
    ws, d, _pl = _desk(tmp_path, plane=False)
    quiesce(ws)
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    ws.pointer.move(1, 1)                       # a trackball's: shown
    d.frame(DT)
    drawn = ws.frame_state.frames_drawn
    ws.pointer.move(3, 0)
    d.frame(DT)
    assert ws.cursor_drawn() and ws.pointer_box() is not None
    assert ws.frame_state.frames_drawn == drawn + 1
    assert (w, h) == ws.panel_wh


def test_the_plane_wears_the_shape_where_the_pointer_stands(tmp_path):
    ws, d, pl = _desk(tmp_path)
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    ws.pointer.move(1, 1)
    d.hover(w // 2, h // 2)
    for _ in range(3):
        ws.pointer.move(1, 0)                   # shown, on the desk's ground
        d.frame(DT)
    assert pl.sprites, "the arrow, handed once"
    n = len(pl.sprites)
    for i in range(5):
        ws.pointer.move(1, 0)
        d.frame(DT)
    assert len(pl.sprites) == n, "the same shape: no new sprite"
    fam, px = ws.look.pointer_at(ws.look.effective_chrome_scale())
    arrow = pointers.box(fam, "arrow", 0, 0, px)
    got = pl.sprites[-1]
    assert (got[3], got[4]) == (min(arrow[2], 64), min(arrow[3], 64))
    assert (got[5], got[6]) == (-arrow[0], -arrow[1])
    assert len(got[0]) == len(got[1]) == got[2] * got[4] * 2


def test_the_plane_is_off_over_the_boot_logo(tmp_path):
    ws, d, pl = _desk(tmp_path)
    ws.splash_until = 10 ** 9
    ws.frame(DT)
    assert pl.bound[-1] is None
    ws.splash_until = None
    ws.frame(DT)
    assert pl.bound[-1] is ws.pointer
