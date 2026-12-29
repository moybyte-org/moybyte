"""The bar widgets' popovers (runtime/system/popover.py,
docs/theme_and_shell_2026-11.md §8.6) as a user drives them: the clock's
month, paged by the arrows and, on the desk and under touch, by its
chevrons, back on this month at each open; the control center, on the desk
and a handheld, whose sliders move Settings' levels by keys and taps and
whose Wi-Fi row opens the Wi-Fi popover; every one closed by B, a
tap outside it and a tap on its anchor. An app's status section in them is
test_status_items.py's."""

import pytest

from ws_helpers import build_desktop_ws, build_ws, make_drv


def shift_month(y, m, n):
    """(year, month) `n` months after month `m` of year `y`."""
    k = y * 12 + (m - 1) + n
    return k // 12, k % 12 + 1


def _desk(tmp_path):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.home.open_desk()
    drv = make_drv(ws)
    drv.frame(1 / 30)
    return ws, drv


def _handheld(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    for _ in range(3):
        drv.frame(1 / 30)
    return ws, drv


def _press(drv, name, frames=2):
    drv.press(name)
    for _ in range(frames):
        drv.frame(1 / 30)


def _tap(drv, x, y, frames=2):
    drv.click(x, y)
    for _ in range(frames):
        drv.frame(1 / 30)


def _cell(ws, where, name):
    _bar, (x, y, w, h) = ws.bar_layer.cell(where, name)
    return x + w // 2, y + h // 2


def _open_by_tap(ws, drv, where, name):
    ws.bar_layer.handle_bar_tap(where, *_cell(ws, where, name))
    drv.frame(1 / 30)
    assert ws.sysmenu.open and ws.sysmenu.widget == name


def _shown(ws):
    """The month the open clock popover shows: (year, month)."""
    y, m, _d = ws.sysmenu.comp.month()
    return y, m


def _this_month(ws):
    y, m, _d = ws.bar_layer.today()
    return y, m


def _box(ws, key):
    """The rect of the open popover's row `key` ("volume", "brightness")."""
    return ws.sysmenu.comp.host.box({"volume": "vol", "brightness": "bri"}[key])


def _chevrons(ws, drv):
    """Tap along the head of the open month, from its right, until a tap
    pages it: the steps the taps made, in order (the next month's chevron
    stands right of the previous one's)."""
    px, py, pw, ph = ws.sysmenu.panel_rect()
    steps = []
    for dx in range(4, pw // 2, 4):
        for dy in range(4, min(ph, 72), 4):
            before = _shown(ws)
            _tap(drv, px + pw - dx, py + dy)
            assert ws.sysmenu.open, "a tap inside the card keeps it open"
            now = _shown(ws)
            if now != before:
                k = (now[0] * 12 + now[1]) - (before[0] * 12 + before[1])
                if not steps or steps[-1] != k:
                    steps.append(k)
                break
        if len(steps) == 2:
            break
    return steps


# -- the clock's month --------------------------------------------------------

def test_the_desk_clock_opens_on_this_month_and_its_arrows_page_it(tmp_path):
    ws, drv = _desk(tmp_path)
    _open_by_tap(ws, drv, "desk", "clock")
    y, m = _this_month(ws)
    assert _shown(ws) == (y, m)
    assert ws.sysmenu.comp.month()[2] == ws.bar_layer.today()[2], "today is marked"
    _press(drv, "right")
    _press(drv, "right")
    assert _shown(ws) == shift_month(y, m, 2)
    assert ws.sysmenu.comp.month()[2] == 0, "another month marks no day"
    _press(drv, "left")
    _press(drv, "left")
    _press(drv, "left")
    assert _shown(ws) == shift_month(y, m, -1)
    _press(drv, "b")
    assert not ws.sysmenu.open
    _open_by_tap(ws, drv, "desk", "clock")
    assert _shown(ws) == (y, m), "each open starts on this month"


def test_the_desk_month_pages_by_its_chevrons(tmp_path):
    ws, drv = _desk(tmp_path)
    _open_by_tap(ws, drv, "desk", "clock")
    assert _chevrons(ws, drv) == [1, -1]


def test_the_clock_popover_closes_on_its_anchor_and_a_tap_outside(tmp_path):
    ws, drv = _desk(tmp_path)
    _open_by_tap(ws, drv, "desk", "clock")
    ws.bar_layer.handle_bar_tap("desk", *_cell(ws, "desk", "clock"))
    drv.frame(1 / 30)
    assert not ws.sysmenu.open, "the anchor tapped again closes it"
    _open_by_tap(ws, drv, "desk", "clock")
    px, py, pw, ph = ws.sysmenu.panel_rect()
    _tap(drv, px - 40, py + ph + 40)
    assert not ws.sysmenu.open, "a tap outside the card closes it"


def test_a_handheld_opens_the_clock_from_the_bar_by_keys_alone(tmp_path):
    ws, drv = _handheld(tmp_path)
    _press(drv, "up")
    for _ in range(8):
        it = ws.bar_layer.focus_item
        if it is not None and it[2] == "clock":
            break
        _press(drv, "right")
    assert ws.bar_layer.focus_item[2] == "clock"
    _press(drv, "a")
    assert ws.sysmenu.open and ws.sysmenu.widget == "clock"
    y, m = _this_month(ws)
    _press(drv, "right")
    assert _shown(ws) == shift_month(y, m, 1)
    _press(drv, "left")
    _press(drv, "left")
    assert _shown(ws) == shift_month(y, m, -1)
    _press(drv, "b")
    assert not ws.sysmenu.open


def test_a_handheld_under_touch_pages_the_month_by_its_chevrons(tmp_path):
    ws, drv = _handheld(tmp_path)
    ws.use_inputs([("local", "touch")])
    drv.frame(1 / 30)
    _tap(drv, *_cell(ws, "home", "clock"))
    assert ws.sysmenu.open and ws.sysmenu.widget == "clock"
    assert _chevrons(ws, drv) == [1, -1]


# -- the control center ---------------------------------------------------------

def test_the_desk_control_center_moves_the_levels_by_keys(tmp_path):
    ws, drv = _desk(tmp_path)
    _open_by_tap(ws, drv, "desk", "control")
    sl = ws.settings_layer
    vol, bri = sl.level("volume")[0], sl.level("brightness")[0]
    _press(drv, "left")
    assert sl.level("volume")[0] == vol - 1 and sl.level("brightness")[0] == bri
    _press(drv, "down")
    _press(drv, "right")
    assert sl.level("brightness")[0] == bri + 1 and sl.level("volume")[0] == vol - 1
    _press(drv, "b")
    assert not ws.sysmenu.open


def test_a_console_with_no_radio_and_no_light_offers_neither(tmp_path):
    """The browser page (issue 270): no Brightness where there is no panel
    light, no Wi-Fi where there is no radio -- in Settings, in the control
    center, and the bar, which lays out no Wi-Fi widget."""
    ws, drv = _handheld(tmp_path)
    ws.wifi = None
    ws.panel_light = False
    ws.look.apply_layout()                      # as the boot's first resolve finds it
    assert ws.layout.wifi_btn is None, "no Wi-Fi widget is laid out"
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "wifi" not in keys and "brightness" not in keys and "volume" in keys
    ws.toggle_popover("wifi")
    assert not ws.sysmenu.open
    ws.toggle_popover("control")
    drv.frame(1 / 30)
    cc = ws.sysmenu.comp
    assert cc.rows() == 1
    sl = ws.settings_layer
    vol, bri = sl.level("volume")[0], sl.level("brightness")[0]
    _press(drv, "left")
    assert sl.level("volume")[0] == vol - 1, "Volume is the first stop"
    _press(drv, "down")
    _press(drv, "right")
    _press(drv, "down")
    _press(drv, "a")
    assert sl.level("brightness")[0] == bri and ws.sysmenu.widget != "wifi"
    ws2, drv2 = _desk(tmp_path / "desk")
    _open_by_tap(ws2, drv2, "desk", "control")
    lit = ws2.sysmenu.comp.size()
    ws2.panel_light = False
    assert ws2.sysmenu.comp.size()[1] < lit[1], "the desk's control center loses a row"


def test_a_console_with_a_radio_after_one_without_lays_out_its_wifi(tmp_path):
    """The bar's page is one per process: a console laid out with no Wi-Fi
    widget leaves nothing for the next one, whose own widget gets its cell
    once its radio links and opens the control center."""
    ws, drv = _handheld(tmp_path / "none")
    ws.wifi = None
    ws.look.apply_layout()
    drv.frame(1 / 30)
    ws2, drv2 = _desk(tmp_path / "desk")
    ws2.wifi.connect("Home WiFi", "pw")
    drv2.frame(1 / 30)
    x, y, w, h = ws2.wm.root_ctx.layout.wifi_btn
    assert w > 0 and h > 0
    _tap(drv2, x + w // 2, y + h // 2)
    assert ws2.sysmenu.open and ws2.sysmenu.widget == "control"


def test_the_desk_control_center_moves_the_levels_by_taps(tmp_path):
    ws, drv = _desk(tmp_path)
    _open_by_tap(ws, drv, "desk", "control")
    sl = ws.settings_layer
    lo, hi = sl.level("brightness")[1:]
    x, y, w, h = _box(ws, "brightness")
    _tap(drv, x + w - 6, y + h // 2)
    assert sl.level("brightness")[0] == hi, "a tap at the track's end takes its top"
    x, y, w, h = _box(ws, "volume")
    vol = sl.level("volume")[0]
    _tap(drv, x + w * 3 // 5, y + h // 2)
    assert lo <= sl.level("volume")[0] < vol, "a tap inside the track takes its value there"
    assert ws.sysmenu.open


def test_the_handheld_control_center_moves_the_levels_and_opens_wifi(tmp_path):
    ws, drv = _handheld(tmp_path)
    ws.toggle_popover("control")
    drv.frame(1 / 30)
    assert type(ws.sysmenu.comp).__name__ == "ControlCenter"
    sl = ws.settings_layer
    vol, bri = sl.level("volume")[0], sl.level("brightness")[0]
    _press(drv, "left")
    assert sl.level("volume")[0] == vol - 1, "Volume is the first stop"
    _press(drv, "down")
    _press(drv, "right")
    assert sl.level("brightness")[0] == bri + 1
    _press(drv, "down")
    _press(drv, "a")
    assert ws.sysmenu.open and ws.sysmenu.widget == "wifi", "the Wi-Fi row opens Wi-Fi's popover"
    _press(drv, "b")
    assert not ws.sysmenu.open


class _Gauge:
    """A battery gauge reading `lvl` percent (None: no cell)."""

    def __init__(self, lvl):
        self.lvl = lvl

    def level(self):
        return self.lvl

    def charging(self):
        return None if self.lvl is None else False


def test_the_handheld_control_center_heads_with_the_batterys_level(tmp_path):
    """The battery's line, its percent, heads the control center where the
    board reads a level, and is gone where it reads none; the panel's
    height follows it."""
    ws, drv = _handheld(tmp_path)
    ws.battery = _Gauge(None)
    ws.toggle_popover("control")
    drv.frame(1 / 30)
    none_h = ws.sysmenu.size[1]
    ws.close_popover()
    ws.battery = _Gauge(97)
    ws.toggle_popover("control")
    drv.frame(1 / 30)
    import cc_ui
    assert cc_ui.s.power and cc_ui.s.battery == "97%"
    assert ws.sysmenu.size[1] > none_h, "the line takes a row"
    ws.battery.lvl = None                   # the cell taken out, read at the panel's next draw
    ws.popover_touch()
    for _ in range(2):
        drv.frame(1 / 30)
    assert not cc_ui.s.power and ws.sysmenu.size[1] == none_h


@pytest.mark.parametrize("where", ["desk", "handheld"])
def test_the_control_center_opens_from_the_bar_and_closes_on_b(tmp_path, where):
    if where == "desk":
        ws, drv = _desk(tmp_path)
        _open_by_tap(ws, drv, "desk", "control")
    else:
        ws, drv = _handheld(tmp_path)
        _press(drv, "up")
        for _ in range(8):
            it = ws.bar_layer.focus_item
            if it is not None and it[2] == "cluster":
                break
            _press(drv, "right")
        _press(drv, "a")
        assert ws.sysmenu.open and ws.sysmenu.widget == "control"
    _press(drv, "b")
    assert not ws.sysmenu.open


def _bar_px(ws, where, name, pad=12):
    """The system canvas's pixels over status icon `name`'s cell, `pad`
    either side (room for its ON mark), as bytes."""
    _bar, (x, y, w, h) = ws.bar_layer.cell(where, name)
    cv = ws.sys_canvas
    buf = bytes(cv._buf)
    x0, x1 = max(0, x - pad), min(cv.w, x + w + pad)
    return b"".join(buf[(r * cv.w + x0) * 2:(r * cv.w + x1) * 2] for r in range(y, y + h))


@pytest.mark.parametrize("opener", ["wifi", "battery", "battery_low", "control"])
def test_the_desk_marks_the_status_icon_the_control_center_opened_from(tmp_path, opener):
    """On the desk the status icon tapped wears the bar's ON mark while the
    control center it opened shows, and while the Wi-Fi panel its row opens
    shows in its place; the other icon does not, and the mark goes with the
    popover. The battery's hand-drawn low glyph wears it too."""
    from ws_helpers import Gauge, full_cluster
    ws, drv = _desk(tmp_path)
    name = "battery" if opener == "battery_low" else opener
    if opener != "control":
        full_cluster(ws)
        if opener == "battery_low":
            ws.battery = Gauge(lvl=5)
    for _ in range(3):
        drv.frame(1 / 30)
    other = {"wifi": "battery", "battery": "wifi"}.get(name)
    shut = _bar_px(ws, "desk", name)
    shut_other = other and _bar_px(ws, "desk", other, -4)    # its glyph, not its neighbour's mark
    ws.bar_layer.handle_bar_tap("desk", *_cell(ws, "desk", name))
    drv.frame(1 / 30)
    assert ws.sysmenu.open and ws.sysmenu.widget == "control"
    assert ws.cc_at == name and ws.bar_layer._opened() == name
    assert _bar_px(ws, "desk", name) != shut, "the opener wears the ON mark"
    if other:
        assert _bar_px(ws, "desk", other, -4) == shut_other, "the other icon does not"
    marked = _bar_px(ws, "desk", name)
    if ws.wifi is not None:
        ws.toggle_popover("wifi")              # what the control center's Wi-Fi row runs
        drv.frame(1 / 30)
        assert ws.sysmenu.open and ws.sysmenu.widget == "wifi"
        assert ws.cc_at == name and _bar_px(ws, "desk", name) == marked
    _press(drv, "b")
    assert not ws.sysmenu.open
    assert _bar_px(ws, "desk", name) == shut, "the mark goes with the popover"


@pytest.mark.parametrize("where", ["desk", "handheld", "large"])
def test_the_clock_wears_the_open_mark_while_its_calendar_shows(tmp_path, where):
    """The clock wears the bar's ON mark while its calendar is open, on the
    desk and on a handheld (the T-Deck's, and the Waveshare's glass at font
    scale 2, whose bar is cached), as a status icon does while its popover
    is; the mark goes with the calendar, and the control center opened next
    marks its opener, not the clock."""
    from runtime import shell_layout
    if where == "large":
        ws = build_ws(tmp_path, sys_size=(1024, 600), font_scale=2, panel_diagonal_in=7.0)
        ws.home.open_desk()
        drv = make_drv(ws)
    else:
        ws, drv = _desk(tmp_path) if where == "desk" else _handheld(tmp_path)
    from ws_helpers import full_cluster
    full_cluster(ws)
    cv = ws.sys_canvas

    def clock():
        _i, (x, y, w, h) = shell_layout.cell_of(ws.layout.bars, "clock")
        buf = bytes(cv._buf)
        return b"".join(buf[(r * cv.w + x) * 2:(r * cv.w + x + w) * 2] for r in range(y, y + h))
    for _ in range(2):
        drv.frame(1 / 30)
    shut = clock()
    ws.widget_tap("clock")
    for _ in range(2):
        drv.frame(1 / 30)
    assert ws.sysmenu.open and ws.bar_layer._opened() == "clock"
    assert clock() != shut, "the clock wears the ON mark"
    _press(drv, "b")
    assert not ws.sysmenu.open
    assert clock() == shut, "the mark goes with the calendar"
    ws.widget_tap("clock")
    calendar = ws.bar_layer._status_key()
    ws.close_popover()
    ws.widget_tap("control")            # in one step, no frame between
    assert ws.bar_layer._status_key() != calendar, "the bar's key tells the two apart"
    for _ in range(4):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert ws.sysmenu.widget == "control"
    assert clock() == shut, "the control center marks its opener, not the clock"


# -- the minute ---------------------------------------------------------------

@pytest.mark.parametrize("make", [_desk, _handheld])
def test_an_untouched_console_paints_the_minute_it_turns(tmp_path, monkeypatch, make):
    """With no input at all the bar's clock follows: one minute, one paint
    a buffer, and none between."""
    import wallclock
    from runtime.shell import bar_layer
    start = 1793000000 // 60 * 60
    at = [start]
    monkeypatch.setattr(wallclock, "_now", lambda: at[0])
    monkeypatch.setattr(bar_layer, "_ticks_ms", lambda: (at[0] - start) * 1000)
    ws, drv = make(tmp_path)

    def painted(n):
        was = ws.frame_state.frames_drawn
        for _ in range(n):
            drv.frame(1 / 30)
        return ws.frame_state.frames_drawn - was

    for _ in range(300):
        if not painted(10):
            break
    text, glass = ws.bar_layer.clock_text(), bytes(ws.glass_canvas._buf)
    at[0] += 59
    assert painted(5) == 0 and ws.bar_layer.clock_text() == text
    at[0] += 1
    assert 1 <= painted(10) <= 2
    assert ws.bar_layer.clock_text() != text and bytes(ws.glass_canvas._buf) != glass
