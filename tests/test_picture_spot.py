"""A page on which only a picture moved draws the picture's place alone (`uit_frame`), whatever
the app is written in, and the glass holds the page drawn whole: a picture put again, one put
the first time, a picture shown in several places, as a control's icon; and a page with a popover or a dialog over it, or a pointer."""
import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE]

from test_app_page_rest import _is_whole  # noqa: E402


def _sky(x):
    """A sky with one round cloud at x (thousandths)."""
    from runtime import moy_carts
    b = moy_carts.encode_moyimg(48, 48, bytes(7 if (i % 48 - x * 48 // 1000) ** 2 + (i // 48 - 14) ** 2 < 36 else 12
                                              for i in range(48 * 48)))
    return b.encode() if isinstance(b, str) else b


def _dots(n):
    from runtime import moy_carts
    b = moy_carts.encode_moyimg(16, 16, bytes((n * 7 + (i // 16 + i % 16) // 4 * 5) % 64 for i in range(256)))
    return b.encode() if isinstance(b, str) else b


# what a step does, one each sixth frame (`_step`): a key and the bytes put under it (or its drop), or a state and
# what it is.
# "late" is put the first time at the fourth.
STEPS = [("sky", _sky(200)), ("dot", _dots(1)), ("sky", _sky(230)), ("late", _dots(2)), ("dot", _dots(3)),
         ("sky", _sky(260)), ("late", _dots(4)), ("sky", _sky(900)),
         ("menu", True), ("sky", _sky(300)), ("dot", _dots(5)), ("menu", False), ("sky", _sky(330)),
         ("ask", True), ("sky", _sky(360)), ("late", _dots(6)), ("ask", False), ("sky", _sky(390)),
         ("dot", b"no picture"), ("sky", _sky(420)), ("dot", _dots(7)), ("sky", _sky(450)),
         ("dot", "drop"), ("sky", _sky(480)), ("dot", _dots(8)), ("late", _dots(9))]

LUA = '''ui.app("Spot", { icon = "calc" })
local s = ui.state { sky = ui.IMAGE, dot = ui.IMAGE, late = ui.IMAGE, menu = false, ask = false,
                     art = ui.model { key = "id", id = "", pic = ui.IMAGE } }
local AT, STEPS = 0, { @STEPS@ }
GO = false                              -- the test's word for a step (`_step`)
ui.action("poll", "Poll", function()
  ui.after(0, "poll")
  if not GO then return end
  GO, AT = false, AT + 1
  local what, to = STEPS[AT][1], STEPS[AT][2]
  if to == "drop" then ui.pictures.drop(what)
  elseif type(to) == "string" then ui.pictures.put(what, { data = to }) else s[what] = to end
end)
ui.action("go", "Go", function() end)
ui.action("no", "No", function() end)
ui.action("open_it", "Open", function(row) end, { takes = "row" })
ui.hook("opened", function()
  s.sky, s.dot, s.late = ui.image.own("sky"), ui.image.own("dot"), ui.image.own("late")
  s.art:set({ { id = "a", pic = ui.image.own("dot") }, { id = "b", pic = ui.image.own("late") }, { id = "c" } })
  ui.after(0, "poll")
end)
ui.page("p", function()
  ui.split({ dir = "col", sizes = { 90, "1*" } }, function()
    ui.group("", function()
      ui.picture("sky", { side = 60 })
      ui.label("Words under it")
    end)
    ui.group("", function()
      ui.picture("dot", { side = 40 })
      ui.button("go", { icon = "own:dot", label = "Go" })
      ui.cards("art", { w = 60, h = 48 }, function()
        ui.card("open_it", { label = "{.id}", image = ".pic", icon = "star" })
      end)
    end)
  end)
  ui.popover("menu", { shown = "menu", anchor = "go" }, function() ui.label("Over the page") ui.label("two lines") end)
  ui.dialog("Sure?", { shown = "ask", buttons = { "no" } }, function() ui.label("Over it all") end)
end, { title = "Spot" })
'''

PY = '''s = ui.state(sky=ui.IMAGE, dot=ui.IMAGE, late=ui.IMAGE, menu=False, ask=False,
             art=ui.model("id", id="", pic=ui.IMAGE))
ui.app("Spot", icon="calc")
AT = [0]
STEPS = [@STEPS@]


def step():
    what, to = STEPS[AT[0]]
    AT[0] += 1
    if to == "drop":
        ui.pictures.drop(what)
    elif isinstance(to, bytes):
        ui.pictures.put(what, data=to)
    else:
        setattr(s, what, to)


def nothing():
    pass


def open_it(row):
    pass


def opened():
    s.sky, s.dot, s.late = ui.image.own("sky"), ui.image.own("dot"), ui.image.own("late")
    s.art.put(dict(id="a", pic=ui.image.own("dot")))
    s.art.put(dict(id="b", pic=ui.image.own("late")))
    s.art.put(dict(id="c", pic=None))


ui.action("step", "Step", step)
ui.action("go", "Go", nothing)
ui.action("no", "No", nothing)
ui.action("open_it", "Open", open_it, takes="row")
ui.hook("opened", opened)


def build():
    with ui.page("Spot"):
        with ui.split("col", sizes=(90, "1*")):
            with ui.group(""):
                ui.picture("sky", side=60)
                ui.label("Words under it")
            with ui.group(""):
                ui.picture("dot", side=40)
                ui.button("go", icon="own:dot", label="Go")
                with ui.cards("art", w=60, h=48):
                    ui.card("open_it", label="{.id}", image=".pic", icon="star")
        with ui.popover("menu", shown="menu", anchor="go"):
            ui.label("Over the page")
            ui.label("two lines")
        with ui.dialog("Sure?", shown="ask", buttons=("no",)):
            ui.label("Over it all")
'''


C = '''#include "moybyte/uitree.h"
#define EXPORT(name) __attribute__((export_name(#name)))
@BYTES@
static const struct { const char *what; const uint8_t *data; int32_t n; } STEPS[] = { @STEPS@ };
static int32_t s_art, s_sky, s_dot;
static int at;

static void nothing(int32_t row) {}
static void opened(int32_t row) {
    static const char rows[] = "a\\0own:dot\\0b\\0own:late\\0c\\0";
    uitree_set_model(s_art, 3, rows, sizeof rows);
    ut_set_text(s_sky, "own:sky");
    ut_set_text(s_dot, "own:dot");
}
static void step(int32_t row) {
    if (at < (int)(sizeof STEPS / sizeof *STEPS)) {
        ut_picture_put(STEPS[at].what, STEPS[at].data, (uint32_t)STEPS[at].n);
        at++;
    }
}
static void page(void) {
    ut_page("p", "Spot") {
        ut_node(UT_PICTURE, "sky");
        ut_prop_("image", "sky");
        ut_p_side("90");
        ut_label("Words under it");
        ut_node(UT_PICTURE, "dot");
        ut_prop_("image", "dot");
        ut_p_side("40");
        ut_button("go", NULL);
        ut_cards("art", NULL, 60, 48) {
            ut_card("open_it", "{.id}", NULL);
            ut_p_image(".pic");
        }
    }
}
EXPORT(_init) void _init(void) {
    s_art = ut_model("art", "id\\0pic", 0, UT_TEXT, UT_TEXT);
    s_sky = ut_text("sky", "");
    s_dot = ut_text("dot", "");
    ut_hook("opened", opened);
    ut_action("go", "Go", nothing);
    ut_action("open_it", "Open", nothing);
    ut_action_chars(ut_action("step", "Step", step), "x");
    ut_open(page);
}
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
'''


def _compiled(carts, tmp, steps):
    import shutil
    from runtime import moy_wasm
    from tools import wasm_cart
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    puts = [(k, v) for k, v in steps if isinstance(v, bytes)]
    text = C.replace("@BYTES@", "\n".join("static const uint8_t B%d[] = {%s};" % (i, ",".join(map(str, v)))
                                          for i, (_k, v) in enumerate(puts)))
    text = text.replace("@STEPS@", ", ".join('{"%s", B%d, sizeof B%d}' % (k, i, i) for i, (k, _v) in enumerate(puts)))
    src = str(tmp / "spot_wasm.moy")
    shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "uitree_arg_wasm.moy"), src)
    with open(os.path.join(src, "src", "main.c"), "w") as f:
        f.write(text)
    wasm_cart.build(src, os.path.join(carts, "spot_wasm.moy"))
    return "Keypad"


def _install(carts, tmp, front, steps):
    if front == "compiled":
        return _compiled(carts, tmp, steps)
    folder = os.path.join(carts, "local.spot.moy")
    os.makedirs(folder)
    if front == "lua":
        text = LUA.replace("@STEPS@", ", ".join(
            '{ "%s", %s }' % (k, '"%s"' % "".join("\\%03d" % b for b in v) if isinstance(v, bytes) else '"drop"' if v == "drop" else str(v).lower())
            for k, v in steps))
    else:
        text = PY.replace("@STEPS@", ", ".join(repr(st) for st in steps))
    main = "main.lua" if front == "lua" else "main.py"
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.spot", "title": "Spot", "runtime": front, "main": main,
                   "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, main), "w") as f:
        f.write(text)
    return "Spot"


def _step(ws, drv, front):
    """The app's next step, taken in the next frame."""
    pl = ws.run.player
    if front == "python":
        pl.tree.act("step")
    elif front == "lua":
        pl.lua.exec("GO = true", "a step")
    else:
        drv.type_char(ord("x"))            # a compiled app puts a picture in an action


def _run(tmp_path, front, each, steps=STEPS):
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    title = _install(carts, tmp_path, front, steps)
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, title)
    quiesce(ws)
    for k in range(12 + 6 * len(steps)):
        if k % 6 == 5 and k < 6 * len(steps):
            _step(ws, drv, front)
        drv.frame(1 / 30)
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        each(ws, drv, k)
    ws.spine.exit()


def _spot(ws):
    """The part of the app's canvas the frame just painted changed, None for all of it."""
    import ui_draw
    face, cv = ws.run.player.face, ws.run.canvas
    ch = face.change
    if not ch[8] or face.change_f != ui_draw.painted() or ch[6] < cv.w or (ch[2] - ch[0]) * (ch[3] - ch[1]) <= 0:
        return None
    return tuple(ch[:4])


def _owes(ws):
    """Whether the page has a frame to draw yet: a picture it waits for among it."""
    from runtime.run import player_face
    tree = ws.run.player.tree
    return tree.engine.idle_owed if tree is not None else player_face._run_due()


@pytest.mark.parametrize("front", ["python", "lua", "compiled"])
def test_a_pictures_place_alone_is_drawn_and_the_glass_holds_the_whole_page(front, tmp_path):
    spots, looks, drew = [], set(), [0]

    def each(ws, drv, k):
        got, n = _spot(ws), ws.frame_state.frames_drawn
        if got:
            spots.append(got)
        if (got or n == drew[0]) and not _owes(ws):
            looks.add(_is_whole(ws, drv))
        drew[0] = ws.frame_state.frames_drawn
    _run(tmp_path, front, each)
    assert len(spots) >= 15 and len(looks) > 12, (len(spots), len(looks), spots)


SKY = [("sky", _sky(200 + 20 * i)) for i in range(8)]


@pytest.mark.parametrize("front", ["python", "lua", "compiled"])
def test_nothing_beside_the_picture_is_drawn(front, tmp_path):
    """A pixel changed beside the sky stays as it is while the sky's frames draw."""
    seen = []

    def each(ws, drv, k):
        cv = ws.run.canvas
        px = memoryview(cv._buf).cast("B").cast("H")
        if _spot(ws):
            seen.append(px[2 * cv.w + 2] == 0x1234)
        px[2 * cv.w + 2] = 0x1234
    _run(tmp_path, front, each, SKY)
    assert seen.count(True) >= 6, seen


@pytest.mark.parametrize("front", ["python", "lua", "compiled"])
def test_a_pointer_over_the_picture_stays(front, tmp_path):
    spots = []

    def each(ws, drv, k):
        if k == 4:
            x, y, w, h = ws.wm.windows["desktop"].content_rect()
            ws.pointer.visible = True
            ws.pointer.place(x + 60, y + 50)
        if _spot(ws):
            spots.append(k)
            if not _owes(ws):
                _is_whole(ws, drv)
    _run(tmp_path, front, each, SKY)
    assert len(spots) >= 6, spots
