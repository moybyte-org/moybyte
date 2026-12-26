"""THE RUN'S GROUND (native/moy_glass/moy_present.h), executed: what a game's
last frame left is under its next one on every board's buffers, whatever the
console draws over it, and a frame that paints over everything copies nothing.

The banded engine is the boards' C (moy_present_banded.c), its transport the
host's fake one over this test's own buffers (moy_glass_host.c): a copy on its
way leaves its destination unreadable until it is waited for, and the picture
a frame puts on the glass is taken as the panel would read it, at the flush.
"""

import ctypes

import pytest

from runtime import glass_binding
from runtime.editors import blocks as B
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
        self.glass.append(bytes(self.fbs[n]))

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
LUA = {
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
         + [("blocks", "once"), ("blocks", "cls")])


def _source(lang, name):
    if lang == "blocks":
        return _blocks(name == "cls")
    return (PY if lang == "py" else LUA)[name]


# -- the boards' buffers -----------------------------------------------------------

BOARDS = ("own", "two")                 # guition_s3 and the P4s; tdeck and cores3


@pytest.fixture
def play(tmp_path, monkeypatch):
    """`play(lang, name, board)`: the console over that board's buffers and
    a function running it `n` frames, answering the game's pictures."""
    from runtime import host_app, host_canvas
    made = []

    def start(lang, src, board, pointer=False, front=None):
        d = tmp_path / str(len(made))
        carts = str(d / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        kw = {"runtime": "lua", "main": "main.lua"} if lang == "lua" else {}
        host_app.moy_carts.create("Trail", carts, src=src, type="game", **kw)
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
                         + [("py", k) for k in ("rect", "camcover", "mapfull")])
def test_a_game_that_paints_it_all_copies_nothing(play, lang, name):
    """But for a run's first frames and one in MOY_BANDED_PROBE."""
    ws, comp, frames = play(lang, _source(lang, name), "two")
    frames(12)
    n = comp.copies
    frames(40)
    assert comp.copies == n


def test_a_game_that_draws_before_it_covers_never_draws_on_what_the_panel_reads(play):
    """Its copies stay on: the drawing it covers would show for a moment."""
    ws, comp, frames = play("py", PY["late"].replace("if n % 3:", "if True:"), "two")
    frames(12)
    n = comp.copies
    frames(20)
    assert comp.copies == n + 20


@pytest.mark.parametrize("lang,name", [("py", "once"), ("lua", "once"), ("blocks", "once"),
                                       ("py", "cls"), ("lua", "cls"), ("py", "title"),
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
        got = []
        for i in range(14):
            if banner and i == 4:
                mp.chrome_note("Badge", "Won it", "star", 60000)
            if i == 8:
                mp.chrome_note("", "", "", 0)
            assert mp.front_frame(1000 + i * 34, 33333) == 1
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
