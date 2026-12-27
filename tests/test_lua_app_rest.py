"""A Lua app on the UI tree is drawn on change (`AppFace.rest`): its page at rest
draws nothing, on the desk or alone on the glass, while its timers and messages go on,
and what they write is drawn."""
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

MAIN = '''ui.app("Rest", { icon = "calc" })
local s = ui.state { beats = 0, shown = 0, rows = ui.model { key = "i", i = "", n = 0 } }
ui.action("beat", "Beat", function()
  s.beats = s.beats + 0
  s.rows:put({ i = "a", n = 1 })       -- what is written again as it was moves nothing
  BEATS = (BEATS or 0) + 1
  ui.after(50, "beat")
end)
ui.action("show", "Show", function() s.shown = s.shown + 1 end)
ui.hook("opened", function() s.rows:put({ i = "a", n = 1 }) ui.after(50, "beat") end)
ui.page("rest", function()
  ui.label("Shown {shown}")
  ui.rows("rows", function() ui.label("{.i} {.n}") end)
  ui.button("show")
  ui.button("go")
  ui.button("later")
end)
ui.action("later", "Later", function() ui.after(700, "show") end)
ui.action("go", "Go on", function() ui.push("next") end)
ui.page("next", function() ui.label("The next page") ui.button("show") end, { title = "Next" })
'''


@pytest.fixture(params=[False, True], ids=["desk", "glass"])
def app(request, tmp_path):
    from ws_helpers import open_cart, quiesce
    from runtime import host_app
    carts = str(tmp_path / "carts")
    folder = os.path.join(carts, "local.rest.moy")
    os.makedirs(folder)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.rest", "title": "Rest", "runtime": "lua",
                   "main": "main.lua", "extensions": ["moybyte.uitree"],
                   "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, "main.lua"), "w") as f:
        f.write(MAIN)
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    if request.param:
        ws.wm.enter_console()
    open_cart(ws, "Rest")
    quiesce(ws)
    for _ in range(30):
        drv.frame(1 / 30)
    yield ws, drv
    ws.spine.exit()


def _lua(ws):
    run = ws.run.player.lua
    assert run.exec("__R = tostring(BEATS or 0)", "ask") is None
    return int(run.get_global("__R"))


def _frames(ws, drv, n):
    """The app's draws and the frames painted over `n` of the console's."""
    pl = ws.run.player
    draw, drawn = pl.draw, [0]

    def counted():
        drawn[0] += 1
        return draw()
    pl.draw = counted
    f = ws.frame_state.frames_drawn
    for _ in range(n):
        drv.frame(1 / 30)
        time.sleep(0.004)
    pl.draw = draw
    return drawn[0], ws.frame_state.frames_drawn - f


def test_a_page_at_rest_draws_nothing_and_its_timer_runs(app):
    ws, drv = app
    was = _lua(ws)
    assert _frames(ws, drv, 90) == (0, 0)
    assert _lua(ws) > was + 2


@pytest.mark.parametrize("app", [False], ids=["desk"], indirect=True)
def test_a_timer_that_arms_itself_again_fills_no_log(app):
    """Its action and its next arming are in no line of the console's log past the first."""
    from runtime.host import moy_log
    ws, drv = app
    _frames(ws, drv, 30)                # past the first, which the app's opening armed
    was, seq = _lua(ws), moy_log.next()
    _frames(ws, drv, 60)
    assert _lua(ws) > was + 2
    assert [r[4] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]] == []
    drv.press("a")
    _frames(ws, drv, 6)
    assert any("show" in r[4] for r in moy_log.read(seq, 4000))


def test_what_a_timer_or_a_press_writes_is_drawn(app):
    ws, drv = app
    run = ws.run.player.lua
    assert run.exec("ui.post(\"show\")", "ask") is not None      # an action is not posted: the page's own press
    drv.press("a")
    drawn, painted = _frames(ws, drv, 30)
    assert 1 <= drawn <= 6 and painted >= 1


def _whole(ws, drv):
    """What the glass shows at rest, and what a frame drawn whole shows."""
    at_rest = bytes(drv.rgb888())
    ws.run.player.face.owe()
    ws.mark_dirty()
    drv.frame(0)
    return at_rest, bytes(drv.rgb888())


def test_the_bar_names_the_page_a_press_opened(app):
    ws, drv = app
    import ui_draw
    drv.press("down")
    _frames(ws, drv, 6)
    drv.press("a")
    _frames(ws, drv, 30)
    assert ui_draw.page_title(ui_draw.RUN_UI) == "Next"
    at_rest, whole = _whole(ws, drv)
    assert at_rest == whole


def test_a_finger_gone_takes_its_mark_along(app):
    ws, drv = app
    win = getattr(ws.wm, "windows", {}).get("desktop")
    x, y = win.content_rect()[:2] if win is not None else (0, 40)
    drv.touch(x + 40, y + 20)
    drv.frame(1 / 30)
    drv.touch_drag(x + 90, y + 60)
    drv.frame(1 / 30)
    drv.touch_up()
    t = time.time()
    while ws.pointer.live() and time.time() - t < 20:       # moy_input's POINTER_LINGER_MS
        drv.frame(1 / 30)
        time.sleep(0.01)
    _frames(ws, drv, 8)
    at_rest, whole = _whole(ws, drv)
    assert at_rest == whole


@pytest.mark.parametrize("app", [False], ids=["desk"], indirect=True)
def test_what_a_timer_writes_is_no_frame_of_the_desk(app):
    """The app draws what its timer wrote, and the desk about its window owes no frame for it: on
    a glass of three buffers neither owes the other two a copy."""
    ws, drv = app
    ws.sys_canvas.RETAINED_FRAMES = 3
    for _ in range(2):
        drv.press("down")
        _frames(ws, drv, 6)
    drv.press("a")
    _frames(ws, drv, 6)                 # the press's own frames
    seen = []
    for _ in range(60):
        got = _frames(ws, drv, 1)
        time.sleep(0.02)
        if got[1]:
            seen.append((got, ws.wm._full_debt))
    # one frame shows it, and one lays the page out by what that one measured
    assert seen == [((1, 1), 0)] * 2
