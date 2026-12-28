"""A still pane (`ui.pane(still = true)`): its body a picture of itself, so a
press anywhere on it takes hold of the pane; and panes in a split's cell beside
a page's own keys."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))
import look_shots  # noqa: E402
from ws_helpers import no_unlock_banner, open_cart, quiesce  # noqa: E402

APP = '''ui.app("Fig", { icon = "calc" })
HITS, KEYS = 0, 0
local s = ui.state { at = ui.opt(""), cut = ui.opt(0) }
ui.action("hit", "Hit", function() HITS = HITS + 1 end)
ui.action("own", "Own", function() KEYS = KEYS + 1 end)
function at() return s.at end
ui.page("p", function()
  ui.split({ dir = "col", sizes = { "1*", 40 }, gap = 8, pad = 8 }, function()
    ui.panes("row", "all", { focused = "at" }, function()
      for i, key in ipairs({ "a", "b" }) do
        ui.pane(key, { head = false, still = %s, min = { 60, 60 }, size = i == 1 and "cut" or nil,
                       start = i == 1 and 150 or nil, grow = i == 2 or nil }, function()
          ui.split({ dir = "row", sizes = { "1*" }, gap = 0, pad = 0 }, function()
            ui.group("", { size = "large", pad = 0 }, function() ui.grid({ cols = 1, rows = 1, gap = 1 }, function() ui.button("hit") end) end)
          end)
        end)
      end
    end)
    ui.group("", { size = "large", pad = 0 }, function() ui.grid({ cols = 1, rows = 1, gap = 1 }, function() ui.button("own") end) end)
  end)
end)
'''


def _page(tmp_path, still):
    from runtime import host_app
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "fig.moy"
    os.makedirs(d)
    (d / "main.lua").write_text(APP % str(still).lower())
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Fig", "runtime": "lua", "main": "main.lua", "sources": ["main.lua"],
        "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}))
    ws = no_unlock_banner(host_app.build_workstation(str(root), sys_size=(640, 480), font_scale=2))
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    ws.use_inputs([("local", "touch")])
    open_cart(ws, "Fig")
    for _ in range(10):
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws, drv


def _tap(ws, drv, x, y):
    drv.touch(x, y)
    for _ in range(2):
        drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(6):
        drv.frame(1 / 30)
    run = ws.run.player.lua
    assert run.exec("__R = ('%s %d %d'):format(at(), HITS, KEYS)", "ask") is None
    return run.get_global("__R")


def _shot(ws, drv):
    ws.mark_dirty()
    drv.frame(1 / 30)
    return look_shots._image(ws).convert("RGB").crop((0, 60, 640, 400)).tobytes()


def test_a_press_on_a_still_pane_takes_hold_of_it_and_presses_nothing(tmp_path):
    ws, drv = _page(tmp_path, True)
    before = _shot(ws, drv)
    assert _tap(ws, drv, 520, 200) == "b 0 0"
    held = _shot(ws, drv)
    assert _tap(ws, drv, 100, 200) == "a 0 0"
    assert held != before == _shot(ws, drv)          # the line round the one held moves with it
    assert _tap(ws, drv, 320, 440) == "a 0 1"       # the page's own key is one


def test_a_pane_not_still_has_its_keys(tmp_path):
    ws, drv = _page(tmp_path, False)
    assert _tap(ws, drv, 100, 200) == "a 1 0"
