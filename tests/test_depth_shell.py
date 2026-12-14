"""The theme's depth in the shell (docs/history/look_2026-10.md step 6): installed
with the theme and its mode, the WM's rounded windows with their foot, the
shadows and outline fringes the desk draws under the windows over pixels it
has just painted (so a drag, a release and a re-render agree to the byte), a
dragged window's smaller shadow, the carousel's hero shadow, cast only at
rest, and an app's page lying on its window's body. Counts are of the
toolkit calls that draw them.
"""

import json

import pytest

from runtime import ui_draw
from ws_helpers import build_desktop_ws, build_ws_with_shelf, open_calc, use_theme

from runtime import host_app, wm_chrome
from ws_helpers import settle_badges  # noqa: E402


def _desk(tmp_path, variant="light"):
    ws = build_desktop_ws(tmp_path)
    ws.look.set_theme("moy", persist=False, variant=variant)
    return ws, host_app.ConsoleDriver(ws)


def _quiet(ws):
    """Still what moves between two runs of a comparison: the pointer, the
    badges, a toast, and the bar's HH:MM, which a minute boundary between the
    two runs would change."""
    ws.pointer.visible = False
    ws.bar_layer.clock_text = lambda: "10:30"
    settle_badges(ws)
    ws.toast_until = 0


def _below_bar(ws):
    """The frame under the OS bar: the bar's clock redraws over a cache
    restore in its own way under this theme, which is not the depth's."""
    y = ws.wm.desk_rect()[1]
    return bytes(ws.sys_canvas._buf)[y * ws.sys_canvas.w * 2:]


def _spy(monkeypatch, mod, name):
    calls = []
    real = getattr(mod._ui_draw, name)

    def spy(*a, **k):
        calls.append(a)
        return real(*a, **k)

    monkeypatch.setattr(mod._ui_draw, name, spy)
    return calls


# -- installing it ------------------------------------------------------------------

def test_the_depth_is_the_live_themes_in_its_mode(tmp_path):
    ws, _ = _desk(tmp_path)
    d = ui_draw.depth()
    assert d[12]                                   # the frame is the depth's
    assert (d[0], d[1], d[2]) == (12, 10, 10)      # the model's radii
    assert d[5] == 1 and (d[8], d[9], d[10]) == (16, 0, 8)
    assert d[7] == (18 * 255 + 50) // 100           # Day: 18%
    ws.look.set_theme("moy", persist=False, variant="dark")
    d = ui_draw.depth()
    assert (d[8], d[10], d[7]) == (14, 6, (55 * 255 + 50) // 100)
    use_theme(ws, "mint", "light")              # a colours-only package
    d = ui_draw.depth()
    assert d[12] and (d[0], d[1], d[2]) == (12, 10, 10)   # Moy's geometry...
    assert d[5] == 0                                       # ... flat


def test_a_theme_naming_a_frame_style_keeps_it(tmp_path):
    ws, _ = _desk(tmp_path)
    pkg = {"format": 2, "name": "boxed", "inherits": "moy",
           "frame": {"style": "win9x"}}
    rc, _notes = ui_draw._C.theme_install(json.dumps(pkg).encode())
    assert rc == 0
    ws.look.set_theme("boxed", persist=False, variant="light")
    d = ui_draw.depth()
    assert not d[12]
    assert ui_draw.frame_geom(400, 300, 36) == (0,) * 6


# -- the windows ----------------------------------------------------------------------

def test_a_window_has_a_foot_for_its_rounded_corners(tmp_path):
    ws, drv = _desk(tmp_path)
    ws.open_settings()
    drv.frame(0.0)
    win = ws.wm.windows["settings"]
    r, foot = ui_draw.frame_geom(win.w, win.h, win.title_h)[:2]
    assert r == 12 and foot == 11 == win.foot
    assert win.content_rect()[3] == win.h - 2 - win.title_h - foot
    assert win.buf.h == win.content_rect()[3]
    # a theme naming a frame style gives the rows back (its bars re-pack:
    # the window is laid out again)
    pkg = {"format": 2, "name": "boxed", "inherits": "moy", "frame": {"style": "win9x"}}
    assert ui_draw._C.theme_install(json.dumps(pkg).encode())[0] == 0
    ws.look.set_theme("boxed", persist=False, variant="light")
    ws.mark_dirty()
    drv.frame(0.0)
    win = ws.wm.windows["settings"]
    assert win.foot == 0 and win.buf.h == win.h - 2 - win.title_h


def _drag(ws, drv):
    """Settings dragged over the desk, the home's window standing still
    beside it (its shadow is the one a careless restore would blend twice)."""
    ws.home.open_projects()
    drv.frame(0.0)
    ws.open_settings()
    drv.frame(0.0)
    _quiet(ws)
    win = ws.wm.windows["settings"]
    gx, gy = win.x + win.w // 2, win.y + 4
    drv.touch(gx, gy)
    drv.frame(0.0)
    drv.touch_drag(gx + 80, gy + 50)
    drv.frame(0.0)
    assert ws.wm._drag is not None
    return win, (gx + 80, gy + 50)


def test_a_drag_frame_is_its_live_render(tmp_path):
    """The cache holds the desk without shadows; each restore redraws them
    over what it restored, so a cached drag frame is byte for byte a live
    render of the same frame: nothing blends twice."""
    ws, drv = _desk(tmp_path)
    win, (hx, hy) = _drag(ws, drv)
    for _ in range(3):
        drv.touch_drag(hx, hy)
        drv.frame(0.0)
    assert ws.wm._backdrop_valid
    cached = _below_bar(ws)
    ws.wm._backdrop_valid = False
    ws.mark_dirty()
    drv.touch_drag(hx, hy)
    drv.frame(0.0)
    assert _below_bar(ws) == cached


@pytest.mark.parametrize("beside", [False, True])
def test_a_drag_restore_laid_with_the_first_shadow_is_the_restore_then_the_shadow(
        tmp_path, monkeypatch, beside):
    """The cache restore a drag frame lays with the first shadow over it, in
    one pass (ui_draw.frame_under_fill), leaves every pixel the restore and
    then the shadow leave: frame for frame, beside a still window or alone,
    the window moving every frame by a step that is not the last's."""
    fills = _spy(monkeypatch, wm_chrome, "frame_under_fill")
    shots = []
    for fused in (True, False):
        ws, drv = _desk(tmp_path / str(fused))
        if not fused:
            ws.wm._fill_ok = lambda rc, laid: False
        if beside:
            ws.home.open_projects()
            drv.frame(0.0)
        ws.open_settings()
        drv.frame(0.0)
        _quiet(ws)
        win = ws.wm.windows["settings"]
        gx, gy = win.x + win.w // 2, win.y + 4
        drv.touch(gx, gy)
        drv.frame(0.0)
        frames = []
        for k in range(8):
            gx += (5, -3, 11, 0, -7, 2, 6, -13)[k]
            gy += (2, 4, -6, 9, 1, -3, 0, 5)[k]
            drv.touch_drag(gx, gy)
            drv.frame(0.0)
            frames.append(bytes(ws.sys_canvas._buf))
        assert ws.wm._drag is not None
        shots.append(frames)
        if fused:
            assert fills, "no drag frame laid its restore with a shadow"
            del fills[:]
        else:
            assert not fills
    for k, (a, b) in enumerate(zip(*shots)):
        assert a == b, "drag frame %d differs" % k


def test_a_released_window_settles_to_its_full_shadow(tmp_path):
    ws, drv = _desk(tmp_path, variant="dark")
    win, (hx, hy) = _drag(ws, drv)
    for k in range(4):
        drv.touch_drag(hx + 7 * k, hy + 3 * k)
        drv.frame(0.0)
    drv.touch_up()
    for _ in range(4):
        ws.mark_dirty()
        drv.frame(0.0)
    settled = _below_bar(ws)
    for _ in range(3):                       # more frames: no darkening
        ws.mark_dirty()
        drv.frame(0.0)
    assert _below_bar(ws) == settled
    ws.wm._backdrop_valid = False            # and a live render agrees
    ws.mark_dirty()
    drv.frame(0.0)
    assert _below_bar(ws) == settled


def test_a_dragged_window_keeps_its_full_shadow_and_a_still_desk_casts_none(
        tmp_path, monkeypatch):
    """A moving window casts the shadow it casts at rest, so nothing pops
    when it is let go."""
    ws, drv = _desk(tmp_path)
    calls = _spy(monkeypatch, wm_chrome, "frame_under")
    win, (hx, hy) = _drag(ws, drv)
    for k in (1, 2):
        del calls[:]
        drv.touch_drag(hx + k, hy)
        drv.frame(0.0)
        mine = [c[5] if len(c) > 5 else ui_draw.UNDER_FULL
                for c in calls if tuple(c[2]) == (win.x, win.y, win.w, win.h)]
        assert mine == [ui_draw.UNDER_FULL]
    drv.touch_up()
    for _ in range(4):
        drv.frame(0.0)
    del calls[:]
    for _ in range(5):                       # a still desk paints nothing
        drv.frame(0.0)
    assert calls == []


def test_the_desk_layer_bakes_no_shadow_per_frame(tmp_path):
    """A shadow's mask is baked once per (radius, blur) and read after: a
    long drag adds no bakes past its first frames."""
    from runtime import glass_binding
    lib = glass_binding._lib() if hasattr(glass_binding, "_lib") else None
    if lib is None or not hasattr(lib, "moy_shape_stats"):
        import pytest
        pytest.skip("the glass library carries no shape counters here")
    import ctypes
    st = (ctypes.c_uint32 * 5)()
    ws, drv = _desk(tmp_path)
    win, (hx, hy) = _drag(ws, drv)
    drv.touch_drag(hx + 1, hy)
    drv.frame(0.0)
    lib.moy_shape_stats(st)
    bakes = st[1]
    for k in range(8):
        drv.touch_drag(hx + 2 + k, hy + k)
        drv.frame(0.0)
    lib.moy_shape_stats(st)
    assert st[1] == bakes


# -- the hero card ----------------------------------------------------------------------

def _settle(drv, n=120):
    for _ in range(n):
        drv.frame(1 / 30)
        if not drv.ws.launcher.moving:
            drv.frame(1 / 30)
            return
    raise AssertionError("the carousel never came to rest")


def test_the_hero_keeps_its_shadow_on_a_moving_frame(tmp_path, monkeypatch):
    """Every frame of a glide draws the card nearest the centre as the
    centre's (the engine's carousel casts it at the theme's size and its
    neighbours smaller, `moy_ui_api_tile_cast`), as the settled row does, so
    no shadow pops when the row stops."""
    from runtime import home_carousel
    tiles = []
    real = home_carousel.Carousel._band_picture

    def picture(self, node, pic, r):
        if r is not None:
            tiles.append(((r[0], r[1], r[2], r[3]), r[8] & 4 != 0))
        return real(self, node, pic, r)

    monkeypatch.setattr(home_carousel.Carousel, "_band_picture", picture)
    ws = build_ws_with_shelf(tmp_path, 8)
    ws.look.set_theme("moy", persist=False, variant="light")
    drv = host_app.ConsoleDriver(ws)
    _settle(drv)
    drv.press("right")
    drv.frame(1 / 30)
    moving = 0
    for _ in range(60):
        if not ws.launcher.moving:
            break
        del tiles[:]
        drv.frame(1 / 30)
        moving += 1
        if ws.launcher.moving:
            assert [t for t, centre in tiles if centre] == [ws.launcher.tile_rect(ws.launcher.nearest())], \
                "a moving frame dropped the hero's shadow"
            assert len(tiles) > 1, "a moving frame dropped the neighbours' shadows"
    assert moving >= 3
    _settle(drv)
    n = len(tiles)
    for _ in range(5):
        drv.frame(1 / 30)
    assert len(tiles) == n                   # a still home paints nothing


def test_the_settled_home_is_its_full_repaint(tmp_path):
    ws = build_ws_with_shelf(tmp_path, 8)
    ws.look.set_theme("moy", persist=False, variant="light")
    drv = host_app.ConsoleDriver(ws)
    _settle(drv)
    drv.press("right")
    drv.frame(1 / 30)
    _settle(drv)
    settled = bytes(ws.sys_canvas._buf)
    ws.launcher_layer._full_streak = 0
    ws.mark_dirty()
    drv.frame(1 / 30)
    row = ws.sys_canvas.w * ws.layout.status_h * 2
    assert bytes(ws.sys_canvas._buf)[row:] == settled[row:]


def test_a_window_shadow_falls_on_the_backdrop_it_covers(tmp_path):
    """The backdrop rasters into the wallpaper bake and the shadow blends over
    what the desk layer has just painted, so a window over Moy Day's disc
    darkens the disc, and moving it rasters nothing again."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    ws.look.set_theme("moy", persist=False, variant="light")
    for _ in range(6):
        drv.frame(1 / 30)
    _quiet(ws)
    w = ws.sys_canvas.w

    def at(buf, x, y):
        return tuple(buf[3 * (y * w + x):3 * (y * w + x) + 3])

    bare = bytes(drv.rgb888())
    rasters = ws.wallpaper.rasters
    open_calc(ws)
    for _ in range(3):
        drv.frame(1 / 30)
    win = ws.wm.windows["desktop"]
    win.x, win.y = 60, 560 - win.h
    ws.wm.dirty = True
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    now = bytes(drv.rgb888())
    x, y = win.x + 40, win.y + win.h + 2
    assert at(bare, x, y) != at(bare, 900, y)        # the disc, not the desk
    assert all(s <= b for s, b in zip(at(now, x, y), at(bare, x, y)))
    assert at(now, x, y) != at(bare, x, y)
    assert ws.wallpaper.rasters == rasters


# -- a window over a window ------------------------------------------------------------

def _overlapping(tmp_path, variant):
    """Files, then Calc above it over its right half."""
    ws, drv = _desk(tmp_path, variant)
    ws.home.open_desk()
    drv.frame(0.0)
    ws.spine.open_app(ws.app("files"))
    drv.frame(0.0)
    open_calc(ws)
    for _ in range(3):
        drv.frame(0.0)
    files, calc = ws.wm.windows["files"], ws.wm.windows["desktop"]
    # Files centred on the glass (the geometry these tests drag in), Calc
    # over its right half.
    ws.wm._move_window(files, (ws.sys_canvas.w - files.w) // 2, files.y)
    ws.wm._move_window(calc, files.x + files.w // 2, files.y + 60)
    _quiet(ws)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(0.0)
    return ws, drv, files, calc


@pytest.mark.parametrize("variant", ["light", "dark"])
def test_a_window_casts_its_shadow_on_the_window_under_it(tmp_path, variant):
    """The shadow of the window in front falls on the window behind as it
    falls on the desk (the targets' Calc over Files), not only on the desk."""
    ws, drv, files, calc = _overlapping(tmp_path, variant)
    w = ws.sys_canvas.w
    x, y = calc.x - 3, calc.y + calc.h // 2              # Files' body, left of Calc
    assert ws.wm._win_at(x, y) == "files"

    def at():
        buf = drv.rgb888()
        return tuple(buf[3 * (y * w + x):3 * (y * w + x) + 3])

    shaded = at()
    ws.wm._move_window(calc, calc.x, files.y + files.h + 40)   # off Files
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(0.0)
    bare = at()
    assert shaded != bare
    assert all(s <= b for s, b in zip(shaded, bare))


@pytest.mark.parametrize("variant", ["light", "dark"])
@pytest.mark.parametrize("active", [True, False])
def test_a_cast_onto_a_window_lands_where_its_frame_paints_whole(tmp_path, variant,
                                                                 active):
    """`frame_under_onto` is `frame_under` on the pixels the window under it
    paints opaque (its frame's and its content's) and nothing anywhere else:
    its corners' outer pixels and its outline's fringe keep what is under
    them, which took the cast when that was painted."""
    ws, _ = _desk(tmp_path, variant)
    cv, th = ws.sys_canvas, ws.theme_colors
    under, over = (120, 100, 300, 200), (300, 150, 300, 200)

    x, y, w, h = under
    foot = ui_draw.frame_geom(w, h, 36)[1]

    def frame_on(bg, cast=None):
        cv.cls(bg)
        ui_draw.frame(cv, th, under, 36, "Under", active, 0, 1)
        cv.rect(x + 1, y + 37, w - 2, h - 38 - foot, 7)     # its content's stamp
        if cast == "onto":
            ui_draw.frame_under_onto(cv, th, over, 36, True, under, 36, active)
        elif cast == "all":
            ui_draw.frame_under(cv, th, over, 36, True)
        return bytes(cv._buf)

    a, b = frame_on(1), frame_on(12)
    whole = [a[i:i + 2] == b[i:i + 2] for i in range(0, len(a), 2)]
    onto, cast = frame_on(1, "onto"), frame_on(1, "all")
    n = 0
    for k, w in enumerate(whole):
        i = 2 * k
        if w:
            assert onto[i:i + 2] == cast[i:i + 2], (k % cv.w, k // cv.w)
            n += onto[i:i + 2] != a[i:i + 2]
        else:
            assert onto[i:i + 2] == a[i:i + 2], (k % cv.w, k // cv.w)
    assert n > 0                                       # it cast


def _frames(ws, ring, drv, n, pointer=False):
    """`n` drawn frames (the console stays dirty), then the still ones."""
    for _ in range(n):
        ws.pointer.visible = pointer
        ws.mark_dirty()
        ring.frame(drv)
    ring.settle(drv, 6)


@pytest.mark.parametrize("variant", ["light", "dark"])
def test_casts_over_a_window_are_a_full_repaints_on_every_buffer(tmp_path, variant):
    """On three retained buffers (the Waveshare P4's), a drag that ends with
    Files' corner under Calc's shadow, the frames after it -- a still cursor
    among them, which repaints the windows' frames over a desk it does not
    restore -- and a raise leave every buffer byte for byte a full repaint:
    a cast onto a window lands once, and never on the corners its arcs
    leave to what is under it."""
    from test_wm_windowed import _Ring
    ws, drv, files, calc = _overlapping(tmp_path, variant)
    ws.wm._move_window(files, files.x - 200, files.y)   # room right of it
    ring = _Ring(ws, 3)
    _frames(ws, ring, drv, 3)
    end = (files.x + files.w + 2, files.y + 4)        # beside Files' top right corner
    gx, gy = calc.x + calc.w // 2, calc.y + 4
    dx, dy = end[0] - calc.x, end[1] - calc.y
    drv.touch(gx, gy)
    ring.frame(drv)
    for k in range(1, 8):
        drv.touch_drag(gx + dx * k // 7, gy + dy * k // 7)
        ring.frame(drv)
    drv.touch_up()
    assert (calc.x, calc.y) == end
    _frames(ws, ring, drv, 6)
    drv.hover(100, ws.sys_canvas.h - 8)
    _frames(ws, ring, drv, 6, pointer=True)
    assert list(ring.bufs) == ring.full(drv)
    _quiet(ws)
    x, y = next((x, y) for y in range(files.y + 2, files.y + files.h, 6)
                for x in range(files.x + 2, files.x + files.w, 6)
                if ws.wm._win_at(x, y) == "files")
    drv.touch(x, y)                                      # Files to the front
    ring.frame(drv)
    drv.touch_up()
    _frames(ws, ring, drv, 6)
    assert ws.wm.z_order[-1] == "files"
    assert list(ring.bufs) == ring.full(drv)


@pytest.mark.parametrize("variant", ["light", "dark"])
def test_an_apps_page_in_a_window_lies_on_the_windows_body(tmp_path, variant):
    """Settings, Files and Calc begin their page in the window they run in,
    so the page's ground is the colour the frame paints the window's body."""
    from runtime.host_canvas import make_system_canvas
    ws, drv = _desk(tmp_path, variant)
    _quiet(ws)
    scratch = make_system_canvas(320, 240)
    ui_draw.frame(scratch, ws.theme_colors, (10, 10, 300, 200), 20, "Window", True, False, 1)
    o = 2 * (208 * scratch.w + 160)
    body = scratch._buf[o] << 8 | scratch._buf[o + 1]
    cv = ws.sys_canvas

    def px(x, y):
        o = 2 * (y * cv.w + x)
        return cv._buf[o] << 8 | cv._buf[o + 1]
    for app in ("settings", "files", "calc"):
        if app == "settings":
            ws.open_settings()
        elif app == "calc":
            open_calc(ws)
        else:
            ws.spine.open_app(ws.app(app))
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(1 / 30)
        cx, cy, cw, ch = ws.wm.windows["desktop" if app == "calc" else app].content_rect()
        # the page's ground: under its last row (Calc's keys reach its foot,
        # so right of its tape)
        x, y = ((cx + cw - 2, cy + 1) if app == "calc"
                else (cx + cw // 2, min(cy + ch, cv.h) - 2))
        assert px(x, y) == body, (app, x, y, hex(px(x, y)), hex(body))
