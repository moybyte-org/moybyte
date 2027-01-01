"""A page on which only a picture moved draws the picture's place alone (`uit_frame`), whatever
the app is written in, and the glass holds the page drawn whole: a picture put again, one put
the first time, a drawing whose shapes moved, a picture shown in several places, under words,
as a control's icon; and a page with a popover or a dialog over it, or a pointer."""
import collections
import json
import os
import shutil
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE]

from test_app_page_rest import _is_whole  # noqa: E402


def _drawing(x):
    """A sky with one round cloud at x (thousandths) and a still hill."""
    def shape(kind, rgb, *at):
        return struct.pack("<BBBBBB", kind, 0, 0, 255, 1, len(at)) + struct.pack("<hBBB", 0, *rgb) \
            + struct.pack("<%dh" % len(at), *at)
    return (b"MSHP\x01" + bytes((90, 140, 200)) + shape(4, (90, 140, 200), 0, 0, 1000, 1000, 0)
            + shape(2, (250, 240, 220), x, 300, 90) + shape(3, (60, 120, 60), 500, 1000, 600, 250))


def _dots(n):
    from runtime import moy_carts
    b = moy_carts.encode_moyimg(16, 16, bytes((n * 7 + (i // 16 + i % 16) // 4 * 5) % 64 for i in range(256)))
    return b.encode() if isinstance(b, str) else b


# what a step does, one each sixth frame (`_step`): a key and the bytes put under it (or its drop), or a state and
# what it is.
# "late" is put the first time at the fourth.
STEPS = [("sky", _drawing(200)), ("dot", _dots(1)), ("sky", _drawing(230)), ("late", _dots(2)), ("dot", _dots(3)),
         ("sky", _drawing(260)), ("late", _dots(4)), ("sky", _drawing(900)),
         ("menu", True), ("sky", _drawing(300)), ("dot", _dots(5)), ("menu", False), ("sky", _drawing(330)),
         ("ask", True), ("sky", _drawing(360)), ("late", _dots(6)), ("ask", False), ("sky", _drawing(390)),
         ("dot", b"no picture"), ("sky", _drawing(420)), ("dot", _dots(7)), ("sky", _drawing(450)),
         ("dot", "drop"), ("sky", _drawing(480)), ("dot", _dots(8)), ("late", _dots(9))]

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
    ui.group("", { look = "open", image = "sky" }, function()
      ui.label("Words over the sky")
      ui.label("and a second line")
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
            with ui.group("", look="open", image="sky"):
                ui.label("Words over the sky")
                ui.label("and a second line")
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
    spots, looks, drew, at = [], set(), [0], set()

    def each(ws, drv, k):
        got, n = _spot(ws), ws.frame_state.frames_drawn
        if got:
            spots.append(got)
            at.add((k + 1) // 6 - 1)
        if (got or n == drew[0]) and not _owes(ws):
            looks.add(_is_whole(ws, drv))
        drew[0] = ws.frame_state.frames_drawn
    _run(tmp_path, front, each)
    assert len(spots) >= 15 and len(looks) > 12, (len(spots), len(looks), spots)
    if front != "compiled":     # a picture put under the popover, and under the dialog
        assert {9, 10, 14, 15} <= at, at
    # a cloud that moved: the place it left and the one it came to, no more of the sky
    assert any(b[2] - b[0] < 40 and b[3] - b[1] < 40 for b in spots), spots


SKY = [("sky", _drawing(200 + 20 * i)) for i in range(8)]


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


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("front", ["python", "lua", "compiled"])
def test_a_change_of_the_app_s_own_is_one_frame_whichever_buffer_is_shown(front, bufs, tmp_path):
    """The glass's buffers presented in turn, as a board's: a picture that moved is one frame of its
    window and none of the desk about it, and a buffer that was away for the steps between shows
    them all, with nothing beside the picture's place touched. (A Python app's change still asks for
    the desk's frame, and the compiled one here is stepped by a key, whose frames follow it.)"""
    held, spots, more, drew = [], [], [], [0]

    def each(ws, drv, k):
        root = ws.sys_canvas
        if k == 0:
            root.RETAINED_FRAMES = bufs
            ws.pointer.visible = False
        n = ws.frame_state.frames_drawn
        if n == drew[0]:
            return
        shot, got = bytes(root._buf), _spot(ws)
        if got and k > 11:
            x, y = ws.wm.windows["desktop"].content_rect()[:2]
            x0, y0, x1, y1 = got[0] + x, got[1] + y, got[2] + x, got[3] + y
            for r in range(root.h):
                a, b = shot[r * root.w * 2:(r + 1) * root.w * 2], held[-1][r * root.w * 2:(r + 1) * root.w * 2]
                if y0 <= r < y1:
                    assert a[:x0 * 2] + a[x1 * 2:] == b[:x0 * 2] + b[x1 * 2:], (k, r)
                else:
                    assert a == b, (k, r)
            spots.append(k)
        elif spots:
            more.append((k, tuple(ws.run.player.face.change)))
        drew[0] = n
        held[:] = (held or [shot] * bufs)[1 - bufs or None:] + [shot] if bufs > 1 else [shot]
        if bufs > 1:
            root._comp.last = shot
            root._buf[:] = held[0]
    _run(tmp_path, front, each, SKY)
    assert len(spots) >= 6 and (front != "lua" or not more), (spots, more)


def _living():
    """The sky and its hill, with a cloud that drifts, one that sways under the words, and four drops that fall."""
    def shape(kind, alpha, rgb, *at):
        return struct.pack("<BBBBBB", kind, 0, 0, alpha, 1, len(at)) + struct.pack("<hBBB", 0, *rgb) \
            + struct.pack("<%dh" % len(at), *at)

    def move(n, vx=0, vy=0, sx=0, sy=0, sway=0, every=0):
        return shape(9, 0, (0, 0, 0), n, 0, 0, vx, vy, sx, sy, sway, every, 0, 0, 0, 0, 0)
    f = _drawing(500) + move(1, vx=300) + shape(2, 255, (250, 240, 220), 700, 300, 60)
    f += move(1, sway=20, every=9) + shape(2, 200, (120, 130, 160), 60, 300, 90)
    for i in range(4):
        f += move(1, vy=4000, sy=1300) + shape(7, 150, (200, 210, 250), 400 + 90 * i, -300, 404 + 90 * i, -300,
                                                 398 + 90 * i, -100, 394 + 90 * i, -100)
    return f


def test_a_drawing_that_lives_moves_on_by_itself(tmp_path):
    """Thirty times a second and no more of the page than its moves' places, what lies under the words drawn
    under them: the glass is the page drawn whole. Under a finger it stands, and is not walked in between."""
    spots, stood, held = [], [], []

    def each(ws, drv, k):
        ws.run.player.lua.exec("NOW = %d; time = function() return NOW end" % (k * 33), "the clock")
        got = _spot(ws)
        if 30 < k < 90:
            spots.append(got)
        if k in (60, 75, 85):
            drv.frame(0)                # (what the last tick moved, no time after it)
            drv.frame(0)
            stood.append(_is_whole(ws, drv))
        if k >= 90:
            x, y, w, h = ws.wm.windows["desktop"].content_rect()
            (drv.touch_drag if k > 90 else drv.touch)(x + 200, y + 60)
        if k > 93:
            held.append(bytes(drv.rgb888()))
    _run(tmp_path, "lua", each, [("sky", _living())] + [("menu", False)] * 18)
    assert len([b for b in spots if b]) > 50 and len(set(stood)) == 3, (spots, len(set(stood)))
    assert len(set(held)) == 1, len(set(held))


def _posed(k, stands=(140, 160, 210)):
    """Its pose `k`: a shape on its way from the last, one that goes round, one that jumps and stands, one that
    never moves, a cloud that drifts under them all, and under that one that stands in the colour `stands`."""
    def shape(kind, rgb, *at):
        return struct.pack("<BBBBBB", kind, 0, 0, 255, 1, len(at)) + struct.pack("<hBBB", 0, *rgb) \
            + struct.pack("<%dh" % len(at), *at)
    at = lambda i: shape(2, (250, 200, 90), 200 + 60 * i, 600, 50)
    eye = shape(2, (20, 20, 90), 700 + 60 * (k // 2 % 2), 300, 20)
    return _drawing(500) + shape(2, stands, 230, 560, 90) + shape(9, (0, 0, 0), 1, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) \
        + shape(2, (250, 240, 220), 300, 300, 60) + shape(10, (0, 0, 0), 3, 150, 0, 0, 0, 0) \
        + at(k - 1) + at(k) + eye + eye + shape(2, (9, 90, 9), 900, 800, 30) * 2 \
        + shape(10, (0, 0, 0), 1, 150, 600, 700, 400, 300) + shape(2, (200, 40, 40), 680, 700, 25)


@pytest.mark.parametrize("stands", [False, True], ids=("same", "another"))
def test_a_drawing_that_eases_takes_its_next_pose_with_what_drifts(stands, tmp_path):
    """A pose that comes is painted in the places that differ, and the glass is the page drawn whole then and
    between, also where the poses go to and fro over a shape that stands and is another each time."""
    spots, stood, shown, colours = [], [], [], [(250 - 20 * k, 240, 20 * k) for k in range(12)]

    def each(ws, drv, k):
        ws.run.player.lua.exec("NOW = %d; time = function() return NOW end" % (k * 33), "the clock")
        got = _spot(ws)
        if got and k > 12:
            spots.append(got)
        if k > 12 and k % 5 != 3:
            drv.frame(0)
            drv.frame(0)
            stood.append(_is_whole(ws, drv))
            if stands:
                glass = bytes(drv.rgb888())
                there = collections.Counter(zip(glass[::3], glass[1::3], glass[2::3]))
                seen = [c for c in colours if sum(n for at, n in there.items()
                                                  if max(abs(a - b) for a, b in zip(at, c)) < 8) > 8]
                assert len(seen) == 1, seen
                shown.extend(seen)
    poses = [_posed(k % 2, colours[k]) if stands else _posed(k) for k in range(12)]
    _run(tmp_path, "lua", each, [("sky", pose) for pose in poses])
    assert len(spots) >= 12 and len(set(stood)) > 30, (len(spots), len(set(stood)))
    assert not stands or len(set(shown)) > 8, set(shown)


def _small(tmp_path, front, steps, bufs, turns):
    """The app on a full screen whose buffers are presented in turn, as an S3's: every frame painted, and
    how many pixels each of the last ones painted. `turns` False: each drawn whole."""
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    carts = str(tmp_path / ("turns" if turns else "whole") / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    title = _install(carts, tmp_path / ("turns" if turns else "whole"), front, steps)
    ws = host_app.build_workstation(carts, sys_size=(480, 320), font_scale=1, panel_diagonal_in=3.5)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, title)
    quiesce(ws)
    ws.pointer.visible = False
    assert ws.run.canvas is ws.sys_canvas
    root, face = ws.sys_canvas, ws.run.player.face
    root.RETAINED_FRAMES = bufs
    if not turns:
        face.takes_turns = lambda cv: False
    held, shots, painted, size = [bytes(root._buf)] * bufs, [], [], len(root._buf)
    for k in range(12 + 6 * len(steps)):
        if k % 6 == 5 and k < 6 * len(steps):
            _step(ws, drv, front)
        if front == "lua":
            ws.run.player.lua.exec("NOW = %d; time = function() return NOW end" % (k * 33), "the clock")
        n, counts = ws.frame_state.frames_drawn, turns and k >= 6 * len(steps) - 12
        if counts:                              # a colour no picture has, to see what is painted
            root._buf[:] = b"\x12\x34" * (size // 2)
        drv.frame(1 / 30)
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        if ws.frame_state.frames_drawn == n:
            root._buf[:] = held[0]
            continue
        if counts:
            now, was = memoryview(bytes(root._buf)).cast("H"), memoryview(held[0]).cast("H")
            bare = memoryview(b"\x12\x34").cast("H")[0]
            painted.append(sum(p != bare for p in now))
            root._buf[:] = memoryview(bytearray(b"".join(
                (q if p == bare else p).to_bytes(2, sys.byteorder) for p, q in zip(now, was))))
        shots.append(bytes(root._buf))
        held = (held + [shots[-1]])[1:]
        root._buf[:] = held[0]
    ws.spine.exit()
    return shots, painted, size // 2


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("front,lives", [("lua", False), ("lua", True), ("compiled", False)])
def test_a_full_screens_buffers_in_turn_each_take_what_they_lack(front, lives, bufs, tmp_path):
    """On a full screen the page is drawn straight into the buffers the glass shows in turn. A picture that
    moved draws its place and what this buffer missed; every frame is the page drawn whole."""
    steps = [("sky", _living())] + [("menu", False)] * 7 if lives else SKY
    got, painted, all_ = _small(tmp_path, front, steps, bufs, True)
    want = _small(tmp_path, front, steps, bufs, False)[0]
    assert len(got) == len(want) and len(set(got)) > 5, (len(got), len(want), len(set(got)))
    assert [i for i, (a, b) in enumerate(zip(got, want)) if a != b] == []
    if front == "lua":                  # (the sky with its rain is a fifth of the glass)
        assert painted and max(painted) < all_ // (3 if lives else 5), (painted, all_)
    elif bufs < 3:                      # its step is a key: that frame draws the page, and so each buffer once
        assert min(painted) < all_ // 5, (painted, all_)
