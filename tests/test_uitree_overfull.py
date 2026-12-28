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
