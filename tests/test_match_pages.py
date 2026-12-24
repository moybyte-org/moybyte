"""A game's pages in a match (docs/netplay_v1.md, #461 phase 4): both
consoles hold one page, stepped in the tick from the two players' buttons.
Shared Bag is one game in Python and in Lua: the guest alone can open the
bag, either player then moves its items, and a timer armed at the start
(`ui.after`) lands a gift in it whether the page is open or not. The match
starts at 60 Hz and its consoles loop at 45, so it steps down to 30 with the
timer pending, over an air that loses packets."""

import json
import shutil
from pathlib import Path

import pytest

import test_espnow_link as link
from runtime import moy_play

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "game_ui"
GIFT_MS = 16000

PY = '''
s = ui.state(bag=ui.model(key="id", id="", tile=0, count=0), gifts=0)
ui.skin(panel=32, focus=35, item=38, button=41, ink=7, dim=6, focus_ink=10, key=14)
opened = 0
x = [40, 200]

def move(a, b):
    m, (_, i), (_, j) = s.bag, a, b
    p, q = m[i], m[j]
    t, c = p.tile, p.count
    m.update(p.id, tile=q.tile, count=q.count)
    m.update(q.id, tile=t, count=c)

def gift():
    s.gifts += 1
    s.bag.update("b7", tile=2, count=9)

ui.action("move", "Move", move, takes="cells")
ui.action("gift", "Gift", gift)

def bag():
    with ui.page("Bag"):
        with ui.popover("card", w=130):
            ui.label("GIFTS {gifts}")
            ui.items("bag", cols=4, rows=2, move="move")

def _init():
    s.bag = [{"id": "b%d" % i, "tile": (1, 2, -1, 5, -1, 3, 4, -1)[i], "count": i} for i in range(8)]
    ui.after(GIFT_MS, "gift")

def _update(dt):
    global opened
    if btnp("a", 1):
        opened += 1
        ui.push(bag)
        return
    for p in (0, 1):
        x[p] = (x[p] + btn("right", p) - btn("left", p)) % 320

def _draw():
    cls(3)
    rect(x[0], 100, 8, 8, 8)
    rect(x[1], 120, 8, 8, 12)
'''.replace("GIFT_MS", str(GIFT_MS))

LUA = '''
s = ui.state { bag = ui.model { key = "id", id = "", tile = 0, count = 0 }, gifts = 0 }
ui.skin { panel = 32, focus = 35, item = 38, button = 41, ink = 7, dim = 6, focus_ink = 10, key = 14 }
opened, x1, x2 = 0, 40, 200
ui.action("move", "Move", function(a, b)
  local m = s.bag
  local p, q = m:at(a[2]), m:at(b[2])
  local t, c = p.tile, p.count
  m:update(p.id, { tile = q.tile, count = q.count })
  m:update(q.id, { tile = t, count = c })
end, { takes = "cells" })
ui.action("gift", "Gift", function()
  s.gifts = s.gifts + 1
  s.bag:update("b7", { tile = 2, count = 9 })
end)
ui.page("bag", function()
  ui.popover("card", { w = 130 }, function()
    ui.label("GIFTS {gifts}")
    ui.items("bag", { cols = 4, rows = 2, move = "move" })
  end)
end, { title = "Bag" })
function _init()
  local t, rows = { 1, 2, -1, 5, -1, 3, 4, -1 }, {}
  for i = 1, 8 do rows[i] = { id = "b" .. i - 1, tile = t[i], count = i - 1 } end
  s.bag:set(rows)
  ui.after(GIFT_MS, "gift")
end
local function step(x, p)
  if btn("right", p) then x = x + 1 end
  if btn("left", p) then x = x - 1 end
  return x % 320
end
function _update(dt)
  if btnp("a", 1) then opened = opened + 1; ui.push("bag") return end
  x1, x2 = step(x1, 0), step(x2, 1)
end
function _draw()
  cls(3)
  rect(x1, 100, 8, 8, 8)
  rect(x2, 120, 8, 8, 12)
end
'''.replace("GIFT_MS", str(GIFT_MS))


def _install(runtime, other=None):
    main = "main.py" if runtime == "python" else "main.lua"

    def ready(wss):
        for i, ws in enumerate(wss):
            src = PY if runtime == "python" else LUA
            if i and other:
                assert src.count(other[0]) == 1
                src = src.replace(*other)
            d = Path(ws.carts_root) / "shared_bag.moy"
            d.mkdir()
            (d / main).write_text(src)
            shutil.copy(FIXTURES / "inventory.moy" / "sprites.moygfx", d)
            (d / "manifest.json").write_text(json.dumps({
                "format": "moy-1", "version": 1, "title": "Shared Bag", "id": "moybyte.shared_bag", "fps": "free",
                "runtime": runtime, "main": main, "canvas": "320x240", "extensions": ["moybyte.uitree"],
                "moybyte": {"type": "game", "permissions": ["graphics", "input", "multiplayer"]}}))
            ws.carts.rescan()
            ws.link.check_worlds(False)     # the pages' digest needs no diag
    return ready


def _play(tmp_path, monkeypatch, runtime, frames, tamper=None, other=None):
    return link._two_consoles(tmp_path, monkeypatch, "Shared Bag", 0.2, frames, tamper=tamper, step=22,
                              ready=_install(runtime, other))


@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_the_guest_opens_a_page_and_both_consoles_hold_it_across_a_step_down(tmp_path, monkeypatch, runtime):
    seen = {"open": 0}

    def watch(k, wss):
        if runtime == "python" and wss[0].run.player.game_ui.pausing():
            seen["open"] += 1

    _worlds, wss = _play(tmp_path, monkeypatch, runtime, 1500, watch)
    nps = [ws.run.player.netplay for ws in wss]
    f0 = nps[0].step_from
    assert f0 is not None and nps[1].step_from == f0, "the premise: the match stepped down"
    for np in nps:
        assert np.stall_ticks > 0, "the premise: packets were lost"
        assert np.tick_hz == 30 and np.ms(f0) < GIFT_MS < np.ms(np.frame), "the timer was pending across it"
        assert np.checks >= 15 and np.desync < 0, (np.checks, np.desync, np.desync_kind)
    if runtime == "python":
        a, b = (ws.run.player.game_ui for ws in wss)
        assert seen["open"] > 200 and wss[0].ns["opened"] > 3, "the premise: the guest opened it, over and over"
        assert a.decl.state._v["gifts"] == b.decl.state._v["gifts"] == 1


# one console's copy apart from the other's: the page's own cursor, what a
# state no page shows holds, and a timer pending
APART = {
    "python": [('ui.items("bag", cols=4, rows=2', 'ui.items("bag", cols=2, rows=4'), ("gifts=0)", "gifts=3)"),
               ("ui.after(16000,", "ui.after(16001,")],
    "lua": [("cols = 4, rows = 2", "cols = 2, rows = 4"), ("gifts = 0 }", "gifts = 3 }"),
            ("ui.after(16000,", "ui.after(16001,")],
}


@pytest.mark.parametrize("runtime", ["python", "lua"])
@pytest.mark.parametrize("what", [0, 1, 2], ids=["cursor", "state", "timer"])
def test_pages_that_part_are_said_out_of_sync(tmp_path, monkeypatch, runtime, what):
    _worlds, wss = _play(tmp_path, monkeypatch, runtime, 700, other=APART[runtime][what])
    for ws in wss:
        np = ws.run.player.netplay
        assert np.desync > 0 and np.desync_kind == 2, (np.desync, np.desync_kind)
