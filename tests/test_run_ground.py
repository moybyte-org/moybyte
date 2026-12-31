"""THE RUN'S GROUND (native/moy_glass/moy_present.h), executed: what a game's
last frame left is under its next one on every board's buffers, whatever the
console draws over it, and a frame that paints over everything copies nothing.

The banded engine is the boards' C (moy_present_banded.c), its transport the
host's fake one over this test's own buffers (moy_glass_host.c): a copy on its
way leaves its destination unreadable until it is waited for, and the picture
a frame puts on the glass is taken as the panel would read it, at the flush.
"""

import ctypes
import json

import pytest

from runtime import glass_binding, moy_wasm, ui_draw
from runtime.editors import blocks as B
from tools import wat
from ws_helpers import no_unlock_banner, select_on_home

W, H = 320, 240


class Banded:
    """moy_glass.BandedCompositor's surface over the host's banded engine."""

    keeps_ground = True
    last = None

    def __init__(self, w, h, gfx, nfbs):
        self.lib = lib = glass_binding._lib()
        for name, args, res in (
                ("moy_glass_host_banded_init", [ctypes.c_int] * 3, None),
                ("moy_glass_host_banded_fbs", [ctypes.c_void_p] + [ctypes.c_int] * 3, None),
                ("moy_glass_host_banded_run", [ctypes.c_int] * 3, ctypes.c_int),
                ("moy_glass_host_banded_ahead", [], ctypes.c_int),
                ("moy_glass_host_banded_present", [], ctypes.c_int),
                ("moy_glass_host_banded_back", [], ctypes.c_int),
                ("moy_glass_host_banded_last", [], ctypes.c_int),
                ("moy_glass_host_banded_spare", [], ctypes.c_int),
                ("moy_glass_host_banded_bare", [], ctypes.c_int),
                ("moy_glass_host_banded_keys", [], ctypes.c_int),
                ("moy_glass_host_banded_unkey", [], ctypes.c_int),
                ("moy_glass_host_banded_copies", [], ctypes.c_int),
                ("moy_glass_host_log", [], ctypes.c_char_p)):
            fn = getattr(lib, name)
            fn.argtypes, fn.restype = args, res
        self.wh, self._gfx = (w, h), gfx
        self.fbs = [bytearray(w * h * 2) for _ in range(nfbs)]
        self._pin = [(ctypes.c_char * len(b)).from_buffer(b) for b in self.fbs]
        at = (ctypes.c_void_p * nfbs)(*[ctypes.addressof(p) for p in self._pin])
        lib.moy_glass_host_banded_init(nfbs, 1, 1)
        lib.moy_glass_host_banded_fbs(at, nfbs, w, h)
        self.glass = []                 # each frame flushed, as the panel reads it

    def close(self):
        self.lib.moy_glass_host_banded_fbs(None, 0, 0, 0)

    def size(self):
        return self.wh

    def gfx(self):
        return self._gfx

    def back_buffer(self):
        return self.fbs[self.lib.moy_glass_host_banded_back()]

    framebuffer = back_buffer
    _buf = property(back_buffer)

    def flush(self):
        n = self.lib.moy_glass_host_banded_back()
        self.lib.moy_glass_host_banded_present()
        got = bytes(self.fbs[n])
        if self._foot is not None:
            px, y = self._foot
            got = got[:2 * W * y] + bytes(px)[:2 * W * (H - y)]
            self.feet += 1
        self._foot = None
        self.glass.append(got)

    _foot, feet = None, 0

    def _run_foot(self, px=None, y=0, changed=False):
        """moy_lcd.foot's: `play` gives it to a board that has THE FOOT."""
        self._foot = (px, y) if px is not None else None

    def _run(self, what, y=0, h=0):
        return self.fbs[self.lib.moy_glass_host_banded_run(what, y, h)]

    def run_frame(self, y, h):
        return self._run(0, y, h)

    @property
    def run_ahead(self):
        return bool(self.lib.moy_glass_host_banded_ahead())

    @property
    def run_bare(self):
        return bool(self.lib.moy_glass_host_banded_bare())

    def run_keys(self):
        return bool(self.lib.moy_glass_host_banded_keys())

    def run_unkey(self):
        return bool(self.lib.moy_glass_host_banded_unkey())

    def run_cover(self):
        return self._run(1)

    def run_over(self, sure):
        return self._run(3 if sure else 2)

    def run_shell(self):
        return self._run(4)

    def run_spare(self):
        return bool(self.lib.moy_glass_host_banded_spare())

    @property
    def copies(self):
        return self.lib.moy_glass_host_banded_copies()


# -- the carts -------------------------------------------------------------------

DOT = "    rect(n * 6, 100, 4, 4, 8)\n"
PY = {
    # the picture painted once, then added to
    "once": "n = 0\ndef _draw():\n    global n\n    if n == 0:\n        cls(1)\n    n += 1\n" + DOT,
    "init": "n = 0\ndef _init():\n    cls(1)\n    rect(9, 9, 30, 30, 5)\n"
            "def _draw():\n    global n\n    n += 1\n" + DOT,
    "never": "n = 0\ndef _draw():\n    global n\n    n += 1\n" + DOT,
    # some frames paint it all, some add to it
    "title": "n = 0\ndef _draw():\n    global n\n    if n < 5 or n == 9:\n        cls(n)\n    n += 1\n" + DOT,
    # paints it all until its copies are past, then only adds
    "stops": "n = 0\ndef _draw():\n    global n\n    if n < 16:\n        cls(1)\n    n += 1\n" + DOT,
    # draws first and covers afterwards
    "late": "n = 0\ndef _draw():\n    global n\n    rect(0, 0, 200, 90, n)\n    pix(n, 3, 7)\n"
            "    if n % 3:\n        cls(1)\n    n += 1\n" + DOT,
    "reads": "n = 0\ns = 0\ndef _draw():\n    global n, s\n    s += pix(n * 6 + 1, 101)\n"
             "    cls(n % 3 + 1)\n    n += 1\n" + DOT + "    print(str(s), 200, 200, 7)\n",
    # a rectangle over everything, and ones a clip or a camera keep from it
    "rect": "n = 0\ndef _draw():\n    global n\n    rect(0, 0, 320, 240, n % 4)\n    n += 1\n" + DOT,
    "clip": "n = 0\ndef _draw():\n    global n\n    clip(0, 0, 320, 120)\n"
            "    rect(0, 0, 320, 240, n % 4)\n    clip()\n    n += 1\n    rect(n * 6, 200, 4, 4, 8)\n",
    "camera": "n = 0\ndef _draw():\n    global n\n    camera(40, 0)\n"
              "    rect(0, 0, 320, 240, n % 4)\n    camera()\n    n += 1\n    rect(310, n * 6, 4, 4, 8)\n",
    "camcover": "n = 0\ndef _draw():\n    global n\n    camera(40, 9)\n"
                "    rect(40, 9, 320, 240, n % 4)\n    camera()\n    n += 1\n" + DOT,
    "fillp": "n = 0\ndef _draw():\n    global n\n    fillp(0x5a5a if n % 2 else 0)\n"
             "    rect(0, 0, 320, 240, n % 4)\n    fillp(0)\n    n += 1\n" + DOT,
    "map": "n = 0\nfor x in range(20):\n    for y in range(15):\n        mset(x, y, 1 + x % 3)\n"
           "for i in range(8):\n    sset(8 + i, i, 5)\n"
           "def _draw():\n    global n\n    if n == 6:\n        mset(10, 9, -1)\n    map(0, 0, 20, 15, 0, 0, -1, 2)\n    n += 1\n" + DOT,
    "mapfull": "n = 0\nfor x in range(20):\n    for y in range(15):\n        mset(x, y, 1 + x % 3)\n"
               "def _draw():\n    global n\n    map(0, 0, 20, 15, 0, 0, -1, 2)\n    n += 1\n" + DOT,
    "cls": "n = 0\ndef _draw():\n    global n\n    cls(1)\n    n += 1\n" + DOT,
    "ground": "n = 0\nbackground(1)\ndef _draw():\n    global n\n    n += 1\n" + DOT,
    "layer": "n = 0\nlay = make_layer(320, 240)\nlay.cls(3)\nlay.rect(20, 20, 50, 50, 9)\n"
             "def _draw():\n    global n\n    if n % 5 != 3:\n        draw_layer(lay, 0, 0)\n    n += 1\n" + DOT,
    "layerall": "n = 0\nlay = make_layer(320, 240)\nlay.cls(3)\n"
                "def _draw():\n    global n\n    draw_layer(lay, 0, 0)\n    n += 1\n" + DOT,
    "small": "n = 0\nlay = make_layer(320, 100)\nlay.cls(3)\n"
             "def _draw():\n    global n\n    draw_layer(lay, 0, 0)\n    n += 1\n    rect(n * 6, 180, 4, 4, 8)\n",
}


def _lua(draw, dot="n * 6, 100"):
    return ("local n = 0\nfunction _draw()\n  %s\n  n = n + 1\n  rect(%s, 4, 4, 8)\nend\n"
            % (draw, dot))


LUA = {
    "rect": _lua("rect(0, 0, 320, 240, n % 4)"),
    "clip": _lua("clip(0, 0, 320, 120) rect(0, 0, 320, 240, n % 4) clip()", "n * 6, 200"),
    "camera": _lua("camera(40, 0) rect(0, 0, 320, 240, n % 4) camera()", "310, n * 6"),
    "camcover": _lua("camera(40, 9) rect(40, 9, 320, 240, n % 4) camera()"),
    "fillp": _lua("fillp(n % 2 * 0x5a5a) rect(0, 0, 320, 240, n % 4) fillp(0)"),
    "laterect": _lua("rect(0, 0, 200, 90, n) if n % 3 > 0 then rect(0, 0, 320, 240, 1) end"),
    # a layer of the screen's size filled whole is no cover of the screen
    "layerrect": "local n = 0\nlocal lay = make_layer(320, 240)\nfunction _init() cls(1) end\nfunction _draw()\n"
                 "  lay:rect(0, 0, 320, 240, n % 4)\n  n = n + 1\n  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "once": "local n = 0\nfunction _draw()\n  if n == 0 then cls(1) end\n  n = n + 1\n"
            "  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "init": "local n = 0\nfunction _init()\n  cls(1)\n  rect(9, 9, 30, 30, 5)\nend\n"
            "function _draw()\n  n = n + 1\n  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "late": "local n = 0\nfunction _draw()\n  rect(0, 0, 200, 90, n)\n  if n % 3 > 0 then cls(1) end\n"
            "  n = n + 1\n  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "cls": "local n = 0\nfunction _draw()\n  cls(1)\n  n = n + 1\n  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "ground": "local n = 0\nbackground(1)\nfunction _draw()\n  n = n + 1\n"
              "  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "layerall": "local n = 0\nlocal lay = make_layer(320, 240)\nlay:cls(3)\nfunction _draw()\n"
                "  draw_layer(lay, 0, 0)\n  n = n + 1\n  rect(n * 6, 100, 4, 4, 8)\nend\n",
    "layer": "local n = 0\nlocal lay = make_layer(320, 240)\nlay:cls(3)\nfunction _draw()\n"
             "  if n % 5 ~= 3 then draw_layer(lay, 0, 0) end\n  n = n + 1\n"
             "  rect(n * 6, 100, 4, 4, 8)\nend\n",
}


def _call(verb, *args):
    return "(call $%s %s)" % (verb, " ".join("(i32.const %d)" % a for a in args))


def _wat(draw, every=True, init=""):
    """A compiled cart: `draw` in its every frame, or its first, then the dot."""
    if not every:
        draw = "(if (i32.eqz (global.get $n)) (then %s))" % draw
    return """(module
  (import "moy" "cls" (func $cls (param i32)))
  (import "moy" "rect" (func $rect (param i32 i32 i32 i32 i32)))
  (import "moy" "clip" (func $clip (param i32 i32 i32 i32)))
  (import "moy" "camera" (func $camera (param i32 i32 i32)))
  (import "moy" "background" (func $background (param i32)))
  (import "moy" "make_layer" (func $make_layer (param i32 i32) (result i32)))
  (import "moy" "draw_layer" (func $draw_layer (param i32 i32 i32)))
  (memory (export "memory") 1 1)
  (global $n (mut i32) (i32.const 0))
  (func (export "_init") %s)
  (func (export "_update") (param $dt f32))
  (func (export "_draw")
    %s
    (global.set $n (i32.add (global.get $n) (i32.const 6)))
    (call $rect (global.get $n) (i32.const 200) (i32.const 4) (i32.const 4) (i32.const 8))))
""" % (init, draw)


WASM = {
    "once": _wat(_call("cls", 1), every=False),
    "cls": _wat(_call("cls", 1)),
    "layerall": _wat(_call("draw_layer", 1, 0, 0), init="(drop %s)" % _call("make_layer", 320, 240)),
    "small": _wat(_call("draw_layer", 1, 0, 0), init="(drop %s)" % _call("make_layer", 320, 100)),
    "ground": _wat("", init=_call("background", 1)),
    "rect": _wat(_call("rect", 0, 0, 320, 240, 1)),
    "camcover": _wat(_call("camera", 40, 9, 0) + _call("rect", 40, 9, 320, 240, 1)
                     + _call("camera", 0, 0, 0)),
    "camera": _wat(_call("camera", 40, 0, 0) + _call("rect", 0, 0, 320, 240, 1)
                   + _call("camera", 0, 0, 0)),
    "clip": _wat(_call("clip", 0, 0, 320, 120) + _call("rect", 0, 0, 320, 240, 1)
                 + _call("clip", 0, 0, 320, 240)),
}


def _blocks(every):
    b = B.make_block
    draw = [b("change_var", {"var": "n", "value": 6}),
            b("rect", {"x": b("var", {"var": "n"}), "y": 100, "w": 4, "h": 4, "color": "red"})]
    clear = b("cls", {"color": "dark_blue"})
    q = B.empty_program()
    q["vars"] = ["n"]
    q["scripts"] = [
        b("on_start", {}, ([] if every else [clear]) + [b("set_var", {"var": "n", "value": 0})]),
        b("on_draw", {}, ([clear] if every else []) + draw)]
    return B.compile_blocks(q)


CARTS = ([("py", k) for k in PY] + [("lua", k) for k in LUA]
         + [("wasm", k) for k in WASM] + [("blocks", "once"), ("blocks", "cls")])


def _source(lang, name):
    if lang == "blocks":
        return _blocks(name == "cls")
    return {"py": PY, "lua": LUA, "wasm": WASM}[lang][name]


# -- the boards' buffers -----------------------------------------------------------

BOARDS = ("own", "two")                 # guition_s3 and the P4s; tdeck and cores3


@pytest.fixture
def play(tmp_path, monkeypatch):
    """`play(lang, name, board)`: the console over that board's buffers and
    a function running it `n` frames, answering the game's pictures."""
    from runtime import host_app, host_canvas
    made = []

    def start(lang, src, board, pointer=False, front=None, foot=False, second=None):
        d = tmp_path / str(len(made))
        carts = str(d / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        if lang == "wasm":
            if not moy_wasm.available():
                pytest.skip("no host wasm binding")
            c = tmp_path / str(len(made)) / "carts" / "trail.moy"
            c.mkdir()
            (c / "manifest.json").write_text(json.dumps(
                {"format": "moy-1", "title": "Trail", "type": "game", "runtime": "wasm",
                 "main": "main.wasm", "memory": 1}))
            (c / "main.wasm").write_bytes(wat.assemble(src))
        else:
            kw = {"runtime": "lua", "main": "main.lua"} if lang == "lua" else {}
            host_app.moy_carts.create("Trail", carts, src=src, type="game", **kw)
        if second is not None:
            host_app.moy_carts.create("Second", carts, src=second, type="game")
        size = (480, 320) if board == "own" else None
        with monkeypatch.context() as m:
            if board == "two":
                m.setattr(host_canvas, "HostCompositor",
                          lambda w, h: Banded(w, h, host_canvas.gfx_binding, 2))
            ws = host_app.build_workstation(carts, sys_size=size)
        no_unlock_banner(ws)
        comp = ws.sys_canvas._comp
        if board == "two":
            assert comp.keeps_ground and ws.sys_canvas.keeps_ground
            ws.sys_canvas.RETAINED_FRAMES = 2
            ws.comp = comp
            if foot:
                comp.run_foot = comp._run_foot
        made.append(comp)
        assert select_on_home(ws, "Trail") is not None
        ws.pointer.visible = pointer

        def frames(n):
            out = []
            for _ in range(n):
                ws.sys_canvas.sync_back()
                ws.mark_dirty()
                ws.frame(1 / 30)
                out.append(comp.glass[-1] if board == "two" else bytes(ws.run.canvas._buf))
            assert ws.run.player.cart_error is None, ws.run.player.cart_error
            return out
        ws.sys_canvas.sync_back()
        if front is not None:
            ws.front_bind = lambda: front.front_ops(None, W, H, panel=comp)
        ws.open()
        return ws, comp, frames
    yield start
    for c in made:
        if isinstance(c, Banded):
            c.close()


def _where(p, q):
    ix = [i // 2 for i in range(len(p)) if p[i] != q[i]]
    xs, ys = [i % W for i in ix], [i // W for i in ix]
    return (min(xs), min(ys), max(xs), max(ys)) if ix else None


def _same(got, want):
    bad = [(i, _where(g, w)) for i, (g, w) in enumerate(zip(got, want)) if g != w]
    assert not bad, bad


@pytest.mark.parametrize("lang,name", CARTS)
def test_a_game_shows_the_same_pictures_on_every_boards_buffers(play, lang, name):
    src = _source(lang, name)
    want = play(lang, src, "own")[2](14)
    assert len(set(want)) > 10
    _same(play(lang, src, "two")[2](14), want)


@pytest.mark.parametrize("lang,name", [c for c in CARTS if c[1] in ("cls", "ground", "layerall")]
                         + [("py", "mapfull")]
                         + [(g, k) for g in ("py", "lua", "wasm") for k in ("rect", "camcover")])
def test_a_game_that_paints_it_all_copies_nothing(play, lang, name):
    """But for a run's first frames."""
    ws, comp, frames = play(lang, _source(lang, name), "two")
    frames(12)
    n = comp.copies
    frames(300)
    assert comp.copies == n


def test_a_game_that_draws_before_it_covers_never_draws_on_what_the_panel_reads(play):
    """Its copies stay on: the drawing it covers would show for a moment."""
    ws, comp, frames = play("py", PY["late"].replace("if n % 3:", "if True:"), "two")
    frames(12)
    n = comp.copies
    frames(20)
    assert comp.copies == n + 20


@pytest.mark.parametrize("lang,name", [("py", "once"), ("lua", "once"), ("blocks", "once"),
                                       ("py", "cls"), ("lua", "cls"), ("py", "title"), ("py", "stops"),
                                       ("py", "ground"), ("lua", "ground")])
def test_what_the_console_draws_over_a_game_leaves_no_trace(play, lang, name):
    src = _source(lang, name)
    want = play(lang, src, "own")[2](16)
    ws, comp, frames = play(lang, src, "two")
    _same(frames(4), want)
    ws.show_fps = True
    over = frames(5)
    assert all(g != w for g, w in zip(over, want[4:]))
    for g, w in zip(over, want[4:]):    # the game around the chip as ever
        x0, y0, x1, y1 = _where(g, w)
        assert (x1 - x0) * (y1 - y0) < W * H // 12, (x0, y0, x1, y1)
    ws.show_fps = False
    _same(frames(7), want[9:])


@pytest.mark.parametrize("lang", ("py", "lua"))
def test_a_paused_game_goes_on_from_its_own_picture(play, lang):
    src = _source(lang, "once")
    want = play(lang, src, "own")[2](12)
    ws, comp, frames = play(lang, src, "two")
    _same(frames(5), want)
    ws.sys_canvas.sync_back()           # as the loop does before the input
    ws.pause.show()
    assert ws.pause.open
    frames(6)
    ws.sys_canvas.sync_back()
    ws.pause.close()
    _same(frames(7), want[5:])


@pytest.mark.parametrize("paused", (False, True))
def test_a_game_put_aside_comes_back_to_its_own_picture(play, paused):
    src = _source("py", "once")
    want = play("py", src, "own")[2](10)
    ws, comp, frames = play("py", src, "two")
    _same(frames(5), want)
    ws.sys_canvas.sync_back()
    if paused:
        ws.pause.show()
        frames(3)
        ws.sys_canvas.sync_back()
    assert ws.procs.minimise()
    for _ in range(4):
        ws.sys_canvas.sync_back()
        ws.mark_dirty()
        ws.frame(1 / 30)
    ws.sys_canvas.sync_back()
    ws.procs.switch(ws.procs.list[0])
    _same(frames(5), want[5:])
    assert ws.run.picture is None


def _page(ws, n=4):
    """`n` frames of the console with no game's picture read of them."""
    ws.sys_canvas.sync_back()
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)
        ws.sys_canvas.sync_back()


@pytest.mark.parametrize("way", ("back", "home", "twice", "other", "asleep"))
def test_a_game_under_the_task_manager_comes_back_to_its_own_picture(play, way):
    """The page is painted over the buffers the game draws in, before the
    game goes on (the page's Back) or is set aside (its Home): its picture is
    kept as the page opens."""
    src = _source("py", "once")
    want = play("py", src, "own")[2](15)
    ws, comp, frames = play("py", src, "two")
    _same(frames(5), want)
    for turn in (1, 2):
        ws.sys_canvas.sync_back()
        ws.open_tasks()
        _page(ws)
        if way == "twice":
            ws.open_tasks()             # its key again, over itself
            _page(ws)
        if way == "asleep":
            ws.saver_state(True)        # what a dark screen shows first
            _page(ws)
            ws.saver_state(False)
            _page(ws)
        assert ws.run.picture
        if way in ("home", "other"):
            ws.close_tasks(home=True)
            _page(ws)
            first = ws.procs.list[0]
            if way == "other":
                assert select_on_home(ws, "Trail") is not None
                _page(ws)
                ws.open_tasks()
                _page(ws)
                ws.close_tasks(home=True)
                _page(ws)
            ws.procs.switch(first)
        else:
            ws.close_tasks()
        _same(frames(5), want[5 * turn:])
        assert ws.run.picture is None


@pytest.mark.parametrize("room", (True, False))
@pytest.mark.parametrize("board", BOARDS)
def test_a_game_comes_back_to_its_own_picture_from_behind_another(play, monkeypatch, board, room):
    """A handheld's games draw on one canvas, the glass's own or one beside
    it (guition_s3): the next game's pictures are over a game put aside."""
    src, other = _source("py", "once"), _source("py", "never")
    want, theirs = (play("py", s, "own")[2](15) for s in (src, other))
    ws, comp, frames = play("py", src, board, second=other)
    if not room:
        monkeypatch.setattr(type(ws.run.canvas), "run_keep", lambda _cv: False)
    _same(frames(5), want)
    ws.sys_canvas.sync_back()
    assert ws.procs.minimise()
    _page(ws)
    assert select_on_home(ws, "Second") is not None
    ws.open()
    _same(frames(5), theirs)
    first, second = ws.procs.list[0].run, ws.run
    assert first is not second and first.canvas is second.canvas
    for turn, (run, pictures) in enumerate(((first, want), (second, theirs)) * 2):
        ws.sys_canvas.sync_back()
        assert ws.procs.screen_go(run) and ws.run is run and run.picture is None
        if room:
            _same(frames(3), pictures[5 + 3 * (turn // 2):])
        else:
            assert not any(bytes(run.canvas._buf))
            frames(3)


def test_a_clear_begun_for_one_game_is_not_under_the_next(play):
    """The fold reads a game's canvas where it lies and lends it a scratch
    with its next frame's background: a game that comes back there would go on
    in that one (`DeviceCanvas._lend`, `turn`)."""
    want = play("py", _source("py", "once"), "own")[2](15)
    ws, comp, frames = play("py", _source("py", "once"), "own", second=_source("py", "ground"))
    comp.fold_fence = lambda: None
    _same(frames(5), want)
    ws.sys_canvas.sync_back()
    assert ws.procs.minimise()
    _page(ws)
    assert select_on_home(ws, "Second") is not None
    ws.open()
    frames(5)
    cv = ws.run.canvas
    assert cv.ahead >= 0
    ws.sys_canvas._lend(cv, type(cv._comp)(W, H))
    assert ws.procs.screen_go(ws.procs.list[0].run)
    assert cv.lent is None and cv.ahead == cv.laid == -1
    _same(frames(5), want[5:])


def test_the_kept_pictures_go_first_where_a_launch_finds_no_room(play):
    import moy_mem
    ws, comp, frames = play("py", _source("py", "once"), "own")
    frames(5)
    ws.sys_canvas.sync_back()
    was = moy_mem.held(moy_mem.GLASS)
    assert ws.procs.minimise() and ws.procs.list[0].run.picture
    assert ws.procs.make_room({"title": "Big"})
    assert moy_mem.held(moy_mem.GLASS) <= was
    ws.procs.switch(ws.procs.list[0])
    assert not any(bytes(ws.run.canvas._buf)) and frames(3)


def test_a_game_put_aside_and_closed_gives_its_picture_back(play):
    import moy_mem
    ws, comp, frames = play("py", _source("py", "once"), "own")
    frames(5)
    ws.sys_canvas.sync_back()
    was = moy_mem.held(moy_mem.GLASS)
    assert ws.procs.minimise() and moy_mem.held(moy_mem.GLASS) >= was + 2 * W * H
    ws.procs.close(ws.procs.list[0])
    assert moy_mem.held(moy_mem.GLASS) <= was


@pytest.mark.parametrize("name", ("ground", "cls"))
def test_a_game_that_paints_it_all_keeps_no_picture_behind_another(play, monkeypatch, name):
    ws, comp, frames = play("py", _source("py", name), "own")
    frames(12)
    ws.pause.show()
    frames(3)
    monkeypatch.setattr(type(ws.run.canvas), "run_keep", lambda _cv: pytest.fail("a picture was kept"))
    assert ws.procs.minimise()


def test_a_game_closed_from_the_task_manager_leaves_no_picture(play):
    import moy_mem
    ws, comp, frames = play("py", _source("py", "once"), "two")
    frames(5)
    ws.sys_canvas.sync_back()
    layers = moy_mem.held(moy_mem.GLASS)
    ws.open_tasks()
    assert ws.run.picture and moy_mem.held(moy_mem.GLASS) >= layers + 2 * W * H
    _page(ws)
    ws.tasks_close("desktop")
    _page(ws)
    assert not ws.run.picture and not ws.procs.list


def test_a_game_that_paints_it_all_keeps_no_picture_under_the_task_manager(play, monkeypatch):
    """It pays neither the bytes nor the copy."""
    ws, comp, frames = play("py", _source("py", "cls"), "two")
    frames(24)
    ws.sys_canvas.sync_back()
    monkeypatch.setattr(type(ws.sys_canvas), "run_keep", lambda _cv: pytest.fail("a picture was kept"))
    ws.open_tasks()
    _page(ws)
    ws.close_tasks()
    frames(3)


def test_a_game_put_aside_keeps_its_picture_where_the_ledger_refuses_every_cache(play):
    """Nothing draws it again, so it is asked for as a layer, which the
    caches give way for: with music, Moy Mesh and a game open a T-Deck's
    PSRAM has room for it and none to spare for a cache."""
    import moy_mem
    src = _source("py", "once")
    want = play("py", src, "own")[2](10)
    ws, comp, frames = play("py", src, "two")
    _same(frames(5), want)
    ws.sys_canvas.sync_back()
    moy_mem.chaos(moy_mem.CHAOS_REFUSE)
    assert ws.procs.minimise()
    for _ in range(4):
        ws.sys_canvas.sync_back()
        ws.mark_dirty()
        ws.frame(1 / 30)
    ws.sys_canvas.sync_back()
    ws.procs.switch(ws.procs.list[0])
    _same(frames(5), want[5:])
    assert ws.run.picture is None


def test_a_game_put_aside_with_no_room_for_its_picture_comes_back_on_black(play, monkeypatch):
    """Not on the launcher's pixels, which its next frames would add to."""
    ws, comp, frames = play("py", _source("py", "once"), "two")
    frames(5)
    ws.sys_canvas.sync_back()
    monkeypatch.setattr(type(ws.sys_canvas), "run_keep", lambda _cv: False)
    assert ws.procs.minimise()
    for _ in range(4):
        ws.sys_canvas.sync_back()
        ws.mark_dirty()
        ws.frame(1 / 30)
    ws.sys_canvas.sync_back()
    ws.procs.switch(ws.procs.list[0])
    assert ws.run.picture is None
    assert not any(bytes(ws.sys_canvas._buf))


@pytest.mark.parametrize("lang,name", [("py", "once"), ("lua", "once"), ("py", "cls"),
                                       ("lua", "cls"), ("py", "title"), ("py", "late")])
def test_the_pointer_over_a_game_leaves_no_trace_and_costs_no_copy(play, lang, name):
    src = _source(lang, name)
    want = play(lang, src, "own")[2](24)
    ws, comp, frames = play(lang, src, "two", pointer=True)
    got = []
    for i in range(20):
        ws.pointer.x, ws.pointer.y = 30 + i * 7 % 60, 90 + i % 9
        at = ws.pointer.x, ws.pointer.y
        got.append(frames(1)[0])
        x0, y0, x1, y1 = _where(got[-1], want[i])
        assert at[0] - 8 <= x0 and at[1] - 8 <= y0 and x1 < at[0] + 28 and y1 < at[1] + 28
    if name == "cls":
        n = comp.copies
        ws.pointer.x += 5
        want += play(lang, src, "own")[2](34)[24:]
        frames(10)
        assert comp.copies == n
        ws.pointer.visible = False
        _same(frames(4)[2:], want[32:34])
        return
    ws.pointer.visible = False
    _same(frames(4)[2:], want[22:])


@pytest.mark.parametrize("lang,name", [("py", "once"), ("lua", "once"), ("py", "cls"),
                                       ("lua", "cls"), ("py", "stops"), ("py", "mapfull")])
@pytest.mark.parametrize("card", (False, True))
def test_the_fps_chip_over_a_game_leaves_no_trace_and_costs_no_copy(play, lang, name, card):
    """Stamped on the game's picture as the pointer is, the pointer over it."""
    src = _source(lang, name)
    want = play(lang, src, "own")[2](44)
    ws, comp, frames = play(lang, src, "two", pointer=True)
    ws.show_fps, ws.perf_hud = True, card
    n = None
    for i in range(30):
        ws.pointer.x, ws.pointer.y = 290 + i % 9, 215 + i % 7       # over the chip
        x0, y0, x1, y1 = _where(frames(1)[0], want[i])
        assert x0 >= (90 if card else 240) and y0 >= (90 if card else 200), (i, x0, y0)
        if i == 12:
            n = comp.copies
    if name in ("cls", "mapfull"):
        assert comp.copies == n
    ws.pointer.visible = False
    x0, y0, x1, y1 = _where(frames(4)[3], want[33])
    ws.show_fps = ws.perf_hud = False
    _same(frames(10)[2:], want[36:])


def test_the_fps_chip_over_a_compiled_games_frame_leaves_it_in_the_carts_memory(play):
    """The frame goes to the glass from the cart's memory, the chip a patch
    over it; one the system canvas refuses is written whole and leaves the
    game's own picture without the chip."""
    from test_frame_handoff import FakeCartFrame, _spy
    ws, comp, frames = play("py", PY["ground"], "two")
    ws.show_fps = True
    frames(12)
    cf = ws.run.cart_frame = FakeCartFrame()
    calls = _spy(ws)
    n = comp.copies
    for _ in range(3):
        cf.owed = True
        cf.log.clear()
        frames(1)
        assert calls[-1][0] == "present" and calls[-1][-1] == 1
        assert "settle" not in cf.log and cf.log[-1] == "presented"
    assert comp.copies == n
    # no frame in its memory: the chip is stamped as on any game's picture
    cf.log.clear()
    frames(2)
    assert calls[-1] == ("composite",) and "presented" not in cf.log
    # refused
    _spy(ws, took=False)
    ws.wm._pf_for = None
    cf.owed = True
    cf.log.clear()
    frames(1)
    assert ("settle", False) in cf.log and cf.rides is False
    cf.owed = True
    cf.log.clear()
    frames(1)
    assert cf.log[0] == "settle"
    ws.run.cart_frame = None


@pytest.mark.parametrize("lang,name", [("py", "cls"), ("lua", "cls"), ("py", "layerall"),
                                       ("wasm", "cls"), ("py", "once"), ("py", "late")])
def test_the_on_screen_keyboard_over_a_game_costs_no_copy_where_it_paints_it_all(play, lang, name):
    """And leaves no trace over one that adds to its picture."""
    src = _source(lang, name)
    want = play(lang, src, "own")[2](40)
    ws, comp, frames = play(lang, src, "two")
    _same(frames(4), want)
    ws.osk.sync = lambda typing: None   # the test shows and hides it
    ws.osk._show(0)
    assert "osk" in [y.id for y in ws.wm.draw_stack()]
    n = None
    for i in range(4, 30):
        x0, y0, x1, y1 = _where(frames(1)[0], want[i])
        assert y0 >= ws.osk.rect[1], (i, y0)
        if i == 14:
            n = comp.copies
    if name not in ("once", "late"):
        assert comp.copies == n
    ws.osk._hide()
    _same(frames(8)[1:], want[31:])


def _keyed(play, src, n):
    """The console with the keyboard over `src`'s game, `n` frames in."""
    ws, comp, frames = play("py", src, "two")
    frames(4)
    ws.osk.sync = lambda typing: None   # the test shows and hides it
    ws.osk._show(0)
    frames(n - 4)
    return ws, comp, frames


@pytest.mark.parametrize("kind", ("touch", "pad"))
def test_the_keyboard_is_off_a_game_that_stopped_painting_once_it_is_hidden(play, monkeypatch, kind):
    """A last page drawn once, under it: the page's ground takes its rows. A
    pad's key has a ring round it, past the keyboard's top."""
    monkeypatch.setattr(ui_draw, "input_kind", lambda *a: kind)
    page = ("n = 0\ndef _draw():\n    global n\n    n += 1\n    if n < 20:\n        cls(n % 3 + 1)\n"
            "    elif n == 20:\n        cls(2)\n        print('over', 40, 40, 7)\n")
    want = play("py", page, "own")[2](40)
    ws, comp, frames = _keyed(play, page, 30)
    assert (ws.osk.highest < ws.osk.rect[1]) == (kind == "pad")
    ws.osk._hide()
    _same(frames(8), want[30:])


@pytest.mark.parametrize("kind", ("touch", "pad"))
@pytest.mark.parametrize("lang,name", [("py", "cls"), ("lua", "cls"), ("py", "layerall"),
                                       ("py", "once"), ("py", "stops"), ("py", "late")])
def test_a_keyboard_the_panel_takes_as_it_is_leaves_the_game_alone(play, monkeypatch, lang, name, kind):
    """THE FOOT (moy_fold.h): its pixels are never in the game's picture, so
    the picture is whole once it is gone, whatever the game did meanwhile."""
    monkeypatch.setattr(ui_draw, "input_kind", lambda *a: kind)
    src = _source(lang, name)
    want = play(lang, src, "own")[2](40)
    drawn = []
    for foot in (False, True):
        ws, comp, frames = play(lang, src, "two", foot=foot)
        frames(4)
        ws.osk.sync = lambda typing: None   # the test shows and hides it
        ws.osk._show(0)
        top = 2 * W * ws.osk.rect[1]
        frames(9)
        ws.osk.focus += 11                  # a pad's step to the next row
        n = comp.copies
        got = frames(17)
        drawn.append([g[top:] for g in got])
    assert comp.feet == 25              # its first frame scrolls the field into view, drawn
    _same([g[:top] for g in got], [w[:top] for w in want[13:]])
    _same(drawn[1], drawn[0])
    if name not in ("once", "stops", "late"):
        assert comp.copies == n
    ws.osk._hide()
    _same(frames(8), want[30:])


@pytest.mark.parametrize("name", ("cls", "stops"))
def test_the_pause_card_does_not_stand_on_the_keyboard(play, name):
    def paused(ws, frames):
        ws.sys_canvas.sync_back()
        ws.pause.show()
        return frames(6)

    ws, comp, frames = play("py", PY[name], "two")
    frames(30)
    want = paused(ws, frames)
    ws, comp, frames = _keyed(play, PY[name], 30)
    ws.osk._hide()
    got = paused(ws, frames)
    if name == "stops":                 # the rows it lost are its page's ground
        top = 2 * W * ws.osk.rect[1]
        got, want = [g[:top] for g in got], [w[:top] for w in want]
    _same(got[1:], want[1:])


@pytest.mark.parametrize("name", list(LUA))
@pytest.mark.parametrize("banner", (False, True))
def test_a_lua_game_the_kernel_drives_shows_the_same_pictures(play, name, banner):
    """The front's frames (moy_play_front_frame), the console asleep: its
    covers are the run's own C, and the kernel's banner goes on a copy."""
    mp = pytest.importorskip("runtime.moy_play")
    want = play("lua", LUA[name], "own")[2](14)
    ws, comp, frames = play("lua", LUA[name], "two", front=mp)
    try:
        assert ws.run.player.front and mp.front_live()
        got, t0 = [], mp.kernel_ms()
        for i in range(14):
            if banner and i == 4:
                mp.chrome_note("Badge", "Won it", "star", 60000)
            if i == 8:
                mp.chrome_note("", "", "", 0)
            assert mp.front_frame(t0 + i * 34, 33333) == 1
            got.append(comp.glass[-1])
        over = range(4, 8) if banner else ()
        _same([g for i, g in enumerate(got) if i not in over],
              [w for i, w in enumerate(want) if i not in over])
        assert not banner or any(got[i] != want[i] for i in over)
    finally:
        mp.chrome_note("", "", "", 0)
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


class _Page:
    """A page over a game, which holds its frames."""
    frames = 0

    def __getattr__(self, name):
        return lambda *a, **k: None

    def holds(self):
        return True

    def held_frame(self, *a):
        self.frames += 1


LAYERED = {
    "py": """
t = 0
lay = make_layer(320, 240)
lay.cls(3)
lay.rect(20, 20, 60, 40, 9)
def _update(dt):
    global t
    t += 1
def _draw():
    draw_layer(lay, 0, 0)
    rect(t % 200, 80, 8, 8, 7)
""",
    "lua": """
t = 0
lay = make_layer(320, 240)
lay:cls(3)
lay:rect(20, 20, 60, 40, 9)
function _update(dt) t = t + 1 end
function _draw()
  draw_layer(lay, 0, 0)
  rect(t % 200, 80, 8, 8, 7)
end
"""}


@pytest.mark.parametrize("lang", sorted(LAYERED))
def test_a_games_layer_is_copied_ahead_only_into_a_frame_it_draws(play, lang, monkeypatch):
    """A game's own canvas is one buffer, which the glass shows again while the
    game is held: the Player starts the layer's copy ahead of the update on the
    frames the game draws, never the console's input stage, whose frames a held
    game has too."""
    from pathlib import Path

    from runtime import gfx_binding
    want = play(lang, LAYERED[lang], "own")[2](6)
    ws, _comp, frames = play(lang, LAYERED[lang], "own")
    cv = ws.run.canvas
    assert cv is not ws.sys_canvas
    kicks = []
    kick = gfx_binding.layer_kick
    monkeypatch.setattr(gfx_binding, "layer_kick",
                        lambda *a: kicks.append(kick(*a)) or kicks[-1])
    gfx_binding.layer_engine(True)              # the copy lands as it starts
    try:
        gfx_binding.layer_init(cv._lrs, True)
        assert frames(6) == want
        assert kicks.count(True) == 5           # every frame but the first
        held = bytes(cv._buf)
        page = _Page()
        monkeypatch.setattr(ws.run.player, "game_ui", page)
        del kicks[:]
        frames(2)
        assert page.frames and not kicks and bytes(cv._buf) == held
    finally:
        gfx_binding.layer_engine(False)
    spine = (Path(__file__).parents[1] / "device" / "desktop_spine.py").read_text()
    assert spine.count("sync_back()") == 1 and "sys_canvas.sync_back()" in spine
