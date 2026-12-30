"""The desk on a glass held upright: the big Guition's own 800x1280 and a
1024x600 panel turned to 600x1024 (board.toml [panel] orientations). The
tier is the desk's either way up, and what a landscape desk lays side by side
an upright one stacks. The pixel nets are the goldens' upright rows
(tests/test_shell_goldens.py)."""

import ctypes
import subprocess
from pathlib import Path

import pytest

import test_shell_goldens as g
from runtime import editor_panes as P
from runtime import host_app, layout_base, touch_pad
from runtime.host import glass_binding
from runtime.wm import FullscreenStackWM
from ws_helpers import open_cart

ROOT = Path(__file__).resolve().parent.parent
UPRIGHT = [((800, 1280), 10.1), ((600, 1024), 7.0)]


@pytest.fixture(autouse=True)
def _handheld_after():
    yield
    layout_base.place_class(layout_base.HANDHELD)


def _ws(tmp_path, size, diag, console=False):
    return g._build(dict(g.CONFIGS["guition_p4_1280x800_windowed"], sys_size=size, diagonal_in=diag,
                         console=console), str(tmp_path / "carts"))


def test_a_desk_s_room_is_the_same_either_way_up_and_a_phone_has_none():
    for w, h in ((1024, 600), (600, 1024), (1280, 800), (800, 1280), (1080, 1920)):
        assert layout_base.desk_room(w, h, 1), (w, h)
    for w, h in ((390, 844), (430, 932), (480, 1067), (599, 1300), (844, 390), (800, 1000)):
        assert not layout_base.desk_room(w, h, 1), (w, h)
    assert not layout_base.desk_room(800, 1280, 2)


@pytest.mark.parametrize("size, diag", UPRIGHT)
def test_the_upright_desk_is_the_windowed_tier(tmp_path, size, diag):
    ws = _ws(tmp_path, size, diag)
    assert type(ws.wm).__name__ == "WindowedWM"
    assert ws.metric_class == layout_base.DESK


# -- the home -------------------------------------------------------------------

@pytest.mark.parametrize("size, diag, cols", [(*UPRIGHT[0], 5), (*UPRIGHT[1], 4)])
def test_the_upright_home_s_cards_stand_in_rows_to_its_foot(tmp_path, size, diag, cols):
    """The chosen game over rows of cards: down steps a row, up from the
    top row goes to the pane's buttons, and a card past the foot scrolls
    into sight."""
    ws = _ws(tmp_path, size, diag, console=True)
    ws.home.go_home()
    ws.home.open_library()
    ws.home.set_home_tab("games")
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(1 / 30)
    la, grid = ws.launcher, ws.launcher_layer.grid
    assert grid.rows() and len(la.items) > cols + 1

    def press(name):
        drv.press(name)
        drv.frame(1 / 30)
        drv.frame(1 / 30)

    assert la.sel == 0 and grid.top_row()
    press("down")
    assert la.sel == cols and not grid.top_row()
    press("right")
    assert la.sel == cols + 1
    press("up")
    assert la.sel == 1 and grid.top_row()


# -- the Editor ------------------------------------------------------------------

def test_an_upright_area_stacks_the_editor_s_panes():
    assert P.tall(800, 1240) and P.tall(600, 984)
    assert not P.tall(1024, 560) and not P.tall(1280, 760)
    # the on-screen keyboard over an upright glass leaves the panes their places
    assert not P.tall(600, 640) and P.tall(600, 640, upright=True)
    # a glass wide enough for the columns keeps them, however tall
    assert not P.tall(1080, 1880, upright=True)


@pytest.mark.parametrize("size, diag", UPRIGHT)
@pytest.mark.parametrize("space", ["settings", "blocks", "code", "world"])
def test_an_upright_workspace_puts_the_game_under_the_work(tmp_path, size, diag, space):
    ws = _ws(tmp_path, size, diag)
    ws.home.open_desk()
    ws.open_in_editor(g._cart_by_title(ws, "Star Catcher"))
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    desk = ws.editor_desk
    if desk.key != space:
        assert desk.switch(space)
    drv.frame(1 / 30)
    panes = [(pane, r) for pane, r, _path in desk.panes()]
    x, y, w, h = desk._area()
    game = [r for pane, r in panes if "game" in pane]
    assert len(game) == 1, panes
    gx, gy, gw, gh = game[0]
    others = [r for pane, r in panes if "game" not in pane and "actor" not in pane]
    assert others and all(r[1] + r[3] <= gy for r in others), panes
    assert gy + gh <= y + h and gh >= 240


# -- a game and its touch pad --------------------------------------------------------



def _viewport(ws, pad):
    ws.tpad.on = pad
    return FullscreenStackWM.viewport(ws.wm)


def test_a_game_stands_over_the_touch_pad_and_near_the_middle_without_one(tmp_path):
    ws = _ws(tmp_path, *UPRIGHT[0], console=True)
    open_cart(ws, "Star Catcher")
    ox, oy, s = _viewport(ws, True)
    assert (ox, s) == (80, 2) and 60 < oy < 200
    assert _viewport(ws, False) == (80, 320, 2)


PAD_GLASS = [(None, None), ((480, 320), 3.5), ((320, 480), 3.5), *UPRIGHT]


@pytest.mark.parametrize("title", ["Moy's Jump", "Star Catcher"])
@pytest.mark.parametrize("size, diag", PAD_GLASS)
def test_the_pad_lays_out_for_a_halved_game_only_beside_one(tmp_path, size, diag, title):
    """Room beside a game is not a game at half its size (`WM.halved`): the
    T-Deck's Junior game alone is halved, pause beside it and A and B in the
    room under it. Elsewhere pause stands with them: under an upright game,
    where the stick and A reach the glass's edges, or in the band beside."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, panel_diagonal_in=diag,
                                    first_variant="dark", pad=True)
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs([("touch", "touch")])
    ws.input_used("touch")
    open_cart(ws, title)
    for _ in range(5):
        drv.frame(1 / 30)
    tp, (ox, oy, s) = ws.tpad, ws.wm.viewport()
    w, h = size or (320, 240)
    right, foot = ox + int(ws.run.canvas.w * s), oy + int(ws.run.canvas.h * s)
    halved = size is None and title == "Moy's Jump"
    assert ws.wm.halved == halved
    if size is None and not halved:
        assert not tp.shows(), "the game fills the glass"
        return
    assert tp.shows() and tp.full
    if halved:
        assert tp.pause[0] >= right and tp.pause[1] < foot <= tp.b[1]
    elif h > w:
        near = 4 * tp._gap
        assert tp.pause[1] >= foot and tp.b[1] >= foot
        assert tp.cx - tp.ring <= near and w - (tp.a[0] + tp.a[2]) <= near
    else:
        assert min(tp.pause[0], tp.a[0], tp.b[0]) >= right and tp.cx + tp.ring <= ox


@pytest.mark.parametrize("size, diag", UPRIGHT)
def test_a_game_full_screen_on_the_desk_stands_where_console_mode_puts_it(tmp_path, size, diag):
    """Its touch pad under it, and moved with nothing left behind when a pad
    connects."""
    ws = _ws(tmp_path, size, diag)
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs([("touch", "touch")])
    open_cart(ws, "Star Catcher")
    seen = []
    for inputs in ([("touch", "touch")], [("usb", "pad")]):
        ws.use_inputs(inputs)
        for _ in range(6):
            drv.frame(1 / 30)
        win = ws.wm.windows["desktop"]
        assert win.full() and ws.wm.mode == "desktop"
        ox, oy, s = ws.wm.viewport()
        assert (ox, oy, s) == FullscreenStackWM.viewport(ws.wm)
        gc, sc = ws.run.canvas, ws.sys_canvas
        px = memoryview(sc._buf).cast("B").cast("H")
        for y in (y for y in range(sc.h) if not oy - 1 <= y <= oy + int(gc.h * s) and not ws.tpad.on):
            assert not any(px[y * sc.w:(y + 1) * sc.w]), y
        seen.append((ws.tpad.on, oy))
    assert seen[0][0] and not seen[1][0] and seen[1][1] > seen[0][1]


def test_an_upright_game_takes_the_largest_sixteenth_that_fits(tmp_path):
    """Only on a canvas whose scaler has them, and in place of 2x or more
    with CRISP PIXELS off alone; a pointer on it lands in the game's pixels."""
    ws = _ws(tmp_path, *UPRIGHT[1], console=True)
    open_cart(ws, "Star Catcher")
    assert _viewport(ws, True)[::2] == (140, 1)
    ws.sys_canvas.SCALE_16THS = True
    ws.wm._vp_gc = None
    assert _viewport(ws, False) == (0, 229, 1.875)
    ox, y, s = _viewport(ws, True)
    assert (ox, s) == (0, 1.875)
    assert ws.wm.game_xy(0, y) == (0, 0) and ws.wm.game_xy(599, y + 449) == (319, 239)
    assert all(type(v) is int for v in ws.wm.game_xy(300, y + 200))
    assert ws.wm.game_has(599, y + 449) and not ws.wm.game_has(599, y + 450)
    # a square view is as wide as the glass, whole with CRISP PIXELS on
    ws.wm._view_src_for = lambda gc, sc: (0, 0, 128, 128)
    ws.wm._vp_gc = None
    assert _viewport(ws, True)[::2] == (0, 600 / 128 // 0.0625 * 0.0625)
    ws.toggles.set_crisp_pixels(True, persist=False)
    assert _viewport(ws, True)[::2] == (44, 4)


def test_crisp_pixels_alone_keeps_a_wide_upright_glass_at_whole_pixels(tmp_path):
    """800 wide: 2.5x and the glass's whole width, 2x with the setting on.
    Held sideways it is 3x either way."""
    ws = _ws(tmp_path, *UPRIGHT[0], console=True)
    open_cart(ws, "Star Catcher")
    ws.sys_canvas.SCALE_16THS = True
    ws.wm._vp_gc = None
    for crisp, want in ((False, (0, 2.5)), (True, (80, 2)), (False, (0, 2.5))):
        ws.toggles.set_crisp_pixels(crisp, persist=False)
        assert _viewport(ws, True)[::2] == want
    ws = _ws(tmp_path / "side", (1280, 800), 10.1, console=True)
    open_cart(ws, "Star Catcher")
    ws.sys_canvas.SCALE_16THS = True
    for crisp in (False, True):
        ws.toggles.set_crisp_pixels(crisp, persist=False)
        assert _viewport(ws, True) == (160, 40, 3)


@pytest.mark.parametrize("size, diag, stick, button, four", [
    ((800, 1280), 10.1, 36, 20, 20), ((600, 1024), 7.0, 30, 16.5, 16.5),
    ((320, 480), 3.5, 20, 11, 9.4), ((1280, 800), 10.1, 20, 11, 9.7),
    ((1024, 600), 7.0, 20, 11, 10.2), ((1024, 600), 10.1, 27.6, 15.2, 14.9),
])
@pytest.mark.parametrize("pills", [0, 0x3F])
def test_the_pad_grows_with_a_hand_s_room(tmp_path, size, diag, stick, button, four, pills):
    """Every control by one factor of the room's millimetres, inside the
    room, clear of the game and of each other, and taken by a press
    anywhere on its drawing; A, B, X and Y together a little smaller where
    the four would not fit the hand's width."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, panel_diagonal_in=diag,
                                    first_variant="dark", pad=True)
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs([("touch", "touch")])
    ws.input_used("touch")
    if ws.wm.has_desk:
        ws.wm.enter_console()
    open_cart(ws, "Star Catcher")
    ws.cart["buttons"] = pills << 7
    for _ in range(5):
        drv.frame(1 / 30)
    tp, (ox, oy, s) = ws.tpad, ws.wm.viewport()
    mm = tp.per_mm()
    assert tp.shows() and tp.full and tp.pills == pills
    k = stick / 20
    button = four if pills else button
    assert abs(2 * tp.ring / mm - stick) < 0.5 and abs(tp.a[2] / mm - button) < 0.4
    assert abs(tp.pause[2] / mm - 7 * k) < 0.4
    w, h = size
    rects = [(tp.cx - tp.ring, tp.cy - tp.ring, 2 * tp.ring, 2 * tp.ring), tp.a, tp.b, tp.pause]
    codes = [touch_pad.G_STICK, touch_pad.G_A, touch_pad.G_B, touch_pad.G_PAUSE]
    for i in range(6 if pills else 0):
        rects.append(tp._pill[i])
        codes.append(touch_pad.G_PILL + i)
    game = (ox, oy, int(320 * s), int(240 * s))
    for i, (r, code) in enumerate(zip(rects, codes)):
        assert 0 <= r[0] and 0 <= r[1] and r[0] + r[2] <= w and r[1] + r[3] <= h, (code, r)
        # by their circles where both are round: B and A stand at a slant
        for j, o in [(-1, game)] + list(enumerate(rects))[:i]:
            if {i, j} <= {1, 2, 4, 5}:
                gap = ((r[0] - o[0]) ** 2 + (r[1] - o[1]) ** 2) ** 0.5 - r[2]
                assert gap > 0
                continue
            assert (r[0] >= o[0] + o[2] or o[0] >= r[0] + r[2]
                    or r[1] >= o[1] + o[3] or o[1] >= r[1] + r[3]), (code, r, o)
        x, y = r[0] + r[2] // 2, r[1] + r[3] // 2
        for px, py in ((x, y), (r[0], y), (r[0] + r[2] - 1, y), (x, r[1]), (x, r[1] + r[3] - 1)):
            assert touch_pad.tpad_at(px, py) == code, (code, px, py)
    # smooth words: a face of their size, never the UI face's pixels doubled
    assert tp._letters[3] != "ui" and tp._letters[4] == 1 and tp._word_f[1] == 1


@pytest.mark.parametrize("s16", [30, 28, 32])
def test_the_host_composite_takes_sixteenths(s16):
    """moy_game_composite with no PPA: nearest at any scale (CRISP PIXELS'
    pixels at a fraction)."""
    sw, sh = 32, 8
    src = bytearray(b"".join(int(i).to_bytes(2, "little") for i in range(sw * sh)))
    dw, dh = 80, 24
    dst = bytearray(dw * dh * 2)
    glass_binding.game_composite(dst, dw, dh, 3, 2, src, sw, sh, s16 / 16, False)
    for y in range(sh * s16 // 16):
        for x in range(sw * s16 // 16):
            o = ((y + 2) * dw + x + 3) * 2
            assert int.from_bytes(dst[o:o + 2], "little") == y * 16 // s16 * sw + x * 16 // s16


# -- the PPA's spans on rows that are no whole cache lines ----------------------------

def test_a_span_of_rows_is_whole_cache_lines(tmp_path):
    """moy_ppa_lines.h, compiled: 600 px of RGB565 end on a 64-byte line every
    fourth row; the pictures whose rows are whole lines keep their spans."""
    src = tmp_path / "lines.c"
    src.write_text('#include "moy_ppa_lines.h"\n'
                   "int rows(int w) { return moy_line_rows(w, 64); }\n"
                   "void span(int r, int h, int *a, int *b) { moy_line_span(r, h, a, b); }\n"
                   "int band(int w, int sy, int h, int n) { return moy_line_band(w, sy, h, n, 64); }\n")
    so = tmp_path / "lines.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Werror", "-I",
                    str(ROOT / "native/p4/moy_ppa"), "-o", str(so), str(src)], check=True)
    lib = ctypes.CDLL(str(so))
    assert [lib.rows(w) for w in (320, 800, 1024, 1280, 600)] == [1, 1, 1, 1, 4]
    for y0, y1 in ((0, 1024), (5, 9), (4, 8), (1021, 1024), (7, 8)):
        a, b = ctypes.c_int(y0), ctypes.c_int(y1)
        lib.span(4, 1024, ctypes.byref(a), ctypes.byref(b))
        assert a.value <= y0 and b.value >= y1 and b.value <= 1024
        assert a.value % 4 == 0 and b.value % 4 == 0 and b.value - a.value < y1 - y0 + 7
    size = 40 * 1024
    for sy, h in ((0, 1024), (3, 700), (8, 401), (1, 33)):
        n = lib.band(600, sy, h, size)
        assert n > 0 and n % 4 == 0
        # any band of the block, and the last one pulled back to be whole
        for y0 in list(range(0, h - n, n)) + [h - n] if h >= n else []:
            a, b = ctypes.c_int(sy + y0), ctypes.c_int(sy + y0 + n)
            lib.span(4, 1024, ctypes.byref(a), ctypes.byref(b))
            assert (b.value - a.value) * 1200 <= size, (sy, h, y0)
    assert lib.band(1280, 0, 800, size) == 16 and lib.band(1280, 7, 33, size) == 16
