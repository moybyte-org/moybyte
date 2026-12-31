"""One rule says when an app's page stands (`uit_still`, `uit_due`), whatever the app is written
in: at rest it draws nothing, a finger held where it moves nothing leaves the page as it is, and
a change is drawn. What the glass holds is each time the page drawn whole."""
import hashlib
import json
import os
import shutil
import sys

import pytest
from pictures import apart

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
    assert not apart(held, bytes(drv.rgb888()), ws.sys_canvas.w)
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


# Cards side by side: a counter each, one whose words widen its neighbour out, one that hides a
# row of its own, a slider, a popover, and a heading that reads one of them.
PY_CARDS = '''s = ui.state(a=0, b=0, wide='Short', more=False, lamp=40, head=0, pop=False)
ui.app("Keys", icon="calc")


def bump(n):
    def go(): setattr(s, n, getattr(s, n) + 1)
    return go


def turn(n):
    def go(): setattr(s, n, not getattr(s, n))
    return go


def widen(n):
    def go(): s.wide = "Short" if s.wide != "Short" else "A label far too long for its half of the page"
    return go


for n, w, fn in (("a", "A", bump), ("b", "B", bump), ("head", "Head", bump),
                 ("wide", "Wide", widen), ("more", "More", turn), ("pop", "Pop", turn)):
    ui.action("do_" + n, w, fn(n))


def build():
    with ui.page("Keys"):
        with ui.split("col", sizes=(40, "1*", "1*"), gap=8):
            with ui.group(""):
                ui.label("Heading {head}")
            with ui.split("row", sizes=("1*", "1*"), gap=8):
                with ui.group("", look="card"):
                    ui.label("Count {a}")
                    ui.button("do_a")
                with ui.group("", look="card"):
                    ui.label("Other {b}")
                    ui.button("do_b")
                    ui.button("do_head")
            with ui.split("row", sizes=("1*", "1*"), gap=8):
                with ui.group("", look="card"):
                    ui.link("do_wide", label="{wide}")
                    ui.slider("Lamp", "lamp", 0, 100)
                with ui.group("", look="card"):
                    ui.label("Lamp {lamp}")
                    ui.button("do_more")
                    ui.label("Another line", shown="more")
                    ui.button("do_pop")
        with ui.popover("p", shown="pop", anchor="do_pop"):
            ui.label("A word over it all")
'''
LUA_CARDS = '''ui.app("Keys", { icon = "calc" })
local s = ui.state { a = 0, b = 0, wide = "Short", more = false, lamp = 40, head = 0, pop = false }
ui.action("do_a", "A", function() s.a = s.a + 1 end)
ui.action("do_b", "B", function() s.b = s.b + 1 end)
ui.action("do_wide", "Wide", function() s.wide = s.wide ~= "Short" and "Short" or "A label far too long for its half of the page" end)
ui.action("do_more", "More", function() s.more = not s.more end)
ui.action("do_head", "Head", function() s.head = s.head + 1 end)
ui.action("do_pop", "Pop", function() s.pop = true end)
ui.page("keys", function()
  ui.split({ dir = "col", sizes = { 40, "1*", "1*" }, gap = 8 }, function()
    ui.group("", function() ui.label("Heading {head}") end)
    ui.split({ dir = "row", sizes = { "1*", "1*" }, gap = 8 }, function()
      ui.group("", { look = "card" }, function() ui.label("Count {a}") ui.button("do_a") end)
      ui.group("", { look = "card" }, function()
        ui.label("Other {b}") ui.button("do_b") ui.button("do_head")
      end)
    end)
    ui.split({ dir = "row", sizes = { "1*", "1*" }, gap = 8 }, function()
      ui.group("", { look = "card" }, function()
        ui.link("do_wide", { label = "{wide}" })
        ui.slider("lamp", { lo = 0, hi = 100 })
      end)
      ui.group("", { look = "card" }, function()
        ui.label("Lamp {lamp}") ui.button("do_more")
        ui.label("Another line", { shown = "more" })
        ui.button("do_pop")
      end)
    end)
  end)
  ui.popover("p", { shown = "pop", anchor = "do_pop" }, function() ui.label("A word over it all") end)
end, { title = "Keys" })
'''


CARD_KEYS = ("do_a", "do_b", "do_head", "do_wide", "lamp", "do_more", "do_pop")


@pytest.fixture(scope="module")
def card_stops(tmp_path_factory):
    """Where the cards' keys lie, by the toolkit's context of the Python page: the Lua one's lie there too."""
    import ui_draw
    opened = _open(tmp_path_factory.mktemp("cards"), "python", False, text=PY_CARDS)
    ws, drv = next(opened)
    ws.wm.toggle_max(ws.wm.windows["desktop"])
    _painted(ws, drv, 40)
    ctx = ws.run.player.ui[0]
    x, y, _, _ = ws.wm.windows["desktop"].content_rect()
    at = {k: ui_draw._C.api_hit_box(ctx, k) for k in CARD_KEYS}
    assert all(at.values()), at
    yield {k: (x + b[0] + b[2] // 2, y + b[1] + b[3] // 2) for k, b in at.items()}
    for _ in opened:
        pass


def _cards_played(tmp_path, front, stops, whole):
    """Each key tapped in turn: every frame's picture, and the part of the page it drew (1 all)."""
    opened = _open(tmp_path / ("whole" if whole else "parts"), front, False,
                   text=PY_CARDS if front == "python" else LUA_CARDS)
    ws, drv = next(opened)
    face = ws.run.player.face
    ws.wm.toggle_max(ws.wm.windows["desktop"])
    _painted(ws, drv, 40)
    page = ws.run.player.run.canvas.w * ws.run.player.run.canvas.h
    if whole:
        face.holds = lambda cv: False
    out = []
    for key in ("do_a", "do_a", "do_b", "do_b", "do_head", "do_wide", "do_wide", "lamp", "lamp",
                "do_pop", "do_a", "do_a", "do_more"):
        for k in range(9):
            if k == 0:
                drv.touch(*stops[key])
            elif k == 3:
                drv.touch_up()
            elif k == 4:
                ws.pointer.touched = False
            b, part = list(face.change), 0
            if _painted(ws, drv, 1):
                b = list(face.change)
                part = (b[2] - b[0]) * (b[3] - b[1]) / page if b[8] and b[6] == 32767 else 1
            out.append((key, k, hashlib.sha1(ws.sys_canvas._buf).digest(), part))
    for _ in opened:
        pass
    return out


@pytest.mark.parametrize("front", ["python", "lua"])
def test_a_key_draws_its_card_alone(front, tmp_path, card_stops):
    """A press, and what it changes, is drawn where it shows, and each frame is the page drawn
    whole: a cell that grows, one that shows a row more, a popover."""
    parts = _cards_played(tmp_path, front, card_stops, False)
    held = _cards_played(tmp_path, front, card_stops, True)
    drew = {}
    for (key, k, a, part), (_, _, b, _) in zip(parts, held):
        assert a == b, (key, k, part)
        drew.setdefault(key, []).append(part)
    assert len({a for _, _, a, _ in parts}) > 15
    count = drew["do_a"][9:18]          # the second tap: what it changed, in its card alone
    assert 0 < max(count[4:]) < 0.25, count


def test_a_finger_s_tap_leaves_the_card_tapped_before(tmp_path, card_stops):
    """Under touch no focus ring is drawn, so a tap in one card draws nothing of the card the focus
    stood in, past the frame that takes the finger's mark off it."""
    import ui_draw
    before = ui_draw.input_kind()
    opened = _open(tmp_path, "lua", False, text=LUA_CARDS)
    ws, drv = next(opened)
    try:
        ws.use_inputs([("local", "touch")])
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        _painted(ws, drv, 40)
        face, left = ws.run.player.face, []
        for key in ("do_a", "do_b"):
            left.clear()
            for k in range(8):
                if k == 0:
                    drv.touch(*card_stops[key])
                elif k == 3:
                    drv.touch_up()
                face.change[2] = 0
                if _painted(ws, drv, 1) and face.change[2] > 0:
                    left.append(face.change[0])
        assert len(left) > 2 and min(left[1:]) > card_stops["do_a"][0], left
    finally:
        for _ in opened:
            pass
        ui_draw.input_kind(before)


def test_a_change_is_all_the_desk_copies(tmp_path, card_stops):
    """The desk copies onto the glass what a page changed, the first quiet frame after a full paint
    too, and what a scroll moved."""
    opened = _open(tmp_path, "lua", False, text=LUA_CARDS)
    ws, drv = next(opened)
    ws.wm.toggle_max(ws.wm.windows["desktop"])
    _painted(ws, drv, 40)
    root, sent = ws.wm.root_canvas, []
    blit = root.blit_strip_rect
    root.blit_strip_rect = lambda cv, *a: (sent.append(a[4] * a[5]), blit(cv, *a))
    page = ws.run.player.run.canvas.w * ws.run.player.run.canvas.h
    ws.wm.chrome_quiet = False                      # what a full paint that moved something leaves
    drv.touch(*card_stops["do_a"])
    _painted(ws, drv, 1)
    sent.clear()
    _painted(ws, drv, 3)
    assert sent and max(sent) < page / 20, sent
    for _ in opened:
        pass


CLOSE_AND_OPEN = {"lua": """ui.app("Keys", { icon = "calc" })
local s = ui.state { n = 0, more = false }
ui.action("count", "Count", function() s.n = s.n + 1 end)
ui.action("gear", "Gear", function() ui.push("gear") end)
ui.action("clock", "Clock", function() ui.pop() ui.push("clock") end)
ui.action("wake", "Wake", function() ui.pop() end)
ui.action("far", "Far", function() ui.focus("late") end)
ui.action("late", "Late", function() s.more = false end, { when = "more", off = "hide" })
ui.page("keys", function()
  ui.button("count")
  ui.button("gear")
  ui.button("far")
  ui.button("late")
  ui.label("{n}")
end, { title = "Keys" })
ui.page("gear", function() ui.button("clock") end, { title = "Gear" })
ui.page("clock", function() ui.button("wake") end, { title = "Clock" })
""", "python": """s = ui.state(n=0, more=False)
ui.app("Keys", icon="calc")


def count():
    s.n += 1


def gear():
    ui.push(gear_page)


def clock():
    ui.pop()
    ui.push(clock_page)


def wake():
    ui.pop()


def far():
    ui.focus("late")


def late():
    s.more = False


ui.action("count", "Count", count)
ui.action("gear", "Gear", gear)
ui.action("clock", "Clock", clock)
ui.action("wake", "Wake", wake)
ui.action("far", "Far", far)
ui.action("late", "Late", late, when="more", off="hide")


def build():
    with ui.page("Keys"):
        ui.button("count")
        ui.button("gear")
        ui.button("far")
        ui.button("late")
        ui.label("{n}")


def gear_page():
    with ui.page("Gear"):
        ui.button("clock")


def clock_page():
    with ui.page("Clock"):
        ui.button("wake")
"""}


@pytest.fixture(params=["python", "lua"])
def closing(request, tmp_path):
    yield from _open(tmp_path, request.param, False, text=CLOSE_AND_OPEN[request.param])


def _press(ws, drv, *names):
    for name in names:
        drv.press(name)
        _painted(ws, drv, 4)


def test_a_page_closed_and_another_opened_in_one_step_comes_back_to_rest(closing):
    """The page under both has no such key as the one that opened the second: it comes back to the
    key that opened the first, and rests."""
    ws, drv = closing
    named = lambda: ws.bar_layer.page_named("tool")     # noqa: E731
    _press(ws, drv, "down", "a")
    assert named() == "Gear"
    _press(ws, drv, "a")
    assert named() == "Clock"
    _press(ws, drv, "a")
    assert named() == "Keys"
    _painted(ws, drv, 10)
    assert _painted(ws, drv, 60) == 0
    _press(ws, drv, "a")
    assert named() == "Gear"            # focus is on the key that opened it


def test_a_page_whose_app_asked_for_a_hidden_key_rests(closing):
    ws, drv = closing
    _press(ws, drv, "down", "down", "a")
    _painted(ws, drv, 10)
    assert ws.run.player.cart_error is None and _painted(ws, drv, 60) == 0


PICTURE = {"python": """s = ui.state(n=0, pic=ui.IMAGE)
ui.app("Keys", icon="calc")


def tap():
    s.n += 1


ui.action("tap", "Tap", tap)


def build():
    with ui.page("Keys"):
        ui.button("tap")
        ui.picture("pic", side=96, icon="music", on="tap"LOOK)
        ui.label("{n}")
""", "lua": """local s = ui.state { n = 0, pic = ui.IMAGE }
ui.app("Keys", { icon = "calc" })
ui.action("tap", "Tap", function() s.n = s.n + 1 end)
ui.page("keys", function()
  ui.button("tap")
  ui.picture("pic", { side = 96, icon = "music", on = "tap"LOOK })
  ui.label("{n}")
end, { title = "Keys" })
"""}


@pytest.mark.parametrize("look", ["", "tile"])
@pytest.mark.parametrize("front", ["python", "lua"])
def test_a_page_whose_picture_was_pressed_rests(front, look, tmp_path):
    """A picture that takes a press takes the focus, and a page whose focus rests on one owes no
    frame for it."""
    say = "" if not look else ', look="tile"' if front == "python" else ', look = "tile"'
    for ws, drv in _open(tmp_path, front, False, text=PICTURE[front].replace("LOOK", say)):
        _press(ws, drv, "down")
        _painted(ws, drv, 10)
        assert _painted(ws, drv, 60) == 0
        _press(ws, drv, "a")            # its press is its on=
        _painted(ws, drv, 10)
        assert _painted(ws, drv, 60) == 0


TICKS = """s = ui.state(n=0)
ui.app("Keys", icon="calc")


def tick():
    s.n += 1
    ui.after(20, "tick")


ui.hook("tick", tick)
ui.hook("opened", tick)


def build():
    with ui.page("Keys"):
        ui.label("{n}")
"""


def test_what_an_app_under_a_full_screen_window_owes_is_no_frame(tmp_path):
    """...and it is drawn as soon as the glass shows the app again."""
    from ws_helpers import quiesce
    for ws, drv in _open(tmp_path, "python", False, text=TICKS):
        assert _painted(ws, drv, 60) > 20
        ws.open_settings()
        quiesce(ws)
        _painted(ws, drv, 2)
        kind = ws.wm.top_kind()
        if not ws.wm.windows[kind].full():
            ws.wm.toggle_max(ws.wm.windows[kind])
        _painted(ws, drv, 30)
        assert kind != "desktop" and _painted(ws, drv, 60) <= 2
        ws.wm.toggle_max(ws.wm.windows[kind])
        assert _painted(ws, drv, 60) > 20
