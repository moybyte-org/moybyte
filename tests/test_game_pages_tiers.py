"""A game's pages in Python and in Lua, one behaviour (docs/app_api_v1.md, A
game's pages): the same game in both languages draws the same page, its
timers count its ticks under a page as in play, `back=False` holds B, the
game's own `ui.pop()` closes every page, and a running page is drawn over
each frame."""

import hashlib
import json
import random
import shutil
from pathlib import Path

import pytest

import pixel_goldens
import test_game_pages as pages
from runtime import host_app
from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce

FIXTURES = pages.FIXTURES


@pytest.fixture(autouse=True)
def _keys():
    yield from pages._keys.__wrapped__()


def _open(tmp_path, folder, title):
    random.seed(7)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    shutil.copytree(folder, Path(ws.carts_root) / Path(folder).name)
    ws.carts.rescan()
    open_cart(ws, title)
    drv = make_drv(ws)
    quiesce(ws)
    pages._frames(drv, 4)
    assert ws.cart_error is None, ws.cart_error
    return ws, drv


def _pixels(ws):
    quiesce(ws)
    cv = ws.run.canvas
    return hashlib.sha256(b"".join(pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h))).hexdigest()[:16]


def test_the_lua_bag_draws_what_the_python_bag_draws_step_by_step(tmp_path):
    """Tiny Bag and its Lua twin on the same presses: the bag opened, an item
    lifted, carried past the bag's edge into the chest and dropped, one put
    back by B, the bag closed: the same frame after each."""
    a, da = _open(tmp_path / "py", FIXTURES / "inventory.moy", "Tiny Bag")
    b, db = _open(tmp_path / "lua", FIXTURES / "inventory_lua.moy", "Tiny Bag Lua")
    assert _pixels(a) == _pixels(b)
    seen = set()
    for i, k in enumerate(("a", "a", "right", "down", "down", "a", "a", "left", "b", "b", "right")):
        for d in (da, db):
            pages._press(d, k)
        assert b.cart_error is None, b.cart_error
        assert _pixels(a) == _pixels(b), (i, k)
        seen.add(_pixels(a))
        if i == 2:
            assert _pixels(b) == pages.GOLDEN["bag_lifted"]
    assert len(seen) >= 9, "the premise: the presses moved the page"


def test_a_lua_page_wears_the_cart_s_skin_with_no_vm_in_the_tick(tmp_path, monkeypatch):
    """A board ticks a Lua game with no VM in it, so nothing has said that a
    cart's code runs (`ui_draw.cart_text`): the page is the cart's all the same."""
    import moy_play
    import ui_draw
    frame, seen = moy_play.frame, []

    def bare(*a, **kw):
        was = ui_draw.cart_text(False)
        try:
            return frame(*a, **kw)
        finally:
            seen.append(ui_draw.cart_text(was))

    monkeypatch.setattr(moy_play, "frame", bare)
    b, db = _open(tmp_path / "lua", FIXTURES / "inventory_lua.moy", "Tiny Bag Lua")
    for k in ("a", "a", "right"):
        pages._press(db, k)
    assert seen and not any(seen), "the premise: each tick ran outside the boundary"
    assert _pixels(b) == pages.GOLDEN["bag_lifted"]


def test_a_finger_drags_an_item_in_lua(tmp_path, monkeypatch):
    """Tiny Bag's sword dragged two cells on: the frame Python draws after the
    same drag, though a pointer let go has no place, as on a board."""
    import moy_play
    frame, ups = moy_play.frame, []

    def bare(run, ticks, dt, render, x, y, touch, *a, **kw):
        if not touch & 2:
            ups.append((x, y))
            x = y = 0
        return frame(run, ticks, dt, render, x, y, touch, *a, **kw)

    monkeypatch.setattr(moy_play, "frame", bare)
    seen = []
    for name, title in (("inventory.moy", "Tiny Bag"), ("inventory_lua.moy", "Tiny Bag Lua")):
        ws, drv = _open(tmp_path / name, FIXTURES / name, title)
        pages._press(drv, "a")
        shots = [_top(ws)]
        x, y = 112, 82                              # the bag's first cell (the bag_lifted golden's)
        drv.touch(x + 12, y + 12)
        pages._frames(drv, 2)
        drv.touch_drag(x + 2 * 24 + 12, y + 12)
        pages._frames(drv, 2)
        drv.touch_up()
        pages._frames(drv, 2)
        assert ws.cart_error is None, ws.cart_error
        shots.append(_top(ws))
        assert shots[0] != shots[1]
        seen.append(shots)
    assert any(p != (0, 0) for p in ups), "the premise: a place was taken from the pointer let go"
    assert seen[0] == seen[1]


def _top(ws):
    """The bag's first row of cells, clear of the pointer below it."""
    quiesce(ws)
    return bytes(ws.run.canvas._buf[2 * 320 * 60:2 * 320 * 92])

PY = '''
s = ui.state(score=0, times=0)
ui.skin(ground=7, ink=1)
ticks = 0

def late():
    s.times += 1
    ui.push(over)

def again():
    ui.pop()

ui.action("late", "Late", late)
ui.action("again", "Again", again)

def hud():
    with ui.page("", world="run", rect=(0, 0, 320, 24)):
        ui.label("SCORE {score}")

def over():
    with ui.page("", back=False):
        with ui.popover("card", w=120):
            ui.label("LATE {times}")
            ui.button("again")

def _init():
    ui.push(hud)
    ui.after(500, "late")

def _update(dt):
    global ticks
    ticks += 1
    if ticks % 10 == 0:
        s.score += 1
    if btnp("b"):
        ui.pop()

def _draw():
    cls(2)
    rect(ticks % 300, 100, 8, 8, 8)
'''

LUA = '''
s = ui.state { score = 0, times = 0 }
ui.skin { ground = 7, ink = 1 }
local ticks = 0
ui.action("late", "Late", function() s.times = s.times + 1; ui.push("over") end)
ui.action("again", "Again", function() ui.pop() end)
ui.page("hud", function() ui.label("SCORE {score}") end, { world = "run", rect = { 0, 0, 320, 24 } })
ui.page("over", function()
  ui.popover("card", { w = 120 }, function()
    ui.label("LATE {times}")
    ui.button("again")
  end)
end, { back = false })
function _init()
  ui.push("hud")
  ui.after(500, "late")
end
function _update(dt)
  ticks = ticks + 1
  if ticks % 10 == 0 then s.score = s.score + 1 end
  if btnp("b") then ui.pop() end
end
function _draw()
  cls(2)
  rect(ticks % 300, 100, 8, 8, 8)
end
'''


def _score(tmp_path, runtime, kind="game", src=None):
    main = "main.py" if runtime == "python" else "main.lua"
    d = tmp_path / ("score_%s.moy" % runtime)
    d.mkdir(parents=True)
    (d / main).write_text(src or (PY if runtime == "python" else LUA))
    shutil.copy(FIXTURES / "inventory.moy" / "sprites.moygfx", d)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "version": 1, "title": "Score", "id": "moybyte.score_test", "fps": 30, "runtime": runtime,
        "main": main, "canvas": "320x240", "extensions": ["moybyte.uitree"],
        "moybyte": {"type": kind, "permissions": ["graphics", "input"]}}))
    return d


def test_a_running_page_a_timer_and_a_page_b_does_not_close_go_alike_in_both(tmp_path):
    """The score's page over the running game, repainted as it moves; half a
    second of ticks on, the timer's page over it, which holds the game and B;
    its button back to the score's page; and the game's own ui.pop() closing
    that one."""
    runs = [_open(tmp_path / r, _score(tmp_path / ("c" + r), r), "Score") for r in ("python", "lua")]
    shots = []

    def both(frames, press=None):
        for ws, drv in runs:
            if press:
                drv.press(press)
            pages._frames(drv, frames)
            assert ws.cart_error is None, ws.cart_error
        shots.append([_pixels(ws) for ws, _d in runs])
        assert shots[-1][0] == shots[-1][1], (len(shots), press)
        return shots[-1][0]

    both(8)
    held = both(12)                 # past 500 ms: LATE stands over the game
    assert both(30) == held, "the page holds the game"
    assert both(3, "b") == held, "back=False"
    assert both(4, "a") != held     # its button: the game goes on under the score
    playing = both(3)
    assert both(3, "b") != playing
    gt = runs[0][0].run.player.game_ui
    assert gt.eng._shut, "the game's ui.pop() closed every page"


def test_a_timer_that_only_writes_repaints_a_running_page_in_both(tmp_path):
    py = PY.replace("    ui.push(over)\n", "").replace("        s.score += 1", "        pass")
    lua = LUA.replace('; ui.push("over")', "").replace("then s.score = s.score + 1 end", "then end")
    py, lua = py.replace("SCORE {score}", "LATE {times}"), lua.replace("SCORE {score}", "LATE {times}")
    assert py.count("LATE {times}") == lua.count("LATE {times}") == 2, "the premise"
    runs = [_open(tmp_path / r, _score(tmp_path / ("c" + r), r, src=src), "Score")
            for r, src in (("python", py), ("lua", lua))]
    seen = []
    for frames in (4, 20):
        for _ws, drv in runs:
            pages._frames(drv, frames)
        for ws, _drv in runs:
            assert ws.cart_error is None, ws.cart_error
        quiesce(runs[0][0]), quiesce(runs[1][0])
        a, b = [bytes(ws.run.canvas._buf[:2 * 320 * 20]) for ws, _drv in runs]
        assert a == b
        seen.append(a)
    assert seen[0] != seen[1], "the timer's write is on the page"


@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_an_app_has_no_skin_and_no_item_grid(tmp_path, runtime):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    shutil.copytree(_score(tmp_path / "c", runtime, "app"), Path(ws.carts_root) / "score.moy")
    ws.carts.rescan()
    open_cart(ws, "Score")
    pages._frames(make_drv(ws), 2)
    assert "N09" in str(ws.cart_error)


WORLD_PY = '''
SEEN = ""
s = ui.state(opens=0)
ui.skin(ground=7, ink=1)

def bag():
    with ui.page(""):
        ui.label("BAG {opens}")

def said():
    global SEEN
    SEEN = "%d %d %d" % (stage.beats, stage.b, s.opens)

def _init():
    stage.beats = stage.b = 0
    world.again(stage, 0.1, "beat")

@on(stage, "timer", "beat")
def beat(self):
    stage.beats += 1
    said()

@on(stage, "press", "a")
def opens(self, player):
    s.opens += 1
    ui.push(bag)
    said()

@on(stage, "press", "b")
def b(self, player):
    stage.b += 1
    said()

def _draw():
    cls(stage.beats % 16)
'''

WORLD_LUA = '''
SEEN = ""
s = ui.state { opens = 0 }
ui.skin { ground = 7, ink = 1 }

ui.page("bag", function()
  ui.label("BAG {opens}")
end)

local function said() SEEN = stage.beats .. " " .. stage.b .. " " .. s.opens end

function _init()
  stage.beats, stage.b = 0, 0
  world.again(stage, 0.1, "beat")
end

on(stage, "timer", "beat", function(self)
  stage.beats = stage.beats + 1
  said()
end)

on(stage, "press", "a", function(self, player)
  s.opens = s.opens + 1
  ui.push("bag")
  said()
end)

on(stage, "press", "b", function(self, player)
  stage.b = stage.b + 1
  said()
end)

function _draw() cls(stage.beats % 16) end
'''


@pytest.mark.parametrize("tier", ["python", "lua"])
def test_a_world_s_handler_opens_a_page_which_holds_the_world(tmp_path, tier):
    """The page takes a button first (docs/moy_cart_api.md, The event world):
    a `press` handler opens it, the press that opened it is not the page's
    first, the world's timers and handlers stand still under it, and the B
    that closes it is no `press` of the world's; the next one is."""
    import moycore
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    lua = {"runtime": "lua", "main": "main.lua"} if tier == "lua" else {}
    host_app.moy_carts.create("Held", carts, src=WORLD_LUA if lua else WORLD_PY, type="game", format="moy-1",
                              fps=30, extensions=["moybyte.world", "moybyte.uitree"], **lua)
    ws = host_app.build_workstation(carts)
    no_unlock_banner(ws)
    open_cart(ws, "Held")
    drv = make_drv(ws)

    def seen():
        assert ws.cart_error is None, ws.cart_error
        v = moycore.get_global("SEEN") if lua else ws.run.player.ns["SEEN"]
        return [int(x) for x in v.split()]

    def top():                                  # clear of the host's pointer, which fades by the clock
        quiesce(ws)
        return bytes(ws.run.canvas._buf[:2 * 320 * 60])

    pages._frames(drv, 30)
    assert seen()[0] >= 5 and seen()[1:] == [0, 0]
    pages._press(drv, "a")
    beats, b, opens = seen()
    assert (b, opens) == (0, 1)
    page = top()
    pages._frames(drv, 30)
    assert seen() == [beats, 0, 1] and top() == page, "the world stands still under the page"
    pages._press(drv, "b")
    assert seen()[1:] == [0, 1], "the B that closes the page is the page's alone"
    assert top() != page
    pages._frames(drv, 10)
    assert seen()[0] > beats
    pages._press(drv, "b")
    assert seen()[1:] == [1, 1]
