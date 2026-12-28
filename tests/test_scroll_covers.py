"""A page of covers scrolled moves the last frame's pixels, the focused card with its ring among them,
and a cover that arrives on the way is drawn where the move takes it: every frame is held to the page
drawn whole, and all but a few of them move (`moy_ui_api_shift_over`, `moy_ui_api_card_piece`)."""
import ctypes
import os
import sys

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__))]

from runtime.ui_draw import _C  # noqa: E402
from test_app_page_rest import _open  # noqa: E402

PY = '''s = ui.state(art=ui.model("name", name="", pic=ui.IMAGE))
ui.app("Covers", icon="calc")


def go(row):
    pass


def drawing(k):
    import moy_carts
    b = moy_carts.encode_moyimg(24, 24, bytes((k * 7 + x // 5 + y // 3) % 60 + 1 for y in range(24) for x in range(24)))
    return b.encode() if isinstance(b, str) else b


def opened():
    for k in range(30):
        ui.pictures.put("c%d" % k, data=drawing(k))
        s.art.put(dict(name="Cover %d" % k, pic=ui.image.WHICH))


def again(k, ink):
    ui.pictures.put("c%d" % k, data=drawing(ink))


ui.action("go", "Go", go, takes="row")
ui.hook("opened", opened)


def build():
    with ui.page("Covers"):
        with ui.cards("art", w=300, h=260):
            ui.card("go", label="{.name}", image=".pic", icon="star")
'''


class Lender:
    """The console's covers, one each time it is asked."""
    gen = 1

    def picture(self, key, size):
        k = int(key[1:])
        return type("Cover", (), dict(w=20, h=20, pix=bytes((k * 31 + i // 80) & 255 for i in range(800))))()


@pytest.fixture(params=["own", "cart"])
def covers(tmp_path, request, monkeypatch):
    from runtime import uitree_pics
    was = uitree_pics.PicEngine.__init__
    monkeypatch.setattr(uitree_pics.PicEngine, "__init__",
                        lambda self, app, x, files, covers=None: was(self, app, x, files, Lender()))
    opened = _open(tmp_path, "python", True, text=PY.replace("WHICH", request.param + '("c%d" % k)'))
    ws, drv = next(opened)
    ws.wm.full_key()
    ws.pointer.visible = False
    for _ in range(80):
        drv.frame(1 / 30)
    yield ws, drv, ws.run.player.tree.engine
    for _ in opened:
        pass


class Gate:
    """The covers' decoding, one when the test says."""

    def __init__(self, engine):
        self.x, self.step, self.left, self.came = engine.pics.x, engine.pics.x.pics_step, 1 << 30, 0
        self.x.pics_step = self

    def __call__(self):
        if self.left <= 0:
            return False
        got = self.step()
        self.left -= got
        self.came += got
        return got


def _share(engine, area):
    """The share of the page the last frame drew: 1 where it moved none of them."""
    out, ctx = (ctypes.c_int32 * 96)(), engine._ui.ctx
    n = _C.lib.moy_ui_api_floor((ctypes.c_uint8 * len(ctx)).from_buffer(ctx), out, 24)
    return 1 if n < 0 else sum(out[4 * i + 2] * out[4 * i + 3] for i in range(n)) / area


def _swipe(ws, drv, engine, gate, frames, each, change=None):
    """A swipe up and down, a cover let in every `each` frames: how much of the page each
    frame drew, by whether one came, the picture held to the page drawn whole."""
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    face, drew = ws.run.player.face, {False: [], True: []}
    ys = [y + h * 4 // 5 - 11 * k for k in range(frames)]
    ys += ys[::-1]
    for k, at in enumerate(ys):
        gate.left = 1 if each and k % each == 0 else 0
        came = gate.came
        if change:
            change(k)
        (drv.touch_drag if k else drv.touch)(x + w // 2, at)
        drv.frame(1 / 30)
        if k > 3 and k != frames and k % 3:    # (the frame after a check follows one drawn whole)
            drew[gate.came > came].append(_share(engine, w * h))
        gate.left = 0
        held = bytes(drv.rgb888())
        if k % 3 == 2:                      # (a picture of two moves or three on the one before)
            face.holds = lambda cv: False
            face.owe()
            ws.mark_dirty()
            drv.frame(0)
            del face.holds
            assert held == bytes(drv.rgb888()), k
    drv.touch_up()
    return drew


def test_the_focused_card_moves_with_the_rest(covers):
    ws, drv, engine = covers
    gate = Gate(engine)
    engine.pics.budget = 1 << 23                # room for all of them
    drv.press("down")
    _swipe(ws, drv, engine, gate, 30, 1)        # the covers it passes come
    for _ in range(60):
        drv.frame(1 / 30)
    drew = _swipe(ws, drv, engine, gate, 30, 0)
    assert not drew[True] and max(drew[False]) < 0.2, drew


def test_a_cover_that_arrives_is_drawn_where_the_scroll_takes_it(covers):
    ws, drv, engine = covers
    from runtime import uitree
    gate = Gate(engine)

    def change(k):
        if k % 5 == 1:                      # a cover the app draws anew, in view or not
            engine.run(ws.run.player.ns["again"], k % 9, k, action="console")
            uitree.commit(engine)
    engine.pics.budget = 300 * 260 * 2 * 7       # fewer than a swipe passes: they go, and come again
    drew = _swipe(ws, drv, engine, gate, 30, 2, change)
    came = sorted(drew[True])                   # (one the app put anew draws the page whole)
    assert len(came) > 1 and came[len(came) // 2] < 0.4, drew
