"""A drawing (native/moy_gfx/moy_backdrop.h's MSHP): a picture of shapes, and
the box in which two of them differ redrawn alone."""

import os
import random
import struct
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import gfx_binding as g  # noqa: E402

W, H = 120, 80
FILL, CIRCLE, WAVE, POLY, TEXT, MOVE = 0, 2, 6, 7, 8, 9
SANS_BOLD = 1
SMOOTH, FINE = 0, 3


def shape(kind, at, *stops, mode=SMOOTH, alpha=255):
    out = struct.pack("<BBBBBB", kind, mode, 0, alpha, len(stops), len(at))
    for i, c in enumerate(stops):
        out += struct.pack("<h3B", 1000 * i // max(1, len(stops) - 1), *c)
    return out + struct.pack("<%dh" % len(at), *at)


def scene(x, *more):
    return b"MSHP\1" + bytes((20, 30, 40)) + shape(FILL, (), (10, 20, 60), (200, 180, 160), mode=FINE) + \
        shape(POLY, (100, 900, 500, 300, 900, 900), (60, 120, 60)) + shape(CIRCLE, (x, 250, 150), (250, 200, 90)) + \
        b"".join(more)


def draw(f, box=(0, 0, W, H), buf=None, t=0):
    buf = bytearray(W * H * 2) if buf is None else bytearray(buf)
    assert g.drawing(buf, W, H, f, 0, *box, t=t) >= 0
    return bytes(buf)


def test_what_moved_redrawn_alone_is_the_whole_drawing_drawn_again():
    a, b = scene(300), scene(420)
    box = g.drawing_moved(a, b, W, H)
    assert 0 < (box[2] - box[0]) * (box[3] - box[1]) < W * H // 2
    assert draw(b, box, draw(a)) == draw(b) != draw(a)
    same = g.drawing_moved(a, a, W, H)
    assert same[0] >= same[2] or same[1] >= same[3]


def test_a_wave_is_whole_in_every_box_about_its_curve():
    """A box above its curve draws none of it, and one the curve only swings into past its points does."""
    rng = random.Random(7)
    for _ in range(60):
        n = rng.randint(2, 8)
        at = [v for i in range(n) for v in (1000 * i // (n - 1), rng.randint(100, 900))]
        f = b"MSHP\1\0\0\0" + shape(WAVE, at, (250, 250, 250))
        want = draw(f)
        for _ in range(6):
            y0 = rng.randrange(H - 1)
            y1, x0 = min(H, y0 + rng.randint(1, 12)), rng.randrange(W - 8)
            got = draw(f, (x0, y0, x0 + 8, y1))
            for y in range(y0, y1):
                k = (y * W + x0) * 2
                assert got[k:k + 16] == want[k:k + 16], (at, y0, y1, x0)


def test_drawings_of_other_shapes_differ_whole():
    assert g.drawing_moved(scene(300), scene(300, shape(CIRCLE, (1, 1, 1), (1, 1, 1))), W, H) is None


@pytest.mark.parametrize("cut", (4, 7, 9, 20, 41))
def test_a_file_cut_short_draws_nothing(cut):
    buf = bytearray(b"\x5a" * (W * H * 2))
    assert g.drawing(buf, W, H, scene(300)[:cut], 0, 0, 0, W, H) == -1
    assert buf == b"\x5a" * (W * H * 2)


def test_a_fine_paint_keeps_a_rows_mean_colour_past_rgb565():
    """A colour the glass has no word for: over a row its pixels average it, each a step away at most."""
    want = (18, 22, 27)
    px = memoryview(draw(b"MSHP\1\0\0\0" + shape(FILL, (), want, want, mode=FINE))).cast("H")
    rows = px[:W * 4]
    for shift, bits, c in ((11, 5, want[0]), (5, 6, want[1]), (0, 5, want[2])):
        seen = [(v >> shift & (1 << bits) - 1) * 255 / ((1 << bits) - 1) for v in rows]
        assert abs(sum(seen) / len(seen) - c) < 1.2 and max(seen) - min(seen) <= 255 / ((1 << bits) - 1) + 0.1


def words(text, x=500, align=1, size=300, face=SANS_BOLD):
    return shape(TEXT, (x, 600, size, align, face) + tuple(text.encode("latin-1")), (250, 250, 250))


def test_words_stand_in_a_drawing_where_they_are_aligned():
    plain = draw(scene(300))

    def across(align):
        f = memoryview(draw(scene(300, words("21\xb0", align=align)))).cast("H")
        p = memoryview(plain).cast("H")
        at = [i % W for i in range(W * H) if f[i] != p[i]]
        return min(at), max(at)
    left, mid, right = across(0), across(1), across(2)
    assert left[0] >= W // 2 - 1 and right[1] <= W // 2 + 1 and mid[0] < W // 2 < mid[1]


def test_words_that_change_are_redrawn_alone():
    a, b = scene(300, words("14:02")), scene(300, words("14:03"))
    box = g.drawing_moved(a, b, W, H)
    assert 0 < (box[2] - box[0]) * (box[3] - box[1]) < W * H // 2
    assert draw(b, box, draw(a)) == draw(b) != draw(a)


def test_words_in_swapped_pixels_are_the_same_words():
    f, buf = scene(300, words("Hi")), bytearray(W * H * 2)
    assert g.drawing(buf, W, H, f, 1, 0, 0, W, H) >= 0
    buf[0::2], buf[1::2] = buf[1::2], buf[0::2]
    assert bytes(buf) == draw(f)


@pytest.mark.parametrize("bad", (words(""), words("x" * 41), words("x", face=99), words("x", size=32000), words("x", size=-9)))
def test_words_out_of_measure_draw_nothing(bad):
    buf = bytearray(draw(scene(300)))
    was = bytes(buf)
    rc = g.drawing(buf, W, H, scene(300, bad), 0, 0, 0, W, H)
    assert rc == -1 or bytes(buf) == was


def move(n, x=0, y=0, vx=0, vy=0, sx=0, sy=0, sway=0, every=0, turn=0, clip=(0, 0, 0, 0)):
    return shape(MOVE, (n, x, y, vx, vy, sx, sy, sway, every, turn) + clip, (0, 0, 0))


def test_a_move_carries_its_shapes_and_no_other():
    """(vx, vy) is a second's way in tenths of the drawing's thousandths."""
    drop, rest = shape(CIRCLE, (100, 200, 50), (250, 250, 250)), shape(CIRCLE, (800, 700, 90), (90, 20, 20))
    f = scene(300, move(1, vx=500, vy=1000), drop, rest)
    there = scene(300, shape(CIRCLE, (200, 400, 50), (250, 250, 250)), rest)
    assert draw(f, t=2000)[:] == draw(scene(300, move(1, x=100, y=200), drop, rest)) == draw(there)
    assert draw(f) == draw(scene(300, drop, rest))


def test_a_move_with_a_clip_shows_in_it_alone():
    drop = shape(CIRCLE, (100, 200, 100), (250, 250, 250))
    f, bare = scene(300, move(1, vx=500, clip=(100, 0, 200, 1000)), drop), draw(scene(300))
    whole = draw(scene(300, move(1, vx=500), drop), t=500)
    for y in range(H):
        for x0, x1, want in ((0, W // 10, bare), (W // 10, W // 5, whole), (W // 5, W, bare)):
            a, b = (y * W + x0) * 2, (y * W + x1) * 2
            assert draw(f, t=500)[a:b] == want[a:b]


def test_a_move_with_a_loop_comes_round_and_one_that_sways_comes_back():
    drop = shape(CIRCLE, (100, 200, 50), (250, 250, 250))
    f = scene(300, move(1, vy=1000, sy=500), drop)
    assert draw(f, t=5000) == draw(f) != draw(f, t=2500)
    f = scene(300, move(1, sway=100, every=20), drop)
    assert draw(f, t=2000) == draw(f) == draw(f, t=1000)
    assert draw(f, t=500) == draw(scene(300, move(1, x=100), drop))
    assert draw(scene(300, move(1, sway=100, every=20, turn=250), drop)) == draw(f, t=500)
    f = scene(300, move(1, y=100, vx=-300, vy=1000, sy=500), drop)     # its way across begins anew with each fall
    assert draw(f, t=4500) == draw(f, t=9500) != draw(f, t=500)


def test_a_drift_redrawn_in_its_boxes_is_the_whole_drawing_drawn_again():
    rng = random.Random(5)
    for _ in range(40):
        more = []
        for _ in range(rng.randint(1, 12)):
            more.append(move(rng.randint(1, 2), rng.randint(-200, 900), rng.randint(-200, 900), rng.randint(-900, 9000),
                             rng.randint(-900, 30000), rng.choice((0, 1100)), rng.choice((0, 1200)),
                             rng.choice((0, 40)), rng.randint(5, 60), rng.randint(0, 999),
                             rng.choice(((0, 0, 0, 0), (100, 100, 700, 800)))))
            x, y = rng.randint(0, 300), rng.randint(0, 300)
            more.append(shape(CIRCLE, (x, y, 30), (250, 250, 250), alpha=rng.choice((120, 255))))
            more.append(shape(POLY, (x, y, x + 20, y, x - 20, y + 200, x - 40, y + 200), (160, 170, 230), alpha=150))
        f = scene(300, *more)
        t = rng.randint(0, 4000000)
        buf, most = draw(f, t=t), rng.choice((1, 4, 16))
        for _ in range(4):
            to = t + rng.randint(1, 90)
            boxes = g.drawing_drift(f, W, H, t, to, most)
            assert len(boxes) <= most
            now, buf = g.drawing_place(f, W, H, to), bytearray(buf)
            for a in boxes:
                g.drawing_at(buf, W, H, f, 0, now, a)
            assert buf == draw(f, t=to)
            t = to


def test_a_drawing_without_moves_never_drifts():
    assert g.drawing_drift(scene(300), W, H, 0, 5000) == []


def test_a_change_under_way_is_redrawn_where_it_stands_then():
    drop = shape(CIRCLE, (100, 200, 50), (250, 250, 250))
    a = scene(300, move(1, vx=900), drop)
    b = scene(300, move(1, vx=900), shape(CIRCLE, (100, 200, 60), (50, 250, 250)))
    box = g.drawing_moved(a, b, W, H, t=3000)
    assert 0 < (box[2] - box[0]) * (box[3] - box[1]) < W * H // 4
    assert draw(b, box, draw(a, t=3000), t=3000) == draw(b, t=3000)


def test_what_lies_under_quick_shapes_is_a_picture_of_its_own():
    """A slow cloud is under them, and where they may come holds every place they are at."""
    def circle(x, y, r=40):
        return shape(CIRCLE, (x, y, r), (250, 250, 250))
    slow, still = move(1, vx=3, sx=1200) + circle(-100, 200), circle(500, 500)
    rng = random.Random(3)
    for _ in range(30):
        m = move(1, rng.randint(0, 300), rng.randint(0, 300), rng.randint(-3000, 3000), rng.randint(500, 9000),
                 rng.choice((0, 700)), rng.choice((0, 800)), rng.choice((0, 50)), rng.randint(9, 40), rng.randint(0, 999))
        f = scene(300, slow, still, m, circle(rng.randint(0, 400), rng.randint(-200, 400)))
        placed = g.drawing_place(f, W, H, 0)
        first, box = g.drawing_quick(f, W, H, placed)
        assert first == len(placed) // 20 - 1
        for t in range(0, 20000, 170):
            x0, y0, x1, y1 = struct.unpack("<4h", g.drawing_place(f, W, H, t)[-8:])
            if x0 < x1 and y0 < y1:
                assert box[0] <= x0 and box[1] <= y0 and box[2] >= x1 and box[3] >= y1, (t, box, (x0, y0, x1, y1))
    assert g.drawing_quick(scene(300, slow), W, H, g.drawing_place(scene(300, slow), W, H, 0))[0] == 4
