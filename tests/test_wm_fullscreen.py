"""Full screen: what maximise means on the desk (the owner's E-05,
docs/media/look_2026-10/MAXIMISE_VARIANTS.md's V2).

A maximised window takes the whole glass: no bar, no chips, no strip, no
frame. Its row is the top of the glass -- the app's own band where its
content draws one, the band's ground under the WM's row otherwise -- with
the window's icon and title at its head and minimise, restore and close at
its right, the controls every strip draws. Leaving is the corner's restore
or F11 (the `full` button), never Esc; a restore puts the window back
exactly where it was. A game's window is the game alone, at the largest
whole scale that leaves the corner's controls clear, on black. The state
is remembered per board (`win_full`), and the Editor opens full screen the
first time (E-04)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from ws_helpers import build_desktop_ws, open_calc, open_cart, settle_badges  # noqa: E402

DT = 1 / 30
_TAP_FLOOR = 32


def _desk(tmp_path, size=(1024, 600), restored_editor=False):
    """The P4 as shipped (the Moy look, font scale 1 on 7-inch glass), on
    the desk."""
    ws = build_desktop_ws(tmp_path, sys_size=size, font_scale=1, panel_diagonal_in=7.0)
    ws.look.set_theme("moy", persist=False, variant="light")
    if restored_editor:
        ws.system.set("win_full", {"menu": False})
    ws.home.open_desk()
    _frames(ws)
    return ws


def _frames(ws, n=3):
    for _ in range(n):
        if ws.pointer is not None:
            ws.pointer.visible = False
        settle_badges(ws)
        ws.toast_until = 0
        ws.show_fps = False
        ws.mark_dirty()
        ws.frame(DT)


def _drv(ws):
    from runtime import host_app
    return host_app.ConsoleDriver(ws)


def _tap(ws, drv, x, y):
    drv.click(x, y)
    drv.frame(DT)
    _frames(ws, 2)


def _open(ws, app):
    """App `app`'s window; Calc's, a cart's run window."""
    if app == "calc":
        open_calc(ws)
        _frames(ws)
        return ws.wm.windows["desktop"]
    ws.spine.open_app(ws.app(app))
    _frames(ws)
    return ws.wm.windows[app]


def _btn(ws, win, name):
    return dict(ws.wm._strip_buttons(win))[name]


def _centre(r):
    return r[0] + r[2] // 2, r[1] + r[3] // 2


def _px(cv, x, y):
    i = (y * cv.w + x) * 2
    return cv._buf[i] << 8 | cv._buf[i + 1]


def test_the_strip_control_enters_and_the_corner_restore_leaves(tmp_path):
    ws = _desk(tmp_path)
    drv = _drv(ws)
    win = _open(ws, "files")
    was = (win.x, win.y, win.w, win.h)
    _tap(ws, drv, *_centre(_btn(ws, win, "max")))
    assert win.full() and (win.x, win.y, win.w, win.h) == (0, 0, 1024, 600)
    assert ws.wm.full_cover() == ws.wm.z_order.index("files")
    # the row above the content: Files draws no band of its own
    assert win.row == ws.wm._row_h() == 40
    assert win.content_rect() == (0, 40, 1024, 560)
    assert (win.buf.w, win.buf.h) == (1024, 560)
    assert win.ctx.layout.w == 1024 and win.ctx.layout.h == 560
    # the corner's controls: minimise, restore and close, right to left
    names = [n for n, _r in ws.wm._strip_buttons(win)]
    assert names[:3] == ["close", "max", "min"]
    for _n, r in ws.wm._strip_buttons(win):
        assert r[1] >= 0 and r[1] + r[3] <= 40
    _tap(ws, drv, *_centre(_btn(ws, win, "max")))
    assert not win.full() and (win.x, win.y, win.w, win.h) == was   # unchanged
    assert ws.wm.full_cover() == -1


def test_f11_toggles_and_esc_never_leaves(tmp_path):
    ws = _desk(tmp_path)
    drv = _drv(ws)
    win = _open(ws, "calc")
    was = (win.x, win.y, win.w, win.h)
    drv.full_key()                        # the host's and the page's F11
    drv.frame(DT)
    assert win.full()
    drv.press("b")                        # B: the app's
    drv.frame(DT)
    assert win.full()
    drv.escape()                          # Esc: the host's back, the app's
    drv.frame(DT)
    assert win.full()
    drv.full_key()
    drv.frame(DT)
    assert not win.full() and (win.x, win.y, win.w, win.h) == was


class _Keys:
    """A frame's input that pressed `name` alone."""

    last_key = 0
    text_mode = False

    def __init__(self, name):
        self.name = name

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name, player=None):
        return name == self.name

    def held(self, name, player=None):
        return False


def test_a_keyboard_s_full_button_toggles_the_focused_window(tmp_path):
    """A board's keyboards press the `full` button (a BLE keyboard's F11):
    the windows' key route answers it before the window's content."""
    ws = _desk(tmp_path)
    win = _open(ws, "handbook")
    assert ws.wm._route_key(_Keys("full")) and win.full()
    ws.wm._route_key(_Keys("stop"))       # a keyboard's Esc: never leaves
    assert win.full()
    assert ws.wm._route_key(_Keys("full")) and not win.full()


def test_a_ble_keyboard_s_f11_is_the_full_button():
    from test_input_sources import _Ble, device_input
    inp = device_input.InputState()
    inp.text_mode = False
    ble = _Ble(inp)
    ble.press(0x44)                       # F11
    ble.poll()
    inp.begin_frame()
    assert inp.pressed("full") and inp.last_key == 0


def test_the_bar_and_its_chips_are_hidden_and_the_desk_is_not_drawn(tmp_path, monkeypatch):
    ws = _desk(tmp_path)
    win = _open(ws, "files")
    ws.wm.toggle_max(win)
    _frames(ws)
    drawn = []
    real = ws.bar_layer.draw_status_strip
    monkeypatch.setattr(ws.bar_layer, "draw_status_strip",
                        lambda where: (drawn.append(where), real(where)))
    chips = []
    monkeypatch.setattr(ws.wm, "_draw_taskbar_chips", lambda quiet=False: chips.append(1))
    desk = []
    bd = ws.wm._backdrop_layer
    monkeypatch.setattr(bd, "_draw_desktop", lambda dt: desk.append(1))
    _frames(ws, 4)
    assert "desk" not in drawn and not chips and not desk
    # a tap where a chip was is the row's, not the chip's
    for _k, rect, _label in ws.wm.chip_rects():
        assert ws.wm._win_at(*_centre(rect)) == "files"
    # the glass's top row is the band's ground, the bar's colours nowhere
    sc = ws.wm.root_canvas
    band = _px(sc, 600, 4)
    assert all(_px(sc, x, 4) == band for x in range(200, 800, 50))
    ws.wm.toggle_max(win)
    _frames(ws)
    assert chips and (desk or "desk" in drawn)


def test_windows_under_a_full_screen_one_are_not_drawn(tmp_path, monkeypatch):
    ws = _desk(tmp_path)
    _open(ws, "handbook")
    win = _open(ws, "files")
    ws.wm.toggle_max(win)
    _frames(ws)
    seen = []
    real = ws.wm._draw_app_window
    monkeypatch.setattr(ws.wm, "_draw_app_window",
                        lambda w, f, dt: (seen.append(w.kind), real(w, f, dt)))
    _frames(ws, 4)
    assert "handbook" not in seen and "files" in seen


@pytest.mark.parametrize("name", ["min", "max", "close"])
def test_the_corner_controls_take_a_tap_32_pixels_wide_and_tall(tmp_path, name):
    ws = _desk(tmp_path)
    win = _open(ws, "files")
    ws.wm.toggle_max(win)
    _frames(ws)
    cx, cy = _centre(_btn(ws, win, name))
    hit = ws.wm._strip_button_hit
    xs = [x for x in range(cx - 40, cx + 41) if hit(win, x, cy) == name]
    ys = [y for y in range(0, 80) if hit(win, cx, y) == name]
    assert len(xs) >= _TAP_FLOOR and xs == list(range(xs[0], xs[-1] + 1)), xs
    assert len(ys) >= _TAP_FLOOR and ys[0] == 0, ys


def test_the_corner_minimises_and_closes(tmp_path):
    ws = _desk(tmp_path)
    drv = _drv(ws)
    win = _open(ws, "files")
    ws.wm.toggle_max(win)
    _frames(ws)
    _tap(ws, drv, *_centre(_btn(ws, win, "min")))
    assert win.minimized and ws.wm.full_cover() == -1     # the bar is back
    ws.wm.chip_tap("files")                               # its chip: full screen again
    _frames(ws)
    assert not win.minimized and win.full() and ws.wm.full_cover() >= 0
    _tap(ws, drv, *_centre(_btn(ws, win, "close")))
    assert "files" not in ws.wm.windows


def test_a_band_app_s_band_is_its_row(tmp_path):
    """The Editor full screen: its content takes the glass, its band is the
    row, and the band's zone lies between the title slot and the corner."""
    ws = _desk(tmp_path)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    _frames(ws)
    wm = ws.wm
    win = wm.windows["menu"]
    assert win.full(), "the Editor opens full screen the first time (E-04)"
    assert win.row == 0 and win.content_rect() == (0, 0, 1024, 600)
    wm.install_window(win.ctx, win)
    try:
        x0, x1 = wm.band_span()
        bar = win.ctx.layout.bars[0]
        zone = ws.bar_layer.lent_zone("menu", bar)
    finally:
        wm.install_window(wm.root_ctx)
    assert zone[0] == x0 and zone[0] + zone[2] == x1
    assert x0 == 16 + 144                          # the title slot at 1024
    assert x1 < min(r[0] for _n, r in wm._strip_buttons(win))
    assert wm._full_title(win) == "Star Catcher"
    assert wm.band_span() is None                  # the root's layouts: no row


def test_full_screen_is_remembered_per_board(tmp_path):
    ws = _desk(tmp_path)
    win = _open(ws, "files")
    ws.wm.toggle_max(win)
    assert ws.system.get("win_full")["files"] is True
    ws.wm.close_window_kind("files")
    _frames(ws)
    win = _open(ws, "files")
    assert win.full() and (win.x, win.y, win.w, win.h) == (0, 0, 1024, 600)
    ws.wm.toggle_max(win)
    assert ws.system.get("win_full")["files"] is False
    ws.wm.close_window_kind("files")
    _frames(ws)
    assert not _open(ws, "files").full()


def test_a_restored_editor_stays_restored(tmp_path):
    ws = _desk(tmp_path, restored_editor=True)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    _frames(ws)
    assert not ws.wm.windows["menu"].full()


@pytest.mark.parametrize("size,scale", [((1024, 600), 2), ((1280, 800), 3)])
def test_a_desk_play_is_full_screen_the_game_alone(tmp_path, size, scale):
    """Play on the desk is full screen (owner, 2026-10-31): the game alone
    at the largest whole scale the glass holds, on black, with no row and
    no window buttons; a tap in the corner is the game's, never a
    control's."""
    ws = _desk(tmp_path, size)
    open_cart(ws, "Star Catcher")
    _frames(ws, 4)
    wm = ws.wm
    win = wm.windows["desktop"]
    assert win.full() and win.row == 0
    ox, oy, s = wm._player_view(win)
    assert s == scale
    assert wm._strip_buttons(win) == []
    gw, gh = ws.run.canvas.w * s, ws.run.canvas.h * s
    sc = wm.root_canvas
    for x, y in ((2, 2), (size[0] - 3, 2), (2, size[1] - 3),
                 (ox - 1 if ox else 0, size[1] // 2)):
        if not (ox <= x < ox + gw and oy <= y < oy + gh):
            assert _px(sc, x, y) == 0, (x, y)
    _tap(ws, _drv(ws), size[0] - 8, 8)
    assert win.full() and "desktop" in wm.windows


def test_a_window_bound_app_cart_full_screen_is_an_app_window(tmp_path):
    """Notes runs in the player's window but is an app: full screen it takes
    the row an app's window takes -- its icon, its title, the corner's
    controls -- over content that fills the glass under the row, and wears
    no game's FPS chip."""
    ws = _desk(tmp_path)
    open_cart(ws, "Notes")
    _frames(ws)
    wm = ws.wm
    win = wm.windows["desktop"]
    assert ws.run.app_window_canvas and not win.full()
    drv = _drv(ws)
    _tap(ws, drv, *_centre(_btn(ws, win, "max")))
    assert win.full() and (win.x, win.y, win.w, win.h) == (0, 0, 1024, 600)
    assert win.row == wm._row_h() == 40
    assert win.content_rect() == (0, 40, 1024, 560)
    assert wm.app_window_content() == (1024, 560)       # the content reaches the glass's foot
    assert wm._player_view(win) == (0, 40, 1)
    assert wm._full_title(win).startswith("Notes")
    names = [n for n, _r in wm._strip_buttons(win)]
    assert names[:3] == ["close", "max", "min"]
    ws.show_fps = True
    assert not wm._fps_chip_on()
    # the row is the WM's: its head drags, the content under it does not
    assert wm._on_row_head(win, 20, 20) and not wm._on_row_head(win, 20, 60)
    _tap(ws, drv, *_centre(_btn(ws, win, "max")))
    assert not win.full() and win.row == 0


def test_a_full_screen_rows_head_is_placed_again_where_what_places_it_moves(tmp_path,
                                                                           monkeypatch):
    """The row's head cell is kept between frames (`_row_head`): asked
    again with nothing moved it is not placed again, and a title or a look
    that moved places it again -- the cell a fresh placement gives."""
    from runtime import wm_chrome
    ws = _desk(tmp_path)
    open_cart(ws, "Notes")
    _frames(ws)
    wm = ws.wm
    win = wm.windows["desktop"]
    wm.toggle_max(win)
    _frames(ws)
    head = wm_chrome._strip.head
    placed = []

    def counted(*a):
        placed.append(a[2])
        return head(*a)
    monkeypatch.setattr(wm_chrome._strip, "head", counted)

    def fresh():
        a = wm._row_args(win)
        return head(a[0], a[1], a[2], a[3], a[4], a[5], a[6], True)

    first = wm._row_head(win)
    assert wm._row_head(win) == first == fresh() and len(placed) <= 1
    n = len(placed)
    win._row_t = "Another title"
    assert wm._row_head(win) == fresh() and placed[n:] == ["Another title"]
    ws.look.look_gen += 1
    assert wm._row_head(win) == fresh() and len(placed) == n + 2


def test_a_window_bound_app_cart_shown_again_goes_on_with_no_pause_menu(tmp_path):
    """Minimised, an app cart's run is minimised as a game's is -- not
    held -- and shown again it goes on, with no pause menu
    (docs/os_2026-11/processes.md §1)."""
    ws = _desk(tmp_path)
    open_cart(ws, "Notes")
    _frames(ws)
    wm = ws.wm
    win = wm.windows["desktop"]
    wm.toggle_max(win)
    _frames(ws)
    wm.minimize(win, True)
    _frames(ws)
    assert win.minimized and not ws.run.player.pace.paused
    wm.minimize(win, False)
    _frames(ws)
    assert not ws.pause.open and not ws.run.player.pace.paused and win.full()


@pytest.mark.parametrize("kind", ["settings", "tasks"])
def test_a_page_whose_strip_is_its_title_starts_under_the_full_screen_row(tmp_path, kind):
    """Settings and the task manager lend a desk window's bar no zone: their
    title strip is the bar. Full screen that strip is the row, so the page
    starts under it, the row lying on the band's ground, as a window whose
    content draws no band does."""
    ws = _desk(tmp_path)
    ws.open_settings() if kind == "settings" else ws.open_tasks()
    _frames(ws)
    win = ws.wm.windows[kind]
    ws.wm.toggle_max(win)
    _frames(ws, 4)
    row = ws.wm._row_h()
    layer = ws.settings_layer if kind == "settings" else ws.tasks_layer
    _x, cy, _w, _h = win.content_rect()
    assert win.full() and cy + layer._content()[1] >= row, (win.content_rect(), row)
    sc = ws.wm.root_canvas
    # (the screens' indicator, the desk and this window, draws in the row:
    # its cells and the room up to the window's buttons, a marked one's face
    # wider than its cell)
    btns = ws.wm._frame_buttons(win)
    scr = [r for name, r, _right in btns if name.startswith("screen")]
    assert scr, "two screens: the row shows the indicator"
    x1 = next(r[0] for name, r, _right in btns if name == "min")
    x0 = scr[0][0] - (x1 - scr[-1][0] - scr[-1][2])
    under = {_px(sc, x, y) for y in range(row - 8, row - 2) for x in range(0, sc.w, 4)
             if not x0 <= x < x1}
    assert len(under) == 1, "the page's pixels reach into the row"
    ws.wm.toggle_max(win)
    _frames(ws)
    assert win.content_rect()[1] == win.y + 1 + win.title_h and layer._content()[1] == 0
