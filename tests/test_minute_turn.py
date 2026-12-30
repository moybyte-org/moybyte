"""The minute turning on a still console: a frame draws the clocks on the glass, the rest of
their bar kept, and where the glass shows none nothing is drawn (`Workstation._needs_redraw`,
`FullscreenStackWM.shows_clock`, `BarLayer._render_cart_part`)."""
import json
import os
import time

import pytest

import wallclock as wc
from runtime import host_app
from test_app_page_rest import _install
from test_bars import _bar, _pick
from test_hidden_bar import PY
from test_wallclock import _at, _kernel
from ws_helpers import no_unlock_banner, open_cart

DT = 1 / 30.0
SMALL = ((320, 240), {})
CARD = ((480, 320), {"panel_diagonal_in": 3.5})
TALL = ((320, 480), {})
DESK = ((1024, 600), {"panel_diagonal_in": 7.0, "windowed": True})
FULL = (SMALL, CARD, TALL)
IDS = lambda g: "%dx%d" % g[0]      # noqa: E731


class Glass:
    """A console on glass `g`, its clock the test's."""

    def __init__(self, tmp_path, monkeypatch, g):
        size, kw = g
        self.now = [_at(2026, 12, 30, 10, 0)]
        _kernel(1)
        monkeypatch.setattr(wc, "_now", lambda: self.now[0])
        self.ws = host_app.build_workstation(
            str(tmp_path / "carts"), sys_size=None if size == (320, 240) else size,
            first_variant="dark", pad=True, **kw)
        no_unlock_banner(self.ws)
        self.drv = host_app.ConsoleDriver(self.ws)
        self.layers = []
        real = self.ws.bar_layer.draw_surface

        def counted(layer, dt, app=False):
            self.layers.append(layer.id)
            return real(layer, dt, app)

        monkeypatch.setattr(self.ws.bar_layer, "draw_surface", counted)

    def still(self):
        """Frames until one draws nothing, no cursor on the glass."""
        self.ws.pointer.visible = False
        fs = self.ws.frame_state
        end = time.monotonic() + 10
        while time.monotonic() < end:
            n = fs.frames_drawn
            self.drv.frame(DT)
            if fs.frames_drawn == n:
                return self
        raise AssertionError("never still")

    def turn(self, minutes=1):
        """The minute turns: (frames drawn till it is still, the content layers they drew)."""
        self.now[0] += 60 * minutes
        self.ws.bar_layer.clock_at = -1
        n = self.ws.frame_state.frames_drawn
        self.layers.clear()
        self.still()
        return self.ws.frame_state.frames_drawn - n, list(self.layers)

    def picture(self):
        return bytes(self.ws.sys_canvas._buf)

    def whole(self):
        """The picture of a frame drawn whole, no strip kept."""
        bar = self.ws.bar_layer
        for where in list(bar._bar_strips):
            bar.drop_strips(where)
        self.ws.mark_dirty()
        self.still()
        return self.picture()


@pytest.fixture
def glass(tmp_path, monkeypatch):
    return lambda g: Glass(tmp_path, monkeypatch, g)


def _cart(ws, title):
    return next(c for c in ws.carts.all if c.get("title") == title)


def _clock_alone(g):
    """Each minute draws one frame, whose strip draws its clock's part alone, and the glass is
    a whole frame's."""
    costs = []
    note = g.ws.perf.note_cost
    g.ws.perf.note_cost = lambda name, *a: (costs.append(name), note(name, *a))[1]
    g.whole()
    for _ in range(3):
        was = g.picture()
        costs.clear()
        drawn, _layers = g.turn()
        got = g.picture()
        assert drawn == 1 and got != was
        assert [c for c in costs if c.startswith("bar.")] == ["bar.strip.part"]
    assert got == g.whole()


@pytest.mark.parametrize("size", FULL, ids=IDS)
def test_a_page_under_the_bar_draws_its_clock_alone(glass, size):
    g = glass(size)
    g.ws.open_settings()
    _clock_alone(g)


@pytest.mark.parametrize("size", FULL, ids=IDS)
def test_the_home_s_cards_draw_the_clock_alone(glass, size):
    g = glass(size)
    g.ws.home.go_home()
    _clock_alone(g)


@pytest.mark.parametrize("size", FULL, ids=IDS)
def test_the_editor_s_bar_draws_its_clock_alone(glass, size):
    g = glass(size)
    g.ws.open_in_editor(_cart(g.ws, "Star Catcher"))
    _clock_alone(g)


LAYOUTS = {
    "middle": (_bar("top", 18, ["zone"], ["clock"], ["wifi", "battery", "close", "menu"]),),
    "bottom": (_bar("bottom", 22, ["menu", "zone"], [], ["close", "wifi", "clock"]),),
    "side": (_bar("top", 18, ["zone"], [], ["close"]),
             _bar("left", 24, ["menu", "separator"], [], ["clock", "battery"])),
}


@pytest.mark.parametrize("layout", sorted(LAYOUTS))
@pytest.mark.parametrize("focus", [False, True], ids=["", "focused"])
def test_the_clock_s_part_of_a_strip_is_the_whole_strip_s(glass, layout, focus):
    """Wherever a theme puts the clock, and under the keys' mark."""
    g = glass(CARD)
    _pick(g.ws, LAYOUTS[layout])
    g.ws.open_settings()
    g.still()
    bar = g.ws.bar_layer
    if focus:
        items = bar.focus_items("settings")
        bar.focus_enter("settings", k=next(k for k in range(len(items)) if "clock" in items[k]))
    costs = []
    note = g.ws.perf.note_cost
    g.ws.perf.note_cost = lambda name, *a: (costs.append(name), note(name, *a))[1]

    def strip():
        bar.draw_status_strip("settings")
        return g.picture()

    strip()
    for minutes in (1, 1, 2, 60, 1):
        was = g.picture()
        g.now[0] += 60 * minutes
        bar.clock_at = -1
        costs.clear()
        part = strip()
        assert costs == ["bar.strip.part"] and part != was
        for where in list(bar._bar_strips):
            bar.drop_strips(where)
        assert part == strip()


@pytest.mark.parametrize("window", [False, True], ids=["desk", "window"])
def test_the_desk_s_bar_draws_its_clock_and_no_window(glass, monkeypatch, window):
    g = glass(DESK)
    g.ws.home.open_desk()
    if window:
        g.ws.open_settings()
    g.still()
    page = []
    draw = g.ws.settings_layer.draw
    monkeypatch.setattr(g.ws.settings_layer, "draw", lambda dt: (page.append(1), draw(dt))[1])
    was = g.picture()
    drawn, _layers = g.turn()
    got = g.picture()
    assert drawn and not page and got != was
    assert got == g.whole()


def test_a_full_screen_window_s_title_row_has_no_clock_to_draw(glass):
    g = glass(DESK)
    g.ws.home.open_desk()
    g.ws.open_settings()
    g.still()
    g.ws.wm.toggle_max(g.ws.wm.windows["settings"])
    was = g.still().picture()
    assert g.turn() == (0, []) and g.picture() == was
    g.ws.wm.toggle_max(g.ws.wm.windows["settings"])
    assert g.still().picture() == g.whole()


def test_the_editor_s_full_window_has_none_either(glass):
    g = glass(DESK)
    g.ws.open_in_editor(_cart(g.ws, "Star Catcher"))
    g.still()
    was = g.picture()
    assert g.turn() == (0, [])
    assert g.picture() == was == g.whole()


@pytest.mark.parametrize("size", FULL, ids=IDS)
def test_a_page_with_no_clock_draws_nothing_at_the_minute(glass, size):
    """Small Junior takes no bar: its page took a CoreS3 140 ms each minute for nothing."""
    g = glass(size)
    g.ws.open_in_editor(_cart(g.ws, "Moy's Jump"))
    assert g.ws.content_layer().id == "junior"
    was = g.still().picture()
    assert g.turn() == (0, [])
    assert g.picture() == was
    g.ws.home.go_home()                 # and a page that has one reads the time as it is now
    assert g.still().picture() == g.whole()


def _app(glass, tmp_path, size, front):
    """A console with an app of the verbs in front, one that can be the front page or not."""
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    title = _install(carts, tmp_path, "python", False, False, PY)
    path = os.path.join(carts, "local.keys.moy", "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man["moybyte"]["start_page"] = front
    with open(path, "w") as f:
        json.dump(man, f)
    g = glass(size)
    g.ws.system.set("front_bar_told", True)
    open_cart(g.ws, title)
    return g.still()


@pytest.mark.parametrize("size", FULL, ids=IDS)
def test_an_app_under_the_bar_draws_its_clock(glass, tmp_path, size):
    _clock_alone(_app(glass, tmp_path, size, False))


@pytest.mark.parametrize("bar", [False, True], ids=["hidden", "shown"])
@pytest.mark.parametrize("size", FULL + (DESK,), ids=IDS)
def test_a_front_page_draws_at_the_minute_only_with_its_bar_shown(glass, tmp_path, size, bar):
    """An app with the whole glass (Moy Home) draws its own clock when it says so, and the
    console none; the bar a swipe laid over it reads the minute."""
    g = _app(glass, tmp_path, size, True)
    ws = g.ws
    if size is DESK and not ws.wm.windows["desktop"].full():
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        g.still()
    assert ws.run.whole
    was = g.picture()
    if bar:
        ws.hidden_bar.show()
        was = g.still().picture()
        drawn, _layers = g.turn()
        got = g.picture()
        assert got == g.whole()
        # (a full-screen window's row on the desk has no clock)
        assert drawn and (got == was if size is DESK else got != was)
    else:
        assert g.turn() == (0, []) and g.picture() == was


def test_a_new_day_draws_the_page_whole(glass):
    """Pages say Today and Yesterday."""
    g = glass(SMALL)
    g.ws.open_settings()
    g.still()
    drawn, layers = g.turn(14 * 60)
    assert drawn and "settings" in layers


def test_under_a_menu_the_minute_draws_whole(glass):
    g = glass(SMALL)
    g.ws.open_settings()
    g.ws.toggle_sysmenu()
    g.still()
    drawn, layers = g.turn()
    assert drawn and "settings" in layers
    assert g.picture() == g.whole()


def test_a_key_pressed_as_the_minute_turns_shows_both(tmp_path, monkeypatch):
    """The keyboard's own frame copies the last one: not one the clock changed in."""
    from test_osk import K_CHAR, _key, _name_field
    ws, drv = _name_field(tmp_path)
    ws.pointer.visible = False
    clock = ["12:34"]
    monkeypatch.setattr(ws.bar_layer, "clock_text", lambda: clock[0])
    for _ in range(4):
        ws.mark_dirty()
        drv.frame(DT)
    x, y, w, h = ws.osk.keys[_key(ws, K_CHAR, "q")][:4]
    clock[0] = "12:35"
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(DT)
    got = bytes(ws.sys_canvas._buf)
    ws.mark_dirty()
    drv.frame(DT)
    assert got == bytes(ws.sys_canvas._buf)
