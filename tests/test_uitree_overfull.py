"""A page that shows more parts that keep state than a page holds stops with N10, naming the
page and the count, in Python, Lua and a compiled app: past the room a divider takes a press
and moves nothing."""
import os
import sys

import pytest

import test_uitree_c_run_codes as RC
import test_uitree_lua as LUA

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAID = ("81 parts that keep state", "a page holds 64")       # 80 tables and the page's own scroll


def _python(tmp_path, first, then=0):
    """An app of a page of `first` tables, which pushes one of `then`: drawn, the push made."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    names = ["r%d" % i for i in range(first + then)]
    page = lambda ns: "".join('        ui.table("%s", cols=[("{.id}", "Id", "1*")])\n' % n for n in ns)
    src = ("import uitree as ui\n\ns = ui.state(%s)\n\n\ndef fill():\n%s\n\n"
           "def second():\n    with ui.page(\"Second\"):\n%s\n\n"
           "ui.hook(\"opened\", fill)\nui.action(\"go\", \"Go\", None, push=second)\n\n\n"
           "def build():\n    with ui.page(\"Many\"):\n        ui.link(\"go\")\n%s"
           % (", ".join('%s=ui.model(key="id", id="")' % n for n in names),
              "".join('    s.%s = [{"id": "a"}]\n' % n for n in names),
              page(names[first:]) or '        ui.label("x")\n', page(names[:first])))
    tmp_path.mkdir(exist_ok=True)
    mod = RC._module(tmp_path, "many", src)
    cls = uitree_app.app_layer("many_c", "Many", mod.build, engine=uitree_c.CEngine)
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, cls)
    P.frames(RC.C.CONFIGS[0], P.Surface(opened), ["f:3", "k:a", "f:4"])
    return len(seen["app"].engine.pages)


def test_a_python_page_says_so(tmp_path):
    import uitree as S
    with pytest.raises(S.UIError) as e:
        _python(tmp_path, 80)
    said = e.value.text()
    assert e.value.code == "N10" and all(w in said for w in SAID) and "app.py:" in said and "'build'" in said, said


def test_a_page_change_is_no_overflow(tmp_path):
    """The room the page before took is let go at the next frame: two pages that fit alone fit."""
    assert _python(tmp_path, 40, 40) == 2


def _lua(tmp_path, n, between=lambda: None):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    LUA._cart(carts, "Many", 'ui.app("Many", { icon = "calc" })\nlocal t = {}\n'
              'for i = 1, %d do t["r" .. i] = ui.model { key = "id", id = "" } end\n'
              'local s = ui.state(t)\n'
              'ui.hook("opened", function() for i = 1, %d do s["r" .. i]:set({ { id = "a" } }) end end)\n'
              'ui.page("many", function()\n'
              '  for i = 1, %d do ui.table("r" .. i, { row = 20 }, function()\n'
              '    ui.canvas("c", { draw = function() end }) end) end\n'
              'end)\n' % (n, n, n))
    ws, drv, frame, open_cart = LUA._console(carts)
    open_cart(ws, "Many")
    for _ in range(4):
        between()
        frame()
    return ws.run.player.cart_error


def test_a_lua_page_says_so(tmp_path):
    assert not _lua(tmp_path / "fits", 60)
    said = _lua(tmp_path / "over", 80)
    assert said and "error[N10] main.lua:" in said and all(w in said for w in SAID) and "many" in said, said


def test_a_page_whose_room_others_take_says_so(tmp_path):
    """Contexts of many parts drawn between two of the page's frames, one more than there are
    blocks: its parts would lose their state every frame."""
    import test_kept_block as K
    ctxs = [K.ui_draw.ui_context() for _ in range(K.BLOCKS)]

    def others(n):
        return lambda: [K._frame(c, K.MANY) for c in ctxs[:n]]
    assert not _lua(tmp_path / "fits", 40, others(K.BLOCKS - 1))
    said = _lua(tmp_path / "over", 40, others(K.BLOCKS))
    assert said and "error[N10] main.lua:" in said and "lose their state each frame" in said, said


ROBBED = """ui.app("Robbed", { icon = "calc" })
local t = { sky = ui.IMAGE, long = ui.model { key = "id", id = "" } }
for i = 1, 10 do t["r" .. i] = ui.model { key = "id", id = "" } end
local s = ui.state(t)
function sky(data) ui.pictures.put("sky", { data = data }) end
ui.hook("opened", function()
  local rows = {}
  for i = 1, 60 do rows[i] = { id = "row " .. i } end
  s.long:set(rows)
  for i = 1, 10 do s["r" .. i]:set({ { id = "a" } }) end
  s.sky = ui.image.own("sky")
end)
ui.page("robbed", function()
  ui.split({ dir = "row", sizes = { 120, 120, "1*" } }, function()
    ui.group("", { look = "open", image = "sky" }, function() ui.label("Sky") end)
    ui.split({ dir = "col", sizes = { 25, 25, 25, 25, 25, 25, 25, 25, 25, "1*" } }, function()
      for i = 1, 10 do ui.group("", function() ui.table("r" .. i, function() ui.col("{.id}") end) end) end
    end)
    ui.group("", function() ui.table("long", { cols = { "Id" } }, function() ui.col("{.id}") end) end)
  end)
end)
"""


def _robbed(tmp_path, turns, moving, robbed=True):
    """What the glass shows, frame by frame: the long list dragged down, the page left alone or its
    picture moved each frame, its block taken once by others, and a touch on the list."""
    import test_kept_block as K
    from runtime import host_app
    from test_picture_spot import _drawing
    from ws_helpers import open_cart, settle_badges
    carts = str(tmp_path / ("turns" if turns else "whole") / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    LUA._cart(carts, "Robbed", ROBBED)
    ws = host_app.build_workstation(carts, sys_size=(480, 320), font_scale=1, panel_diagonal_in=3.5)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, "Robbed")
    settle_badges(ws)
    ws.pointer.visible = False
    ws.sys_canvas.RETAINED_FRAMES = 1
    if not turns:
        ws.run.player.face.takes_turns = lambda cv: False
    ctxs = [K.ui_draw.ui_context() for _ in range(K.BLOCKS)]
    shots = []

    def frames(n):
        for _ in range(n):
            if moving:
                data = "".join("\\%03d" % b for b in _drawing(200 + 9 * len(shots)))
                ws.run.player.lua.exec('sky("%s")' % data, "the sky")
            ws.toast_until = 0
            ws.mark_dirty()
            drv.frame(0)
            assert ws.run.player.cart_error is None, ws.run.player.cart_error
            shots.append(bytes(ws.sys_canvas._buf))
    frames(4)
    top = shots[-1]
    drv.touch(420, 260)
    frames(1)
    for y in range(240, 60, -20):
        drv.touch_drag(420, y)
        frames(1)
    drv.touch_drag(420, 80)
    frames(8)                           # held still: it lands where it is, no fling
    drv.touch_up()
    frames(8)
    down = shots[-1]
    if robbed:
        for c in ctxs:
            K._frame(c, K.MANY)
    frames(4)
    rest = shots[-1]
    drv.touch(420, 200)
    frames(2)
    drv.touch_up()
    frames(4)
    ws.spine.exit()
    return shots, top, down, rest


@pytest.mark.parametrize("moving", (False, True))
def test_a_page_whose_room_was_taken_once_is_drawn_whole(tmp_path, moving):
    """A page left alone draws nothing, and one whose picture moves the picture's place: not the frame
    after another context took its block, for the list it scrolled is at its top again."""
    got, top, down, rest = _robbed(tmp_path, True, moving)
    want = _robbed(tmp_path, False, moving)[0]
    assert [i for i, (a, b) in enumerate(zip(got, want)) if a != b] == []
    assert len(got) == len(want)
    if not moving:
        assert down != top and rest != down
        kept = _robbed(tmp_path / "kept", True, moving, robbed=False)
        assert kept[3] == kept[2] != kept[1]


def test_a_compiled_page_says_so(tmp_path):
    import uitree_lua_shots as shots
    from runtime import host_app, moy_wasm
    from ws_helpers import open_cart, quiesce
    sys.path.insert(0, ROOT)
    from tools import wasm_cart
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    wasm_cart.build(os.path.join(ROOT, "tests", "fixtures", "uitree_many_wasm.moy"), os.path.join(carts, "many_wasm.moy"))
    ws = host_app.build_workstation(carts, **shots.SIZES["320"])
    drv = host_app.ConsoleDriver(ws)
    seq = moy_log.next()
    open_cart(ws, "Many")
    for _ in range(4):
        quiesce(ws)
        ws.mark_dirty()
        drv.frame(shots.DT)
    said = "\n".join(r[4] for r in moy_log.read(seq, 4000) if "N10" in r[4])
    assert "N10 uitree_frame(Many): " in said and all(w in said for w in SAID), said
