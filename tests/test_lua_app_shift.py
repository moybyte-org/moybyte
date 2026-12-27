"""A Lua app's scroll in a window moves the last frame's pixels and draws the rest
(`AppFace.keeps`, moy_ui_run_keeps): what the glass holds is the page drawn whole."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

MAIN = '''ui.app("Long", { icon = "calc" })
local s = ui.state { rows = ui.model { key = "i", i = "", on = false }, sel = ui.row_of("rows") }
ui.action("pick", "Choose", function(row) s.rows:put({ i = row.i, on = not row.on }) end, { takes = "row" })
ui.hook("opened", function()
  local t = {}
  for n = 1, 60 do t[n] = { i = "Row " .. n, on = false } end
  s.rows:set(t)
end)
ui.page("long", function()
  ui.group("Things", { look = "card" }, function()
    ui.rows("rows", function() ui.link("pick", { label = "{.i}", value = "{.on?yes:no}" }) end)
  end)
end)
'''


def _finger(drv, at, was=[None]):
    if at is not None:
        (drv.touch_drag if was[0] else drv.touch)(*at)
    elif was[0]:
        drv.touch_up()
        drv.ws.pointer.touched = False      # gone at the lift, not a second and a half of the wall's clock on
    was[0] = at


def _where(a, b):
    from PIL import Image, ImageChops
    a, b = (Image.frombytes("RGB", (1280, 800), x) for x in (a, b))
    return ImageChops.difference(a, b).getbbox()


def _open(tmp, main):
    from ws_helpers import open_cart, quiesce
    from runtime import host_app
    carts = os.path.join(str(tmp), "carts")
    folder = os.path.join(carts, "local.long.moy")
    os.makedirs(folder)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.long", "title": "Long", "runtime": "lua",
                   "main": "main.lua", "extensions": ["moybyte.uitree"],
                   "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, "main.lua"), "w") as f:
        f.write(main)
    ws = host_app.build_workstation(carts, sys_size=(1280, 800), windowed=True, panel_diagonal_in=10.1,
                                    font_scale=1)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, "Long")
    quiesce(ws)
    return ws, drv


def _both(ws, drv):
    """What the glass holds, and the same moment drawn whole."""
    face = ws.run.player.face
    kept = bytes(drv.rgb888())
    face.holds = lambda cv: False
    face.owe()
    ws.mark_dirty()
    drv.frame(0)
    del face.holds
    return kept, bytes(drv.rgb888())


def test_a_scrolled_page_is_the_page_drawn_whole(tmp_path):
    import ui_draw
    ws, drv = _open(tmp_path, MAIN)
    for _ in range(20):
        drv.frame(1 / 30)
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    path = [(x + w // 2, y + h * 3 // 4 - 9 * k) for k in range(15)] + [None] * 30 \
        + [(x + w // 2, y + h // 4 + 7 * k) for k in range(15)] + [None] * 30
    moved, seen, box = 0, set(), ui_draw.array("i", [0] * 8)
    for i, at in enumerate(path):
        _finger(drv, at)
        n = ws.frame_state.frames_drawn
        drv.frame(1 / 30)
        if ws.frame_state.frames_drawn != n and ui_draw._C.api_run_changed(box):
            moved += 1
        if i % 5 == 4:                  # four frames each out of the one before, then the check
            kept, whole = _both(ws, drv)
            seen.add(whole)
            if kept != whole:           # a card's corner at the page's edge, a shade off
                off = [abs(p - q) for p, q in zip(kept, whole) if p != q]
                assert max(off) <= 24 and len(off) < 130, (i, _where(kept, whole), max(off), len(off))
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert moved > 15 and len(seen) > 5, (moved, len(seen))
    ws.spine.exit()
