"""A page with the console's bar off (`ui.page(bar=False)`): its app full screen shows no title and
no button over it, the bar's rows are the page's ground, and the bar is back with the page."""
import pytest

from test_app_page_rest import _install, _painted

PY = '''s = ui.state(n=0)
ui.app("Bars", icon="calc")


def dark():
    with ui.page("Dark", bar=False):
        with ui.split(dir="col", sizes="1*", gap=0, pad=0):
            with ui.group("", look="night", align="center"):
                ui.button("light")


def dim():
    ui.push(dark)


def light():
    ui.pop()


ui.action("dim", "Dim", dim)
ui.action("light", "Light", light)


def build():
    with ui.page("Bright"):
        ui.button("dim")
'''

LUA = '''ui.app("Bars", { icon = "calc" })
s = ui.state({ n = 0 })
ui.page("bright", function() ui.button("dim") end, { title = "Bright" })
ui.page("dark", function()
  ui.split({ dir = "col", sizes = { "1*" }, gap = 0, pad = 0 }, function()
    ui.group("", { look = "night", align = "center" }, function() ui.button("light") end)
  end)
end, { title = "Dark", bar = false })
ui.action("dim", "Dim", function() ui.push("dark") end)
ui.action("light", "Light", function() ui.pop() end)
'''


@pytest.fixture(params=["python", "lua"])
def opened(request, tmp_path):
    def go(size, windowed):
        from runtime import host_app
        from ws_helpers import open_cart, quiesce
        carts = str(tmp_path / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        title = _install(carts, tmp_path, request.param, False, False, PY if request.param == "python" else LUA)
        ws = host_app.build_workstation(carts, sys_size=size, windowed=windowed)
        drv = host_app.ConsoleDriver(ws)
        left.append(ws)
        open_cart(ws, title)
        quiesce(ws)
        _painted(ws, drv, 20)
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        return ws, drv
    left = []
    yield go
    for ws in left:
        ws.spine.exit()


def _rows(drv, ws, n):
    """The colours of the glass's top `n` rows."""
    px, w = bytes(drv.rgb888()), ws.sys_canvas.w
    return {px[i:i + 3] for i in range(0, w * n * 3, 3)}


def _press(ws, drv):
    drv.press("a")
    _painted(ws, drv, 12)
    return ws.bar_layer.page_named("tool")


def test_a_full_screen_app_s_page_has_its_bar_off_and_back(opened):
    ws, drv = opened((1024, 600), True)
    win = ws.wm.windows["desktop"]
    if not win.full():
        ws.wm.toggle_max(win)
    _painted(ws, drv, 6)
    room, bar = ws.app_content_rect(), win.row
    assert bar and len(_rows(drv, ws, bar)) > 1 and ws.wm._frame_buttons(win)
    assert _press(ws, drv) == "Dark"
    assert _rows(drv, ws, bar) == {b"\0\0\0"} and not ws.wm._frame_buttons(win)
    assert ws.app_content_rect() == room
    assert _painted(ws, drv, 30) == 0
    drv.touch(1000, 4)                              # where the close button was
    _painted(ws, drv, 3)
    drv.touch_up()
    _painted(ws, drv, 6)
    assert ws.run.player.cart_error is None and ws.wm.windows["desktop"] is win and win.full()
    assert _press(ws, drv) == "Bright"
    assert len(_rows(drv, ws, bar)) > 1 and ws.wm._frame_buttons(win)


def test_an_app_that_fails_on_such_a_page_has_its_buttons_again(opened):
    ws, drv = opened((1024, 600), True)
    win = ws.wm.windows["desktop"]
    if not win.full():
        ws.wm.toggle_max(win)
    assert _press(ws, drv) == "Dark" and not ws.wm._frame_buttons(win)
    ws.run.player.cart_error = "ValueError: no light"
    ws.mark_dirty()
    _painted(ws, drv, 6)
    assert ws.wm._frame_buttons(win) and len(_rows(drv, ws, win.row)) > 1


def test_a_framed_window_keeps_its_title(opened):
    ws, drv = opened((1024, 600), True)
    win = ws.wm.windows["desktop"]
    if win.full():
        ws.wm.toggle_max(win)
    _painted(ws, drv, 6)
    assert _press(ws, drv) == "Dark"
    assert ws.wm._frame_buttons(win)


def test_a_handheld_s_app_has_its_bar_off_and_back(opened):
    ws, drv = opened((320, 240), False)
    bar = ws.app_bar_h()
    assert bar and len(_rows(drv, ws, bar)) > 1
    assert _press(ws, drv) == "Dark"
    assert _rows(drv, ws, bar) == {b"\0\0\0"}
    assert _press(ws, drv) == "Bright"
    assert len(_rows(drv, ws, bar)) > 1
