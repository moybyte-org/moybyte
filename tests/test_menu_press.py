"""A menu's rows act as every page's do: when the finger lifts on them, never as it lands, and a
finger that moves scrolls the menu. One rule for the control center, a status item's menu, the
Wi-Fi card, the system menu, the pause card and a question
(`ui_host.AppHost.point`). A row that closes its menu leaves no error in the frame that ran it."""

import pytest

from runtime import net_item as N
from runtime import ui_draw
from runtime.status_items import ITEMS
from test_net_item import _Host
from test_music_app import GROOVE, _app, _settle, face  # noqa: F401
from ws_helpers import build_desktop_ws, build_ws, make_drv

DT = 1 / 30


def _frames(drv, n=1):
    for _ in range(n):
        drv.frame(DT)


def _served(tmp_path, desk):
    """The browser console serving and its rows open: the control center on a handheld, the
    item's own menu on a desk."""
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path)
    if desk:
        ws.home.open_desk()
    ws.webhost = _Host()
    ws.web.turn(True, show=False)
    drv = make_drv(ws)
    N.NET.attach(ws)
    _frames(drv, 3)
    if desk:
        ws.notices.open_status_menu(ITEMS.at(0))
    else:
        ws.widget_tap("control")
    _frames(drv, 3)
    return ws, drv


def _row(ws, label):
    """The centre of the open menu's row `label`."""
    comp = ws.sysmenu.comp
    p = ITEMS.panels[ITEMS.at(0).k]
    r = next(r for r in range(p.n) if p.label[r] == label)
    x, y, w, h = comp.host.box("0.%d/press" % r)
    return x + w // 2, y + h // 2


def _drag(drv, x, y0, y1, steps=12):
    drv.touch(x, y0)
    _frames(drv, 2)
    for k in range(1, steps + 1):
        drv.touch_drag(x, y0 + (y1 - y0) * k // steps)
        _frames(drv)


def _lift(drv):
    drv.touch_up()
    _frames(drv, 3)


@pytest.fixture(autouse=True)
def _no_item():
    yield
    N.NET.attach(None)


@pytest.mark.parametrize("desk", (False, True))
def test_turn_off_acts_at_the_lift_and_its_closing_leaves_no_error(tmp_path, desk):
    ws, drv = _served(tmp_path, desk)
    x, y = _row(ws, "Turn off")
    drv.touch(x, y)
    _frames(drv, 8)
    assert ws.webhost.serving and ws.sysmenu.open, "a finger that rests on a row presses nothing"
    _lift(drv)                      # (a frame's error reaches the driver, which raises it)
    assert not ws.webhost.serving and not ws.sysmenu.open


@pytest.mark.parametrize("desk", (False, True))
def test_a_finger_that_leaves_its_row_presses_nothing(tmp_path, desk):
    ws, drv = _served(tmp_path, desk)
    x, y = _row(ws, "Turn off")
    _drag(drv, x, y, y - 90)
    _lift(drv)
    assert ws.webhost.serving and ws.sysmenu.open


def test_a_drag_scrolls_the_control_center(tmp_path):
    ws, drv = _served(tmp_path, False)
    x, y = _row(ws, "Turn off")
    _drag(drv, x, y, y - 90)
    assert _row(ws, "Turn off")[1] < y, "the rows go up with the finger"
    _lift(drv)
    px, py, pw, ph = ws.sysmenu.panel_rect()
    assert _row(ws, "Running in the background")[1] < py + ph - 8, "the last row is in view"


def test_a_drag_over_music_s_card_scrolls_the_control_center(tmp_path, face):
    from runtime import music_app as M
    ws = build_ws(tmp_path)
    ws.spine.open_app(_app(ws))
    _settle(ws, 1)
    M.STREAM.play("radio", GROOVE[0], GROOVE[2])
    ws.home.go_home()
    ws.widget_tap("control")
    _settle(ws, 3)
    m = ws.sysmenu
    sc = next(s for s in m.comp.secs if s is not None)
    m.size = (m.size[0], m.size[1] - 40)        # a card that must scroll
    m.comp.lay = ws.layout
    ws.popover_touch()
    _settle(ws, 2)
    pressed = []
    M.STREAM.toggle = lambda: pressed.append(1)
    M.STREAM.section.nav = type("Nav", (), {"open_app": lambda self, n: pressed.append(n)})()
    drv = make_drv(ws)
    try:
        for dy, part in ((-60, lambda: sc.engine.slot_rect("head")), (60, lambda: sc.host.box("main"))):
            x, y, w, h = part()
            top = sc.engine.slot_rect("head")[1]
            _drag(drv, x + w // 2, y + 8, y + 8 + dy)
            _lift(drv)
            now = sc.engine.slot_rect("head")[1]
            assert m.open and (now - top) * dy > 0, (dy, top, now)
        assert pressed == []
    finally:
        del M.STREAM.toggle
        M.STREAM.stop()


def test_the_wifi_card_picks_a_network_at_the_lift_and_scrolls(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.wifi.scan = lambda: [("Net %d" % k, -40 - k, True) for k in range(12)]
    _frames(drv, 2)
    ws.toggle_popover("wifi")
    _frames(drv, 8)
    sl, comp = ws.settings_layer, ws.sysmenu.comp

    def at(name):
        sid = next(s for s in comp.page.engine.stop_kinds() if name in s)
        x, y, w, h = comp.host.box(sid)
        return x + w // 2, y + h // 2
    x, y = at("Net 2")
    drv.touch(x, y)
    _frames(drv, 6)
    assert sl.wifi_pick is None
    _drag(drv, x, y, y - 60)
    _lift(drv)
    assert sl.wifi_pick is None and at("Net 2")[1] < y
    _frames(drv, 60)                # the rows come to rest: a press on moving ones stops them
    drv.touch(*at("Net 5"))
    _frames(drv, 3)
    _lift(drv)
    assert sl.wifi_pick is not None


@pytest.mark.parametrize("what", ("menu", "pause", "ask"))
def test_the_shell_s_other_cards_act_at_the_lift(tmp_path, what):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    _frames(drv, 2)
    if what == "menu":
        ws.toggle_sysmenu()
        host = lambda: ws.menu_ui.host                          # noqa: E731
        up = lambda: ws.sysmenu.open                            # noqa: E731
    elif what == "ask":
        ws.confirm.ask_close("Close it?", "It is open.", lambda: None)
        host = lambda: ws.confirm._host                         # noqa: E731
        up = lambda: ws.confirm.open                            # noqa: E731
    else:
        ws.open()
        _frames(drv, 10)
        ws.pause.show()
        host = lambda: ws.pause._host                           # noqa: E731
        up = lambda: ws.pause.open                              # noqa: E731
    _frames(drv, 4)
    assert up()
    pg = {"menu": lambda: ws.menu_ui, "ask": lambda: ws.confirm, "pause": lambda: ws.pause}[what]()
    stops = [pg.focused] if what == "ask" else [s for s in pg._page.stop_kinds() if host().box(s)]
    x, y, w, h = host().box(stops[0])
    drv.touch(x + w // 2, y + h // 2)
    _frames(drv, 8)
    assert up(), "a finger that rests presses nothing"
    _lift(drv)
    _frames(drv, 4)
    assert not up(), (what, stops)


@pytest.mark.parametrize("hovers", (False, True), ids=("finger", "finger beside a mouse"))
@pytest.mark.parametrize("desk", (False, True), ids=("handheld", "desk"))
def test_a_card_s_menu_stays_through_the_lift_of_the_press_that_opened_it(tmp_path, desk, hovers):
    """The finger that held a home's card lifts over its menu: the press was
    the menu's, so the home drawn under it opens no cart, a pointer resting
    on the card (a console with a mouse) no more than none."""
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path)
    drv = make_drv(ws)
    _frames(drv, 3)
    ws.home.go_home()
    if desk:
        ws.home.open_library()
    _frames(drv, 6)
    ui_draw.input_kind("touch")
    ws.pointer.hovers = hovers
    lau = ws.launcher
    x, y, w, h = lau.tile_rect(lau.sel)
    opened = []
    ws.launcher_layer._on_open = lambda: opened.append(1)
    drv.touch(x + w // 2, y + h // 2)
    for _ in range(40):
        _frames(drv)
        if ws.sysmenu.open:
            break
    assert ws.sysmenu.open and ws.sysmenu.widget == "card"
    _frames(drv, 3)
    drv.touch_up()
    _frames(drv, 4)
    assert ws.sysmenu.open and ws.sysmenu.widget == "card"
    assert opened == []
