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



# A list that scrolls under a heading that does not.
PY_LONG = '''s = ui.state(rows=ui.model(key="i", i="", n=0))
ui.app("Keys", icon="calc")


def go(row):
    pass


def opened():
    s.rows = [dict(i="Row %d" % k, n=k * 7) for k in range(60)]


ui.action("go", "Go", go, takes="row")
ui.hook("opened", opened)


def build():
    with ui.page("Keys"):
        with ui.split("col", sizes=(80, "1*")):
            with ui.group(""):
                ui.label("Above the list")
            with ui.group(""):
                with ui.rows("rows"):
                    ui.link("go", label="{.i}", value="{.n}")
'''
LUA_LONG = '''ui.app("Keys", { icon = "calc" })
local s = ui.state { rows = ui.model { key = "i", i = "", n = 0 } }
ui.action("go", "Go", function(row) end, { takes = "row" })
ui.hook("opened", function()
  local t = {}
  for k = 0, 59 do t[k + 1] = { i = "Row " .. k, n = k * 7 } end
  s.rows:set(t)
end)
ui.page("keys", function()
  ui.split({ dir = "col", sizes = { 80, "1*" } }, function()
    ui.group("", function() ui.label("Above the list") end)
    ui.group("", function()
      ui.rows("rows", function() ui.link("go", { label = "{.i}", value = "{.n}" }) end)
    end)
  end)
end, { title = "Keys" })
'''
C_LONG = '''#include "moybyte/uitree.h"
#define EXPORT(name) __attribute__((export_name(#name)))
static int32_t s_items;
static void go(int32_t row) {}
static void opened(int32_t row) {
    static char rows[60 * 8];
    int n = 0;
    for (int k = 0; k < 60; k++) {
        rows[n++] = (char)('0' + k / 10); rows[n++] = (char)('0' + k % 10); rows[n++] = 0;
        rows[n++] = 'r'; rows[n++] = 'o'; rows[n++] = 'w'; rows[n++] = 0;
    }
    uitree_set_model(s_items, 60, rows, n);
}
static void page(void) {
    ut_page("keys", "Keys") {
        ut_group("List") ut_rows("items", NULL) ut_link("go", "{.id} {.name}");
    }
}
EXPORT(_init) void _init(void) {
    s_items = ut_model("items", "id\\0name", 0, UT_TEXT, UT_TEXT);
    ut_hook("opened", opened);
    ut_action("go", "Go", go);
    ut_open(page);
}
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
'''


def _install(carts, tmp, front, long, card=False, text=None):
    if front == "compiled":
        from runtime import moy_wasm
        from tools import wasm_cart
        if not moy_wasm.available():
            pytest.skip("no host wasm binding")
        src = str(tmp / "keys_wasm.moy")
        shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "uitree_arg_wasm.moy"), src)
        if long:
            with open(os.path.join(src, "src", "main.c"), "w") as f:
                f.write(C_LONG)
        wasm_cart.build(src, os.path.join(carts, "keys_wasm.moy"))
        return "Keypad"
    folder = os.path.join(carts, "local.keys.moy")
    os.makedirs(folder)
    main, own = ("main.py", PY_LONG if long else PY) if front == "python" else (
        "main.lua", LUA_LONG if long else LUA)
    text = text or own
    if card:                                # the rows' group on a plate
        text = text.replace('ui.group(""):\n                with', 'ui.group("", look="card"):\n                with')
        text = text.replace('ui.group("", function()\n      ui.rows', 'ui.group("", { look = "card" }, function()\n      ui.rows')
        assert "card" in text
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.keys", "title": "Keys", "runtime": front,
                   "main": main, "extensions": ["moybyte.uitree"],
                   "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, main), "w") as f:
        f.write(text)
    return "Keys"


@pytest.fixture(params=["python", "lua", "compiled"])
def app(request, tmp_path):
    yield from _open(tmp_path, request.param, False)


@pytest.fixture(params=["python", "lua", "compiled"])
def scroller(request, tmp_path):
    yield from _open(tmp_path, request.param, True)


def _open(tmp_path, front, long, card=False, text=None):
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    title = _install(carts, tmp_path, front, long, card, text)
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


def test_a_scroll_draws_its_region_alone(scroller, request):
    """What lies round the rows a finger moves is not drawn again, and the glass holds the page
    drawn whole."""
    import ui_draw
    ws, drv = scroller
    pl = ws.run.player
    cv = pl.run.canvas
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    at = (x + w // 2, y + h * 3 // 4)
    moved, seen = 0, set()
    stained = request.node.callspec.params["scroller"] != "compiled"    # a heading over the rows, out of their region
    for k in range(24):
        drv.touch(*at) if not k else drv.touch_drag(at[0], at[1] - 8 * k)
        if stained and k > 4 and k % 6 == 1:
            was = cv._buf[2 * (cv.w * 4 + 9)]
            cv._buf[2 * (cv.w * 4 + 9)] = was ^ 0x55         # a drawn page would take it off
        drv.frame(1 / 30)
        moved += pl.face.change[8] and ui_draw.painted() == pl.face.change_f and pl.face.change[3] > 0
        if stained and k > 4 and k % 6 == 1:
            assert cv._buf[2 * (cv.w * 4 + 9)] == was ^ 0x55, k
            cv._buf[2 * (cv.w * 4 + 9)] = was
        if k % 6 == 5:
            seen.add(_is_whole(ws, drv))
    assert moved > 10 and len(seen) == 4, (moved, len(seen))
    drv.touch_up()
    ws.pointer.touched = False
    for k in range(40):                             # the fling, and what it comes to
        drv.frame(1 / 30)
        if k % 8 == 7:
            _is_whole(ws, drv)


def test_a_page_with_nothing_to_focus_rests_too(tmp_path):
    opened = _open(tmp_path, "lua", False, text='''ui.app("Keys", { icon = "calc" })
ui.page("words", function() ui.label("Nothing to press here") end, { title = "Words" })
''')
    ws, drv = next(opened)
    assert _painted(ws, drv, 60) == 0
    for _ in opened:
        pass


@pytest.mark.parametrize("front", ["python", "lua"])
def test_a_card_whose_rows_scroll_keeps_its_plate(front, tmp_path):
    """Rows on a card's plate move over the plate, which stays where it is."""
    opened = _open(tmp_path, front, True, card=True)
    ws, drv = next(opened)
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    at = (x + w // 2, y + h * 3 // 4)
    seen = set()
    for k in range(18):
        drv.touch(*at) if not k else drv.touch_drag(at[0], at[1] - 8 * k)
        drv.frame(1 / 30)
        if k % 6 == 5:
            seen.add(_is_whole(ws, drv))
    assert len(seen) == 3
    for _ in opened:
        pass


def test_rows_of_split_cells_move_with_their_scroll_whatever_the_app_keeps(tmp_path):
    """A list whose rows are splits, a heading and plain words after its last button: a scroll moves
    their pixels and draws what comes into view alone, in an app of more states than the page shows."""
    import ui_draw
    opened = _open(tmp_path, "lua", True, text='''ui.app("Keys", { icon = "calc" })
local keep = { n = 0 }
for i = 1, 200 do keep["other" .. i] = i end
local s = ui.state(keep)
ui.action("go", "Go", function(i) s.n = tonumber(i) end, { takes = "arg" })
ui.page("keys", function()
  ui.split({ dir = "col", sizes = { 60, "1*" } }, function()
    ui.group("", function() ui.label("Above the list {n}") end)
    ui.scroll("list", function()
      ui.group("Lamps", { look = "card" }, function()
        for i = 1, 14 do
          ui.split({ dir = "row", sizes = { "1*", 90 }, gap = 4, pad = 2 }, function()
            ui.group("", function() ui.label("Lamp " .. i) end)
            ui.group("", function() ui.button("go", { arg = tostring(i), label = "Move " .. i }) end)
          end)
        end
      end)
      ui.group("Words", { look = "card" }, function()
        for i = 1, 16 do ui.info("Word " .. i, { value = tostring(i * 7) }) end
      end)
    end)
  end)
end, { title = "Keys" })
''')
    ws, drv = next(opened)
    pl = ws.run.player
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    at = (x + w // 3, y + h * 3 // 4)
    moved, seen = 0, set()
    for pull in (-1, -1, -1, 1, 1):
        for k in range(18):
            drv.touch(*at) if not k else drv.touch_drag(at[0], at[1] + pull * 12 * k)
            drv.frame(1 / 30)
            moved += pl.face.change[8] and ui_draw.painted() == pl.face.change_f and pl.face.change[3] > 0
            seen.add(_is_whole(ws, drv))
        drv.touch_up()
        ws.pointer.touched = False
        _painted(ws, drv, 40)
    assert moved > 60 and len(seen) > 60, (moved, len(seen))
    for _ in opened:
        pass
