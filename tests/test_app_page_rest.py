"""One rule says when an app's page stands (`uit_still`, `uit_due`), whatever the app is written
in: at rest it draws nothing, a finger held where it moves nothing leaves the page as it is, and
a change is drawn. What the glass holds is each time the page drawn whole."""
import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE]

PY = '''s = ui.state(n=0)
ui.app("Keys", icon="calc")


def go():
    s.n += 1


ui.action("go", "Go", go)


def build():
    with ui.page("Keys"):
        ui.label("{n}")
        ui.button("go")
'''
LUA = '''ui.app("Keys", { icon = "calc" })
local s = ui.state { n = 0 }
ui.action("go", "Go", function() s.n = s.n + 1 end)
ui.page("keys", function()
  ui.label("{n}")
  ui.button("go")
end, { title = "Keys" })
'''


def _install(carts, tmp, front):
    if front == "compiled":
        from runtime import moy_wasm
        from tools import wasm_cart
        if not moy_wasm.available():
            pytest.skip("no host wasm binding")
        src = str(tmp / "keys_wasm.moy")
        shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "uitree_arg_wasm.moy"), src)
        wasm_cart.build(src, os.path.join(carts, "keys_wasm.moy"))
        return "Keypad"
    folder = os.path.join(carts, "local.keys.moy")
    os.makedirs(folder)
    main, text = ("main.py", PY) if front == "python" else ("main.lua", LUA)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.keys", "title": "Keys", "runtime": front,
                   "main": main, "extensions": ["moybyte.uitree"],
                   "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, main), "w") as f:
        f.write(text)
    return "Keys"


@pytest.fixture(params=["python", "lua", "compiled"])
def app(request, tmp_path):
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    title = _install(carts, tmp_path, request.param)
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, title)
    quiesce(ws)
    for _ in range(40):
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    yield ws, drv
    ws.spine.exit()


def _painted(ws, drv, n):
    f = ws.frame_state.frames_drawn
    for _ in range(n):
        drv.frame(1 / 30)
    return ws.frame_state.frames_drawn - f


def _is_whole(ws, drv):
    face = ws.run.player.face
    held = bytes(drv.rgb888())
    face.holds = lambda cv: False
    face.owe()
    ws.mark_dirty()
    drv.frame(0)
    del face.holds
    assert held == bytes(drv.rgb888())
    return held


def test_a_page_at_rest_draws_nothing_and_a_change_is_drawn(app):
    ws, drv = app
    assert _painted(ws, drv, 60) == 0
    was = _is_whole(ws, drv)
    drv.press("down")
    drv.press("a")
    assert _painted(ws, drv, 30) >= 1
    assert _is_whole(ws, drv) != was
    _painted(ws, drv, 10)
    assert _painted(ws, drv, 60) == 0


def test_a_finger_that_moves_nothing_leaves_the_page(app):
    ws, drv = app
    face = ws.run.player.face
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    stood = 0
    for k in range(16):                 # over the bare foot of the page, which does not scroll
        (drv.touch_drag if k else drv.touch)(x + w // 2 - 6 * k, y + h - 20 - 6 * k)
        drv.frame(1 / 30)
        stood += list(face.change) == [0, 0, 0, 0, 0, 0, 32767, 32767, 1]
        if k in (3, 12):
            _is_whole(ws, drv)
    assert stood >= 8, stood
    drv.touch_up()
    ws.pointer.touched = False          # gone at the lift, not a second and a half of the wall's clock on
    _painted(ws, drv, 10)
    _is_whole(ws, drv)


def test_another_theme_is_drawn(app):
    ws, drv = app
    was = _is_whole(ws, drv)
    ws.look.set_theme("blocks", persist=False)
    _painted(ws, drv, 10)
    assert _is_whole(ws, drv) != was
