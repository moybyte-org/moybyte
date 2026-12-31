"""The bar hidden over a front page (runtime/shell/hidden_bar.py): an app that says it can be a
console's front page has the whole glass at full screen, a swipe down from the top edge lays the bar
over it, and it is back wherever the app is not in front, whole and running."""
import json
import os

import pytest

import ui_draw

import ui_checks
from pictures import apart
from test_app_page_rest import _install, _painted

PY = '''s = ui.state(n=0)
ui.app("Wall", icon="home")


def more():
    with ui.page("More"):
        with ui.group(""):
            ui.label("more")


ui.action("open", "Open", lambda: ui.push(more))
ui.action("count", "Count", lambda: s.set(n=s.n + 1))


def build():
    with ui.page("Wall"):
        with ui.group(""):
            ui.button("open")
            ui.link("count", label="Count", value="{n}")
            for i in range(90):
                ui.label("row")
'''

LUA = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0 })
ui.action("open", "Open", function() ui.push("more") end)
ui.page("wall", function()
  ui.group("", function()
    ui.button("open")
    for i = 1, 90 do ui.label("row") end
  end)
end, { title = "Wall" })
ui.page("more", function() ui.group("", function() ui.label("more") end) end, { title = "More" })
'''

PY_BESIDE = '''s = ui.state(n=0)
ui.app("Wall", icon="home")


def on():
    s.n += 1
    (ui.push if s.n == 3 else ui.go)((left, right, more)[s.n - 1])


ui.action("on", "On", on)


def more():
    with ui.page("More"):
        ui.button("on")


def left():
    with ui.page("Left", beside=(None, right)):
        ui.button("on")


def right():
    with ui.page("Right", beside=(left, None)):
        ui.button("on")


def build():
    with ui.page("Wall"):
        ui.button("on")
'''

LUA_BESIDE = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0 })
ui.action("on", "On", function()
  s.n = s.n + 1
  local to = s.n == 3 and ui.push or ui.go
  to(({ "left", "right", "more" })[s.n])
end)
ui.page("wall", function() ui.button("on") end, { title = "Wall" })
ui.page("left", function() ui.button("on") end, { title = "Left", beside = { "", "right" } })
ui.page("right", function() ui.button("on") end, { title = "Right", beside = { "left", "" } })
ui.page("more", function() ui.button("on") end, { title = "More" })
'''

SIZES = [((1280, 800), True), ((800, 1280), True), ((480, 320), False), ((320, 240), False)]


@pytest.fixture(params=["python", "lua"])
def opened(request, tmp_path):
    def go(size, windowed, front=True, py=PY, lua=LUA):
        from runtime import host_app
        from ws_helpers import open_cart, quiesce
        carts = str(tmp_path / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        title = _install(carts, tmp_path, request.param, False, False, py if request.param == "python" else lua)
        path = os.path.join(carts, "local.keys.moy", "manifest.json")
        with open(path) as f:
            man = json.load(f)
        if front:
            man["moybyte"]["start_page"] = True
        with open(path, "w") as f:
            json.dump(man, f)
        ws = host_app.build_workstation(carts, sys_size=size, windowed=windowed,
                                        panel_diagonal_in=10.1 if windowed else None)
        ws.system.set("front_bar_told", True)
        drv = host_app.ConsoleDriver(ws)
        left.append(ws)
        open_cart(ws, title)
        quiesce(ws)
        _painted(ws, drv, 20)
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        if windowed and not ws.wm.windows["desktop"].full():
            ws.wm.toggle_max(ws.wm.windows["desktop"])
            _painted(ws, drv, 20)
        return ws, drv
    left = []
    yield go
    for ws in left:
        ws.spine.exit()


def _swipe(ws, drv, to=None):
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    _drag(ws, drv, [(w // 2, y) for y in (1, h // 20, h // 10, to or h // 6)])
    _painted(ws, drv, 3)


def _drag(ws, drv, points):
    for i, (x, y) in enumerate(points):
        (drv.touch_drag if i else drv.touch)(x, y)
        _painted(ws, drv, 1)
    drv.touch_up()


def _tap(ws, drv, x, y):
    drv.touch(x, y)
    _painted(ws, drv, 2)
    drv.touch_up()
    _painted(ws, drv, 6)


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_front_page_has_the_whole_glass_and_a_swipe_brings_the_bar(opened, size, windowed):
    ws, drv = opened(size, windowed)
    assert ws.run.whole and tuple(ws.app_content_rect()) == (0, 0) + size
    before, room = bytes(drv.rgb888()), ws.app_content_rect()
    _swipe(ws, drv)
    assert ws.hidden_bar.up and ws.app_content_rect() == room
    over = bytes(drv.rgb888())
    x, y, w, h = ws.hidden_bar.rect()
    assert (x, y, w) == (0, 0, size[0]) and over[:w * h * 3] != before[:w * h * 3]
    assert over[w * h * 3:] == before[w * h * 3:]           # the page under it stands where it did
    _tap(ws, drv, size[0] - 3, size[1] - 3)
    assert not ws.hidden_bar.up and not apart(bytes(drv.rgb888()), before, ws.sys_canvas.w)


PY_ROWS = '''s = ui.state(n=0)
ui.app("Wall", icon="home")


def hit():
    with ui.page("Hit"):
        ui.label("hit")


ui.action("on", "On", lambda i: ui.push(hit), takes="arg")


def build():
    with ui.page("Wall"):
        with ui.group(""):
            for i in range(60):
                ui.button("on", arg=i)
'''

LUA_ROWS = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0 })
ui.action("on", "On", function(i) ui.push("hit") end, { takes = "arg" })
ui.page("wall", function()
  ui.group("", function() for i = 1, 60 do ui.button("on", { arg = i }) end end)
end, { title = "Wall" })
ui.page("hit", function() ui.label("hit") end, { title = "Hit" })
'''


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_press_that_takes_the_bar_away_presses_nothing(opened, size, windowed):
    """The next one does; and a drag that took the bar away scrolls the page."""
    ws, drv = opened(size, windowed, py=PY_ROWS, lua=LUA_ROWS)
    x, y = size[0] // 2, size[1] * 2 // 3
    page, first = lambda: ws.bar_layer.page_named("tool"), bytes(drv.rgb888())
    _swipe(ws, drv)
    _tap(ws, drv, x, y)
    assert not ws.hidden_bar.up and page() == "Wall" and not apart(bytes(drv.rgb888()), first, ws.sys_canvas.w)
    _swipe(ws, drv)
    _drag(ws, drv, [(x, y - i * size[1] // 12) for i in range(6)])
    _painted(ws, drv, 120)
    assert not ws.hidden_bar.up and page() == "Wall" and bytes(drv.rgb888()) != first
    _tap(ws, drv, x, y)
    assert page() == "Hit"


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_bar_goes_by_itself(opened, size, windowed, monkeypatch):
    import hidden_bar
    monkeypatch.setattr(hidden_bar, "SHOW_MS", 1)
    ws, drv = opened(size, windowed)
    before = bytes(drv.rgb888())
    _swipe(ws, drv)
    _painted(ws, drv, 6)
    assert not ws.hidden_bar.up and not apart(bytes(drv.rgb888()), before, ws.sys_canvas.w)


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_pages_beside_one_another_have_the_whole_glass(opened, size, windowed):
    """A page that lies over the first but stands beside others is a place of its own."""
    ws, drv = opened(size, windowed, py=PY_BESIDE, lua=LUA_BESIDE)
    for name, whole in (("left", True), ("right", True), ("more", False)):
        drv.press("a")
        _painted(ws, drv, 30)
        assert ws.bar_layer.page_named("tool").lower() == name
        assert ws.hidden_bar.covers() == whole, name


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_page_over_the_first_has_the_bar(opened, size, windowed):
    ws, drv = opened(size, windowed)
    drv.press("a")
    _painted(ws, drv, 12)
    assert ws.bar_layer.page_named("tool") == "More" and not ws.run.whole
    assert ws.app_content_rect()[3] < size[1]
    ws.run.player.face.back()
    _painted(ws, drv, 12)
    assert ws.run.whole and tuple(ws.app_content_rect()) == (0, 0) + size


@pytest.mark.parametrize("size,windowed", SIZES)
def test_its_hint_waits_until_the_bar_stays_away(opened, size, windowed, monkeypatch):
    """An app whose first page brings the bar right back has not used the hint up."""
    import hidden_bar
    ws, drv = opened(size, windowed)
    ws.system.set("front_bar_told", False)
    drv.press("a")
    _painted(ws, drv, 12)
    ws.use_inputs([("local", "touch")])
    ws.run.player.face.back()
    _painted(ws, drv, 2)
    drv.press("a")                              # a page over the first, at once
    _painted(ws, drv, 12)
    monkeypatch.setattr(hidden_bar, "TELL_MS", 0)
    ws.use_inputs([("local", "touch")])
    _painted(ws, drv, 6)
    assert not ws.run.whole and not ws.system.get("front_bar_told")
    ws.run.player.face.back()
    _painted(ws, drv, 12)
    assert ws.run.whole and ws.system.get("front_bar_told")


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_glass_never_shows_a_page_in_the_other_s_room(opened, size, windowed, monkeypatch):
    ws, drv = opened(size, windowed)
    shown, flush = [], ws.comp.flush

    def seen():
        shown.append(bytes(drv.rgb888()))
        flush()
    monkeypatch.setattr(ws.comp, "flush", seen)
    first = bytes(drv.rgb888())
    drv.press("a")
    _painted(ws, drv, 12)
    more = shown[-1]
    pages = [p for p in shown if p != first and p != more]
    assert more != first and len(pages) <= 2, len(pages)    # (the button pressed, on the first page)
    del shown[:]
    ws.run.player.face.back()
    _painted(ws, drv, 12)
    assert [p for p in shown if p not in (more, shown[-1])] == [] and ws.run.whole


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_swipe_from_the_edge_moves_no_list(opened, size, windowed):
    ws, drv = opened(size, windowed)
    first = bytes(drv.rgb888())
    _drag(ws, drv, [(size[0] // 2 + i * 20, 1) for i in range(6)])     # sideways: neither the bar nor the page
    _painted(ws, drv, 6)
    assert not ws.hidden_bar.up and not apart(bytes(drv.rgb888()), first, ws.sys_canvas.w)
    top = size[1] * 3 // 4                                  # a drag inside the page is the page's
    _drag(ws, drv, [(size[0] // 2, top - i * size[1] // 10) for i in range(6)])
    _painted(ws, drv, 120)                                  # (a fling comes to rest, its thumb goes)
    assert not ws.hidden_bar.up and bytes(drv.rgb888()) != first
    moved = bytes(drv.rgb888())
    _swipe(ws, drv)                                         # and one from the edge moves no list that has scrolled
    assert ws.hidden_bar.up
    ws.hidden_bar.hide()
    _painted(ws, drv, 6)
    assert not apart(bytes(drv.rgb888()), moved, ws.sys_canvas.w)


@pytest.mark.parametrize("size,windowed", SIZES)
def test_the_person_s_switch_a_crash_and_another_app_bring_it_back(opened, size, windowed):
    ws, drv = opened(size, windowed)
    ws.toggles.set_front_bar(False)
    _painted(ws, drv, 6)
    assert not ws.run.whole and ws.app_content_rect()[3] < size[1]
    ws.toggles.set_front_bar(True)
    _painted(ws, drv, 6)
    assert ws.run.whole
    ws.run.player.cart_error = "ValueError: no wall"
    ws.mark_dirty()
    _painted(ws, drv, 6)
    assert not ws.run.whole


@pytest.mark.parametrize("size,windowed", SIZES)
def test_an_app_that_says_nothing_keeps_its_bar(opened, size, windowed):
    ws, drv = opened(size, windowed, front=False)
    assert not ws.run.whole and ws.app_content_rect()[3] < size[1]
    _swipe(ws, drv)
    assert not ws.hidden_bar.up


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_sideways_swipe_at_the_top_is_the_page_s(opened, size, windowed, monkeypatch):
    """...and steps the screens again along the bar laid over."""
    ws, drv = opened(size, windowed)
    steps = []
    monkeypatch.setattr(ws.screens, "step", steps.append)
    monkeypatch.setattr(ws.screens, "count", lambda: 2)
    y = max(8, ws.hidden_bar.rect()[3] - 4)
    _drag(ws, drv, [(size[0] // 2 + i * size[0] // 14, y) for i in range(6)])
    _painted(ws, drv, 3)
    assert steps == []
    if ws.run.player.face.back():                           # (it ended on the button there)
        _painted(ws, drv, 6)
    ws.hidden_bar.show()
    _painted(ws, drv, 2)
    _drag(ws, drv, [(size[0] // 2 + i * size[0] // 14, y) for i in range(6)])
    assert steps == [-1]


def test_the_close_button_of_the_bar_laid_over_closes(opened):
    ws, drv = opened((1280, 800), True)
    _swipe(ws, drv)
    rects = dict((n, r) for n, r in ws.wm._strip_buttons(ws.wm.windows["desktop"]))
    r = rects["close"]
    _tap(ws, drv, r[0] + r[2] // 2, r[1] + r[3] // 2)
    assert "desktop" not in ws.wm.windows and not ws.hidden_bar.up


def test_a_framed_window_keeps_its_title(opened):
    ws, drv = opened((1280, 800), True)
    ws.wm.toggle_max(ws.wm.windows["desktop"])
    _painted(ws, drv, 6)
    assert not ws.run.whole and ws.wm._frame_buttons(ws.wm.windows["desktop"])


def test_a_question_stands_over_it(opened):
    ws, drv = opened((1280, 800), True)
    ws.notices.notice("A restore stopped midway", "Go on in Settings, Backups.", "warn")
    _painted(ws, drv, 3)
    assert ws.notice_layer in ws.wm.visible_stack() and ws.run.whole


def test_settings_has_the_switch_where_an_app_can_be_the_front_page(opened):
    from runtime.system import settings_rows
    ws, drv = opened((1280, 800), True)
    ws.open_settings()
    _painted(ws, drv, 4)
    assert settings_rows.s.has_front and settings_rows.s.front_bar
    host = ws.settings_layer._host
    host.focus("front_bar")
    _painted(ws, drv, 2)
    drv.press("a")
    _painted(ws, drv, 4)
    assert ws.front_bar is False and ws.system.get("front_bar") is False


@pytest.mark.parametrize("over", ["desk", "settings"])
@pytest.mark.parametrize("shown", [False, True])
def test_nothing_of_it_is_left_over_what_comes_in_front(opened, over, shown):
    """The HOME key puts the app's window away and shows the desk, or Settings opens over it: the
    glass's top edge is theirs, and no bar of the app lies there."""
    ws, drv = opened((1280, 800), True)
    if shown:
        ws.hidden_bar.show()
        _painted(ws, drv, 2)
    if over == "desk":
        ws.home.home_key()
        _painted(ws, drv, 8)
        assert ws.wm.windows["desktop"].minimized
    else:
        ws.open_settings()
        _painted(ws, drv, 8)
        assert ws.wm.top_is("settings")
    assert not ws.hidden_bar.covers() and not ws.hidden_bar.up
    assert ws.hidden_bar_layer not in ws.wm.visible_stack()
    drv.touch(ws.sys_canvas.w // 2, 3)
    drv.frame(1 / 30)
    assert ws.hidden_bar._press is None, "the press on the top edge is what is in front's"
    drv.touch_up()


def _lending(opened, size=(800, 1280), **kw):
    """The front page with leave to open others, as Moy Home has."""
    ws, drv = opened(size, True, **kw)
    ws.run.player.granted = ("launch",)
    return ws, drv


def _paint(ws, drv):
    assert ws.spine.open_app(ws.app("artwork"))
    _painted(ws, drv, 20)
    assert ws.wm.top_kind() == "artwork"
    return ws.wm.windows["artwork"]


def test_an_app_opened_from_it_has_the_whole_glass_too(opened):
    """...the bar a swipe away, its close with it, and the front page under it as it was."""
    ws, drv = _lending(opened)
    first = bytes(drv.rgb888())
    win = _paint(ws, drv)
    assert win.content_rect() == (0, 0, 800, 1280) and ws.hidden_bar.covers()
    before = bytes(drv.rgb888())
    _swipe(ws, drv)
    assert ws.hidden_bar.up and win.content_rect() == (0, 0, 800, 1280)
    h = ws.hidden_bar.rect()[3]
    over = bytes(drv.rgb888())
    assert over[:800 * h * 3] != before[:800 * h * 3] and over[800 * h * 3:] == before[800 * h * 3:]
    r = dict((n, r) for n, r in ws.wm._strip_buttons(win))["close"]
    _tap(ws, drv, r[0] + r[2] // 2, r[1] + r[3] // 2)
    _painted(ws, drv, 10)
    assert ws.wm.top_kind() == "desktop" and not ws.hidden_bar.up and ws.run.whole
    assert not apart(bytes(drv.rgb888())[800 * h * 3:], first[800 * h * 3:], ws.sys_canvas.w)     # (the finger was on the first button's row)


def test_the_bar_over_an_app_opened_from_it_goes_by_itself(opened, monkeypatch):
    import hidden_bar
    monkeypatch.setattr(hidden_bar, "SHOW_MS", 1)
    ws, drv = _lending(opened)
    _paint(ws, drv)
    before = bytes(drv.rgb888())
    _swipe(ws, drv)
    _painted(ws, drv, 6)
    assert not ws.hidden_bar.up and not apart(bytes(drv.rgb888()), before, ws.sys_canvas.w)


def _way(ws, win):
    got = ws.wm._strip_buttons(win)
    assert [n for n, _r in got] == ["back"]
    return got[0][1]


@pytest.mark.parametrize("size", [(800, 1280), (1280, 800)])
@pytest.mark.parametrize("kind", ["artwork", "myart", "files"])
@pytest.mark.parametrize("at", [(1, 1), (24, 24)])
def test_an_app_on_lent_glass_shows_the_way_back(opened, kind, size, at):
    """One tap on the button at its top left, or in the glass's corner, is back on the front page as it was; Paint keeps its
    whole page, the button in the room its own row leaves; the others have a row with their name."""
    ws, drv = _lending(opened, size)
    first = bytes(drv.rgb888())
    assert ws.spine.open_app(ws.app(kind))
    _painted(ws, drv, 20)
    win = ws.wm.windows[kind]
    x, y, w, h = _way(ws, win)
    assert (x, y) == (0, 0) and 48 <= w <= 60 and h >= (48 if kind == "artwork" else win.row) and win.bare
    assert win.content_rect()[1] == (0 if kind == "artwork" else win.row) and (kind == "artwork") == (not win.row)
    img, W = bytes(drv.rgb888()), size[0]
    spot = {img[(j * W + i) * 3:(j * W + i) * 3 + 3] for j in range(y, y + h) for i in range(x, x + w)}
    assert len(spot) > 1                                    # it is drawn there
    _painted(ws, drv, 30)
    assert not apart(bytes(drv.rgb888())[:W * 40 * 3], img[:W * 40 * 3], ws.sys_canvas.w)    # ...and never over itself
    _tap(ws, drv, *at)
    _painted(ws, drv, 10)
    assert ws.wm.top_kind() == "desktop" and kind not in ws.wm.windows and ws.run.whole
    assert not apart(bytes(drv.rgb888())[W * 60 * 3:], first[W * 60 * 3:], ws.sys_canvas.w)


@pytest.mark.parametrize("size", [(320, 240), (480, 320)])
@pytest.mark.parametrize("kind", ["artwork", "myart"])
def test_with_no_windows_that_app_keeps_its_bar(opened, kind, size, monkeypatch):
    """A handheld's screen: the bar stands over the app, its back chevron the way back to the
    front page as it was, whose button under the finger is not pressed."""
    ws, drv = opened(size, False)
    ws.run.player.granted = ("launch",)
    assert ws.run.whole
    import moy_app
    title = ws.run.project.cart["title"]
    g = ws.app_abi.grant("local.keys", ("nav",), run=True)
    pid = ws.run.player.pid
    monkeypatch.setattr(ws.procs, "pid_of", lambda _g: pid)     # the run's own grant
    assert moy_app.Nav(ws.app_abi, g).open_app(kind)
    _painted(ws, drv, 20)
    assert ws.wm.top_kind() == kind and not ws.hidden_bar.covers()
    _tap(ws, drv, 40, 14)
    _painted(ws, drv, 20)
    ws.app_abi.end(g)
    assert ws.wm.top_kind() == "desktop" and ws.run.whole and ws.run.project.cart["title"] == title
    _tap(ws, drv, 40, 14)                                   # ...and the next tap is the page's
    assert ws.run.page_over


def test_paints_tools_stay_clear_of_the_way_back(opened):
    """Undo's change draws Paint's row again under the button, which stays as it was; the button
    beside it is Paint's own."""
    ws, drv = _lending(opened)
    win = _paint(ws, drv)
    x, y, w, h = _way(ws, win)
    lay = ws.layer_of("artwork")
    spot = lambda: [bytes(drv.rgb888())[(j * 800 + x) * 3:(j * 800 + x + w) * 3] for j in range(y, y + h)]
    was = spot()
    drv.touch(300, 500)
    _painted(ws, drv, 2)
    drv.touch_drag(400, 520)
    _painted(ws, drv, 2)
    drv.touch_up()
    _painted(ws, drv, 4)
    assert lay.doc.history and spot() == was
    assert ws.wm._strip_button_hit(win, 47, 47) == "back"
    ui_draw.UI_TARGET[0] = lay.page_host().ctx          # (the app behind has ticked since Paint drew)
    boxes = [b for k, _kind, b, _w in ui_checks.stop_boxes(lay.engine) if k != "way"]
    assert len(boxes) > 8 and not [b for b in boxes if b[0] < w and b[1] < h]


def test_the_way_back_goes_where_the_glass_is_the_apps_own(opened):
    """No button and no room for one with the front page's bar on, nor in a window of its own."""
    ws, drv = _lending(opened)
    win = _paint(ws, drv)
    lay = ws.layer_of("artwork")
    assert lay.lent and lay.way_rect() is not None
    ws.toggles.set_front_bar(False)
    _painted(ws, drv, 6)
    assert not lay.lent and lay.way_rect() is None
    assert "close" in [n for n, _r in ws.wm._strip_buttons(win)]
    ws.toggles.set_front_bar(True)
    _painted(ws, drv, 6)
    assert lay.lent
    ws.wm.toggle_max(win)
    _painted(ws, drv, 6)
    assert not lay.lent and lay.way_rect() is None


def test_that_app_has_its_bar_where_the_front_page_has_one(opened):
    """The switch in Settings is both's; and an app opened from the desk keeps its own."""
    ws, drv = _lending(opened)
    win = _paint(ws, drv)
    top = win.content_rect()[1]
    ws.toggles.set_front_bar(False)
    _painted(ws, drv, 6)
    assert top == 0 and win.content_rect()[1] > 0 and not ws.hidden_bar.covers()
    ws.toggles.set_front_bar(True)
    _painted(ws, drv, 6)
    assert win.content_rect()[1] == 0
    ws.wm.toggle_max(win)                                   # a window of the person's own from here on
    ws.wm.toggle_max(win)
    _painted(ws, drv, 6)
    assert win.content_rect()[1] > 0


PY_TOP = '''s = ui.state(n=0)
ui.app("Wall", icon="home")


def on():
    s.n += 1


ui.action("on", "On", on)


def build():
    with ui.page("Wall"):
        with ui.split("col", sizes=(60, "1*"), gap=0):
            with ui.group("", pad=0):
                ui.button("on")
            with ui.group("", pad=0):
                ui.label("{n}")
'''
LUA_TOP = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0 })
ui.action("on", "On", function() s.n = s.n + 1 end)
ui.page("wall", function()
  ui.split({ dir = "col", sizes = { 60, "1*" }, gap = 0 }, function()
    ui.group("", { pad = 0 }, function() ui.button("on") end)
    ui.group("", { pad = 0 }, function() ui.label("{n}") end)
  end)
end, { title = "Wall" })
'''


def test_a_tap_on_a_button_at_the_top_edge_is_the_button_s(opened):
    """The swipe's edge reaches into the page's first button: let go where it began, the press is
    the button's."""
    ws, drv = opened((800, 1280), True, py=PY_TOP, lua=LUA_TOP)
    shown = {bytes(drv.rgb888())}
    for y in (20, 24, 28):
        drv.touch(60, y)
        for _ in range(8 if y == 24 else 1):        # rested on, or gone in a frame
            drv.frame(1 / 30)
        drv.touch_up()
        _painted(ws, drv, 12)
        now = bytes(drv.rgb888())
        assert now not in shown and not ws.hidden_bar.up, y
        shown.add(now)
