"""A page that slides to the one beside it (moy_ui_api.h's THE PAGES' SLIDE, `screens.Slide.page`):
the finger takes it along, a release goes on or springs back, a tap runs it by the clock, and the
page that lands is the app's own, drawn whole."""

import json
import os
import re

import pytest

from pictures import apart
import ws_helpers

MAIN = {"lua": "main.lua", "python": "main.py"}
LUA = '''ui.app("Rooms", { icon = "calc" })
S = ui.state { n = 0, away = false }
ui.action("count", "Count", function() S.n = S.n + 1 end, { keys = { "c" } })
ui.action("third", "Third", function() ui.push("third") end, { keys = { "t" } })
ui.action("over", "Over", function() S.away = true ui.push("right") end,
          { keys = { "role:swipe_left" }, when = "!away", off = "hide" })
ui.action("home", "Home again", function() S.away = false ui.pop() end,
          { keys = { "role:swipe_right" }, when = "away", off = "hide" })
ui.page("home", function()
  ui.group("Home", function() ui.link("over") ui.link("count") ui.label("{n} taps") end)
end, { title = "Home", beside = { "", "right" } })
ui.page("right", function()
  ui.group("", { look = "card" }, function() ui.label("{n} taps") for i = 1, 9 do ui.label("Right " .. i) end end)
end, { title = "Right", beside = { "home", "" } })
ui.page("third", function() ui.label("Third, {n} taps") end, { title = "Third" })
'''


PY = '''s = ui.state(n=0, away=False)
ui.app("Rooms", icon="calc")


def count():
    s.n += 1


def over():
    s.away = True
    ui.push(right)


def home():
    s.away = False
    ui.pop()


ui.action("count", "Count", count, keys=("c",))
ui.action("third", "Third", lambda: ui.push(third), keys=("t",))
ui.action("over", "Over", over, keys=("role:swipe_left",), when="!away", off="hide")
ui.action("home", "Home again", home, keys=("role:swipe_right",), when="away", off="hide")


def build():
    with ui.page("Home", beside=(None, right)):
        with ui.group("Home"):
            ui.link("over")
            ui.link("count")
            ui.label("{n} taps")


def right():
    with ui.page("Right", beside=(build, None)):
        with ui.group("", look="card"):
            ui.label("{n} taps")
            for i in range(1, 10):
                ui.label("Right %d" % i)


def third():
    with ui.page("Third"):
        ui.label("Third, {n} taps")
'''


def _rooms(tmp_path, kind, text=None):
    front, _, console = kind.partition("-")
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    folder = os.path.join(carts, "local.rooms.moy")
    os.makedirs(folder)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.rooms", "title": "Rooms", "runtime": front, "main": MAIN[front],
                   "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, MAIN[front]), "w") as f:
        f.write(text or (LUA if front == "lua" else PY))
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), windowed=not console, panel_diagonal_in=7.0)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    ws.glass_canvas.PAGE_SLIDE = True
    open_cart(ws, "Rooms")
    quiesce(ws)
    for _ in range(10):
        drv.frame(1 / 30)
    if not console:
        assert ws.wm.full_key()
    for _ in range(60):
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    yield ws, drv
    ws.spine.exit()


@pytest.fixture(params=["lua", "python", "lua-console", "python-console"])
def app(tmp_path, request):
    yield from _rooms(tmp_path, request.param)


@pytest.fixture(params=["lua", "python", "lua-console", "python-console"])
def alone(tmp_path, request):
    """The same app, no page naming what stands beside it."""
    text = re.sub(r", beside = \{[^}]*\}|, beside=\([^)]*\)", "", LUA if "lua" in request.param else PY)
    assert "beside" not in text
    yield from _rooms(tmp_path, request.param, text)


def _glass(drv):
    return bytes(drv.rgb888())


def _page(ws):
    import ui_draw
    pl = ws.run.player
    return ui_draw.page_title(ui_draw.RUN_UI if pl.ui is None else pl.ui[0])


def w0(ws):
    return ws.wm.page_rect()[2]


def _whole(ws, drv):
    """The glass, which a frame drawn whole leaves as it is."""
    held = _glass(drv)
    ws.wm.glass_void()
    ws.run.player.face.owe()
    ws.mark_dirty()
    drv.frame(0)
    assert not apart(_glass(drv), held, ws.sys_canvas.w)
    return held


def _drag(ws, drv, x0, dx, n=8, hold=0):
    x, y, w, h = ws.wm.page_rect()
    for k in range(n + 1):
        px = x + x0 + dx * k // n
        (drv.touch_drag if k else drv.touch)(px, y + h - 40)
        drv.frame(1 / 30)
    for _ in range(hold):
        drv.touch_drag(px, y + h - 40)
        drv.frame(1 / 30)
    return px


def _let(ws, drv, n=60):
    drv.touch_up()
    ws.pointer.touched = False
    for _ in range(n):
        drv.frame(1 / 30)


def test_the_page_goes_with_the_finger_and_lands_on_the_one_beside(app):
    ws, drv = app
    x, y, w, h = ws.wm.page_rect()
    home = _whole(ws, drv)
    sl = ws.screens.slide
    assert len(sl.kept) == (2 if ws.run.player.face.peeks() else 1)     # home at rest, and the page beside it
    _drag(ws, drv, w * 3 // 4, -w // 2)
    assert sl.phase == 3 and _page(ws) == "Home"
    got = _glass(drv)
    off = ws.run.player.face.pan[1]
    assert w // 3 < off < w // 2 + 1
    row = lambda im, yy, a, b: im[3 * (yy * 1024 + a):3 * (yy * 1024 + b)]       # noqa: E731
    for yy in range(y, y + h, 7):
        assert row(got, yy, x, x + w - off) == row(home, yy, x + off, x + w), yy
    assert got[:3 * 1024 * y] == home[:3 * 1024 * y]         # the bar stands
    _let(ws, drv)
    assert sl.phase == 0 and _page(ws) == "Right"
    right = _whole(ws, drv)
    assert right != home and len(sl.kept) == 2
    # and back, the page that comes in its own picture
    _drag(ws, drv, w // 4, w // 2)
    off = -ws.run.player.face.pan[1]
    got = _glass(drv)
    for yy in range(y, y + h, 7):
        assert row(got, yy, x, x + off) == row(home, yy, x + w - off, x + w), yy
    _let(ws, drv)
    assert _page(ws) == "Home" and not apart(_whole(ws, drv), home, ws.sys_canvas.w)


def _half(ws, drv, dx):
    """A drag held half way: the part of the glass the page beside covers, its rows and columns."""
    x, y, w, h = ws.wm.page_rect()
    _drag(ws, drv, w * 3 // 4 if dx < 0 else w // 4, dx, hold=20)
    off = ws.run.player.face.pan[1]
    im = _glass(drv)
    a, b = (x + w - off, x + w) if off > 0 else (x, x - off)
    return [im[3 * (yy * 1024 + a):3 * (yy * 1024 + b)] for yy in range(y, y + h)], (a, b, x, y, w, h)


def test_a_page_nobody_saw_yet_is_under_the_finger(tmp_path):
    for ws, drv in _rooms(tmp_path, "lua"):
        home = _whole(ws, drv)
        sl = ws.screens.slide
        assert len(sl.kept) == 2 and _page(ws) == "Home"
        part, (a, b, x, y, w, h) = _half(ws, drv, -w0(ws) * 7 // 10)
        assert sl.phase == 3 and _page(ws) == "Home"
        _let(ws, drv)
        assert _page(ws) == "Right"
        right = _whole(ws, drv)
        for k, yy in enumerate(range(y, y + h)):
            assert part[k] == right[3 * (yy * 1024 + x):3 * (yy * 1024 + x + b - a)], yy
        # and at once the way back, before anything rested
        part, (a, b, x, y, w, h) = _half(ws, drv, w0(ws) * 7 // 10)
        for k, yy in enumerate(range(y, y + h)):
            assert part[k] == home[3 * (yy * 1024 + x + w - (b - a)):3 * (yy * 1024 + x + w)], yy
        _let(ws, drv)
        assert _page(ws) == "Home" and not apart(_whole(ws, drv), home, ws.sys_canvas.w)


def test_the_shown_page_is_as_it_was_after_a_look_beside(tmp_path):
    """Its scroll and its focus stand, and nothing of the page looked at ran."""
    text = LUA.replace('ui.link("count") ui.label("{n} taps") end)', 'ui.link("count") for i = 1, 60 do ui.link("r" .. i) end end)')
    text = text.replace('ui.page("home"', 'for i = 1, 60 do ui.action("r" .. i, "Row " .. i, function() end) end\nui.page("home"', 1)
    text = text.replace('{ title = "Right", beside', '{ title = "Right", shown = "seen", beside')
    text = text.replace('ui.page("third"', 'ui.hook("seen", function() S.n = S.n + 100 end)\nui.page("third"', 1)
    for ws, drv in _rooms(tmp_path, "lua", text):
        sl, top = ws.screens.slide, _whole(ws, drv)
        for _ in range(30):
            drv.press("down")
            drv.frame(1 / 30)
            drv.frame(1 / 30)
        _let(ws, drv)
        before, n = _whole(ws, drv), len(sl.kept)
        row = 3 * 1024 * (ws.wm.page_rect()[1] + 20)
        assert n == 2 and before[row:row + 3 * 1024 * 60] != top[row:row + 3 * 1024 * 60], "it scrolled"
        gone = next(k for k in sl.kept if k != ws.run.player.face.page_key())
        sl.kept.pop(gone)[0].release()
        ws.run.player.face.owe()
        ws.mark_dirty()
        _let(ws, drv)
        assert gone in sl.kept and not apart(_whole(ws, drv), before, ws.sys_canvas.w) and _n(ws) == 0


@pytest.mark.parametrize("by", ["touch", "wheel"])
def test_a_scroll_no_focus_made_stands_after_a_look_beside(tmp_path, by):
    """The page's scroll outlives a look, and a second one, and its focus comes back without the
    page going to it."""
    text = LUA.replace('ui.label("{n} taps") end)', 'for i = 1, 60 do ui.label("Row " .. i) end end)', 1)
    for ws, drv in _rooms(tmp_path, "lua", text):
        sl, face, (x, y, w, h) = ws.screens.slide, ws.run.player.face, ws.wm.page_rect()
        here, top = face.page_key(), _whole(ws, drv)
        for k in range(12):
            if by == "wheel":
                drv.hover(x + w // 2, y + h // 2)
                drv.wheel(0, 1)
            else:
                (drv.touch_drag if k else drv.touch)(x + w // 2, y + h - 60 - 20 * k)
            drv.frame(1 / 30)
        _let(ws, drv)
        before = _whole(ws, drv)
        row = 3 * 1024 * (y + 120)
        assert before[row:row + 3 * 1024 * 200] != top[row:row + 3 * 1024 * 200], "it scrolled"
        for _ in range(2):
            gone = next(k for k in sl.kept if k != here)
            sl.kept.pop(gone)[0].release()
            face.owe()
            ws.mark_dirty()
            _let(ws, drv)
            assert gone in sl.kept and not apart(_whole(ws, drv), before, ws.sys_canvas.w)


def test_a_picture_that_moves_while_the_page_beside_is_looked_at_stands_on(tmp_path):
    """The shown page keeps what it has decoded: no frame after the look shows it veiled."""
    from test_picture_spot import _drawing
    def text_of(b):
        return '"' + "".join("\\%03d" % c for c in b) + '"'
    text = LUA.replace('ui.link("count")', 'ui.picture("pic", { side = 200 }) ui.link("count")')
    text = text.replace("ui.state {", "ui.state { pic = ui.IMAGE,", 1).replace('ui.page("home"', """
PICS, GO = { %s, %s }, 0
ui.hook("opened", function() S.pic = ui.image.own("sky") ui.pictures.put("sky", { data = PICS[1] }) ui.after(0, "poll") end)
ui.action("poll", "Poll", function() ui.after(0, "poll") if GO > 0 then ui.pictures.put("sky", { data = PICS[GO] }) GO = 0 end end)
ui.page("home\"""" % (text_of(_drawing(200)), text_of(_drawing(800))), 1)
    for ws, drv in _rooms(tmp_path, "lua", text):
        sl, run = ws.screens.slide, ws.run.player
        _let(ws, drv)
        before = _whole(ws, drv)
        for go in (2, 1):
            beside = next(k for k in sl.kept if k != run.face.page_key())
            sl.kept.pop(beside)[0].release()
            sl.quiet(run)
            assert sl.phase == 4
            run.lua.exec("GO = %d" % go, "t")
            shown = []
            for _ in range(40):
                drv.frame(1 / 30)
                shown.append(_glass(drv))
            after = _whole(ws, drv)
            assert beside in sl.kept and after != before
            assert not [i for i, g in enumerate(shown) if g != before and g != after]
            before = after


def test_a_page_with_no_picture_comes_in_as_the_outlines_of_one(tmp_path):
    for ws, drv in _rooms(tmp_path, "lua"):
        sl = ws.screens.slide
        beside = next(k for k in sl.kept if k != ws.run.player.face.page_key())
        sl.kept.pop(beside)[0].release()
        rect = ws.wm.page_rect()
        at = 3 * ((rect[1] + rect[3] - 3) * 1024 + rect[0] + 2)
        ground = _whole(ws, drv)[at:at + 3]
        part, (a, b, x, y, w, h) = _half(ws, drv, -w0(ws) * 7 // 10)
        assert b - a > w // 2 and sl.inc is None
        assert len({bytes(row) for row in part}) >= 4, "a title's place and boxes on its ground"
        assert part[-3][:3] == ground, "the same ground as the page it goes over"
        _let(ws, drv)
        assert _page(ws) == "Right" and beside in sl.kept


def test_a_page_beside_is_ready_soon_and_looked_at_again_for_its_own_pictures_alone(tmp_path, monkeypatch):
    import screens
    now = [None]
    real = screens._ticks_ms
    monkeypatch.setattr(screens, "_ticks_ms", lambda: real() if now[0] is None else now[0])
    for ws, drv in _rooms(tmp_path, "lua"):
        sl = ws.screens.slide
        sl.forget()
        ws.run.player.face.owe()
        ws.mark_dirty()
        n = 0
        while len(sl.kept) < 2:
            drv.frame(1 / 30)
            n += 1
            assert n < 12, "within a third of a second"
        _let(ws, drv)
        beside = next(k for k in sl.kept if k != ws.run.player.face.page_key())
        at = sl._made[beside][0]
        now[0] = at + 100 * screens.PEEK_AGAIN      # nothing on it moved: never, however old
        _let(ws, drv, 90)
        assert sl._made[beside][:2] == (at, 0)
        face, owes = ws.run.player.face, [True]
        monkeypatch.setattr(face, "owes_page", lambda: owes[0])
        sl.kept.pop(beside)[0].release()
        _let(ws, drv, 90)
        assert sl._made[beside][:2] == (now[0], screens.PEEK_SOON)
        at = now[0]
        now[0] = at + screens.PEEK_SOON - 1
        _let(ws, drv, 90)
        assert sl._made[beside][0] == at
        owes[0] = False
        now[0] += 1
        _let(ws, drv, 90)
        assert sl._made[beside][:2] == (now[0], 0) and _page(ws) == "Home"


def test_another_look_makes_every_picture_again(tmp_path):
    for ws, drv in _rooms(tmp_path, "lua"):
        sl = ws.screens.slide
        _let(ws, drv)
        old = [k[0] for k in sl.kept.values()]
        sl._asked[1] = 0
        ws.look.set_theme("night", persist=False)
        _let(ws, drv, 90)
        assert len(sl.kept) == 2 and not any(k.live for k in old)
        assert 1 not in sl._asked and not sl._missed


def test_a_page_there_was_no_room_for_is_tried_again_once_there_is(tmp_path, monkeypatch):
    import moy_mem as mm
    import screens
    now = [None]
    real = screens._ticks_ms
    monkeypatch.setattr(screens, "_ticks_ms", lambda: real() if now[0] is None else now[0])
    for ws, drv in _rooms(tmp_path, "lua"):
        sl, here = ws.screens.slide, ws.run.player.face.page_key()
        _let(ws, drv)
        beside = next(k for k in sl.kept if k != here)
        sl.kept.pop(beside)[0].release()
        mm.chaos(mm.CHAOS_REFUSE)
        try:
            _let(ws, drv)
            assert beside in sl._missed and here in sl.kept
            looks = []
            monkeypatch.setattr(sl, "_peeked", lambda *a: looks.append(a))
            now[0] = sl._missed[beside] + 10 * screens.PEEK_AGAIN
            _let(ws, drv)
            assert not looks                        # the page is not drawn for a picture nobody keeps
            monkeypatch.undo()
            monkeypatch.setattr(screens, "_ticks_ms", lambda: real() if now[0] is None else now[0])
        finally:
            mm.chaos(mm.CHAOS_OFF)
        now[0] = sl._missed[beside] + screens.PEEK_ROOM - 1
        _let(ws, drv)
        assert beside not in sl.kept
        now[0] += 1
        _let(ws, drv)
        assert beside in sl.kept and not sl._missed


def test_a_value_that_moves_on_the_page_beside_is_in_its_picture(tmp_path, monkeypatch):
    """The page that shows says nothing of it: only the picture is made again, and only for what
    the page beside reads."""
    import screens
    now = [0]
    real = screens._ticks_ms
    monkeypatch.setattr(screens, "_ticks_ms", lambda: real() + now[0])
    text = LUA.replace("n = 0,", "n = 0, far = 0, none = 0,").replace('ui.label("Right "', 'ui.label("{far} Right "')
    text = text.replace(', when = "!away", off = "hide"', '')     # home looks the same from everywhere
    text = text.replace('ui.page("home"', 'ui.hook("move", function() S[MOVE] = S[MOVE] + 1 end)\nui.page("home"', 1)
    for ws, drv in _rooms(tmp_path, "lua", text):
        sl, run = ws.screens.slide, ws.run.player
        _let(ws, drv)
        beside = next(k for k in sl.kept if k != run.face.page_key())
        looks = []
        real_peeked = sl._peeked
        monkeypatch.setattr(sl, "_peeked", lambda p, pan: (looks.append(1), real_peeked(p, pan)))
        now[0] += 4000
        _let(ws, drv, 90)               # the first look's second, soon after
        home, n = _whole(ws, drv), len(looks)
        now[0] += 5000
        run.lua.exec('MOVE = "none" ui.post("move")', "t")
        _let(ws, drv)
        assert len(looks) == n, "nothing there reads it"
        run.lua.exec('MOVE = "far" ui.post("move")', "t")
        _let(ws, drv)
        assert len(looks) > n and not apart(_whole(ws, drv), home, ws.sys_canvas.w)
        n = len(looks)
        _let(ws, drv)
        assert len(looks) == n, "once"
        part, (a, b, x, y, w, h) = _half(ws, drv, -w0(ws) * 7 // 10)
        _let(ws, drv)
        right = _whole(ws, drv)
        for k, yy in enumerate(range(y, y + h)):
            assert part[k] == right[3 * (yy * 1024 + x):3 * (yy * 1024 + x + b - a)], yy
        # and the one that was shown, whose value moves behind its back
        run.lua.exec('MOVE = "n" ui.post("move")', "t")
        now[0] += 5000
        _let(ws, drv, 90)
        part, (a, b, x, y, w, h) = _half(ws, drv, w0(ws) * 7 // 10)
        _let(ws, drv)
        back = _whole(ws, drv)
        assert back != home
        for k, yy in enumerate(range(y, y + h)):
            assert part[k] == back[3 * (yy * 1024 + x + w - (b - a)):3 * (yy * 1024 + x + w)], yy


def test_a_run_that_leaves_the_front_gives_its_pictures_back(tmp_path):
    for ws, drv in _rooms(tmp_path, "lua"):
        sl = ws.screens.slide
        _let(ws, drv)
        held = [k[0] for k in sl.kept.values()]
        assert len(held) == 2 and all(h.live for h in held)
        assert ws.procs.detach()
        assert not sl.kept and not any(h.live for h in held)


def test_a_finger_ends_a_look_beside(tmp_path):
    for ws, drv in _rooms(tmp_path, "lua"):
        sl = ws.screens.slide
        at = _count_at(ws, drv)
        n = _n(ws)
        _let(ws, drv)
        gone = next(k for k in sl.kept if k != ws.run.player.face.page_key())
        sl.kept.pop(gone)[0].release()
        sl.quiet(ws.run.player)
        assert sl.phase == 4
        _tap(ws, drv, *at)
        assert _n(ws) == n + 1 and _page(ws) == "Home"
        _let(ws, drv)
        assert gone in sl.kept


def test_a_press_right_after_a_look_is_never_the_page_beside_s(tmp_path):
    """The frame drawn last was the other page's, with a key where the finger lands."""
    text = LUA.replace("n = 0,", "n = 0, wrong = 0,").replace(
        'for i = 1, 9 do ui.label("Right " .. i) end', 'for i = 1, 9 do ui.button("other", { arg = i }) end').replace(
        'ui.page("home"', 'ui.action("other", "Other", function() S.wrong = S.wrong + 1 end, { takes = "arg" })\nui.page("home"', 1)
    for ws, drv in _rooms(tmp_path, "lua", text):
        sl, run = ws.screens.slide, ws.run.player
        at = _count_at(ws, drv)
        for after in range(4):
            n = _n(ws)
            _let(ws, drv)
            sl.kept.pop(next(k for k in sl.kept if k != run.face.page_key()))[0].release()
            sl.quiet(run)
            for _ in range(200):
                if sl.phase == 5:
                    break
                drv.frame(1 / 30)
            assert sl.phase == 5
            for _ in range(after):
                drv.frame(1 / 30)
            _tap(ws, drv, *at)
            _let(ws, drv)
            assert run.lua.exec("__W = S.wrong", "t") is None and run.lua.get_global("__W") == 0
            assert _n(ws) == n + 1 and _page(ws) == "Home"


def test_a_short_slow_drag_springs_back_and_taps_nothing(app):
    ws, drv = app
    x, y, w, h = ws.wm.page_rect()
    home = _whole(ws, drv)
    _drag(ws, drv, w * 3 // 4, -w // 6, hold=10)
    assert ws.screens.slide.phase == 3 and _glass(drv) != home
    _let(ws, drv)
    assert ws.screens.slide.phase == 0 and _page(ws) == "Home" and not apart(_whole(ws, drv), home, ws.sys_canvas.w)


def test_a_page_that_names_none_beside_it_changes_at_once(alone):
    ws, drv = alone
    for x, way, page in ((900, -500, "Right"), (200, 500, "Home")):
        _drag(ws, drv, x, way)
        assert ws.screens.slide.phase == 0 and not ws.run.player.face.pan[0]     # nothing goes along
        drv.touch_up()
        drv.frame(1 / 30)
        drv.frame(1 / 30)
        assert _page(ws) == page
        _let(ws, drv)


def test_a_side_with_no_page_stays(app):
    ws, drv = app
    x, y, w, h = ws.wm.page_rect()
    home = _whole(ws, drv)
    _drag(ws, drv, w // 4, w // 2)
    assert ws.screens.slide.phase == 0 and not apart(_glass(drv), home, ws.sys_canvas.w)
    _let(ws, drv)
    assert _page(ws) == "Home"


def test_a_tap_that_opens_the_page_beside_runs_the_slide(app):
    ws, drv = app
    import ui_draw
    sl = ws.screens.slide
    box = None
    drv.press("a")                              # the first link: Over
    seen = []
    for _ in range(30):
        drv.frame(1 / 30)
        seen.append(ws.run.player.face.pan[1] if sl.phase == 3 else 0)
    moved = [v for v in seen if v]
    assert len(moved) >= 3 and moved == sorted(moved) and moved[0] < 1024
    assert _page(ws) == "Right" and sl.phase == 0
    _whole(ws, drv)


def test_an_app_that_ends_gives_its_pictures_back(app):
    ws, drv = app
    sl = ws.screens.slide
    lay = next(iter(sl.kept.values()))[0]
    assert lay.live
    ws.home.go_home()
    for _ in range(5):
        drv.frame(1 / 30)
    assert not sl.kept


def _n(ws):
    from test_app_field_typing import _value
    return _value(ws, "n")


def _tap(ws, drv, x, y):
    drv.touch(x, y)
    drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(4):
        drv.frame(1 / 30)
    ws.pointer.touched = False
    drv.frame(1 / 30)


def _count_at(ws, drv):
    """Where Home's Count row is, found by tapping."""
    x, y, w, h = ws.wm.page_rect()
    for ty in range(y + h // 2, y, -8):         # from below: Over, the row above it, is never tapped
        _tap(ws, drv, x + 200, ty)
        if _n(ws):
            return x + 200, ty
    raise AssertionError("no Count row")


@pytest.mark.parametrize("after", [0, 1, 2, 3, 4])
def test_a_tap_before_the_landed_page_has_drawn_is_that_page_s(app, after):
    ws, drv = app
    x, y, w, h = ws.wm.page_rect()
    at = _count_at(ws, drv)
    _drag(ws, drv, w * 3 // 4, -w // 2)
    _let(ws, drv)
    assert _page(ws) == "Right"
    n = _n(ws)
    _drag(ws, drv, w // 4, w // 2)
    drv.touch_up()
    ws.pointer.touched = False
    for _ in range(30):
        drv.frame(1 / 30)
        if ws.run.player.face.pan[0] == 3:      # landed: the page it brought has not drawn yet
            break
    for _ in range(after):
        drv.frame(1 / 30)
    _tap(ws, drv, *at)
    _let(ws, drv)
    assert _page(ws) == "Home" and _n(ws) == n + 1


def test_a_second_swipe_that_catches_the_glide_goes_on(app):
    ws, drv = app
    x, y, w, h = ws.wm.page_rect()
    _drag(ws, drv, w * 3 // 4, -w // 2)
    drv.touch_up()
    for _ in range(2):
        drv.frame(1 / 30)
    assert ws.run.player.face.pan[0] == 2       # still on its way to the right page
    _drag(ws, drv, w // 4, w // 2, n=14)
    _let(ws, drv)
    assert _page(ws) == "Home"


# -- what comes while the page that landed is made (moy_ui_api.h's MOY_UI_PAN_HOLD) -------------

def _landing(ws, drv, after):
    """A drag to the right page let go, and the frame `after` the one it landed in."""
    w = ws.wm.page_rect()[2]
    _drag(ws, drv, w * 3 // 4, -w // 2)
    drv.touch_up()
    ws.pointer.touched = False
    for _ in range(30):
        drv.frame(1 / 30)
        if ws.run.player.face.pan[0] == 3:
            break
    for _ in range(after):
        drv.frame(1 / 30)
    steps = 1 if ws.run.player.face.peeks() else 3      # (a peek made the page already)
    assert ws.run.player.face.pan[0] == (3 if after < steps else 0)


def _key(drv, ch):
    drv.type_char(ord(ch))
    drv.frame(1 / 30)


def _stands(ws, drv, title):
    _let(ws, drv)
    assert ws.run.player.cart_error is None
    assert _page(ws) == title and ws.screens.slide.phase == 0
    _whole(ws, drv)


AFTER = pytest.mark.parametrize("after", [0, 1, 2, 3])


@AFTER
def test_new_data_in_a_landing_shows_on_the_page(app, after):
    ws, drv = app
    n = _n(ws)
    _landing(ws, drv, after)
    _key(drv, "c")
    _stands(ws, drv, "Right")
    assert _n(ws) == n + 1
    got = _glass(drv)
    _key(drv, "c")
    _let(ws, drv)
    assert _glass(drv) != got           # its label shows the count


@AFTER
def test_another_page_in_a_landing_is_the_page(app, after):
    ws, drv = app
    _landing(ws, drv, after)
    _key(drv, "t")
    _stands(ws, drv, "Third")
    drv.press("b")
    _stands(ws, drv, "Right")


@AFTER
def test_a_second_swipe_in_a_landing_goes_back(app, after):
    ws, drv = app
    w = ws.wm.page_rect()[2]
    _landing(ws, drv, after)
    _drag(ws, drv, w // 4, w // 2, n=14)
    _stands(ws, drv, "Home")


@AFTER
def test_another_look_in_a_landing_draws_the_page_in_it(app, after):
    ws, drv = app
    _landing(ws, drv, after)
    ws.look.set_theme_variant("dark" if ws.look.theme_variant == "light" else "light")
    _stands(ws, drv, "Right")


@AFTER
def test_another_text_size_in_a_landing_draws_the_page_in_it(app, after):
    ws, drv = app
    _landing(ws, drv, after)
    mode = ws.wm.mode
    ws.look.set_font_scale(2 if ws.look.font_scale == 1 else 1)
    if mode == "desktop":               # this glass has no windows at size 2: the app ends with them
        _let(ws, drv)
        assert ws.wm.mode == "console" and ws.screens.slide.phase == 0
        assert not ws.screens.slide.kept
        ws_helpers.open_cart(ws, "Rooms")
        return _stands(ws, drv, "Home")
    _stands(ws, drv, "Right")


@AFTER
def test_another_size_in_a_landing_draws_the_page_in_it(app, after):
    ws, drv = app
    if ws.wm.mode == "console":
        pytest.skip("a full-screen console's page has one size")
    _landing(ws, drv, after)
    ws.wm.full_key()                    # out of the full screen
    _stands(ws, drv, "Right")


def test_a_page_that_lands_is_made_a_step_a_frame(app):
    """Its build, its lowering and its first drawing are three frames where no peek made it; a page made
    by one draws at once."""
    ws, drv = app
    made = ws.run.player.face.peeks()
    _landing(ws, drv, 0)
    seen = []
    for _ in range(4):
        got = _glass(drv)
        drv.frame(1 / 30)
        seen.append((ws.run.player.face.pan[0], _page(ws), _glass(drv) == got))
    if made:
        assert [x[0] for x in seen] == [0] * 4 and seen[0][1] == "Right"
        return
    assert [x[0] for x in seen] == [3, 3, 0, 0]
    assert [x[1] for x in seen][:3] == ["Home", "Home", "Right"]
    assert seen[0][2] and seen[1][2]                # the picture stands


BUILDS = '''ui.app("Kept", { icon = "calc" })
S = ui.state { away = false, h = 0, r = 0 }
word, hs, rs = "one", 0, 0
function count() S.h, S.r = hs, rs end
ui.action("word", "Word", function() word = "two" end, { keys = { "x" } })
ui.action("tell", "Tell", function() count() end, { keys = { "c" } })
ui.action("over", "Over", function() S.away = true ui.push("right") end,
          { keys = { "role:swipe_left" }, when = "!away", off = "hide" })
ui.action("home", "Home again", function() S.away = false ui.pop() end,
          { keys = { "role:swipe_right" }, when = "away", off = "hide" })
ui.page("home", function() hs = hs + 1 ui.link("over") ui.label("Home " .. word) end,
        { title = "Home", beside = { "", "right" } })
ui.page("right", function() rs = rs + 1 ui.label("Right " .. word) ui.label("{r} builds") end,
        { title = "Right", beside = { "home", "" } })
'''


def test_a_page_beside_is_built_once_for_its_peek_and_its_landings(tmp_path):
    """A page a peek made is the one the slide lands on, and stays made while slides lead on."""
    from test_app_field_typing import _value
    for ws, drv in _rooms(tmp_path, "lua", BUILDS):
        for _ in range(3):
            _to_and_fro(ws, drv, 1)
        _key(drv, "c")
        _let(ws, drv)
        first = _value(ws, "h"), _value(ws, "r")
        _landing(ws, drv, 1)
        assert _page(ws) == "Right"
        _key(drv, "c")
        assert (_value(ws, "h"), _value(ws, "r")) == first


def test_a_page_landed_on_shows_what_it_is_built_from_now(tmp_path):
    """A state of its reads= moved since its peek: it lands as it is now."""
    from test_app_field_typing import _value
    main = BUILDS.replace('h = 0, r = 0 }', 'h = 0, r = 0, said = "one" }').replace('word = "two"', 'S.said = "two"') \
        .replace('"Right " .. word', '"Right " .. S.said').replace('{ "home", "" } }', '{ "home", "" }, reads = { "said" } }')
    for ws, drv in _rooms(tmp_path, "lua", main):
        for _ in range(20):
            drv.frame(1 / 30)
        _key(drv, "c")
        _let(ws, drv)
        was = _value(ws, "r")
        _key(drv, "x")
        _let(ws, drv)
        _drag(ws, drv, ws.wm.page_rect()[2] * 3 // 4, -ws.wm.page_rect()[2] // 2)
        _let(ws, drv)
        now = _glass(drv)
        for _ in range(60):
            drv.frame(1 / 30)
        assert not apart(_glass(drv), now, ws.sys_canvas.w)
        _key(drv, "c")
        assert (_value(ws, "r"), _value(ws, "said"), _page(ws)) == (was + 1, "two", "Right")


# -- a page's picture where the ledger is short (`Slide._room`) --------------------------------

def _asks(monkeypatch, then=lambda: None):
    import moy_mem as mm
    asked, drop = [], mm.drop
    kept = [mm.cache(64, mm.COVER) for _ in range(9)]       # what an ask finds to drop

    def ask(total, pages=False):
        asked.append(total)
        ok = drop(total, pages) and bool(kept)
        then()
        return ok
    monkeypatch.setattr(mm, "drop", ask)
    return mm, asked


def _to_and_fro(ws, drv, n):
    w = ws.wm.page_rect()[2]
    for _ in range(n):
        _drag(ws, drv, w * 3 // 4, -w // 2)
        _let(ws, drv)
        _drag(ws, drv, w // 4, w // 2)
        _let(ws, drv)


def test_a_page_with_no_room_for_its_picture_asks_for_it_once(app, monkeypatch):
    """Whatever the answer, and however long the page shows and slides, until a while has passed."""
    import moy_mem as mm
    import screens

    said = set()

    class Asked(dict):
        def __setitem__(self, key, when):
            said.add((key, when))
            dict.__setitem__(self, key, when)
    monkeypatch.setattr(screens, "ROOM_AGAIN", 1 << 28)
    ws, drv = app
    ws.screens.slide.forget()
    ws.screens.slide._asked = Asked()
    kept = [mm.cache(64, mm.COVER) for _ in range(40)]      # (an ask drops one where there is one)
    mm.chaos(mm.CHAOS_REFUSE)
    try:
        ws.run.player.face.owe()
        ws.mark_dirty()
        _let(ws, drv, 200)
        _to_and_fro(ws, drv, 4)
        assert 0 < len(said) <= 2             # home, and the page beside it
        assert not ws.screens.slide.kept and ws.run.player.cart_error is None
        _whole(ws, drv)
    finally:
        mm.chaos(mm.CHAOS_OFF)
        del kept


def test_a_page_that_is_given_room_slides(app, monkeypatch):
    ws, drv = app
    sl = ws.screens.slide
    sl.forget()
    mm, asked = _asks(monkeypatch, then=lambda: mm.chaos(mm.CHAOS_OFF))
    mm.chaos(mm.CHAOS_REFUSE)
    try:
        ws.run.player.face.owe()
        ws.mark_dirty()
        _let(ws, drv)
        assert len(asked) == 1 and len(sl.kept) == (2 if ws.run.player.face.peeks() else 1)
        held = sl.kept[ws.run.player.face.page_key()][0]
        assert held.live
        # Let go again: it is a cache like any other, however many this process holds.
        while held.live and mm.drop(mm.stats()[0] + 1, True):
            pass
        assert not held.live
    finally:
        mm.chaos(mm.CHAOS_OFF)
    _to_and_fro(ws, drv, 1)
    _whole(ws, drv)


def test_the_ledger_is_asked_before_a_page_further_off_gives_its_picture(app, monkeypatch):
    ws, drv = app
    sl, player = ws.screens.slide, ws.run.player
    _to_and_fro(ws, drv, 1)
    assert len(sl.kept) == 2
    here, far = player.face.page_key(), 12345
    was = sl.kept.pop(here)
    sl.kept[far] = was
    mm, asked = _asks(monkeypatch, then=lambda: mm.chaos(mm.CHAOS_OFF))
    mm.chaos(mm.CHAOS_REFUSE)
    try:
        player.face.owe()
        ws.mark_dirty()
        _let(ws, drv)
        assert len(asked) == 1 and far in sl.kept and here in sl.kept
        mm.chaos(mm.CHAOS_REFUSE)
        sl.kept.pop(here)[0].release()              # it went: the ledger was asked for this page
        player.face.owe()
        ws.mark_dirty()
        _let(ws, drv)
        assert len(asked) == 1 and far not in sl.kept
    finally:
        mm.chaos(mm.CHAOS_OFF)


def _goes(ws, drv, x0, dx):
    """How far the page goes with a finger, which then lifts."""
    _drag(ws, drv, x0, dx)
    off = ws.run.player.face.pan[1]
    _let(ws, drv)
    return off


def test_a_page_that_had_no_room_slides_at_the_next_finger_once_there_is(tmp_path):
    """Though it is the same page still, and nothing on it moved."""
    import moy_mem as mm
    for ws, drv in _rooms(tmp_path, "lua-console"):
        sl, w = ws.screens.slide, w0(ws)
        sl.forget()
        mm.chaos(mm.CHAOS_REFUSE)
        try:
            _drag(ws, drv, w * 3 // 4, -w // 2)
            assert ws.run.player.face.pan[1] == 0 and _page(ws) == "Home"
            drv.touch_drag(w * 3 // 4, 300)
            drv.touch_up()
            drv.frame(1 / 30)
            assert _page(ws) == "Home"
        finally:
            mm.chaos(mm.CHAOS_OFF)
        assert _goes(ws, drv, w * 3 // 4, -w // 2) > w // 4 and _page(ws) == "Right"


@pytest.fixture
def small(tmp_path):
    """The app at full screen of a console whose ledger's heap is 32 MB, and a taker of all of it that is free."""
    import moy_mem as mm
    mm.fake(32 << 20, 20000)
    mm.heap_reserve(0, 0, 1 << 20)
    rooms = _rooms(tmp_path, "lua-console")
    try:
        ws, drv = next(rooms)
        row = mm.row(mm.KERNEL, "a game")
        held = []
        for _ in range(2):
            while (p := mm.take(row, 1 << 18)):
                held.append(p)
            ws.screens.slide.forget()               # (the pictures no take dropped)
        yield ws, drv, mm, held
        next(rooms, None)
    finally:
        mm.fake(0)
        mm.heap_reserve(0, 0)


def test_the_pages_slide_again_after_a_game_that_took_all_the_room(small):
    """Room that came back and went to what the desk keeps is the page's: a finger sees it, nobody
    sees the other (guition_p4, 2027-01-01)."""
    ws, drv, mm, held = small
    sl, w = ws.screens.slide, w0(ws)
    n = w * sl.rect[3] * 2
    _let(ws, drv)
    assert not sl.kept
    assert _goes(ws, drv, w * 3 // 4, -w // 2) == 0 and _goes(ws, drv, w // 4, w // 2) == 0
    desk = []
    while len(desk) < 2:                            # the game ends, and the desk keeps its own again
        while mm.stats()[0] < n + (1 << 20) + (1 << 18):
            mm.give(held.pop())
        desk.append(mm.cache(n, mm.HELD_PAGE))
        assert desk[-1].live
    assert mm.stats()[0] < n + (1 << 20)
    _let(ws, drv)
    for _ in range(2):
        assert _goes(ws, drv, w * 3 // 4, -w // 2) > w // 4
        assert _goes(ws, drv, w // 4, w // 2) < -w // 4


def test_a_console_with_room_for_one_picture_slides_every_page(small):
    """The shown page's is the one: what comes in is a sketch."""
    ws, drv, mm, held = small
    sl, w = ws.screens.slide, w0(ws)
    while mm.stats()[0] < w * sl.rect[3] * 2 + (1 << 20) + (1 << 18):
        mm.give(held.pop())
    _let(ws, drv)
    for _ in range(3):
        assert _goes(ws, drv, w * 3 // 4, -w // 2) > w // 4
        assert _goes(ws, drv, w // 4, w // 2) < -w // 4
        assert len(sl.kept) <= 1


@pytest.mark.parametrize("by", ["touch", "keys"])
def test_the_pages_slide_after_a_full_screen_game_was_left_by_the_pause_menu(tmp_path, by):
    """Its card is owed to every buffer as its row is pressed, and the game ends before they are
    paid: nothing stays owed, so the console rests and a finger takes the page along."""
    from test_wm_windowed import _Ring
    for ws, drv in _rooms(tmp_path, "lua"):
        ring, wm = _Ring(ws, 3), ws.wm
        ring.settle(drv, 20)
        rooms = ws.run.player
        ws.home.launch_named("Star Catcher")
        ring.settle(drv, 40)
        assert ws.run.player is not rooms and wm.windows["desktop"].full()
        ws.pause.show()
        ring.settle(drv, 20)
        assert ws.pause.open and wm._pause_rides() and not wm.popover_owed()
        if by == "keys":
            for k in ("down",) * 4 + ("a",):
                drv.press(k)
                ring.settle(drv, 2)
        else:
            x, y, bw, bh = ws.pause._host.box("Quit")
            drv.touch(x + bw // 2, y + bh // 2)
            ring.frame(drv)
            drv.touch_up()
            ring.frame(drv)
        assert not ws.pause.open
        ws.pointer.touched = False
        ws.toast_until = 0
        ring.settle(drv, 90)
        assert ws.run.player is rooms and wm.top_kind() == "desktop" and not wm.popover_owed()
        ring.settle(drv, 10)
        assert ring.stacks == [], ring.stacks       # nobody touches it: no frame is drawn
        assert _goes(ws, drv, w0(ws) * 3 // 4, -w0(ws) // 2) > w0(ws) // 4


def test_a_slide_paints_its_rect_once_a_frame(app):
    """Either way, and on a page that landed a moment ago: the window under it copies nothing."""
    ws, drv = app
    if ws.wm.mode == "console":
        pytest.skip("a full-screen console's page is the glass's own")
    w, h = ws.wm.page_rect()[2:]
    cv, px = ws.wm.root_canvas, []
    real = cv.blit_strip_rect

    def count(layer, dx, dy, rx, ry, rw, rh):
        px.append(rw * rh)
        real(layer, dx, dy, rx, ry, rw, rh)
    _to_and_fro(ws, drv, 1)
    cv.blit_strip_rect = count
    try:
        for x0, dx in ((w * 3 // 4, -w // 2), (w // 4, w // 2)):
            _drag(ws, drv, x0, dx, n=4)             # the slide is on
            for k in range(1, 5):
                del px[:]
                drv.touch_drag(ws.wm.page_rect()[0] + x0 + dx + k, ws.wm.page_rect()[1] + h - 40)
                drv.frame(1 / 30)
                assert ws.screens.slide.phase == 3 and sum(px) == w * h
            _let(ws, drv, 16)
    finally:
        del cv.blit_strip_rect
    _whole(ws, drv)


def test_a_press_that_becomes_a_slide_is_not_in_its_picture(app):
    """The part the finger went down on shows its press until the page goes along: the page that
    slides is the one at rest."""
    ws, drv = app
    x, y, w, h = ws.wm.page_rect()
    home = _whole(ws, drv)
    row = lambda im, yy, a, b: im[3 * (yy * 1024 + a):3 * (yy * 1024 + b)]       # noqa: E731
    for py in range(y + 20, y + h - 60, 12):        # a link, by what a press marks
        drv.touch(x + w // 2, py)
        drv.frame(1 / 30)
        drv.frame(1 / 30)
        if _glass(drv) != home:
            break
        _let(ws, drv, 40)               # at rest again, its picture kept
    else:
        raise AssertionError("no part of the page marks a press")
    for k in range(1, 7):
        drv.touch_drag(x + w // 2 - 40 * k, py)
        drv.frame(1 / 30)
    off, got = ws.run.player.face.pan[1], _glass(drv)
    assert ws.screens.slide.phase == 3 and off > 40
    for yy in range(y, y + h, 3):
        assert row(got, yy, x, x + w - off) == row(home, yy, x + off, x + w), yy
    drv.touch_drag(x + w // 2, py)
    drv.frame(1 / 30)
    _let(ws, drv)
    assert _page(ws) == "Home" and _n(ws) == 0 and not apart(_whole(ws, drv), home, ws.sys_canvas.w)


@pytest.mark.parametrize("how", ["key", "button"])
def test_a_key_in_a_look_beside_is_heard(tmp_path, how):
    for ws, drv in _rooms(tmp_path, "lua"):
        sl = ws.screens.slide
        if how == "button":
            drv.press("down")
            _let(ws, drv)
        def go():
            if how == "key":
                drv.type_char(ord("c"))
            else:
                drv.press("a")
            drv.frame(1 / 30)
            drv.frame(1 / 30)
        go()
        _let(ws, drv)
        n = _n(ws)
        assert n == 1, "it counts with no look under way"
        gone = next(k for k in sl.kept if k != ws.run.player.face.page_key())
        sl.kept.pop(gone)[0].release()
        sl.quiet(ws.run.player)
        assert sl.phase == 4
        go()
        _let(ws, drv)
        assert _n(ws) == n + 1


def test_an_app_that_fails_as_its_page_lands_shows_that_it_stopped(tmp_path):
    """The slide it was in ends with it: the glass is the console's again, and a press is answered."""
    text = LUA.replace("S.away = true ui.push", 'S.away = true ui.after(1, "boom") ui.push').replace(
        'ui.page("home"', 'ui.hook("boom", function() error("no more") end)\nui.page("home"')
    assert text.count('"boom"') == 2
    for ws, drv in _rooms(tmp_path, "lua", text):
        x, y, w, h = ws.wm.page_rect()
        _drag(ws, drv, w * 3 // 4, -w // 2)
        half = _glass(drv)
        _let(ws, drv, 40)
        assert "no more" in ws.run.player.cart_error
        assert ws.screens.slide.phase == 0 and not ws.screens.slide.kept
        stopped = _glass(drv)
        assert stopped != half and ws.pause.open
        ws.wm.glass_void()
        ws.mark_dirty()
        drv.frame(1 / 30)
        assert not apart(_glass(drv), stopped, ws.sys_canvas.w)


# -- a page come to by a finger lands once ------------------------------------------------------

def _pressed(tmp_path, right, more=""):
    """Home's button at its foot pressed by a finger, back again, and pressed once more: the glass
    of each frame of that second landing, and how many frames it drew once the page's picture stood."""
    import ui_draw
    text = LUA.replace('ui.group("Home", function() ui.link("over") ui.link("count") ui.label("{n} taps") end)',
                       'ui.split({ dir = "col", sizes = { "1*", 60 } }, function()\n'
                       '    ui.group("Home", function() ui.label("{n} taps") end)\n'
                       '    ui.group("", function() ui.button("over") end)\n  end)')
    text = text.replace('ui.page("home"', 'ui.action("pick", "Pick", function(i) end, { takes = "arg" })\n' + more + 'ui.page("home"', 1)
    at = text.index('  ui.group("", { look = "card" }')
    text = text[:at] + right + text[text.index('\nend, { title = "Right"'):]
    was = ui_draw.input_kind()
    try:
        for ws, drv in _rooms(tmp_path, "lua", text):
            x, y, w, h = ws.wm.page_rect()
            ui_draw.input_kind("touch")
            ws.wm.glass_void()
            ws.run.player.face.owe()
            ws.mark_dirty()                     # the keys' hints and ring go
            for turn in range(2):
                _let(ws, drv)
                drv.touch(x + 56, y + h - 58)
                drv.frame(1 / 30)
                drv.frame(1 / 30)
                drv.touch_up()
                seen, drawn = [], []
                for _ in range(60):
                    n = ws.frame_state.frames_drawn
                    drv.frame(1 / 30)
                    if _page(ws) == "Right" and ws.screens.slide.phase == 0:
                        seen.append(_glass(drv)[3 * 1024 * y:])     # (the bar names the page a frame later)
                        drawn.append(ws.frame_state.frames_drawn - n)
                assert _page(ws) == "Right" and ws.run.player.cart_error is None
                if not turn:
                    _half(ws, drv, w * 7 // 10)
                    _let(ws, drv)
                    assert _page(ws) == "Home"
            yield ws, drv, seen, drawn
    finally:
        ui_draw.input_kind(was)


def test_a_page_in_the_middle_of_its_cells_lands_where_it_stays(tmp_path):
    """A cell lies by the height it drew before: a page come to again drew at its cells' tops, and
    a frame later in its place."""
    right = '''  ui.split({ dir = "row", sizes = { "1*", "1*" } }, function()
    ui.group("a", { align = "center" }, function() ui.label("One") ui.label("Two") end)
    ui.group("b", { align = "end" }, function() ui.label("{n} taps") end)
  end)'''
    for ws, drv, seen, drawn in _pressed(tmp_path, right):
        assert all(f == seen[-1] for f in seen)


def test_a_finger_s_page_draws_no_frame_for_a_focus_nobody_sees(tmp_path):
    right = '  ui.group("", { look = "card" }, function() ui.link("home") ui.link("count") ui.label("Right") end)'
    for ws, drv, seen, drawn in _pressed(tmp_path, right):
        assert sum(drawn[:4]) <= 2, drawn       # (one more comes as the finger's pointer runs out)


@pytest.mark.parametrize("rows", [0, 2, 4, 6])
def test_a_finger_s_page_is_not_scrolled_to_a_focus_nobody_sees(tmp_path, rows):
    """The focus the button at the foot had passes to the card nearest there, which the page's edge
    cuts: brought into view, it moved the page up as it landed."""
    right = '''  ui.scroll("all", function()
    for i = 1, %d do ui.label("Row " .. i) end
    ui.cards("shelf", { cur = "at", cols = 4 }, function() ui.card("open", { label = "{.name}", icon = "calc" }) end)
  end)''' % rows
    more = '''more = ui.state { shelf = ui.model { key = "id", id = "", name = "" }, at = ui.row_of("shelf") }
ui.action("open", "Open", function(row) end, { takes = "row" })
ui.hook("opened", function()
  local t = {}
  for i = 1, 40 do t[i] = { id = "c" .. i, name = "Card " .. i } end
  more.shelf:set(t)
end)
'''
    for ws, drv, seen, drawn in _pressed(tmp_path, right, more):
        assert all(f == seen[-1] for f in seen)


def test_a_finger_that_is_up_frames_nothing(tmp_path):
    """Its pointer lingers where it let go: a row of the page that landed there had a mouse's frame."""
    right = '''  ui.scroll("all", function()
    for i = 1, 40 do ui.button("pick", { arg = i }) end
  end)'''
    for ws, drv, seen, drawn in _pressed(tmp_path, right):
        assert all(f == seen[-1] for f in seen)


STILL = '''ui.app("Still", { icon = "calc" })
away = false
ui.action("over", "Over", function() if not away then away = true ui.push("right") end end, { keys = { "role:swipe_left" } })
ui.action("home", "Home again", function() if away then away = false ui.pop() end end, { keys = { "role:swipe_right" } })
ui.page("home", function() ui.link("over") end, { title = "Home", beside = { "", "right" } })
ui.page("right", function() for i = 1, 6 do ui.label("Right " .. i) end end, { title = "Right", beside = { "home", "" } })
'''


def test_a_page_set_aside_as_it_stood_is_drawn_once(tmp_path):
    """The page a peek laid out draws in the landing's first frame; the frame after it, whose focus lands,
    draws none of it again."""
    for ws, drv in _rooms(tmp_path, "lua", STILL):
        face = ws.run.player.face
        _to_and_fro(ws, drv, 1)
        _landing(ws, drv, 0)
        drew = []
        for _ in range(6):
            face._drew = False
            drv.frame(1 / 30)
            if face._drew:
                ch = list(face.change)
                drew.append((ch[2] - ch[0]) * (ch[3] - ch[1]) if ch[8] else -1)
        assert _page(ws) == "Right"
        assert len([n for n in drew if n < 0 or n > 4]) == 1, drew


def test_the_menus_dimming_is_not_minted_ahead_under_a_full_screen_app(app):
    """The idle frame's scrim snapshot (`WindowOverlays.prealloc`) is the desk's: under a full-screen
    app its room is the pages', and back on the desk the idle frame mints it."""
    ws, drv = app
    wm = ws.wm
    if not hasattr(wm, "_pop_wash") or wm.mode == "console":
        pytest.skip("a console with no desk mints none")
    ws.glass_canvas.RETAINED_FRAMES = 1
    wm._release_layer(wm._pop_wash[0])
    wm._pop_wash[0] = None
    assert wm._pop_rides() and not wm._pop_live()
    wm.prealloc()
    assert wm._pop_wash[0] is None
    assert wm.full_key()                # a window again
    wm.prealloc()
    assert wm._pop_wash[0] is not None
