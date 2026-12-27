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
FILL, CIRCLE, WAVE, POLY, TEXT = 0, 2, 6, 7, 8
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


def draw(f, box=(0, 0, W, H), buf=None):
    buf = bytearray(W * H * 2) if buf is None else bytearray(buf)
    assert g.drawing(buf, W, H, f, 0, *box) >= 0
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
