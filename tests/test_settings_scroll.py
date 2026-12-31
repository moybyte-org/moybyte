"""Settings' rows page scrolls (docs/history/look_2026-10.md step 19): the page
(runtime/toolkit/ui_draw.py) keeps the focused row in view as the keys move
it, a finger drag scrolls it and is no tap, and a clean tap activates the row
under it. The rows are the session's (`_settings_rows`, memoized on the
capabilities), the page its groups of them.
"""

import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_DT = 1 / 30


def _ws(tmp_path, ota=False, **kw):
    """Settings open on a fresh console; `ota`: with the update rows, which
    the page holds from its first frame."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"), **kw)
    if ota:
        _force_ota_rows(ws)
    ws.open_settings()
    return ws


def _force_ota_rows(ws):
    # No real updater on the host; flip the cached availability flags so
    # _settings_rows appends UPDATE FW + CHANNEL + UPDATE ONLINE.
    ws._updater_ok = True
    ws._online_ok = True


def _drv(ws):
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    drv.frame(_DT)
    drv.frame(_DT)
    return drv


def _band(ws):
    """A digest of the page's content rect, the bar's rows left out."""
    cv = ws.sys_canvas
    lay = ws.layout
    buf = bytes(cv._buf)
    row = 2 * cv.w
    return hashlib.sha1(buf[lay.cy * row:(lay.cy + lay.ch) * row]).hexdigest()


def _feed(ws, drv, x, y, *, press=False, down=True):
    """One pointer sample through the REAL console path (the device loop's
    handle_pointer + frame), so these exercise the same routing the glass does."""
    if press:
        drv.touch(x, y)
    elif down:
        drv.touch_drag(x, y)
    else:
        ws.pointer.place(int(x), int(y))
        drv.touch_up()
    drv.frame(_DT)


def _drag(ws, drv, x, y0, dy, steps=12, still=0):
    """A drag of `dy` in `steps` samples, held `still` frames before it lets go."""
    _feed(ws, drv, x, y0, press=True)
    for i in range(1, steps + 1):
        _feed(ws, drv, x, y0 + dy * i // steps)
    for _ in range(still):
        _feed(ws, drv, x, y0 + dy)
    _feed(ws, drv, x, y0 + dy, down=False)


def _settle(ws, drv, most=60):
    """Frames until no page of Settings glides or coasts."""
    for _ in range(most):
        if not ws.settings_layer._host.moving:
            return
        drv.frame(_DT)
    raise AssertionError("the page never came to rest")


def test_every_row_is_reachable_by_keyboard(tmp_path):
    """Walking down reaches the first page's last section, scrolled into view,
    and walking back up reaches the first row with the page back at its top."""
    ws = _ws(tmp_path, ota=True)
    drv = _drv(ws)
    sl = ws.settings_layer
    top = _band(ws)
    assert sl._focused == "volume"
    seen = [sl._focused]
    for _ in range(40):
        drv.press("down")
        drv.frame(_DT)
        drv.frame(_DT)
        if sl._focused == seen[-1]:
            break
        seen.append(sl._focused)
    assert "updates/section" in seen, "the sections below the fold are reached"
    assert seen[-2:] == ["console/section", "dev/section"], "This console and Developer are the last stops"
    assert _band(ws) != top, "the page scrolled to keep focus in view"
    for _ in range(len(seen) - 1):      # one more goes on to the bar
        drv.press("up")
        drv.frame(_DT)
        drv.frame(_DT)
    assert sl._focused == "volume"
    _settle(ws, drv)
    assert _band(ws) == top, "back at the top, the page is as it opened"


def test_set_msel_reads_and_moves_the_focused_row(tmp_path):
    ws = _ws(tmp_path)
    drv = _drv(ws)
    sl = ws.settings_layer
    rows = sl._settings_rows()
    i = [r[0] for r in rows].index("volume")
    sl.set_msel = i
    drv.frame(_DT)
    assert sl._focused == "volume" and sl.set_msel == i


def test_a_drag_scrolls_the_page_and_is_no_tap(tmp_path):
    ws = _ws(tmp_path, ota=True)
    drv = _drv(ws)
    sl = ws.settings_layer
    lay = ws.layout
    top = _band(ws)
    x = lay.cx + lay.cw // 2
    _drag(ws, drv, x, lay.cy + lay.ch * 2 // 3, -lay.ch // 2, still=4)
    assert _band(ws) != top, "the rows moved under the finger"
    assert not (sl.showing("wifi") or sl.showing("bt") or sl.showing("crash") or sl.showing("tz")), \
        "letting go of a drag opened nothing"
    moved = _band(ws)
    for _ in range(10):
        drv.frame(_DT)
    assert _band(ws) == moved, "a finger held still lets the page rest where it left it"
    assert not sl._host.moving


def test_a_fling_coasts_the_page_and_the_gate_recloses(tmp_path):
    """A drag let go at speed flings the page on (the engine's fling, every
    verbs page's): it keeps moving with no input, comes to rest, and then
    the console paints nothing more."""
    ws = _ws(tmp_path, ota=True)
    drv = _drv(ws)
    sl = ws.settings_layer
    lay = ws.layout
    x = lay.cx + lay.cw // 2
    _drag(ws, drv, x, lay.cy + lay.ch * 2 // 3, -24, steps=2)
    assert sl._host.moving, "the release flung the page"
    at = _band(ws)
    drv.frame(_DT)
    assert _band(ws) != at, "the page coasts on with no finger"
    _settle(ws, drv)
    assert not (sl.showing("wifi") or sl.showing("bt") or sl.showing("crash") or sl.showing("tz"))
    drv.frame(_DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(5):
        drv.frame(_DT)
    assert ws.frame_state.frames_drawn == drawn, "at rest, the gate closes"


def test_a_tap_on_a_row_activates_it(tmp_path):
    ws = _ws(tmp_path)
    drv = _drv(ws)
    sl = ws.settings_layer
    bx, by, bw, bh = sl._host.box("wifi")
    _feed(ws, drv, bx + bw // 2, by + bh // 2, press=True)
    _feed(ws, drv, bx + bw // 2, by + bh // 2, down=False)
    drv.frame(_DT)
    assert sl.showing("wifi"), "the tapped Wi-Fi row opened its panel"


def test_the_windowed_page_scrolls(tmp_path):
    """The same drag inside the desk's Settings WINDOW (window-local coords
    under the window's own layout)."""
    ws = _ws(tmp_path, sys_size=(2048, 1200), font_scale=2, windowed=True)
    _force_ota_rows(ws)
    drv = _drv(ws)
    win = ws.wm.windows["settings"]
    lay = win.ctx.layout
    ox, oy = win.x + 1, win.y + 1 + win.title_h
    sl = ws.settings_layer
    before = hashlib.sha1(bytes(ws.sys_canvas._buf)).hexdigest()
    _drag(ws, drv, ox + lay.cx + lay.cw // 2, oy + lay.cy + lay.ch * 2 // 3, -lay.ch // 2)
    after = hashlib.sha1(bytes(ws.sys_canvas._buf)).hexdigest()
    assert after != before
    assert not sl.showing("wifi")


def test_a_windowed_page_let_go_mid_swipe_rests_where_it_coasted(tmp_path):
    """Letting go of the desk window's page mid-swipe never snaps the rows
    back to the top (the on-glass "thrown at the start" report): the release
    coasts on in the swipe's direction, then the rows hold where they
    stopped. Read as the boards' suites read it: how far `state`'s focused
    row moved up."""
    from runtime.dev_channel import _remote_state
    ws = _ws(tmp_path, sys_size=(2048, 1200), font_scale=2, windowed=True)
    _force_ota_rows(ws)
    drv = _drv(ws)
    win = ws.wm.windows["settings"]
    ws.wm.resize_window(win, win.w, 340)
    for _ in range(3):
        drv.frame(_DT)
    lay = win.ctx.layout
    ox, oy = win.x + 1, win.y + 1 + win.title_h

    def at():
        return _remote_state(ws)["settings"]["focus_box"][1]

    top = at()
    x = ox + lay.cx + lay.cw // 2
    _drag(ws, drv, x, oy + lay.cy + lay.ch * 2 // 3, -lay.ch // 3, steps=4)
    let_go = at()
    assert let_go < top, "the swipe moved the rows up"
    _settle(ws, drv)
    rest = at()
    assert rest <= let_go, "the release snapped the rows back toward the top"
    for _ in range(10):
        drv.frame(_DT)
    assert at() == rest, "the rows hold where they stopped"


# -- the row set is memoized (P4 allocation, 2026-07-26) ------------------------

def test_settings_rows_are_memoized(tmp_path):
    """_settings_rows must return the SAME tuple until a capability flips.

    It reads as a cheap accessor, so callers treat it as one: the draw loop asks
    once per ROW and the pointer/scroll paths ask again, ~15 times per frame, and
    each call used to rebuild the tuple through up to four concatenations. On P4
    glass that was ~2.3KB of the ~4.5KB a Settings frame allocated (measured with
    tools/p4_alloc.py). Identity is the assertion because it is what proves no
    rebuild happened -- equality would pass on a fresh copy."""
    ws = _ws(tmp_path)
    lay = ws.settings_layer
    first = lay._settings_rows()
    assert lay._settings_rows() is first
    assert lay._settings_rows() is first


def test_a_capability_appearing_rebuilds_the_rows(tmp_path):
    """...and the memo must not outlive the flags it was built from: an updater
    that becomes available mid-session has to show up."""
    ws = _ws(tmp_path)
    lay = ws.settings_layer
    before = lay._settings_rows()
    assert "UPDATE FW" not in [r[1] for r in before]
    _force_ota_rows(ws)
    after = lay._settings_rows()
    assert after is not before
    assert "UPDATE FW" in [r[1] for r in after]
    assert lay._settings_rows() is after          # ...and the new set caches too


def test_the_c6_row_is_capability_gated_and_opens_the_flow(tmp_path):
    """UPGRADE C6 RADIO (#7/#58) appears exactly where ws.c6_updater is
    injected (the P4) and nowhere else -- the same gating as BLUETOOTH/CRISP,
    so every other board's Settings rows and frozen pixels stay untouched."""
    ws = _ws(tmp_path)
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "update_c6" not in keys, "no capability -> no row (goldens depend on it)"

    ws.c6_updater = object()
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    after = keys[keys.index("update_c6") + 1:]
    assert set(after) <= {"password", "services"}, \
        "the row joins the update group at its bottom, only Access's rows after it"

    opened = []
    ws.update_ui.open_update_c6 = lambda: opened.append(1)
    ws.settings_layer._activate_settings_action("update_c6")
    assert opened == [1]


def test_a_key_step_paints_once(tmp_path):
    """A down press moves focus and its scroll at the engine's begin, so a
    press that scrolls nothing paints one frame and owes none after it; one
    that scrolls paints the glide's frames and rests when it lands
    (docs/history/scroll_and_text_2026-10.md §7)."""
    import moy_ui
    ws = _ws(tmp_path, ota=True)
    drv = _drv(ws)
    sl = ws.settings_layer
    lay = ws.layout
    for _ in range(3):
        drv.frame(_DT)
    kinds = set()
    for _ in range(10):
        off = moy_ui.api_offset(sl._host.ctx, lay.cx + 4, lay.cy + lay.ch // 2)
        drawn = ws.frame_state.frames_drawn
        drv.press("down")
        for _ in range(20):
            drv.frame(_DT)
        paints = ws.frame_state.frames_drawn - drawn
        if moy_ui.api_offset(sl._host.ctx, lay.cx + 4, lay.cy + lay.ch // 2) == off:
            assert paints == 1, "a step in view paints once: %d" % paints
            kinds.add("still")
        else:
            assert 2 <= paints <= 12, "a glide's frames, then rest: %d" % paints
            kinds.add("glide")
    assert kinds == {"still", "glide"}


def test_the_time_zone_page_opens_on_its_zone_with_no_frame_forced(tmp_path):
    """The Time zone picker focuses the zone in force as it opens, a row below
    what its first frame shows: the frame that focus owes is painted on its
    own (no key, no mark_dirty), and it scrolls that row into view."""
    ws = _ws(tmp_path)
    ws.toggles.set_time_zone("CET-1CEST,M3.5.0,M10.5.0/3", persist=False)
    drv = _drv(ws)
    ws.settings_layer.open_page("tz")
    for _ in range(30):
        drv.frame(_DT)
    sl, lay = ws.settings_layer, ws.layout
    fid = sl._sub_focused
    assert fid and fid.startswith("CET-1CEST"), fid
    x, y, w, h = sl._sub.box(fid)
    assert lay.cy <= y and y + h <= lay.cy + lay.ch, ((x, y, w, h), (lay.cy, lay.ch))


def test_in_a_desk_window_the_page_starts_under_the_title_strip(tmp_path):
    """In a desk window the title strip is Settings' bar: its page fills the
    window's content, no empty band reserved over its first rows."""
    ws = _ws(tmp_path, sys_size=(1024, 600), windowed=True)
    drv = _drv(ws)
    for _ in range(4):
        drv.frame(_DT)
    win = ws.wm.windows["settings"]
    cx, cy, cw, _ch = win.content_rect()
    cv = ws.glass_canvas
    band = ws.layout.cy
    buf = bytes(cv._buf)
    seen = {buf[2 * (y * cv.w + x):2 * (y * cv.w + x) + 2]
            for y in range(cy, cy + band) for x in range(cx, cx + cw)}
    assert len(seen) > 2, "the window's top %d rows are one flat fill" % band


# -- the column on a wide page (moy_ui.h's MOY_UI_COLUMN) ---------------------------

def _wide(tmp_path, size=(1280, 800), inch=10.1, fs=1, full=True):
    """Settings over the whole of a P4's glass, or in the window it opens in."""
    ws = _ws(tmp_path, ota=True, sys_size=size, font_scale=fs, windowed=True, panel_diagonal_in=inch)
    drv = _drv(ws)
    if full and ws.windowed_chrome:
        ws.wm.toggle_max(ws.wm.windows["settings"])
        for _ in range(3):
            drv.frame(_DT)
    return ws, drv


def test_a_wide_page_stands_in_a_column_and_no_other_does(tmp_path):
    """A wide desk window splits into the sidebar and the open section; an
    upright glass or a narrow window stays one column, and a subpage on a
    wide desk stands in a centered 640 px column."""
    for i, (size, inch, fs, full, is_two) in enumerate((
            ((1280, 800), 10.1, 1, True, True),
            ((1024, 600), 7.0, 1, True, True),
            ((800, 1280), 10.1, 1, True, False),
            ((1280, 800), 10.1, 1, False, True))):
        ws, _drv_ = _wide(tmp_path / str(i), size, inch, fs, full)
        sl = ws.settings_layer
        assert sl.rows.two is is_two, (size, fs, full)
        if is_two:
            sx, _sy, sw, _sh = sl._host.box("general/section")
            wx, _wy, ww, _wh = sl._host.box("wifi")
            assert sx + sw < wx and ww > sw, (size, (sx, sw), (wx, ww))
        else:
            bx, _y, bw, _h = sl._host.box("wifi")
            assert bx < 32 * fs and bw > size[0] - 64 * fs, (size, fs, bx, bw)


def _on_glass(ws, x, y):
    """A point of the page's canvas, on the glass."""
    r = ws.wm.windows["settings"].content_rect()
    return r[0] + x, r[1] + y


def test_the_page_scrolls_beside_its_column_and_a_tap_there_opens_nothing(tmp_path):
    """A subpage (Time zone) on a wide desk stands in a centered column: a
    drag beside the column scrolls it, and a tap beside it picks nothing."""
    ws, drv = _wide(tmp_path)
    sl = ws.settings_layer
    sl.open_page("tz")
    for _ in range(4):
        drv.frame(_DT)
    fid = sl._sub_focused
    top = sl._sub.box(fid)
    assert top[0] >= 300 and top[2] <= 660, top
    for x in (60, 1200):
        _drag(ws, drv, *_on_glass(ws, x, 600), -300, still=4)
        for _ in range(20):
            drv.frame(_DT)
        assert sl._sub.box(fid) != top, "a drag beside the column scrolls the page"
        assert sl.page == "tz"
        _drag(ws, drv, *_on_glass(ws, x, 200), 400, still=4)
        for _ in range(20):
            drv.frame(_DT)
        assert sl._sub.box(fid) == top
        _feed(ws, drv, *_on_glass(ws, x, top[1] + 8), press=True)
        _feed(ws, drv, *_on_glass(ws, x, top[1] + 8), down=False)
        for _ in range(3):
            drv.frame(_DT)
        assert sl.page == "tz", "a tap level with a row is no tap on it"


def test_a_region_as_wide_as_the_column_scrolls_beside_it_too(tmp_path):
    """The Achievements page's cards scroll in a region of their own."""
    ws, drv = _wide(tmp_path)
    sl = ws.settings_layer
    sl.open_page("achievements")
    for _ in range(3):
        drv.frame(_DT)
    top = _band(ws)
    _drag(ws, drv, *_on_glass(ws, 60, 600), -300, still=4)
    for _ in range(30):
        drv.frame(_DT)
    assert _band(ws) != top


# -- the sections ------------------------------------------------------------------

def _shown(ws, drv, key):
    ws.settings_layer.show_row(key)
    for _ in range(4):
        drv.frame(_DT)


def _back(ws, drv):
    ws.input_policy.back(leave=True)
    for _ in range(4):
        drv.frame(_DT)


@pytest.mark.parametrize("kw", [{}, {"sys_size": (800, 1280), "windowed": True, "panel_diagonal_in": 10.1}],
                         ids=["handheld", "upright desk"])
def test_back_from_a_linked_section_rests_on_its_row(tmp_path, kw):
    """A link opens the section that has its row, one page over the first
    however many came before it, and Back rests on that section's row."""
    ws = _ws(tmp_path, ota=True, **kw)
    drv = _drv(ws)
    sl = ws.settings_layer
    for key, sec in (("services", "access"), ("ota_channel", "updates")):
        _shown(ws, drv, key)
        assert sl._focused == key and sl.rows.over()
    _back(ws, drv)
    assert not sl.rows.over()
    assert sl._focused == sec + "/section"
    _shown(ws, drv, "volume")
    assert sl._focused == "volume" and not sl.rows.over()


def test_a_link_on_a_wide_desk_shows_its_section_beside_the_first_page(tmp_path):
    ws = _ws(tmp_path, ota=True, sys_size=(1280, 800), windowed=True, panel_diagonal_in=10.1)
    drv = _drv(ws)
    _shown(ws, drv, "ota_channel")
    sl = ws.settings_layer
    assert sl._focused == "ota_channel" and not sl.rows.over()
    kinds = sl.rows.kinds()
    assert "general/section" in kinds and "updates/section" in kinds
    # the open section's row stands on the tint, with the focus beside it
    cv = ws.glass_canvas

    def ground(key):
        x, y, w, h = sl._host.box(key)
        x, y = _on_glass(ws, x + w - 6, y + h // 2)
        return bytes(cv._buf[2 * (y * cv.w + x):][:2])
    assert ground("updates/section") != ground("general/section") == ground("games/section")


@pytest.mark.parametrize("kw", [
    {"sys_size": (1280, 800), "windowed": True, "panel_diagonal_in": 10.1},
    {"sys_size": (800, 1280), "windowed": True, "panel_diagonal_in": 10.1},
    {},
], ids=["wide", "upright", "handheld"])
def test_theme_and_wallpaper_inside_settings_on_all_three_sizes(tmp_path, kw):
    """Theme and wallpaper is a page over Settings' rows as any other is, its
    way back to its row in Home and look."""
    ws = _ws(tmp_path, **kw)
    drv = _drv(ws)
    sl = ws.settings_layer
    sl._activate_settings_action("appearance")
    for _ in range(6):
        drv.frame(_DT)
    assert sl.page == "appearance"
    assert sl.page_title() == "Theme and wallpaper"
    sl.appearance.open_walls()
    for _ in range(4):
        drv.frame(_DT)
    assert sl.page_title() == "Wallpaper"
    _back(ws, drv)
    assert sl.page == "appearance" and sl.page_title() == "Theme and wallpaper"
    _back(ws, drv)
    assert sl.page is None and sl._focused == "appearance"


def test_appearance_doors_land_in_settings_and_back_returns_to_caller(tmp_path):
    """Opening Theme and wallpaper from the desk menu or open_appearance lands
    on Settings' Theme and wallpaper page, and Back returns to the caller."""
    from runtime import host_app
    # Handheld: from home -> open_appearance -> Back returns to home
    ws = host_app.build_workstation(str(tmp_path / "hh"))
    drv = _drv(ws)
    ws.open_appearance()
    for _ in range(6):
        drv.frame(_DT)
    assert ws.screen == "settings" and ws.settings_layer.page == "appearance"
    _back(ws, drv)
    assert ws.screen != "settings"
    # ...and from an app to that app, as it was
    ws.spine.open_app(ws.app("files"))
    drv.frame(_DT)
    ws.open_appearance()
    for _ in range(6):
        drv.frame(_DT)
    _back(ws, drv)
    assert ws.screen == "files"
    # ...and Settings' own row leads back to Settings, whatever opened the page before
    ws.open_settings()
    ws.settings_layer._activate_settings_action("appearance")
    for _ in range(6):
        drv.frame(_DT)
    _back(ws, drv)
    assert ws.screen == "settings" and ws.settings_layer.page is None

    # Desk: from desk menu -> _open_appearance -> Back closes Settings
    ws2 = host_app.build_workstation(str(tmp_path / "desk"), sys_size=(1280, 800),
                                     windowed=True, panel_diagonal_in=10.1)
    drv2 = _drv(ws2)
    ws2.wm._backdrop_layer._open_appearance()
    for _ in range(6):
        drv2.frame(_DT)
    assert "settings" in ws2.wm.windows and ws2.settings_layer.page == "appearance"
    _back(ws2, drv2)
    assert "settings" not in ws2.wm.windows
    # over a Settings window already open: Back is its rows
    ws2.open_settings()
    ws2.wm._backdrop_layer._open_appearance()
    for _ in range(6):
        drv2.frame(_DT)
    _back(ws2, drv2)
    assert "settings" in ws2.wm.windows and ws2.settings_layer.page is None


def test_settings_engine_reports_focused_stop_on_rows_and_theme_page(tmp_path):
    """SettingsLayer.engine exposes the active uitree Engine so window.__moyState
    (`input.stop`) reports the focused row key on Settings' rows and subpages."""
    ws = _ws(tmp_path, sys_size=(1280, 800), windowed=True, panel_diagonal_in=10.1)
    drv = _drv(ws)
    sl = ws.settings_layer
    assert sl.engine is not None and sl.engine.focus_key == "general/section"
    _shown(ws, drv, "appearance")
    assert sl.engine.focus_key == "appearance"
    sl._activate_settings_action("appearance")
    for _ in range(6):
        drv.frame(_DT)
    assert sl.page == "appearance"
    assert sl.engine is sl.appearance.engine
    assert sl.engine.focus_key == "moy/use"
    sl.appearance.show_row("Accent")
    for _ in range(4):
        drv.frame(_DT)
    assert sl.engine.focus_key == "accent"
    sl.appearance.change("accent", sl.appearance.accent_value("coral"))
    for _ in range(4):
        drv.frame(_DT)
    sl.appearance.show_row("Name")
    for _ in range(4):
        drv.frame(_DT)
    assert sl.engine.focus_key == "name_ask"
    sl.appearance.open_name()
    for _ in range(4):
        drv.frame(_DT)
    assert sl.engine.focus_key == "name"
