"""A tap on what a bar's lent zone DREW fires what was drawn there.

The zone an app draws into and the zone it hit-tests are one rect
(`BarLayer.lent_zone`), on every tier: the Editor's tab ladder, undo, redo
and Play on the handheld's glass and in the desk's window (where the strip's
zone runs on to its end), and every other zone owner a desk window holds.
The drawn items are read off the draw itself -- the rects the Editor's
`draw_zone` paints each item at -- and tapped at their centres through the
real pointer feed, so a hit test that lays the zone out on any other rect
than the draw's fails here.

Every shipped bar holds the Editor's whole ladder -- the seven tabs, undo,
redo and Play -- each tappable across at least the board's tap floor: the
T-Deck's 320x240 (the browser's handheld is the same glass, undeclared),
the Guition S3's 3.5" tap floor, the P4's Editor window (the browser's desk
declares the same 7.0") and the Guition P4's."""

import pytest

import test_shell_goldens as g

from runtime import bar_layer, editor_app
from ws_helpers import full_cluster

DESK = "p4_1024x600_cs2_fs1_windowed"
HANDHELD = "tdeck_320x240_fs1_dark"
TAPFLOOR = "guition_tapfloor_dark"
GUITION_P4 = "guition_p4_1280x800_windowed"
DESKS = (DESK, GUITION_P4)
# Every item the Editor's bar owes: the seven tabs, undo, redo and Play.
_ALL = [tab for tab, _glyph in editor_app.ZONE_ITEMS]
# glyph (or icon-set slot) -> the zone action it draws
_ACTION = {glyph: tab for tab, glyph in editor_app.ZONE_ITEMS}
_ACTION.update({slot: _ACTION[glyph] for glyph, slot in bar_layer.SET_KIND.items()})
# The desk Editor's row (look step 30): the five workspaces, undo, redo and Play.
_WS_BY_LABEL = {label: "ws:" + key for key, label, _icon in editor_app._WORKSPACES}
_WS_BY_ICON = {icon: "ws:" + key for key, _label, icon in editor_app._WORKSPACES}
_ALL_WS = list(_WS_BY_LABEL.values()) + _ALL[-3:]


def _all(ws):
    desk = ws.editor_desk
    return _ALL_WS if desk is not None and desk.active() else _ALL


@pytest.fixture(autouse=True)
def _uninstall():
    yield
    import moy_ui
    from runtime import iconsets, ui_draw
    moy_ui.theme_uninstall()
    iconsets.reset()
    ui_draw.input_kind("keys")


def _ws(tmp_path, config, theme, inputs):
    import moy_ui
    from runtime import host_api
    moy_ui.theme_uninstall()
    cfg = dict(g.CONFIGS[config])
    cfg["theme"] = theme
    ws = g._build(cfg, tmp_path / "carts")
    ws.use_inputs([("local", inputs)])
    return ws, host_api.ConsoleDriver(ws)


def _frames(ws, drv, n=4):
    for _ in range(n):
        g._quiesce(ws)
        ws.mark_dirty()
        drv.frame(g._DT)


def _bar_origin(ws):
    """The glass origin of the Editor's bar: its window's content origin plus
    the bar's place in it on the desk, the bar's place on the glass
    elsewhere."""
    win = getattr(ws.wm, "windows", {}).get("menu")
    if win is not None and getattr(ws.wm, "mode", None) == "desktop":
        cx, cy = win.content_rect()[:2]
        bar = win.ctx.layout.bars[0][1]
        return cx + bar[0], cy + bar[1]
    bar = ws.layout.bars[0][1]
    return bar[0], bar[1]


def _drawn(ws, drv, monkeypatch):
    """[(action, rect)] of what the Editor's last zone draw painted, each
    item's rect in its bar's coordinates: a tab's chip or icon, undo's and
    redo's icons, Play's plate, or its glyph and the word beside it."""
    return _drawn_in(ws, drv, monkeypatch)[0]


def _drawn_in(ws, drv, monkeypatch):
    """(`_drawn`'s list, the rect the draw was lent)."""
    app = ws.editor_app
    got = []
    inside = []          # a draw helper that paints through ws.icon is running
    band = []            # the rect the draw was lent

    def zone(cv, rect):
        del got[:]
        band[:] = [rect]
        return real_zone(cv, rect)

    def tab(cv, th, r, active, label="", labels_on=True, *a, **kw):
        desk = ws.editor_desk
        if desk is not None and desk.active():
            got.append((_WS_BY_LABEL[label], r))
        else:
            got.append((_ACTION[kw["kind"]], r))
        return real_tab(cv, th, r, active, label, labels_on, *a, **kw)

    def button(cv, th, r, label, *a, **kw):
        got.append((None, r))
        return real_button(cv, th, r, label, *a, **kw)

    def history(cv, glyph, x, y, ic, enabled):
        got.append((_ACTION[glyph], (x, y, ic, ic)))
        inside.append(1)
        try:
            return real_history(cv, glyph, x, y, ic, enabled)
        finally:
            inside.pop()

    def play(cv, rect, ink):
        got.append((None, rect))
        return real_play(cv, rect, ink)

    def bare(cv, r):
        real_bare(cv, r)
        # the word, a gap right of the glyph: Play's other half
        fs = app._zone_scale()
        x, y, w, h = got[-1][1]
        got.append((None, (x + w + 4 * fs, y,
                           editor_app._ui_draw.print_width("Play", fs), h)))

    def icon(kind, x, y, cv, *a, **kw):
        desk = ws.editor_desk
        names = _WS_BY_ICON if desk is not None and desk.active() else _ACTION
        if not inside and kind in names:
            side = band[0][3]          # the ladder's icons are as tall as its zone
            got.append((names[kind], (x, y, side, side)))
        return real_icon(kind, x, y, cv, *a, **kw)

    owner = app.bar_zone
    look = owner.look
    real_zone = owner.draw_zone
    real_tab, real_button = editor_app._ui_draw.tab, editor_app._ui_draw.button
    real_history, real_play, real_bare = look._draw_history_icon, look._draw_play, look._bare_play
    real_icon = ws.icon
    with monkeypatch.context() as m:
        m.setattr(owner, "draw_zone", zone)
        m.setattr(editor_app._ui_draw, "tab", tab)
        m.setattr(editor_app._ui_draw, "button", button)
        m.setattr(look, "_draw_history_icon", history)
        m.setattr(look, "_draw_play", play)
        m.setattr(look, "_bare_play", bare)
        m.setattr(ws, "icon", icon)
        ws.bar_layer.invalidate()
        _frames(ws, drv, 2)
    return list(got), band[0]


def _taps(ws, drv, monkeypatch, drawn):
    """[(action drawn, its rect, [the actions its centre's tap fired])]."""
    app = ws.editor_app
    fired = []
    monkeypatch.setattr(app, "_activate_zone_tab",
                        lambda tab: fired.append(tab) or True)
    # undo and redo live (off, a tap on them is the no-op test_top_bar pins)
    monkeypatch.setattr(ws.history, "can_both", lambda: (True, True))
    ox, oy = _bar_origin(ws)
    out = []
    for action, (x, y, w, h) in drawn:
        del fired[:]
        drv.click(ox + x + w // 2, oy + y + h // 2)
        _frames(ws, drv, 2)
        out.append((action, (x, y, w, h), list(fired)))
    return out


def _hit_runs(ws, monkeypatch, drawn, band):
    """[(action drawn, the width of the run of columns about its centre a
    tap fires it on)], the Editor's hit test swept across the lent rect at
    the item's centre row."""
    app = ws.editor_app
    fired = []
    monkeypatch.setattr(app, "_activate_zone_tab",
                        lambda tab: fired.append(tab) or True)
    # undo and redo live (off, a tap on them is the no-op test_top_bar pins)
    monkeypatch.setattr(ws.history, "can_both", lambda: (True, True))
    x0, _y0, bw, _bh = band
    out = []
    for action, (x, y, w, h) in drawn:
        py = y + h // 2

        def fires(px):
            del fired[:]
            app.bar_zone.zone_tap(px, py, band)
            return fired == [action]

        cx = x + w // 2
        lo = hi = cx
        while lo > x0 and fires(lo - 1):
            lo -= 1
        while hi + 1 < x0 + bw and fires(hi + 1):
            hi += 1
        out.append((action, hi - lo + 1 if fires(cx) else 0))
    return out


def _tap_floor(ws):
    """The board's tap floor in pixels: a bar icon at its metric class's
    unit and the chrome scale its declared glass asks for (#203)."""
    from runtime import layout_base
    unit = layout_base.CLASSES[ws.metric_class]["unit"]
    return bar_layer._BAR_ICON * unit * max(1, ws.chrome_floor)


def _editor(ws, drv, desk, size=None):
    """The Editor on Star Catcher: on a desk in a window, restored, `size`
    big where given, or full screen where `size` is "full" (its band is the
    full-screen row, between the title slot and the corner's controls)."""
    full = size == "full"
    if desk:
        ws.system.set("win_full", {"menu": full})
        ws.home.open_desk()
        _frames(ws, drv)
    ws.open_in_editor(g._cart_by_title(ws, "Star Catcher"))
    _frames(ws, drv)
    if desk:
        win = ws.wm.windows["menu"]
        assert getattr(ws.wm, "mode", None) == "desktop" and ws.wm.input_holder() == "menu"
        assert win.full() == full
        if full:
            return
        if size is not None:
            win.x, win.y = 160, 60
            ws.wm.resize_window(win, *size)
            _frames(ws, drv)
        assert win.content_rect()[:2] != (0, 0)


@pytest.mark.parametrize("config,inputs,size", [
    (DESK, "touch", None),            # the P4's Editor window, the labelled shelf
    (DESK, "touch", (520, 400)),      # a narrow window, at its workspace's least size
    (DESK, "touch", "full"),          # full screen: the row past the title slot
    (GUITION_P4, "touch", "full"),
    (HANDHELD, "touch", None),
    (HANDHELD, "tdeck", None),        # the T-Deck's trackball pointer
    (TAPFLOOR, "touch", None),        # chrome scale above the font's (#203)
])
@pytest.mark.parametrize("theme", ["moy", "blocks", "contrast"])
def test_a_tap_on_a_drawn_editor_bar_item_fires_that_item(tmp_path, monkeypatch,
                                                          config, inputs, size, theme):
    ws, drv = _ws(tmp_path, config, theme, inputs)
    _editor(ws, drv, config in DESKS, size)
    drawn = _drawn(ws, drv, monkeypatch)
    actions = [a for a, _r in drawn]
    if isinstance(size, tuple):
        # the window stops at the workspace's least size (`EditorDesk.min_window`)
        win = ws.wm.windows["menu"]
        mw, mh = ws.editor_desk.min_window()
        assert win.w >= min(mw, ws.wm.desk_rect()[2]), (win.w, mw)
    assert sorted(set(actions), key=_all(ws).index) == _all(ws), drawn
    taps = _taps(ws, drv, monkeypatch, drawn)
    wrong = [t for t in taps if t[2] != [t[0]]]
    assert not wrong, ("drawn item, its rect, what its tap fired", wrong)


@pytest.mark.parametrize("config,inputs", [
    (HANDHELD, "touch"),
    (HANDHELD, "tdeck"),
    (TAPFLOOR, "touch"),
    (DESK, "touch"),
    (GUITION_P4, "touch"),
])
@pytest.mark.parametrize("theme", ["moy", "blocks", "contrast"])
@pytest.mark.parametrize("full", [False, True])
def test_no_shipped_editor_bar_drops_an_item_or_shrinks_one_under_the_floor(
        tmp_path, monkeypatch, config, inputs, theme, full):
    """The Editor's bar on every shipped glass draws all ten items, and a
    tap fires each across at least the board's tap floor, on a band at
    least that tall: where the zone is too narrow for the ladder at the
    floor, the status widgets give it their room (`BarLayer._make_room`)
    rather than the ladder giving up an item."""
    if full and config not in DESKS:
        pytest.skip("only a desk window goes full screen")
    ws, drv = _ws(tmp_path, config, theme, inputs)
    _editor(ws, drv, config in DESKS, "full" if full else None)
    drawn, band = _drawn_in(ws, drv, monkeypatch)
    actions = [a for a, _r in drawn]
    assert sorted(set(actions), key=_all(ws).index) == _all(ws), drawn
    floor = _tap_floor(ws)
    assert band[3] >= floor, (band, floor)
    narrow = [r for r in _hit_runs(ws, monkeypatch, drawn, band) if r[1] < floor]
    assert not narrow, ("item, its hit width, under the floor of %d px" % floor, narrow)


def test_the_status_widgets_give_way_only_where_the_ladder_needs_their_room(
        tmp_path):
    """The Editor's one bar shows no Wi-Fi (look step 30), and with its room
    the Guition S3's and the T-Deck's ladders fit beside the battery and the
    clock; the S3's home keeps all three."""
    def cells(ws, where):
        return [c[0] for b in ws.bar_layer._packed(where) for c in b[3]]
    for config, gone in ((TAPFLOOR, {"wifi"}), (HANDHELD, {"wifi"})):
        ws, drv = _ws(tmp_path / config, config, "moy", "touch")
        full_cluster(ws)                    # a cell and a link: both glyphs laid out
        _editor(ws, drv, False)
        shown = cells(ws, "menu")
        assert "clock" in shown and not gone & set(shown), (config, shown)
        assert {"battery", "wifi", "clock"} <= set(cells(ws, "home")), config
        assert ws.bar_layer._packed("home") is ws.layout.bars


@pytest.mark.parametrize("where,opener", [
    ("menu", lambda ws: ws.open_in_editor(g._cart_by_title(ws, "Star Catcher"))),
    ("projects", lambda ws: ws.home.open_projects()),
])
def test_a_desk_window_zone_is_tapped_on_the_rect_it_is_drawn_on(tmp_path, monkeypatch,
                                                                 where, opener):
    """Every zone owner a desk window holds is handed one rect for its draw
    and its tap, at the zone's far end as at its head."""
    ws, drv = _ws(tmp_path, DESK, "moy", "touch")
    ws.home.open_desk()
    _frames(ws, drv)
    opener(ws)
    _frames(ws, drv)
    assert ws.bar_layer._in_window(where)
    owner = ws.bar_layer._zone_owner(where)
    drew, tapped = [], []
    real_draw = owner.draw_zone
    monkeypatch.setattr(owner, "draw_zone",
                        lambda cv, rect: (drew.append(rect), real_draw(cv, rect))[1])
    monkeypatch.setattr(owner, "zone_tap",
                        lambda px, py, rect=None: (tapped.append(rect), False)[1])
    ws.bar_layer.invalidate()
    _frames(ws, drv, 2)
    assert drew, "the window's bar drew no zone"
    win = ws.wm.windows[ws.wm.input_holder()]
    cx, cy = win.content_rect()[:2]
    bar = win.ctx.layout.bars[0][1]
    x, y, w, h = drew[-1]
    for px in (x + 4, x + w - 4):
        del tapped[:]
        drv.click(cx + bar[0] + px, cy + bar[1] + y + h // 2)
        _frames(ws, drv, 2)
        assert tapped == [drew[-1]], (px, tapped, drew[-1])


@pytest.mark.parametrize("config", [TAPFLOOR, DESK])
def test_a_bar_draws_one_icon_size_across_its_tray_and_zone(tmp_path, config):
    """Where the chrome scale is above the font scale (the tap-floored
    Guition, a P4 desk at chrome size 2 and font scale 1) the bar's cells are
    the chrome scale's, but every icon alone in it -- the tray's Wi-Fi,
    battery or control center's icon -- draws at its zone's size (16 units at the zone's scale),
    centred in its cell, which keeps the chrome scale's tap."""
    from runtime import bar_engine
    ws, drv = _ws(tmp_path, config, "moy", "touch")
    if config in DESKS:
        ws.home.open_desk()
    _frames(ws, drv)
    zs = max(1, ws.layout.fs)                       # the zone's scale (`_ZoneSink.zone_scale`)
    side = 16 * zs
    assert zs < ws.layout.cs, "the chrome scale is the font's: nothing to pin"
    cv = ws.sys_canvas
    page = bar_engine._page()
    seen = 0
    for name in ("wifi", "battery", "control"):
        r = page.rect_of(name)
        if r is None:
            continue
        x, y, w, h = r
        assert h >= 2 * side, (name, r, side)          # the cell is the chrome scale's
        ink = [(px, py) for py in range(y, y + h) for px in range(x, x + w)
               if _diff(cv, px, py, x, py)]
        assert ink, name
        xs = [p[0] for p in ink]
        ys = [p[1] for p in ink]
        iw, ih = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        assert iw <= side and ih <= side, (name, iw, ih, side)
        cy = (min(ys) + max(ys) + 1) / 2
        assert abs(cy - (y + h / 2)) <= side / 4, (name, cy, r)
        seen += 1
    assert seen, "the bar drew no tray"


def _diff(cv, x, y, x0, y0):
    """Whether pixel (x, y) differs from the ground at (x0, y0) by more
    than a shade."""
    a = cv._buf[(y * cv.w + x) * 2] << 8 | cv._buf[(y * cv.w + x) * 2 + 1]
    b = cv._buf[(y0 * cv.w + x0) * 2] << 8 | cv._buf[(y0 * cv.w + x0) * 2 + 1]
    return sum(abs((a >> s & m) - (b >> s & m)) for s, m in ((11, 31), (5, 63), (0, 31))) > 6


# -- the Guition S3 held upright, and a phone's page: 320 px of bar -------------------------

UPRIGHT = "guition_320x480_tapfloor_dark"
_TABS = _ALL[:7]


def _upright(tmp_path, w, h=480):
    """The upright S3's console, its glass `w` wide, on the Editor."""
    import moy_ui
    from runtime import host_api
    moy_ui.theme_uninstall()
    cfg = dict(g.CONFIGS[UPRIGHT])
    cfg["theme"] = "moy"
    cfg["sys_size"] = (w, h)
    ws = g._build(cfg, tmp_path / ("carts%d" % w))
    ws.use_inputs([("local", "touch")])
    drv = host_api.ConsoleDriver(ws)
    _editor(ws, drv, False)
    return ws, drv


def _row(ws):
    """The upright Editor's row: its zone owner, its zone on the bar and
    its cells [(tab, icon, rect)] there."""
    bl = ws.bar_layer
    own = bl._zone_owner("menu")
    zone = bar_layer._cell_of(bl._packed("menu")[0:1], "zone")[1]
    return own, zone, ws.editor_app.zone_cells(zone)


def _shown(ws, where="menu"):
    return [c[0] for b in ws.bar_layer._packed(where) for c in b[3]]


def test_the_upright_editor_bar_shows_every_item(tmp_path, monkeypatch):
    """320 px hold Moy, the seven tabs, undo, redo and Play: the status
    widgets give their room, the clock last, and the ten cells share the
    zone, each narrower than the tap floor's square and the band's height
    tall (`BarZone.LEAST_W`). A tap fires its item wherever on the bar's
    height it lands, with nothing dead between two cells."""
    ws, drv = _upright(tmp_path, 320)
    assert _shown(ws) == ["menu", "zone"], "the clock gave its room last"
    assert "clock" in _shown(ws, "home")
    own, zone, cells = _row(ws)
    assert own.shared and not own.folded and own.strip is None
    assert [t for t, _i, _r in cells] == _ALL, cells
    floor = _tap_floor(ws)
    least = own.least(zone[3])
    assert zone[3] >= floor and least == floor * 3 // 4
    widths = set(r[2] for _t, _i, r in cells)
    assert len(widths) == 1 and least <= min(widths) < floor, widths
    for a, b in zip(cells, cells[1:7]):
        assert a[2][0] + a[2][2] == b[2][0], "tab to tab, edge to edge"
    fired = []
    monkeypatch.setattr(ws.editor_app, "_activate_zone_tab", lambda tab: fired.append(tab) or True)
    monkeypatch.setattr(ws.history, "can_both", lambda: (True, True))
    ox, oy = _bar_origin(ws)
    bar = ws.layout.bars[0][1]
    for tab, _icon, r in cells:
        for x, y in ((r[0], 1), (r[0] + r[2] - 1, bar[3] - 2)):     # its corners on the bar
            del fired[:]
            drv.click(ox + x, oy + y)
            _frames(ws, drv, 2)
            assert fired == [tab], (tab, (x, y), fired)


def test_a_wider_upright_bar_takes_its_clock_and_its_cells_size_back(tmp_path):
    """The widths come from the zone: a glass wide enough for the cells'
    least widths beside the clock keeps the clock, and from there on a
    wider glass has wider cells."""
    seen = []
    for w in (320, 344, 360, 400):
        ws, _drv = _upright(tmp_path, w)
        own, zone, cells = _row(ws)
        assert [t for t, _i, _r in cells] == _ALL, (w, cells)
        seen.append(("clock" in _shown(ws), min(r[2] for _t, _i, r in cells)))
        assert seen[-1][1] >= own.least(zone[3]), (w, seen)
    assert [c for c, _w in seen] == [False, True, True, True], seen
    assert seen[1][1] < seen[2][1] < seen[3][1], seen


def test_a_finger_scrolls_a_bar_too_narrow_for_its_tabs_and_a_tap_opens_one(tmp_path, monkeypatch):
    """A row whose cells do not fit at their least width (no shipped bar's
    today: here the least is the tap floor's whole square): undo and redo
    are in the More, and the tabs scroll in their strip beside Play, none
    of them in the menu."""
    from runtime import uitree_editor
    monkeypatch.setattr(uitree_editor.BarZone, "LEAST_W", (1, 1))
    ws, drv = _upright(tmp_path, 320)
    ws.text.set_menu_view("code")
    _frames(ws, drv, 2)
    own, zone, cells = _row(ws)
    assert own.strip is not None and [c[1] for c in own.folded] == ["undo", "redo"]
    assert "music" not in [t for t, _i, _r in cells], "past the strip's end"
    ox, oy = _bar_origin(ws)
    sx = ox + own.strip[0] + own.strip[2] - 10
    sy = oy + zone[1] + zone[3] // 2
    drv.touch(sx, sy)
    _frames(ws, drv, 1)
    for i in range(1, 11):
        drv.touch_drag(sx - 12 * i, sy)
        _frames(ws, drv, 1)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert ws.menu_view == "code", "a drag opens nothing"
    own, zone, cells = _row(ws)
    at = dict((t, r) for t, _i, r in cells)
    assert "music" in at and "cards" not in at, cells
    r = at["music"]
    drv.click(ox + r[0] + r[2] // 2, oy + r[1] + r[3] // 2)
    _frames(ws, drv, 2)
    assert ws.menu_view == "music"
    for tab in _TABS:                       # the current tab whole in the strip, whichever it is
        ws.text.set_menu_view(tab)
        own, zone, cells = _row(ws)
        x0, x1 = own.strip[0], own.strip[0] + own.strip[2]
        got = [r for t, _i, r in cells if t == tab]
        assert got and x0 <= got[0][0] and got[0][0] + got[0][2] <= x1, (tab, got, own.strip)
    fired = []
    monkeypatch.setattr(ws.editor_app, "_activate_zone_tab", lambda tab: fired.append(tab) or True)
    play = [r for t, _i, r in _row(ws)[2] if t is None][0]
    drv.click(ox + play[0] + play[2] // 2, oy + play[1] + play[3] // 2)
    _frames(ws, drv, 2)
    assert fired == [None], "Play stands outside the strip, and takes its own tap"


def _tab(tmp_path, size, tab):
    """The Editor's `tab` on the S3's glass, upright or on its side."""
    ws, drv = _upright(tmp_path, *size)
    ws.text.set_menu_view(tab)
    _frames(ws, drv, 3)
    return ws, drv


@pytest.mark.parametrize("size,below,cols", [((320, 480), True, 8), ((480, 320), False, 4)])
def test_the_sprites_tab_s_colours_and_flags_are_a_finger_s(tmp_path, size, below, cols):
    """Under the board's tap floor each of the palette's colours is 30 px
    (owner, 2026-12-24): beside the grid on the glass on its side, under it
    upright, where the flags take a row of their own; the map keeps its
    whole 128."""
    ws, _drv = _tab(tmp_path, size, "paint")
    layer = ws.layer_of("paint")
    lay = layer.layout
    assert (lay.below, lay.cols) == (below, cols) and lay.sw * lay.unit >= 30
    r = layer.page.rect_of("color")
    assert r[2] >= cols * 30 and r[3] >= 16 // cols * 30, r
    assert layer.page.rect_of("map")[2] >= 128 and lay.span >= 96
    if below:
        assert layer._flag_pitch(layer._flags_w)[0] >= 30


@pytest.mark.parametrize("size", [(320, 480), (480, 320)])
def test_the_brushes_are_a_finger_s_and_a_tap_picks_the_one_under_it(tmp_path, size):
    """Under the board's tap floor a brush is 30 px, three across, as many
    rows as the column holds: a tap on the last one picks it, and the pager
    steps by what a page shows."""
    ws, _drv = _tab(tmp_path, size, "map")
    ui, lay = ws.map_ui, ws.map_ui.layout
    assert lay.bcell * lay.bk >= 30 and lay.bcols == 3 and lay.brushes == 3 * lay.brows
    r = ui.page.rect_of("brushes")
    assert r[2] >= 3 * lay.bcell and r[3] >= lay.brows * lay.bcell, r
    edge = 6 * lay.bk
    ui.brush_tap(edge + 2 * lay.bcell + 5, edge + (lay.brows - 1) * lay.bcell + 5)
    assert ui.brush() == lay.brushes - 1
    ui.page_step(1)
    assert ui.brush_ids()[0] == lay.brushes and ui.pager()[2].startswith("2 / ")


def test_the_step_s_cells_are_a_finger_s(tmp_path):
    """The Music tab's step row under the board's tap floor: its wave, volume
    and effect cells 30 px both ways, all on the glass."""
    ws, drv = _tab(tmp_path, (320, 480), "music")
    ws.music_ui.set_view("sounds")
    _frames(ws, drv, 3)
    hits = ws.music_ui.view.hits["step"]
    assert [h[4] for h in hits] == ["wave+", "vol+", "fx_menu"]
    for x, _y, w, h, _verb, _arg in hits:
        assert w >= 30 and h >= 30 and x >= 0 and x + w <= 320, hits


def test_the_code_tab_s_status_line_takes_its_button_s_height(tmp_path):
    """The status line's row is as tall as its tools button, a finger's, and
    no taller than the lines over it leave: under the docked keyboard the
    code keeps the rest."""
    ws, _drv = _tab(tmp_path, (320, 480), "code")
    page = ws.layer_of("code").page
    tools, syms, code = (page.rect_of(k) for k in ("tools", "symbols", "code"))
    line = ws.code_layout.lh
    assert tools[3] == 30 and syms[1] - (code[1] + code[3]) < 30 + line, (tools, syms, code)


def test_the_scene_s_column_says_nothing_picked_on_one_line(tmp_path):
    """The column beside the view pads its rows as its brushes are, 6 px on
    every handheld, so its heading fits over the help under it."""
    from runtime import layout_base, ui_draw
    ws, _drv = _tab(tmp_path, (320, 480), "scene")
    r = ws.scene_ui.page.rect_of("none_row")
    lay = ws.scene_ui.layout
    pad = lay.pad1 * layout_base.scale(lay.fs)
    assert pad == 6 and ui_draw.text_width("Nothing picked", lay.fs, "ui") <= r[2] - 2 * pad, r
