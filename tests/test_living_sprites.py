"""The sprites a moving wallpaper's cart draws over its picture
(runtime/system/living_sprites.py, native/moy_gfx/moy_stamp.h)."""
import json
import os
import re
import shutil

import pytest

from runtime import app_perms, desk_surface, moy_carts, moybyte
from ws_helpers import build_desktop_ws, make_drv, quiesce
from test_desk_surface import _Clock, _glass, _later, _off, _whole

CARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "system_carts")
HARBOUR = os.path.join(CARTS, "moybyte.harbour_town.moy")
ID = "moybyte.harbour_town"
HEAD = "import moybyte\n"


def _desk(tmp_path, monkeypatch, size=(1024, 600), src=None, **manifest):
    clock = _Clock()
    monkeypatch.setattr(desk_surface, "_ticks_ms", clock)
    ws = build_desktop_ws(tmp_path, sys_size=size)
    drv = make_drv(ws)
    dst = tmp_path / (ID + ".moy")
    shutil.copytree(HARBOUR, dst)
    if src is not None:
        (dst / "main.py").write_text(HEAD + src)
    if manifest:
        m = json.loads((dst / "manifest.json").read_text())
        m["moybyte"].update(manifest)
        (dst / "manifest.json").write_text(json.dumps(m))
    cart = moy_carts.load(str(dst))
    cart["cfg"] = {"light": "noon"}
    ws.carts.all.append(cart)
    quiesce(ws)
    ws.look.select_wallpaper(ID, persist=False)
    for _ in range(6):
        drv.frame(1 / 30)
    drv.clock = clock
    _later(ws, drv, 200, 3)
    return ws, drv, cart


def _open(ws, cart, src):
    """The Editor has the cart open, with `src` as its script."""
    p = ws.run.project
    p.cart, p.sheet = dict(cart, src=src), ws.build_sheet(cart)


def _pixels(ws):
    return bytes(ws.wallpaper.picture_pixels(ws.sys_canvas, False))


def _clean(ws):
    """The picture with nothing over it."""
    cv = ws.sys_canvas
    was = ws.wallpaper._pic_pix
    clean = bytes(ws.wallpaper._make_picture(cv.w, cv.h)[2])
    ws.wallpaper._pic_pix = was
    return clean


@pytest.mark.parametrize("size", [(1024, 600), (600, 1024), (1280, 800), (800, 1280)])
def test_the_harbour_goes_through_its_day(tmp_path, monkeypatch, size):
    """...on every glass that takes it, and says nothing on the way."""
    ws, drv, cart = _desk(tmp_path, monkeypatch, size)
    sp = ws.wallpaper.living.over
    assert (sp.w * sp.scale - size[0], sp.h * sp.scale - size[1]) in ((0, 0), (2, 0), (0, 2))
    said = []
    monkeypatch.setattr(sp, "tell", said.append)
    for h in range(0, 24, 2):
        ws.wallpaper.living.data["hours"]["test"] = float(h)
        cart["cfg"] = {"light": "test"}
        _later(ws, drv, 900, 12)
        assert ws.wallpaper.living.over is sp and sp.n >= 8
    assert not said and not sp.told
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got


def test_what_a_sprite_covered_comes_back(tmp_path, monkeypatch):
    """Overlapping, turned over and enlarged, over the edges: gone, they leave the picture."""
    ws, drv, _cart = _desk(tmp_path, monkeypatch, src="""
n = 0
def _draw():
    global n
    n += 1
    if n % 5:
        for i in range(12):
            spr(i % 3, i * 31 + n * 3 - 20, i * 17 + n * 2 - 9, 0, 1 + i % 2, i % 4, 3, 3)
""")
    clean = _clean(ws)
    stood = moved = 0
    for _ in range(20):
        _later(ws, drv, 66)
        if ws.wallpaper.living.over.n:
            moved += _pixels(ws) != clean
        else:
            stood += _pixels(ws) == clean
    assert moved > 10 and stood >= 3


def test_a_slim_cart_s_code_goes_on(tmp_path, monkeypatch):
    """The scan keeps no cart's text (#66): it runs on without, and on a glass that turned it is
    read again."""
    ws, drv, cart = _desk(tmp_path, monkeypatch)
    sp = ws.wallpaper.living.over
    del cart["src"]
    _later(ws, drv, 66, 5)
    assert ws.wallpaper.living.over is sp and sp.n >= 8
    ws.wallpaper._spr_glass = (1, 1)
    _later(ws, drv, 66, 5)
    assert ws.wallpaper.living.over not in (None, sp) and ws.wallpaper.living.over.n >= 8


def test_the_pictures_files_are_not_held_as_text(tmp_path, monkeypatch):
    """Four of them are most of a megabyte, and the picture is read from its file."""
    ws, drv, _cart = _desk(tmp_path, monkeypatch)
    given = []
    real = ws.make_api

    def make_api(*a, **k):
        given.append((k.get("owner"), a[7]))
        return real(*a, **k)
    ws.make_api = make_api
    ws.look.select_wallpaper(None, persist=False)
    ws.look.select_wallpaper(ID, persist=False)
    assert ws.wallpaper.living.over is not None and given == [("wallpaper", {})]


def test_a_sprite_stands_behind_what_is_nearer(tmp_path, monkeypatch):
    """...at the depth named, and only there."""
    ws, drv, _cart = _desk(tmp_path, monkeypatch, src="""
def _draw():
    moybyte.depth("sky")
    spr(0, 150, 60, 0, 6, 0, 3, 3)
""")
    clean, now = _clean(ws), _pixels(ws)
    sky = ws.wallpaper.living.data["depths"]["sky"]
    changed = [was for was, px in zip(clean, now) if was != px]
    assert changed and all(c < sky for c in changed)
    cv = ws.sys_canvas
    under = [clean[y * cv.w + x] for y in range(180, 400) for x in range(450, 850)]
    assert any(c >= sky for c in under)         # (houses stand there)


def test_a_colour_of_the_picture_for_one_of_the_sprites(tmp_path, monkeypatch):
    ws, drv, _cart = _desk(tmp_path, monkeypatch, src="""
def _draw():
    for c in range(1, 16):
        pal(c, 201)
    spr(9, 100, 20, 0, 1, 0, 3, 3)
    pal()
    spr(9, 200, 20, 0, 1, 0, 3, 3)
""")
    clean, now = _clean(ws), _pixels(ws)
    cv = ws.sys_canvas
    got = {}
    for i, (was, px) in enumerate(zip(clean, now)):
        if was != px:
            got.setdefault(i % cv.w > 500, set()).add(px)
    own = set(ws.wallpaper.living.over.looks[:16])
    assert got[False] == {201} and got[True] <= own and len(got[True]) >= 2


@pytest.mark.parametrize("code, words", [
    ("def _draw():\n    circ(9, 9, 5, 8)\n", "circ() can't draw over a moving picture"),
    ("def _draw():\n    cls(1)\n", "cls() can't draw"),
    ("def _draw():\n    moybyte.depth('river')\n    spr(0, 9, 9)\n",
     "This picture has no depth 'river'. It has: sky, sea, land"),
    ("def _draw():\n    for i in range(70):\n        spr(9, i, 9)\n", "takes 64 sprites"),
    ("def _draw():\n    spr(900, 9, 9)\n", "a sprite the sheet doesn't have"),
    ("def _draw():\n    spr(0, 0, 0, 0, 9, 0, 16, 8)\n", "too large"),
    ("def _draw():\n    pal(1, 3)\n    boom()\n", "boom"),
    ("def _draw(:\n", "invalid syntax"),
    ("x = 1\n", "needs a _draw()"),
])
def test_what_cannot_be_done_is_said_once(tmp_path, monkeypatch, capsys, code, words):
    """...in the log, and in the Editor's error line where the cart is open there."""
    ws, drv, cart = _desk(tmp_path, monkeypatch, src=code)
    _later(ws, drv, 66, 5)
    assert capsys.readouterr().out.count(words) == 1
    assert ws.cart_error is None
    _open(ws, cart, HEAD + code + "# again\n")
    _later(ws, drv, 66, 5)
    assert words in ws.cart_error
    assert ws.wallpaper.living is not None      # the picture stays


def test_a_cart_that_fails_leaves_the_picture_and_a_mended_one_runs(tmp_path, monkeypatch):
    ws, drv, cart = _desk(tmp_path, monkeypatch, src="""
n = 0
def _draw():
    global n
    n += 1
    spr(9, 100 + n, 20, 0, 1, 0, 3, 3)
    if n > 6:
        n = 1 // 0
""")
    clean = _clean(ws)
    assert _pixels(ws) != clean
    _later(ws, drv, 66, 10)
    assert ws.wallpaper.living.over is None and _pixels(ws) == clean
    got = _off(_glass(ws), _whole(ws, drv))
    assert got[0] < 30 and got[1] < 40, got
    _open(ws, cart, "def _draw():\n    spr(9, 100, 20, 0, 1, 0, 3, 3)\n")
    _later(ws, drv, 66, 2)
    assert ws.wallpaper.living.over.n == 1 and _pixels(ws) != clean


def test_the_names_are_a_moving_wallpapers_alone():
    for verb in (moybyte.depth, moybyte.hour):
        with pytest.raises(RuntimeError, match="works in a moving wallpaper"):
            verb()


def test_the_references_examples_run_in_one(tmp_path, monkeypatch):
    from test_api_reference import WALLPAPER, _scripts
    todo = [c for _n, c in _scripts("own") if re.search(WALLPAPER, c)]
    assert len(todo) == 2
    ws, _drv, _cart = _desk(tmp_path, monkeypatch, src="def _draw():\n    %s\n" % "\n    ".join(todo))
    over = ws.wallpaper.living.over
    assert over is not None and not over.told


def test_the_code_runs_where_a_picture_moves_and_nowhere_else(tmp_path, monkeypatch):
    """A glass that shows the picture still runs none of it; a cart that says nothing of it, nor one
    on another runtime, neither."""
    src = "print('it ran')\ndef _draw():\n    spr(0, 9, 9)\n"
    ws, drv, cart = _desk(tmp_path / "a", monkeypatch, src=src)
    assert ws.wallpaper.living.over is not None
    ws.look.select_wallpaper(None, persist=False)
    monkeypatch.setattr(type(ws.sys_canvas), "PICTURES_MOVE", 0)
    ws.look.select_wallpaper(ID, persist=False)
    assert ws.wallpaper.living is not None and ws.wallpaper.living.over is None
    monkeypatch.undo()
    ws, drv, cart = _desk(tmp_path / "b", monkeypatch, src=src, animates=False)
    assert ws.wallpaper.living is not None and ws.wallpaper.living.over is None


def test_one_that_arrived_as_files_asks_first(tmp_path, monkeypatch):
    """...since its code runs, where a picture alone waits for nobody."""
    monkeypatch.setattr(app_perms, "asks_first", lambda cart, rec: True)
    ws = build_desktop_ws(tmp_path, sys_size=(1024, 600))
    draws = moy_carts.load(HARBOUR)
    still = moy_carts.load(os.path.join(CARTS, "moybyte.emerald_gorge.moy"))
    assert ws.look.wallpaper_waits(draws) and not ws.look.wallpaper_waits(still)


def test_lamps_burn_from_hour_to_hour(tmp_path, monkeypatch):
    """...over midnight too."""
    ws, drv, cart = _desk(tmp_path, monkeypatch, src="def _draw():\n    pass\n")
    lv = ws.wallpaper.living
    at = 224                                    # 17:45 to 6:24
    seen = {}
    for h in (12.0, 17.5, 18.0, 23.9, 0.5, 6.0, 7.0):
        lv.data["hours"]["test"] = h
        cart["cfg"] = {"light": "test"}
        _later(ws, drv, 900, 16)
        lamp = lv._lamps[4 * [b[0] for b in lv.data["lamps"][1]].index(at) + 3]
        seen[h] = lamp
        c = lv.words[at]
        assert (c >> 16 & 255) + (c >> 8 & 255) > 300 or not lamp
    assert seen == {12.0: 0, 17.5: 0, 18.0: 256, 23.9: 256, 0.5: 256, 6.0: 256, 7.0: 0}
