"""A cart's picture drawn by spr(img, x, y) and sspr(img, sx, sy, sw, sh, dx,
dy, dw, dh, colorkey, flip) (docs/moy_cart_api.md, "Sprites, sheets &
tilemaps"): one kernel, libmoy's moy_bitmap_sspr, on every tier.

  * the Python tier's pixels are the stretch formula's, worked per pixel here
    with nothing of the kernel's: keyed (the call's colorkey, the Image's own
    index, palt), flipped, whole-number scaled, stretched, past the picture's
    edge, under camera, clip, pal and the screen palette;
  * a Lua cart's spr(img, ...) and sspr(img, ...) draw the Python cart's
    pixels, on the screen and on a layer (moycore_lua.c's wrappers);
  * a Lua spr(img, ...) given more than x and y says sspr is the verb;
  * a sheet tile still goes to libmoy's spr and sspr untouched.

The compiled tier's image_sspr is tests/test_wasm_game_ext.py's.
"""

import pytest

from runtime import host_canvas
from runtime import lua_binding as lb
from runtime.cart_api import make_api
from runtime.input import InputState
from runtime.lua_ext import run_prelude
from runtime.moyimg import encode_moyimg

W, H = 96, 72
PW, PH = 13, 11
KEY = 63
PIX = bytes(KEY if (x + y) % 5 == 0 else (x * 7 + y * 3) % 60 + 1
            for y in range(PH) for x in range(PW))
TEXT = encode_moyimg(PW, PH, PIX)

# (sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip): placed, keyed, mirrored,
# whole-number scaled on each axis, stretched, and hanging past every edge of
# the picture and the canvas.
CALLS = (
    (0, 0, PW, PH, 3, 4, PW, PH, -1, 0),
    (0, 0, PW, PH, 20, 2, PW, PH, KEY, 1),
    (2, 1, 6, 5, 40, 10, 18, 15, KEY, 2),
    (0, 0, PW, PH, -5, 30, 26, 11, KEY, 3),
    (-3, -2, 9, 8, 60, 40, 20, 13, 7, 1),
    (5, 4, 12, 12, 80, 50, 36, 24, -1, 0),
    (0, 0, 4, 3, 10, 60, 7, 5, KEY, 0),
)
STATE_PY = """
camera(-2, 1)
clip(1, 1, 90, 66)
pal(9, 30)
pal(30, 12, 1)
palt(5, True)
"""


def _formula(cv, pix, sx, sy, sw, sh, dx, dy, dw, dh, ck, flip, own=-1):
    """The stretch per destination pixel, through the canvas's pix(), which
    owns camera, clip and both palettes."""
    for j in range(dh):
        v = j * sh // dh
        if flip & 2:
            v = sh - 1 - v
        for i in range(dw):
            u = i * sw // dw
            if flip & 1:
                u = sw - 1 - u
            x, y = sx + u, sy + v
            if not (0 <= x < PW and 0 <= y < PH):
                continue
            p = pix[y * PW + x]
            if p >= 64 or p == ck or p == own or cv._palt[p]:
                continue
            cv.pix(dx + i, dy + j, p)


def _py_canvas():
    cv = host_canvas.make_canvas(W, H)
    ns = make_api(cv, InputState(), {}, images={"pic": TEXT})
    cv.cls(2)
    return cv, ns


def test_the_python_tier_draws_the_formulas_pixels():
    cv, ns = _py_canvas()
    ref, _ = _py_canvas()
    img = ns["image"]("pic")
    for c in (cv, ref):
        c.camera(-2, 1)
        c.clip(1, 1, 90, 66)
        c.pal(9, 30)
        c.pal(30, 12, 1)
        c.palt(5, True)
    for call in CALLS:
        ns["sspr"](img, *call)
        _formula(ref, PIX, *call)
    ns["spr"](img, 30, 30)
    _formula(ref, PIX, 0, 0, PW, PH, 30, 30, PW, PH, -1, 0)
    assert bytes(cv._buf) == bytes(ref._buf)
    assert not [k for k in vars(img) if k.startswith("_rgb")], "a picture was baked"


def test_an_images_own_key_and_a_list_of_indices():
    """Image(w, h, list, transparent): its own index and a negative one are
    transparent, the rest masked to the palette, as the bake drew them."""
    cv, ns = _py_canvas()
    ref, _ = _py_canvas()
    rows = [list(PIX[r * PW:(r + 1) * PW]) for r in range(PH)]
    rows[3][4] = -1
    flat = [p for r in rows for p in r]
    from runtime.moy_image import Image
    img = Image(PW, PH, flat, 9)
    ns["spr"](img, 5, 5, -1, 2, 1)
    ns["sspr"](img, 1, 1, 8, 8, 40, 30, 16, 16, KEY, 2)
    masked = bytes(255 if p < 0 else p for p in flat)
    _formula(ref, masked, 0, 0, PW, PH, 5, 5, 2 * PW, 2 * PH, -1, 1, own=9)
    _formula(ref, masked, 1, 1, 8, 8, 40, 30, 16, 16, KEY, 2, own=9)
    assert bytes(cv._buf) == bytes(ref._buf)


def test_a_carts_float_numbers_draw_as_their_ints_do():
    """The canvas hands a cart's numbers to the kernel as they are, which
    truncates a float as int() does."""
    cv, ns = _py_canvas()
    ref, rns = _py_canvas()
    img = ns["image"]("pic")
    ns["spr"](img, 30.7, 20.9, -1, 2.6, 1.0)
    rns["spr"](img, 30, 20, -1, 2, 1)
    ns["sspr"](img, 1.5, 0.2, 6.9, 5.1, 40.8, 10.3, 18.6, 15.2, KEY, 2.0)
    rns["sspr"](img, 1, 0, 6, 5, 40, 10, 18, 15, KEY, 2)
    assert bytes(cv._buf) == bytes(ref._buf)


needs_lua = pytest.mark.skipif(not lb.HostLuaRun.available(),
                               reason="no C compiler for the host lua binding")


class _LuaRun:
    def __init__(self):
        self.canvas = host_canvas.make_canvas(W, H)
        make_api(self.canvas, InputState(), {})
        self.run = lb.HostLuaRun(self.canvas._buf, W, H, wire=self.canvas._wire)
        self.run.image_put("pic", TEXT)
        assert run_prelude(self.run.exec) is None

    def lua(self, src):
        return self.run.exec(src, "@probe")

    def close(self):
        self.run.close()


def _lua_calls(prefix):
    return "\n".join("%ssspr(IMG, %s)" % (prefix, ", ".join(str(a) for a in c))
                     for c in CALLS)


@needs_lua
def test_a_lua_cart_draws_the_python_carts_pixels():
    cv, ns = _py_canvas()
    img = ns["image"]("pic")
    cv.camera(-2, 1)
    cv.clip(1, 1, 90, 66)
    cv.pal(9, 30)
    cv.pal(30, 12, 1)
    cv.palt(5, True)
    for call in CALLS:
        ns["sspr"](img, *call)
    ns["spr"](img, 30, 30)
    r = _LuaRun()
    try:
        err = r.lua("cls(2)\ncamera(-2, 1)\nclip(1, 1, 90, 66)\npal(9, 30)\n"
                    "pal(30, 12, 1)\npalt(5, true)\nIMG = image('pic')\n"
                    + _lua_calls("") + "\nspr(IMG, 30, 30)\n")
        assert err is None, err
        assert bytes(r.canvas._buf) == bytes(cv._buf)
    finally:
        r.close()


@needs_lua
def test_a_lua_layer_draws_the_picture_under_its_own_state():
    cv, ns = _py_canvas()
    img = ns["image"]("pic")
    lay = ns["make_layer"](W, H)
    lay.cls(4)
    lay.camera(3, -1)
    lay.pal(9, 30)
    for call in CALLS:
        lay.sspr(img, *call)
    lay.spr(img, 30, 30)
    ns["draw_layer"](lay, 0, 0)
    r = _LuaRun()
    try:
        err = r.lua("L = make_layer(%d, %d)\nL:cls(4)\nL:camera(3, -1)\nL:pal(9, 30)\n"
                    "IMG = image('pic')\n%s\nL:spr(IMG, 30, 30)\ncls(2)\n"
                    "draw_layer(L, 0, 0)\n" % (W, H, _lua_calls("L:")))
        assert err is None, err
        assert bytes(r.canvas._buf) == bytes(cv._buf)
    finally:
        r.close()


@needs_lua
def test_a_lua_spr_of_an_image_takes_x_and_y_alone():
    r = _LuaRun()
    try:
        err = r.lua("spr(image('pic'), 1, 2, 63)")
        assert err and "sspr(image, ...)" in err, err
        assert r.lua("spr(0, 1, 2, -1, 2, 1)\nsspr(0, 0, 8, 8, 4, 4, 16, 16)") is None
    finally:
        r.close()


def _drawn(texts, ks):
    """A Python cart's screen after cls(0) and each image of `ks` placed in
    a row, the order a Lua frame below draws them."""
    cv = host_canvas.make_canvas(W, H)
    ns = make_api(cv, InputState(), {}, images=texts)
    cv.cls(0)
    for i, k in enumerate(ks):
        ns["spr"](ns["image"]("p%d" % k), i * PW, 0)
    return bytes(cv._buf)


@needs_lua
def test_a_runs_decoded_images_are_a_cache_under_its_budget():
    """moycore_lua.c's THE INDICES ARE A CACHE: a decode past the budget drops
    the image drawn least recently, a dropped image draws its own pixels again
    at its next draw, and a frame's own images are never dropped for it."""
    texts = {"p%d" % k: encode_moyimg(PW, PH, bytes((x + y * 3 + k * 11) % 60 + 1
                                                    for y in range(PH) for x in range(PW)))
             for k in range(4)}
    one = PW * PH + 1
    r = _LuaRun()
    budget = r.run.image_cache()
    for name, text in texts.items():
        r.run.image_put(name, text)
    try:
        r.run.image_cache(2 * one)
        assert r.lua("I, K = {}, {}\nfunction _draw()\n  cls(0)\n"
                     "  for i, k in ipairs(K) do\n"
                     "    I[k] = I[k] or image('p' .. k)\n"
                     "    spr(I[k], (i - 1) * %d, 0)\n  end\nend\n" % PW) is None
        for k in (0, 1, 2, 3, 0, 2, 1):
            assert r.lua("K = {%d}" % k) is None
            assert r.run.tick(1 / 30) is None
            assert r.run.image_held() <= 2 * one
            assert bytes(r.canvas._buf) == _drawn(texts, [k])
        assert r.lua("K = {0, 1, 2, 3}") is None
        for _ in range(3):
            assert r.run.tick(1 / 30) is None
            assert r.run.image_held() == 4 * one
            assert bytes(r.canvas._buf) == _drawn(texts, [0, 1, 2, 3])
    finally:
        r.run.image_cache(budget)
        r.close()
