"""No official cart stops over the size of its screen: each is opened on the
screens a console has, the boards' and a browser window's, upright ones too.
A wallpaper is opened both ways a person can: as the wallpaper, where its
picture shows, and with the Editor's Play, where its own code draws the
console's 320x240 (runtime/shell/cart_uses.py)."""
import json
import shutil
from pathlib import Path

import pytest

from runtime import host_app, moy_store_base
from ws_helpers import make_drv

SEEDS = Path(__file__).resolve().parent.parent / "system_carts"
# The boards' screens, and two a browser window gives: larger than a desk's
# least, and short of 1280x800 one way or both.
SMALL = ((320, 240), (320, 480))
LARGE = ((1024, 600), (800, 1280), (1113, 707), (1920, 790))


def _cards():
    out = {}
    for d in sorted(SEEDS.glob("*.moy")):
        man = json.loads((d / "manifest.json").read_text())
        ven = man.get("moybyte", {})
        # (not one its release compiles, nor one that needs more than a console has to be opened)
        if not ven.get("fixture") and man.get("runtime") != "wasm" and not man.get("needs"):
            out[d.name] = ven.get("type")
    return out


CARDS = _cards()
MOVING = sorted(n for n in CARDS if (SEEDS / n / "living.json").exists())


def _console(tmp_path, size):
    large = {"windowed": True, "panel_diagonal_in": 7.0, "font_scale": 1} if size in LARGE else {}
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, **large)
    for name in CARDS:
        if not Path(ws.carts_root, name).exists():
            shutil.copytree(SEEDS / name, Path(ws.carts_root, name))
    ws.carts.rescan()
    for c in ws.carts.all:
        ws.consent.record(c.get("id"), c.get("permissions") or [])
    if large:
        ws.home.open_desk()
    ws.pointer.visible = False
    return ws, make_drv(ws)


def _cart(ws, name):
    return next(c for c in ws.carts.all if str(c.get("path")).endswith("/" + name))


def _frames(ws, drv, n):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(1 / 30)


@pytest.mark.parametrize("size", SMALL + LARGE)
def test_no_official_cart_stops_over_its_screen(tmp_path, size):
    ws, drv = _console(tmp_path, size)
    stopped = {}
    for name, kind in CARDS.items():
        if kind in ("wallpaper", "theme"):
            continue
        ws.open(_cart(ws, name))
        _frames(ws, drv, 20)
        if ws.cart_error is not None:
            stopped[name] = ws.cart_error
        ws.cart_error = None
        ws.home.go_home()
        _frames(ws, drv, 2)
    assert not stopped


@pytest.mark.parametrize("name", MOVING)
@pytest.mark.parametrize("size", LARGE)
def test_a_moving_wallpaper_shows_its_picture_and_plays(tmp_path, capsys, size, name):
    """...its picture fills the desk on a screen nobody drew it for, and Play shows one too."""
    ws, drv = _console(tmp_path, size)
    cart = _cart(ws, name)
    ws.open(cart)
    _frames(ws, drv, 4)
    assert ws.look.wallpaper_id == cart["id"]
    pix = ws.wallpaper.picture_pixels(ws.sys_canvas)
    assert pix is not None and len(pix) == size[0] * size[1] and len(set(bytes(pix))) > 30
    ws.open_in_editor(cart)
    _frames(ws, drv, 3)
    ws.editor_app.leave()
    _frames(ws, drv, 6)
    assert ws.cart_error is None and "error" not in capsys.readouterr().out
    drawn = memoryview(ws.run.canvas._buf).cast("B").cast("H").tolist()
    assert len(set(drawn)) > 8 and max(drawn.count(v) for v in set(drawn)) < len(drawn) / 2


@pytest.mark.parametrize("name", MOVING)
def test_a_screen_too_small_for_one_says_so(tmp_path, name):
    ws, drv = _console(tmp_path, (320, 240))
    cart = _cart(ws, name)
    was = ws.look.wallpaper_id
    assert moy_store_base.screen_why(cart, (320, 240), True)
    ws.open(cart)
    _frames(ws, drv, 2)
    assert ws.look.wallpaper_id == was and ws.cart is None and ws.notice_up[2] == "warn"
