"""A card's and a picture's `image=` on the C engine: the front decodes the
picture off the frame (`uitree_pics.PicEngine`, on the console's idle step)
and draws it into the card's tile, clipped to the page's room; the icon tile
shows while it has none."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

import uitree_parity as P  # noqa: E402


def _colours(f):
    return {bytes(f.buf[i:i + 2]) for i in range(0, len(f.buf), 2)}


@pytest.fixture(params=["built", "compiled"])
def compiled(request, monkeypatch):
    """The fixture's page built, or loaded compiled (tools/uitree_compile.py)."""
    if request.param == "compiled":
        import uitree_aot
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import uitree_compile as UC
        monkeypatch.setattr(uitree_aot, "BLOBS", UC.compile_modules(["uitree_cards_pics"]).pages)
    return request.param


def test_a_cards_page_draws_its_pictures(compiled):
    import uitree_c
    import uitree_cards_pics as F
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, F.layer(uitree_c.CEngine), cart=True)
    frames = P.frames("tdeck_320x240_fs1_dark", P.Surface(opened), ["idle:40"])
    app = seen["app"].engine
    assert app.pics.stats["decoded"] == 4, app.pics.stats      # three cards' and the picture's
    assert not app.idle_owed            # settled: nothing owed, no frame asked for
    # the settled opening shows them: one colour a picture
    for c in F.COLOURS:
        v = (c[0] >> 3) << 11 | (c[1] >> 2) << 5 | c[2] >> 3
        assert {bytes((v >> 8, v & 255)), bytes((v & 255, v >> 8))} & _colours(frames[0]), c


def test_a_picture_the_app_draws_is_drawn_at_the_cards_size_and_let_go_with_it():
    """`ui.pictures.put(KEY, render=FN)`: the engine asks the app for the
    picture at the card's size on its idle step, copies the layer it answers
    and gives the layer back at once; a put again lets the copy go."""
    import uitree_c
    import uitree_cards_drawn as F
    seen = {}

    def opened(ws):
        F.CANVAS[0] = ws.sys_canvas
        seen["app"] = P.host(ws, F.layer(uitree_c.CEngine), cart=True)
    frames = P.frames("tdeck_320x240_fs1_dark", P.Surface(opened), ["idle:40"])
    app = seen["app"].engine
    assert app.pics.stats["decoded"] == 3, app.pics.stats
    assert len({(w, h) for _ink, w, h in F.DRAWN}) == 1, F.DRAWN    # every card's one size
    _ink, w, h = F.DRAWN[0]
    assert len(F.LAYERS[0]._buf) < w * h * 2, "the layer went back once copied"
    assert app.pics.held("own:d0", w, h)[:3] == (w, h, w * h * 2)
    n = len(F.DRAWN)
    assert app.pics.forget_own("d0") and app.pics.idle_owed         # its pixels stand till the next are there
    assert app.pics.idle_step() and len(F.DRAWN) == n + 1


def test_a_flowing_pages_pictures_end_over_its_hints_band():
    """A card the handheld's band cuts draws its picture down to the band
    and no further: the band's rows hold no picture's ink."""
    import uitree_c
    import uitree_cards_drawn as F
    seen = {}
    was = F.INKS
    F.INKS = (8, 11, 12) * 4

    def opened(ws):
        F.CANVAS[0] = ws.sys_canvas
        seen["app"] = P.host(ws, F.layer(uitree_c.CEngine), cart=True)
    try:
        frames = P.frames("tdeck_320x240_fs1_dark", P.Surface(opened), ["idle:40"])
    finally:
        F.INKS = was

    def band(f):
        w = f.w
        return {bytes(f.buf[i:i + 2]) for i in range((f.h - 20) * w * 2, f.h * w * 2, 2)}
    assert seen["app"].engine.pics.stats["decoded"] >= 6
    assert band(frames[-1]) == band(frames[0])



def test_the_pictures_a_page_shows_arrive_one_a_frame():
    """A picture a card in view waits for is decoded one a frame, before the
    frame paints, not after the idle branch's wait: the page settles with
    all four of its pictures within two frames a picture."""
    import uitree_c
    import uitree_cards_pics as F
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, F.layer(uitree_c.CEngine), cart=True)
    P.frames("tdeck_320x240_fs1_dark", P.Surface(opened), ["idle:9"])
    app = seen["app"].engine
    assert app.pics.stats["decoded"] == 4, app.pics.stats
    assert not app.view_owed


def test_pictures_that_land_together_share_a_paint(monkeypatch):
    """A page's first picture is shown as it lands, those after it at most
    every SHOW_MS, and the last with nothing left owed: a paint of the page
    costs more than a picture does."""
    import uitree_app as A
    now = [1000]
    monkeypatch.setattr(A, "_ticks_ms", lambda: now[0])

    class Pics:
        owed = 6
        idle_owed = property(lambda self: self.owed > 0)

        def idle_step(self):
            self.owed -= 1
            return True
    app = A.Engine.__new__(A.Engine)
    marks = []
    app._damage = type("D", (), {"all": lambda self: marks.append(now[0])})()
    app.pics = Pics()
    shown = []
    for _ in range(6):
        shown.append(app.idle_step())
        now[0] += A.SHOW_MS * 2 // 5
    assert shown == [True, False, False, True, False, True]
    assert len(marks) == 3
    app.pics.idle_step = lambda: False
    assert not app.idle_step(), "nothing landed: no paint is asked for"


def test_a_drawing_stands_whole_in_its_tile_letterboxed():
    """A drawing of another aspect than its card's tile is decoded at its
    own aspect inside the tile, never cropped to fill it."""
    import moy_carts
    import uitree as S
    import uitree_pics
    blob = moy_carts.encode_moyimg(96, 96, bytes([1]) * (96 * 96))
    # the engine the put runs as, in a handler (its run rules take the put): its pictures its own
    app = type("App", (), {"gate": lambda self, op, k: None})()
    was, S._NOW.app = S._NOW.app, app
    try:
        S.pictures.put("t_square", data=blob.encode() if isinstance(blob, str) else blob)
    finally:
        S._NOW.app = was
    import uitree_c
    eng = uitree_pics.PicEngine(app, uitree_c._New(), None)
    eng.budget = 1 << 20
    assert not eng.peek(S.image.own("t_square"), 152, 112)
    assert eng.idle_step()
    assert eng.held(S.image.own("t_square"), 152, 112)[:3] == (112, 112, 112 * 112 * 2)


def test_a_picture_key_is_its_apps_alone():
    """Two apps of one console put one key: each reads its own picture and
    its own gen, and a put outside a handler is refused (S06)."""
    import pytest
    import uitree as S
    a, b = (type(n, (), {"gate": lambda self, op, k: None})() for n in "AB")
    was = S._NOW.app
    try:
        S._NOW.app = a
        S.pictures.put("cover:x", data=b"a")
        S._NOW.app = b
        S.pictures.put("cover:x", data=b"b")
        S.pictures.put("cover:x", data=b"b2")
    finally:
        S._NOW.app = was
    assert S.pictures.source(a, "cover:x") == ("bytes", b"a")
    assert S.pictures.source(b, "cover:x") == ("bytes", b"b2")
    assert (S.pictures.gen_of(a, "cover:x"), S.pictures.gen_of(b, "cover:x")) == (1, 2)
    with pytest.raises(S.UIError, match="S06"):
        S.pictures.put("cover:x", data=b"c")


def test_a_dropped_picture_leaves_nothing_and_its_key_used_again_is_another():
    """An app that names every picture afresh holds the ones it has; a card
    that drew a key's last picture is told by the key's next (`gen_of`)."""
    import uitree as S
    a = type("A", (), {"gate": lambda self, op, k: None})()
    was = S._NOW.app
    S._NOW.app = a
    try:
        for i in range(50):
            S.pictures.put("cover:%d" % i, data=b"png")
            S.pictures.drop("cover:%d" % i)
        S.pictures.drop("cover:never")
        assert not a.own_pics[0] and not a.own_pics[1]
        gens = []
        for _ in range(3):
            S.pictures.put("cover:x", data=b"png")
            gens.append(S.pictures.gen_of(a, "cover:x"))
            S.pictures.drop("cover:x")
            assert S.pictures.gen_of(a, "cover:x") == 0
        assert len(set(gens)) == 3 and 0 not in gens
    finally:
        S._NOW.app = was
