"""The desk's PROJECTS window draws the console home's design (owner,
2026-10-20): the hero, its details and buttons, the shelf, the hint strip and
the tabs in the window's band, laid out in the window's content rect at any
size, on the window's panel and never on the wallpaper. Built on the shell the
goldens build (`tests/test_shell_goldens.py`'s configs and pinning)."""

import types

import pytest

import test_shell_goldens as g
from runtime import launcher_layer
from runtime import home_carousel
from runtime import home_grid

DESK = "p4_1024x600_cs2_fs1_windowed"


def _ws(tmp_path, theme="moy", mode="dark"):
    import moy_ui
    moy_ui.theme_uninstall()
    cfg = dict(g.CONFIGS[DESK], variant=mode)
    if "layout" not in cfg:
        cfg["theme"] = theme
    return g._build(cfg, tmp_path / "carts")


def _frame(ws, n=3):
    for _ in range(n):
        g._quiesce(ws)
        ws.mark_dirty()
        ws.frame(g._DT)


@pytest.fixture(autouse=True)
def _uninstall():
    yield
    import moy_ui
    from runtime import iconsets
    moy_ui.theme_uninstall()
    iconsets.reset()


def _projects(ws, size=None):
    ws.home.open_desk()
    ws.home.open_projects()
    _frame(ws)
    win = ws.wm.windows["projects"]
    if size is not None:
        ws.wm.resize_window(win, *size)
        _frame(ws)
    grid = ws.projects_grid
    grid.sel = next(i for i, it in enumerate(grid.items) if it.get("path"))
    _frame(ws)
    return win, grid


def _inside(r, box):
    return (r[0] >= box[0] and r[1] >= box[1] and r[0] + r[2] <= box[0] + box[2]
            and r[1] + r[3] <= box[1] + box[3])


def _apart(a, b):
    return (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1]
            or b[1] + b[3] <= a[1])


def test_the_window_draws_the_console_homes_design(tmp_path):
    """A Carousel of its own on Make, the desk's geometry: the hero, the
    pane beside it with the tab's buttons, the shelf under them."""
    ws = _ws(tmp_path)
    win, grid = _projects(ws)
    assert isinstance(grid, home_carousel.Carousel) and grid is not ws.launcher
    assert grid.tab == "make"
    ws.wm.install_window(win.ctx)
    try:
        assert grid.desk(), "the window lays out the desk home, not the handheld's"
        verbs = [v for v, _r, _k in ws.projects_layer._desk_buttons()]
        assert verbs[:2] == ["change", "copy"]
        assert ws.bar_layer._zone_owner("projects") is ws.projects_layer.bar_zone
    finally:
        ws.wm.install_window(ws.wm.root_ctx)


@pytest.mark.parametrize("size", [None, (640, 528), (420, 500), (360, 534), (520, 340), (700, 400)])
def test_the_window_lays_out_in_its_content_rect_at_any_size(tmp_path, size):
    """Hero, details pane, its buttons, the shelf's band and the hint strip
    lie inside the window's content rect and apart from one another."""
    ws = _ws(tmp_path)
    win, grid = _projects(ws, size)
    ws.wm.install_window(win.ctx)
    try:
        lay = ws.layout
        content = (lay.cx, lay.cy, lay.cw, lay.ch)
        hero = grid.hero_rect()
        pane = grid.plate_rect()
        band = grid.band_rect()
        hints = grid.foot()[5]
        for name, r in (("hero", hero), ("pane", pane), ("band", band),
                        ("hints", hints)):
            assert _inside(r, content), "%s %r outside %r" % (name, r, content)
        assert _apart(hero, pane), (hero, pane)
        assert hero[1] + hero[3] <= band[1] and pane[1] + pane[3] <= band[1]
        assert band[1] + band[3] <= hints[1]
        buttons = ws.projects_layer._desk_buttons()
        assert buttons, "the pane holds at least its primary button"
        for _v, r, _k in buttons:
            assert _inside(r, pane), (r, pane)
    finally:
        ws.wm.install_window(ws.wm.root_ctx)


def _geom(cw, ch):
    lay = types.SimpleNamespace(fs=1, cx=0, cy=0, cw=cw, ch=ch)
    c = home_carousel.Carousel([])
    return c._geom_desk(lay, 4)


def test_a_narrow_tall_window_stands_the_hero_over_its_details():
    """Too narrow for the pane beside the hero and tall enough for both
    stacked: the hero over the pane, the pane the width, the shelf under."""
    g9 = _geom(360, 1000)[9]
    (hx, hy, hero, _h), dx, dw, shelf_y, pad, _m, dy, _rows, _brows, _cols = g9
    assert hero >= home_grid._COVER_SIDE // 2
    assert dx == hx and dy >= hy + hero and dw == 360 - 2 * pad
    assert shelf_y >= dy + g9[5][5]


def test_a_narrow_short_window_keeps_the_hero_beside_its_details():
    """No height to stack at a hero as large: it stays beside the pane."""
    g9 = _geom(360, 460)[9]
    (hx, hy, hero, _h), dx, _dw, _shelf_y, _pad, _m, dy, _rows, _brows, _cols = g9
    assert dx > hx + hero and dy == hy


def test_a_wide_window_is_the_console_homes_layout():
    """At the glass's own width the window is the console home: the pane
    beside a hero a quarter of the width holds."""
    g9 = _geom(1024, 520)[9]
    (hx, hy, hero, _h), dx, _dw, _shelf_y, pad, _m, dy, rows, brows, cols = g9
    assert cols == 1, "one row across"
    assert brows == 0, "every card's buttons on one row"
    assert pad == 48 and dy == hy and dx == hx + hero + 32 and rows == (True, True)


def test_the_window_lies_on_its_panel_never_the_wallpaper(tmp_path):
    """A wallpaper changes the desk around the window, not a pixel inside
    it; an idle window asks for no frame."""
    ws = _ws(tmp_path)
    win, _grid = _projects(ws)
    ws.look.select_wallpaper(None, persist=False)
    _frame(ws)
    plain = bytes(win.buf._buf)
    ws.look.select_wallpaper("moybyte.space_desktop", persist=False)
    _frame(ws)
    assert bytes(win.buf._buf) == plain
    ws.look.select_wallpaper(None, persist=False)
    _frame(ws)
    assert not ws.animating(g._DT)


def test_a_short_window_drops_the_facts_then_the_metadata():
    """The pane gives up rows before it overruns the shelf: the facts
    first, then the metadata."""
    tall, mid, low = (_geom(800, h)[9] for h in (520, 300, 230))
    assert tall[7] == (True, True)
    assert mid[7] == (False, True)
    assert low[7] == (False, False)
    for g9 in (tall, mid, low):
        hy, hero, dy, pane = g9[0][1], g9[0][2], g9[6], g9[5][5]
        assert max(hy + hero, dy + pane) <= g9[3], "the pane runs into the shelf"


def _own(ws, grid):
    """Select a cart of the kid's own on the window's shelf: a copy of Star
    Catcher (a built-in is copied, never deleted)."""
    from runtime.moy_store_base import builtin_name
    star = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")
    ws.carts.dup(star)
    _frame(ws)
    grid.sel = next(i for i, it in enumerate(grid.items)
                    if it.get("path") and builtin_name(it["path"]) is None)
    _frame(ws)


@pytest.mark.parametrize("size", [None, (360, 534)])
def test_make_leads_with_change_and_keeps_every_card_verb(tmp_path, size):
    """On Make the hero's filled button acts on the hero: CHANGE, with
    DUPLICATE, PLAY (third: the cart in a desk window, owner 2026-10-31) and
    DELETE beside it, every one of them at any width (a button that does not
    fit wraps under, R5-02); NEW is the + tile's primary and stays on the
    strip's N."""
    from runtime import ui_draw
    ws = _ws(tmp_path)
    win, grid = _projects(ws, size)
    _own(ws, grid)
    ws.wm.install_window(win.ctx)
    was = ui_draw.input_kind()
    try:
        lay = ws.layout
        content = (lay.cx, lay.cy, lay.cw, lay.ch)
        home = ws.projects_layer
        buttons = home._desk_buttons()
        assert [(v, k) for v, _r, k in buttons] == [
            ("change", "primary"), ("copy", "normal"), ("window", "normal"),
            ("delete", "danger")]
        pane = grid.plate_rect()
        for _v, r, _k in buttons:
            assert _inside(r, content) and _inside(r, pane), (r, pane)
        ui_draw.input_kind("keys")
        _items, verbs = home._hint_groups()
        assert verbs[:2] == ["new", "change"], "the strip keeps N New on Make"
        grid.sel = next(i for i, it in enumerate(grid.items)
                        if it.get("type") == home_grid.NEW_TILE_TYPE)
        _frame(ws)
        assert [(v, k) for v, _r, k in home._desk_buttons()] == [("new", "primary")]
    finally:
        ui_draw.input_kind(was)
        ws.wm.install_window(ws.wm.root_ctx)


def test_wrapped_buttons_take_up_and_down_between_their_rows(tmp_path):
    """Where the buttons wrap, up and down move between their rows before
    the keys go on to the desk's bar or back to the shelf."""
    from runtime import host_app
    ws = _ws(tmp_path)
    win, grid = _projects(ws, (360, 534))
    _own(ws, grid)
    _frame(ws)
    drv = host_app.ConsoleDriver(ws)
    home = ws.projects_layer
    ws.wm.install_window(win.ctx)
    try:
        buttons = home._desk_buttons()
    finally:
        ws.wm.install_window(ws.wm.root_ctx)
    top = buttons[0][1][1]
    assert len({r[1] for _v, r, _k in buttons}) > 1, "the narrow pane wraps"

    def key(name):
        drv.press(name)
        drv.frame(g._DT)
        drv.frame(g._DT)
    key("up")
    assert home._button_focus == 0
    key("down")
    k = home._button_focus
    assert k is not None and buttons[k][1][1] > top, (k, buttons)
    key("up")
    k = home._button_focus
    assert k is not None and buttons[k][1][1] == top, (k, buttons)
    key("up")
    assert home._button_focus is None and ws.bar_layer.focus_where == "desk", \
        "up past the top row goes on to the desk's bar, as any window's page edge"


def test_delete_stands_last_in_the_danger_look(tmp_path):
    """DEL is the last of the card's buttons, in the danger look, on the
    one row the full-size window holds, the buttons evenly apart."""
    ws = _ws(tmp_path)
    win, grid = _projects(ws)
    _own(ws, grid)
    ws.wm.install_window(win.ctx)
    try:
        (_c, a, _k1), (_y, b, _k2), (_p, p, _k3), (_d, c, kind) = \
            ws.projects_layer._desk_buttons()
        assert kind == "danger" and a[1] == b[1] == p[1] == c[1], "one row at the full size"
        assert c[0] - (p[0] + p[2]) == p[0] - (b[0] + b[2]) == b[0] - (a[0] + a[2]) > 0
    finally:
        ws.wm.install_window(ws.wm.root_ctx)


@pytest.mark.parametrize("where", ["projects", "play"])
def test_the_card_the_shelfs_margin_cuts_shows_its_part_past_it(tmp_path, where):
    """At rest at any offset (where a fling leaves the shelf), the card the
    shelf's left margin cuts draws the part of it past the margin, as the
    band's right edge cuts one: those pixels are the card's own, the ones it
    shows uncut a scroll away. In the Projects window and on Play, the
    console-mode home (owner report, 2026-10-31: the cut card was not
    drawn at all, a card-wide gap at the shelf's start)."""
    ws = _ws(tmp_path)
    if where == "projects":
        win, grid = _projects(ws)
        cv, ctx = win.buf, win.ctx
    else:
        ws.home.open_library()
        ws.home.set_home_arrangement("carousel")
        ws.home.set_home_tab("games")
        grid, cv, ctx = ws.launcher, ws.wm.root_canvas, ws.wm.root_ctx
    grid.sel = len(grid.items) - 1         # far past the card it looks at
    _frame(ws)

    def at(fn):
        ws.wm.install_window(ctx)
        try:
            return fn()
        finally:
            ws.wm.install_window(ws.wm.root_ctx)

    g = at(grid._geom)
    left, pitch, side = g[1][0] + g[9][4] - g[5], g[3], g[2]
    k = 1
    from runtime import host_app
    from test_shell_goldens import _DT
    drv = host_app.ConsoleDriver(ws)
    ox, oy = win.content_rect()[:2] if where == "projects" else (0, 0)
    x0, y0 = ox + g[1][0] + g[1][2] // 2, oy + g[1][1] + g[1][3] // 2

    def put(s):
        # the shelf's offset is the engine's: a drag carries it there, held
        # still before the let-go (no fling)
        def frame():
            ws.mark_dirty()
            drv.frame(_DT)
        d = at(lambda: grid.scroll) - s
        drv.touch(x0, y0)
        for x in (x0 + d // 3, x0 + 2 * d // 3) + (x0 + d,) * 5:
            frame()
            drv.touch_drag(x, y0)
        frame()
        drv.touch_up()
        for _ in range(3):
            frame()
        assert at(lambda: grid.scroll) == s and not grid.moving
        return at(lambda: dict(grid._visible())[k]), bytes(cv._buf)

    whole, a = put(pitch)
    assert whole[0] >= left, "the card shows uncut"
    cut, b = put(pitch + whole[0] - (left - side // 2))
    assert cut[0] < left < cut[0] + cut[2], "the margin cuts the card"
    w, dx = cv.w, whole[0] - cut[0]
    off = [(x, y) for y in range(cut[1] + side // 4, cut[1] + 3 * side // 4)
           for x in range(left, cut[0] + cut[2])
           if b[2 * (y * w + x):2 * (y * w + x) + 2]
           != a[2 * (y * w + x + dx):2 * (y * w + x + dx) + 2]]
    assert not off, "%d of the cut card's pixels past the margin are not its own" % len(off)
