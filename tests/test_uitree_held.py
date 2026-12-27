"""An app that builds its pages again and again holds what it held: a build keeps nothing of the
one before it (runtime/run/uitree.lua, runtime/uitree/uitree.py)."""

import gc
import json
import os

import pytest

MAIN = {"lua": "main.lua", "python": "main.py"}
LUA = '''ui.app("Rooms", { icon = "calc" })
S = ui.state { n = 0 }
ui.action("on", "On", function() ui.push("two") end, { keys = { "t" } })
ui.action("under", "Under", function() ui.pop() end, { keys = { "c" } })
ui.action("go", "Go", function(k) S.n = k end, { takes = "arg" })
ui.page("one", function()
    ui.label("{n} taps")
    for i = 1, 8 do ui.button("go", { label = "Go " .. i, arg = i }) end
end, { title = "One" })
ui.page("two", function()
    for i = 1, 8 do ui.button("go", { label = "Go " .. i, arg = i }) end
end, { title = "Two" })
'''
PY = '''S = ui.state(n=0)
ui.app("Rooms", icon="calc")
ui.action("on", "On", lambda: ui.push(two), keys=("t",))
ui.action("under", "Under", lambda: ui.pop(), keys=("c",))
ui.action("go", "Go", lambda k: S.put(n=k), takes="arg")


def build():
    with ui.page("One"):
        ui.label("{n} taps")
        for i in range(8):
            ui.button("go", label="Go %d" % i, arg=i)


def two():
    with ui.page("Two"):
        for i in range(8):
            ui.button("go", label="Go %d" % i, arg=i)
'''


@pytest.mark.parametrize("front", ["lua", "python"])
def test_a_page_built_again_holds_nothing_more(tmp_path, front):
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
        f.write(LUA if front == "lua" else PY)
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    open_cart(ws, "Rooms")

    def rounds(n):
        for _ in range(n):
            for ch in "tc":
                drv.type_char(ord(ch))
                drv.frame(1 / 30)
                drv.frame(1 / 30)
        assert ws.run.player.cart_error is None

    def held():
        gc.collect()
        if front == "python":
            return len(gc.get_objects())
        import moycore
        return moycore._RUNS[max(moycore._RUNS)].held()

    rounds(150)                     # the layer's trace, a ring, is full
    was = held()
    rounds(100)
    assert held() - was < (400 if front == "python" else 2048)
