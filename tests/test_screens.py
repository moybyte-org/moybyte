"""Full-screen switching (runtime/shell/screens.py, owner 2026-12-06): the
desk, then each full-screen window, is a screen; Super+Left and
Super+Right, the console's key held with a pad's L or R, a sideways swipe
along the top bar and the bar's indicator step between them; a handheld's
running apps are its screens; the slide between two screens leaves every
buffer as a cut would."""

from pathlib import Path

import pytest

from runtime import app_perms, moy_carts
from runtime import moy_input as mi
from runtime import ui_draw
from ws_helpers import (build_desktop_ws, build_ws, hold_ticks, make_drv, no_unlock_banner, open_calc,
                        open_cart, settle_badges)

_DT = 1 / 30
_NOW = [100000]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    hold_ticks(monkeypatch, _NOW)
    yield


def _frames(ws, drv, n=4):
    for _ in range(n):
        _NOW[0] += 33
        drv.frame(_DT)


def _desk(tmp_path, slide=None, **kw):
    ws = build_desktop_ws(tmp_path, **kw)
    no_unlock_banner(ws)
    settle_badges(ws)
    ws.bar_layer.clock_text = lambda: "10:30"
    ws.wallpaper.is_animating = lambda dt: False
    ws.toast_until = 0
    ws.home.open_desk()
    ws.wm.root_canvas.SLIDE_MS = slide       # (a windowed host slides as a P4 does)
    drv = make_drv(ws)
    _frames(ws, drv)
    return ws, drv


def _full(ws, drv, app):
    if app == "settings":
        ws.open_settings()
    else:
        ws.spine.open_app(ws.app(app))
    _frames(ws, drv)
    win = ws.wm.windows[app]
    if win.saved is None:
        ws.wm.toggle_max(win)
    _frames(ws, drv)
    return win


def _two(tmp_path, slide=None, **kw):
    ws, drv = _desk(tmp_path, slide, **kw)
    a = _full(ws, drv, "settings")
    b = _full(ws, drv, "files")
    return ws, drv, a, b


def _super(drv, code):
    drv.key_down(code, mi.SUPER)
    drv.key_up(code, mi.SUPER)
    drv.set_mods(0, tap=False)


def test_the_desk_then_each_full_screen_window_in_order(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    sc = ws.screens
    assert sc.order() == [a, b] and sc.count() == 3
    assert sc.current() == 2 and ws.wm.screen_now() is b
    assert sc.rows() == (("home", False), ("settings", False), ("files", True))
    _super(drv, mi.KEY_LEFT)
    _frames(ws, drv)
    assert sc.current() == 1 and ws.wm.focus_key == "settings"
    assert b.minimized and not a.minimized
    _super(drv, mi.KEY_LEFT)
    _frames(ws, drv)
    assert sc.current() == 0 and a.minimized and b.minimized
    _super(drv, mi.KEY_LEFT)                 # the ends do not wrap
    _frames(ws, drv)
    assert sc.current() == 0
    _super(drv, mi.KEY_RIGHT)
    _frames(ws, drv)
    assert sc.current() == 1 and not a.minimized and b.minimized
    # the order is the screens' own: a window shown again keeps its place
    assert sc.order() == [a, b]


def test_a_window_out_of_full_screen_leaves_the_screens(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    ws.wm.toggle_max(b)
    _frames(ws, drv)
    assert ws.screens.order() == [a] and ws.screens.current() == 1      # a shows under it
    ws.wm.toggle_max(a)
    _frames(ws, drv)
    assert ws.screens.order() == [] and ws.screens.rows() == ()


def test_the_bar_and_the_row_show_the_indicator_and_a_tap_jumps(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    btns = ws.wm.frame_buttons(b)
    names = [n for n, _r, _s in btns]
    assert names[:3] == ["screen0", "screen1", "screen2"] and "min" in names
    r = btns[1][1]
    drv.click(r[0] + r[2] // 2, r[1] + r[3] // 2)
    _frames(ws, drv)
    assert ws.screens.current() == 1
    r = ws.wm.frame_buttons(a)[0][1]
    drv.click(r[0] + r[2] // 2, r[1] + r[3] // 2)
    _frames(ws, drv)
    assert ws.screens.current() == 0
    got = ws.bar_layer.cell("desk", "screens")
    assert got is not None
    bar, cell = got
    n = len(ws.screens.rows())
    x = bar[1][0] + cell[0] + cell[2] * 5 // (2 * n)        # the third icon's middle
    drv.click(x, bar[1][1] + cell[1] + cell[3] // 2)
    _frames(ws, drv)
    assert ws.screens.current() == 2


def _ink(cv, r):
    """The box the ink in rect `r` of `cv` takes: every pixel not its
    top-left corner's ground."""
    rgb = bytes(cv.to_rgb888())

    def at(x, y):
        i = (y * cv.w + x) * 3
        return rgb[i:i + 3]
    ground = at(r[0], r[1])
    xs, ys = [], []
    for y in range(r[1], r[1] + r[3]):
        for x in range(r[0], r[0] + r[2]):
            if at(x, y) != ground:
                xs.append(x)
                ys.append(y)
    return (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def test_a_full_screen_row_is_the_desks_bar_in_size(tmp_path):
    """The owner, 2026-12-06: the bar kept no one size between the desk and
    a full-screen app. The row stands where the bar does, as tall, and its
    icons are the bar's (`wm_strip`'s page is a bar there), the indicator's
    the same on both."""
    ws, drv = _desk(tmp_path, panel_diagonal_in=7.0)
    a = _full(ws, drv, "settings")
    _full(ws, drv, "files")
    _full(ws, drv, "handbook")
    ws.screens.go(0)
    _frames(ws, drv)
    bar, cell = ws.bar_layer.cell("desk", "screens")
    import bar_engine
    r = bar_engine._PAGE[0].rect_of("3/screen")     # Handbook's: no neighbour of it marked
    on_bar = _ink(ws.wm.root_canvas, (r[0], bar[1][1] + cell[1], r[2], cell[3]))
    ws.screens.go(1)
    _frames(ws, drv)
    assert ws.wm._row_h() == bar[1][3] and a.row == bar[1][3]
    r = dict((n, r) for n, r, _s in ws.wm.frame_buttons(a))["screen3"]
    assert _ink(ws.wm.root_canvas, (r[0], r[1] + cell[1], r[2], cell[3])) == on_bar
    close = dict((n, r) for n, r, _s in ws.wm.frame_buttons(a))["close"]
    assert max(_ink(ws.wm.root_canvas, (close[0], close[1] + cell[1], close[2], cell[3]))) <= 16


def test_one_screen_shows_no_indicator(tmp_path):
    ws, drv = _desk(tmp_path)
    assert ws.screens.rows() == ()
    assert ws.bar_layer.cell("desk", "screens") is None


def test_the_indicator_yields_first_on_a_narrow_bar(tmp_path):
    from runtime import bar_layer
    assert bar_layer._YIELD[0] == "screens"
    ws, drv, a, b = _two(tmp_path)
    ws.screens.go(0)
    _frames(ws, drv)
    assert ws.bar_layer.cell("desk", "screens") is not None
    packed = ws.layout.bars_without(("screens",))
    assert all(c[0] != "screens" for bar in packed for c in bar[3])


def test_start_held_with_a_pads_shoulder_steps_and_opens_nothing(tmp_path):
    ws, drv, a, b = _two(tmp_path, pad=True)
    drv.hold("start", True)
    drv.press("start")
    _frames(ws, drv, 1)
    drv.type_char(ord("q"))                  # a pad's L types the tab key
    _frames(ws, drv, 2)
    assert ws.screens.current() == 1
    drv.type_char(ord("q"))                  # still held: each one steps
    _frames(ws, drv, 1)
    assert ws.screens.current() == 0
    _NOW[0] += 800                           # past the task manager's hold
    _frames(ws, drv, 2)
    drv.hold("start", False)
    _frames(ws, drv, 2)
    assert not ws.wm.stack.has(ws.tasks_layer.id) and "tasks" not in ws.wm.windows
    assert not ws.sysmenu.open
    drv.type_char(ord("e"))                  # let go: E is E again
    _frames(ws, drv, 1)
    assert ws.screens.current() == 0


def test_a_sideways_swipe_along_the_top_bar_steps_and_taps_nothing(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    y = ws.wm.bar_band()[1] + 4
    hits = []
    was = ws.wm._strip_do
    ws.wm._strip_do = lambda *a: hits.append(a)
    drv.touch(600, y)
    _frames(ws, drv, 1)
    for x in (580, 540, 480, 420):
        drv.touch_drag(x, y)
        _frames(ws, drv, 1)
    drv.touch_up()
    _frames(ws, drv, 2)
    ws.wm._strip_do = was
    assert ws.screens.current() == 1 and hits == []      # a swipe left shows the one before
    assert not ui_draw.TAKEN[0]


def test_a_swipe_off_the_bar_is_the_surfaces(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    drv.touch(600, 300)
    _frames(ws, drv, 1)
    for x in (560, 480, 400):
        drv.touch_drag(x, 300)
        _frames(ws, drv, 1)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert ws.screens.current() == 2


def _hand(tmp_path):
    ws = build_ws(tmp_path)
    no_unlock_banner(ws)
    drv = make_drv(ws)
    _frames(ws, drv)
    return ws, drv


def test_a_handhelds_running_apps_are_its_screens(tmp_path):
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    _frames(ws, drv)
    sc = ws.screens
    star = ws.run
    assert sc.order() == [star] and sc.current() == 1
    assert ws.procs.minimise()               # the pause card's Minimise: home
    _frames(ws, drv)
    open_cart(ws, "Brick Siege")
    _frames(ws, drv)
    brick = ws.run
    assert sc.order() == [star, brick] and sc.current() == 2
    assert sc.rows() == (("home", False), ("game", False), ("game", True))
    _super(drv, mi.KEY_LEFT)
    _frames(ws, drv)
    assert ws.run is star and sc.current() == 1 and sc.order() == [star, brick]
    assert ws.cart["title"] == "Star Catcher"
    _super(drv, mi.KEY_LEFT)
    _frames(ws, drv)
    assert sc.current() == 0 and ws.wm.top_kind() == "launcher"
    _super(drv, mi.KEY_RIGHT)
    _frames(ws, drv)
    _super(drv, mi.KEY_RIGHT)
    _frames(ws, drv)
    assert ws.run is brick and sc.current() == 2


def test_the_logs_current_process_follows_the_front_run(tmp_path):
    """What a run's end frees is filed under the log's current process, so
    that is the front run's: the shell's at home, the run Switch to brings
    forward, and never a run a close ended."""
    import moy_log
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    _frames(ws, drv)
    star = ws.run.player
    assert moy_log.current() == star.pid
    assert ws.procs.minimise()
    _frames(ws, drv)
    assert moy_log.current() == moy_log.SHELL
    open_cart(ws, "Brick Siege")
    _frames(ws, drv)
    brick = ws.run.player
    assert moy_log.current() == brick.pid != star.pid
    assert ws.procs.screen_go(star.run)          # Switch to
    _frames(ws, drv)
    assert ws.run.player is star and moy_log.current() == star.pid
    (p,) = ws.procs.list
    assert p.player is brick
    ws.procs.close(p)
    _frames(ws, drv)
    assert moy_log.current() == star.pid
    ws.spine.exit_to_caller()
    _frames(ws, drv)
    assert moy_log.current() == moy_log.SHELL


def test_the_screens_allocate_nothing_on_a_still_frame(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    import tracemalloc
    sc = ws.screens
    sc.tick()
    tracemalloc.start()
    try:
        before = tracemalloc.take_snapshot()
        for _ in range(20):
            sc.tick()
        after = tracemalloc.take_snapshot()
    finally:
        tracemalloc.stop()
    grown = [d for d in after.compare_to(before, "lineno")
             if d.size_diff > 0
             and d.traceback[0].filename.replace("\\", "/").endswith("/shell/screens.py")]
    assert grown == []


# -- the slide ------------------------------------------------------------------

class _Ring:
    """A desk's root presenting `bufs` buffers in turn, as tests/test_wm_records.py's
    Pair does: what each painted frame left is the glass, the buffer the
    next frame draws into the one `bufs` frames back."""

    def __init__(self, ws, bufs):
        self.ws = ws
        self.bufs = bufs
        root = ws.wm.root_canvas
        root.RETAINED_FRAMES = bufs
        self.held = [bytes(root._buf)]

    def after(self, k):
        ws = self.ws
        if ws.frame_state.frames_drawn == k or self.bufs < 2:
            return
        root = ws.wm.root_canvas
        h = self.held
        h.append(bytes(root._buf))
        root._comp.last = h[-1]
        root._buf[:] = h[-self.bufs] if len(h) > self.bufs else h[0]
        del h[:-self.bufs]

    def glass(self):
        return self.held[-1] if self.bufs > 1 else bytes(self.ws.wm.root_canvas._buf)


def _ringed(ws, drv, ring, n=1):
    for _ in range(n):
        _NOW[0] += 33
        k = ws.frame_state.frames_drawn
        drv.frame(_DT)
        ring.after(k)


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("to", (1, 0))
def test_after_a_slide_every_buffer_is_what_a_cut_leaves(tmp_path, bufs, to):
    ws, drv, a, b = _two(tmp_path / "slide", slide=200)
    tw, tdrv, ta, tb = _two(tmp_path / "cut")
    rs, rt = _Ring(ws, bufs), _Ring(tw, bufs)
    for _ in range(6):
        _ringed(ws, drv, rs)
        _ringed(tw, tdrv, rt)
    assert rs.glass() == rt.glass()
    ws.screens.go(to)
    tw.screens.go(to)
    sl = ws.screens.slide
    assert sl.phase == 1 and tw.screens.slide.phase == 0
    slid = 0
    while sl.phase:
        _ringed(ws, drv, rs)
        _ringed(tw, tdrv, rt)
        slid += 1
        assert slid < 40
    assert slid >= 4 and sl.out is None and sl.inc is None
    for _ in range(8):
        _ringed(ws, drv, rs)
        _ringed(tw, tdrv, rt)
        assert rs.glass() == rt.glass()


def _calc_and_full(tmp_path, slide, whole):
    """A desk holding Calc's window and Settings full screen, Settings
    showing; `whole`: its desk renders whole every frame, never restored
    from the drag's backdrop cache."""
    ws, drv = _desk(tmp_path, slide, panel_diagonal_in=7.0)
    ws.wm.backdrop_disabled = whole
    open_calc(ws)
    _frames(ws, drv)
    _full(ws, drv, "settings")
    return ws, drv


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_window_dragged_after_a_slide_shows_a_whole_repaint(tmp_path, bufs):
    """The slide's end voids what every buffer held (`glass_void`), and the
    drag that follows restores the desk under the window's trail from the
    cache in each buffer: every frame of it, held, released and at rest, is
    the glass a desk drawn whole every frame shows."""
    ws, drv = _calc_and_full(tmp_path / "slide", 200, False)
    tw, tdrv = _calc_and_full(tmp_path / "whole", None, True)
    rs, rt = _Ring(ws, bufs), _Ring(tw, bufs)
    ws.screens.go(0)
    tw.screens.go(0)
    while ws.screens.slide.phase:
        _ringed(ws, drv, rs)
    _ringed(tw, tdrv, rt)
    for _ in range(6):
        _ringed(ws, drv, rs)
        _ringed(tw, tdrv, rt)
    assert rs.glass() == rt.glass()
    win = ws.wm.windows["desktop"]
    x0, y0 = win.x, win.y
    gx, gy = win.x + win.w // 2, win.y + win.title_h // 2
    for d in (drv, tdrv):
        d.touch(gx, gy)
    steps = [(gx - 60 * i // 8, gy + 40 * i // 8) for i in range(1, 9)]
    for at in steps + [None] * 6:
        for d in (drv, tdrv):
            if at is None:
                d.touch_up()
            else:
                d.touch_drag(at[0], at[1])
        _ringed(ws, drv, rs)
        _ringed(tw, tdrv, rt)
        assert rs.glass() == rt.glass()
    assert win.x < x0 and win.y > y0             # the drag moved it


def test_the_slide_moves_the_two_frames_across(tmp_path):
    ws, drv, a, b = _two(tmp_path, slide=200)
    root = ws.wm.root_canvas
    out = bytes(root._buf)
    ws.screens.go(1)
    _NOW[0] += 33
    drv.frame(_DT)                           # the incoming frame, held; the slide's first step
    sl = ws.screens.slide
    assert sl.phase == 2
    inc = bytes(sl.inc._buf)
    assert inc != out
    _NOW[0] += 100
    drv.frame(_DT)
    mid = bytes(root._buf)
    w = root.w
    off = w * 3 // 4                         # half its time: three quarters of the way, eased
    for y in (40, 300, 590):
        row = y * w * 2
        # moving to the screen before: the incoming frame comes in from the
        # left, the outgoing one slides right
        assert mid[row:row + off * 2] == inc[row + (w - off) * 2:row + w * 2]
        assert mid[row + off * 2:row + w * 2] == out[row:row + (w - off) * 2]


def test_a_board_with_no_slide_cuts(tmp_path):
    ws, drv, a, b = _two(tmp_path)
    ws.screens.go(1)
    assert ws.screens.slide.phase == 0 and ws.screens.current() == 1


def test_the_wide_p4s_slide_and_the_rest_cut():
    """The slide is a board's (board.toml `[canvas] slide_ms`): the Waveshare
    and the Elecrow name one; the Guition, whose slide is rotated onto
    portrait glass, and the handhelds cut. The P4 canvas names none of its
    own, and the windowed host slides as the Waveshare it simulates."""
    from device import device_canvas, p4_canvas
    from runtime.host import host_app
    from tools import board_config
    assert device_canvas.DeviceCanvas.SLIDE_MS is None
    assert "SLIDE_MS" not in vars(p4_canvas.P4SystemCanvas)
    firmware = Path(__file__).resolve().parent.parent / "firmware"
    slides = {d.name: board_config.board_values(d)["SLIDE_MS"]
              for d in sorted(firmware.iterdir()) if (d / "board.toml").exists()}
    assert {b for b, ms in slides.items() if ms} == {
        "esp32_p4_wifi6_touch_lcd_7b", "elecrow_crowpanel_p4_10_1"}
    assert host_app.board_values(host_app.WINDOWED_BOARD)["SLIDE_MS"] == slides[
        "esp32_p4_wifi6_touch_lcd_7b"]


def _projects_full(tmp_path):
    """The desk with Settings full screen, then Projects full screen on a
    project's card."""
    ws, drv = _desk(tmp_path, panel_diagonal_in=7.0)
    s = _full(ws, drv, "settings")
    ws.home.open_projects()
    _frames(ws, drv)
    p = ws.wm.windows["projects"]
    if p.saved is None:
        ws.wm.toggle_max(p)
    _frames(ws, drv)
    g = ws.projects_grid
    g.sel = next(i for i, it in enumerate(g.items) if it.get("path"))
    return ws, drv, s, g.selected()


def test_projects_hands_its_screen_to_the_editor_it_opens(tmp_path):
    """The owner, 2026-12-06: a full-screen Projects opening a project
    leaves one screen, the Editor's, where Projects' was."""
    ws, drv, s, card = _projects_full(tmp_path)
    assert [w.kind for w in ws.screens.order()] == ["settings", "projects"]
    ws.home.change_selected(ws.projects_grid)
    _frames(ws, drv)
    e = ws.wm.windows["menu"]
    assert "projects" not in ws.wm.windows
    assert ws.screens.order() == [s, e] and e.saved is not None
    assert ws.wm.focus_key == "menu" and ws.screens.current() == 2
    assert [n for n, _r, _s in ws.wm.frame_buttons(e)][0] == "back"   # the way back shows


@pytest.mark.parametrize("how", ["esc", "b", "chevron", "close"])
def test_the_editors_back_gives_the_screen_to_projects_again(tmp_path, how):
    ws, drv, s, card = _projects_full(tmp_path)
    ws.home.change_selected(ws.projects_grid)
    _frames(ws, drv)
    e = ws.wm.windows["menu"]
    if how == "esc":
        drv.escape()
    elif how == "b":
        drv.press("b")
    else:
        r = dict((n, r) for n, r, _s in ws.wm.frame_buttons(e))["back" if how == "chevron" else "close"]
        drv.click(r[0] + r[2] // 2, r[1] + r[3] // 2)
    _frames(ws, drv)
    p = ws.wm.windows.get("projects")
    assert "menu" not in ws.wm.windows and p is not None and p.saved is not None
    assert ws.screens.order() == [s, p] and ws.wm.focus_key == "projects"
    assert ws.projects_grid.tab == "make" and ws.projects_grid.selected() is card


def test_a_windowed_projects_keeps_its_window_beside_the_editor(tmp_path):
    ws, drv = _desk(tmp_path, panel_diagonal_in=7.0)
    ws.home.open_projects()
    _frames(ws, drv)
    p = ws.wm.windows["projects"]
    if p.saved is not None:
        ws.wm.toggle_max(p)
        _frames(ws, drv)
    g = ws.projects_grid
    g.sel = next(i for i, it in enumerate(g.items) if it.get("path"))
    ws.home.change_selected(g)
    _frames(ws, drv)
    assert "projects" in ws.wm.windows and "menu" in ws.wm.windows
    assert "back" not in [n for n, _r, _s in ws.wm.frame_buttons(ws.wm.windows["menu"])]


GAME = {"python": "def _init():\n    pmem(0, 0)\n"
                  "def _update(dt):\n"
                  "    for b in ('right', 'down'):\n"
                  "        if btnp(b): pmem(0, pmem(0) + 1)\n"
                  "    t = touch()\n"
                  "    if t and t[2] and pmem(1) == 0: pmem(1, 1)\n"
                  "def _draw(): cls(1)\n",
        "lua": "function _update()\n"
               " for b in all({'right','down'}) do if btnp(b) then pmem(0,pmem(0)+1) end end\n"
               " local x,y,down=touch() if down and pmem(1)==0 then pmem(1,1) end\n"
               "end\n"
               "function all(t) local i=0 return function() i=i+1 return t[i] end end\n"
               "function _draw() cls(1) end\n"}


def _sliding(ws, drv, to):
    """The slide to screen `to`, its incoming frame drawn and held."""
    ws.screens.go(to)
    _frames(ws, drv, 1)
    assert ws.screens.slide.phase == 2


def _key_down(drv):
    drv.key_down(mi.KEY_DOWN)
    drv.key_up(mi.KEY_DOWN)


@pytest.mark.parametrize("press", (_key_down, lambda drv: drv.press("down")), ids=("keyboard", "pad"))
def test_a_page_hears_a_key_pressed_as_its_screen_slides_in(tmp_path, press):
    """A page acts on its keys in the frame that draws it, and a slide's
    frames draw no page: a press ends the slide."""
    seen = {}
    for slide in (None, 200):
        ws, drv, a, b = _two(tmp_path / str(slide), slide=slide)
        ws.screens.go(0)
        _frames(ws, drv, 12)
        e = ws.app("files").engine
        if slide:
            _sliding(ws, drv, 2)
        else:
            ws.screens.go(2)
            _frames(ws, drv, 1)
        got = seen[slide] = [e.focused_id()]
        for _ in range(2):
            press(drv)
            _frames(ws, drv, 2)
            got.append(e.focused_id())
        _frames(ws, drv, 8)
        assert e.focused_id() == got[-1]
    assert seen[200] == seen[None] and len(set(seen[None])) == 3, seen


@pytest.mark.parametrize("runtime", sorted(GAME))
def test_a_game_hears_what_is_pressed_as_its_screen_slides_in(tmp_path, runtime):
    ws, drv = _desk(tmp_path, 200)
    lua = {} if runtime == "python" else {"runtime": "lua", "main": "main.lua"}
    moy_carts.create("Hears", ws.carts_root, src=GAME[runtime], type="game", format="moy-1", **lua)
    ws.carts.rescan()
    app_perms.made_here(ws, next(c for c in ws.carts.all if c.get("title") == "Hears"))
    open_cart(ws, "Hears")
    _frames(ws, drv, 6)

    def cells():
        ws.run.player._pmem_flush()
        return tuple(ws.run.project.pmem.values()[:2])
    for press, want in ((lambda: drv.press("right"), (1, 0)), (lambda: drv.press("down"), (2, 0)),
                        (lambda: drv.click(500, 300), (2, 1))):
        ws.screens.go(0)
        _frames(ws, drv, 12)
        _sliding(ws, drv, 1)
        press()
        _frames(ws, drv, 6)
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        assert cells() == want


def test_a_slide_nothing_is_pressed_in_runs_its_length(tmp_path):
    """The key that switched the screens is down through the slide: held, it
    is no press."""
    ws, drv, a, b = _two(tmp_path, slide=200)
    drv.key_down(mi.KEY_LEFT, mi.SUPER)
    n = 0
    _frames(ws, drv, 1)
    while ws.screens.slide.phase:
        _frames(ws, drv, 1)
        n += 1
    drv.key_up(mi.KEY_LEFT, mi.SUPER)
    assert n >= 5, n
