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


STEPS = ((11, 5), (5, 6), (0, 5))


@pytest.mark.parametrize("layers", (1, 4, 8, 12))
@pytest.mark.parametrize("alpha", (6, 16, 40))
@pytest.mark.parametrize("mode", (SMOOTH, FINE))
def test_faint_shapes_on_one_place_add_up_to_their_mix(layers, alpha, mode):
    """What a soft shadow or a glow is made of: the mean of each 4x4 stands by the exact mix whatever the
    number of layers, in each channel alike, and no pixel far from it, so no ring and no tint shows."""
    rng = random.Random(5)
    pairs = [((240, 240, 248), (20, 20, 40)), ((200, 200, 200), (0, 0, 0)), ((16, 20, 40), (255, 250, 240))]
    pairs += [tuple(tuple(rng.randrange(256) for _ in range(3)) for _ in range(2)) for _ in range(40)]
    tint = [0.0, 0.0, 0.0]
    for ground, ink in pairs:
        ink = ink if mode == FINE else tuple((v >> 8 - n) * 255 / ((1 << n) - 1) for v, (_, n) in zip(ink, STEPS))
        px = memoryview(draw(b"MSHP\1\0\0\0" + shape(FILL, (), ground)
                             + shape(FILL, (), [round(v) for v in ink], mode=mode, alpha=alpha) * layers)).cast("H")
        for k, (shift, bits) in enumerate(STEPS):
            top = (1 << bits) - 1
            seen = [px[y * W + x] >> shift & top for y in range(4) for x in range(4)]
            want = ground[k] >> 8 - bits
            for _ in range(layers):
                want += (ink[k] * top / 255 - want) * alpha / 255
            assert abs(sum(seen) / 16 - want) < 0.6 and max(abs(v - want) for v in seen) < 2.6, (ground, ink, k)
            tint[k] += (sum(seen) / 16 - want) / len(pairs)
    assert max(abs(v) for v in tint) < 0.12, tint


def test_a_moved_glow_redrawn_alone_meets_what_stands_about_it():
    """The order is the place's and the shape's in its list, not the box's."""
    def lit(x):
        return scene(300, *(shape(CIRCLE, (x, 500, 40 + 40 * i), (255, 240, 200), mode=FINE, alpha=20)
                            for i in range(8)))
    a, b = lit(350), lit(400)
    box = g.drawing_moved(a, b, W, H)
    assert box[2] - box[0] < W and draw(b, box, draw(a)) == draw(b) != draw(a)
    buf = bytearray(W * H * 2)
    assert g.drawing(buf, W, H, b, 1, 0, 0, W, H) >= 0
    buf[0::2], buf[1::2] = buf[1::2], buf[0::2]
    assert bytes(buf) == draw(b)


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
        assert first == len(placed) // g._PLACED - 1
        for t in range(0, 20000, 170):
            x0, y0, x1, y1 = struct.unpack("<4h", g.drawing_place(f, W, H, t)[-8:])
            if x0 < x1 and y0 < y1:
                assert box[0] <= x0 and box[1] <= y0 and box[2] >= x1 and box[3] >= y1, (t, box, (x0, y0, x1, y1))
    assert g.drawing_quick(scene(300, slow), W, H, g.drawing_place(scene(300, slow), W, H, 0))[0] == 4


EASE = 10


def ease(n, ms, *turn):
    return shape(EASE, (n, ms) + (turn or (0, 0, 0, 0)), (0, 0, 0))


def circle(x, y, r=60, c=(250, 250, 250), alpha=255):
    return shape(CIRCLE, (x, y, r), c, alpha=alpha)


def test_an_eased_shape_goes_from_here_to_there_and_stays():
    a, b = circle(200, 500), circle(600, 500, 100, alpha=155)
    f = scene(300, ease(1, 1000), a, b, circle(800, 200))
    assert draw(f) == draw(scene(300, a, circle(800, 200)))
    assert draw(f, t=500) == draw(scene(300, circle(400, 500, 80, alpha=205), circle(800, 200)))
    assert draw(f, t=1000) == draw(f, t=99999) == draw(scene(300, b, circle(800, 200)))


def test_an_eased_shape_s_colour_goes_with_it():
    f = scene(300, ease(1, 1000), circle(500, 500, 300, (0, 0, 0)), circle(500, 500, 300, (248, 0, 0)))
    at = (H // 2 * W + W // 2) * 2
    red = [struct.unpack_from("<H", draw(f, t=t), at)[0] >> 11 for t in range(0, 1001, 100)]
    assert red[0] == 0 and red[-1] == 31 and red == sorted(red) and 14 <= red[5] <= 16


def test_shapes_that_go_a_little_way_step_at_the_same_moments():
    """Ways of 1 to 4 pixels: half a pixel a step, no shape at a time of its own, so other frames draw none."""
    px = 1000 / W
    f = scene(300, ease(4, 1000), *(circle(round(200 + k * px * i), 200 * i) for i in (1, 2, 3, 4) for k in (0, 1)))
    was, steps = g.drawing_place(f, W, H, 0), []
    for t in range(1, 1001):
        now = g.drawing_place(f, W, H, t)
        if g.drawing_drift(f, W, H, t - 1, t, 8, was):
            steps.append(t)
        was = now
    assert 2 <= len(steps) <= 8 and steps[-1] == 1000, steps


def test_what_can_not_ease_stands_and_is_the_other_when_the_time_is_up():
    a, b = circle(200, 500), shape(POLY, (100, 100, 200, 100, 200, 200), (9, 200, 9))
    f = scene(300, ease(1, 1000), a, b)
    assert draw(f) == draw(f, t=990) == draw(scene(300, a))
    assert draw(f, t=1000) == draw(scene(300, b))


def test_a_shape_goes_round_by_its_angle():
    """A quarter round a circle half as high as wide: its bow, and no straight way across."""
    f = scene(300, ease(1, 900, 500, 500, 500 * W // H, 900), circle(700, 500, 40))
    assert draw(f) == draw(scene(300, circle(700, 500, 40)))
    x0, y0, x1, y1 = struct.unpack("<4h", g.drawing_place(f, W, H, 900)[-8:])
    assert abs((x0 + x1) / 2 - W / 2) <= 1 and abs((y0 + y1) / 2 - (H / 2 + .2 * W / 2 * W / H)) <= 1
    x0, y0, x1, y1 = struct.unpack("<4h", g.drawing_place(f, W, H, 450)[-8:])
    assert abs((x0 + x1) / 2 - (W / 2 + .2 * W * .707)) <= 1.5


def test_an_ease_redrawn_in_its_boxes_is_the_whole_drawing_drawn_again():
    rng = random.Random(8)
    for _ in range(60):
        def one(kind):
            c, alpha = tuple(rng.randint(0, 255) for _ in range(3)), rng.choice((90, 255))
            at = [rng.randint(0, 900) for _ in range(2)]
            more = {CIRCLE: [40], 3: [90, 50], 4: [200, 120, 20], 5: [90, rng.randint(0, 90), rng.randint(100, 300)],
                    POLY: [rng.randint(0, 900) for _ in range(6)]}[kind]
            return shape(kind, at + more, c, alpha=alpha)
        more, n = [], 0
        for _ in range(rng.randint(1, 4)):
            if rng.random() < .3:
                more += [ease(1, rng.randint(1, 600), rng.randint(200, 800), rng.randint(200, 800), rng.randint(200, 2000),
                              rng.randint(-1800, 1800)), one(rng.choice((CIRCLE, 3, 4, 5, POLY)))]
            else:
                k = rng.choice((CIRCLE, 3, 4, 5, POLY))
                more += [ease(1, rng.randint(1, 600)), one(k), one(k)]
            more.append(circle(rng.randint(0, 900), rng.randint(0, 900), 30))
            n += 2
        f = scene(300, *more)
        placed = g.drawing_place(f, W, H, 0)
        assert len(placed) == g._PLACED * (3 + n)
        assert g.drawing_quick(f, W, H, placed)[0] == len(placed) // g._PLACED
        first, box = g.drawing_quick(f, W, H, placed, eased=True)
        assert first == 3
        t, buf = 0, draw(f)
        while t < 700:
            to = t + rng.randint(1, 90)
            now, buf = g.drawing_place(f, W, H, to), bytearray(buf)
            for a in g.drawing_drift(f, W, H, t, to, 8):
                g.drawing_at(buf, W, H, f, 0, now, a)
            assert buf == draw(f, t=to)
            for i in range(first, len(now) // g._PLACED, 2):
                x0, y0, x1, y1 = struct.unpack("<4h", now[g._PLACED * i + g._PLACED - 8:g._PLACED * (i + 1)])
                if x0 < x1 and y0 < y1:
                    assert box[0] <= x0 and box[1] <= y0 and box[2] >= x1 and box[3] >= y1
            t = to


def test_the_next_pose_begins_where_the_last_one_ended():
    a, b, c = (circle(x, 500) for x in (200, 300, 500))
    one, two = scene(300, ease(1, 250), a, b), scene(300, ease(1, 250), b, c)
    assert (lambda q: q[0] >= q[2])(g.drawing_moved(one, two, W, H, t=250, b0=250))
    box = g.drawing_moved(one, two, W, H, t=100, b0=100)
    assert 0 < (box[2] - box[0]) * (box[3] - box[1]) < W * H // 4


@pytest.mark.parametrize("bad", [(ease(2, 100), circle(1, 1), circle(2, 2), circle(3, 3)), (ease(1, 100), circle(1, 1)),
                                 (ease(-1, 100),), (ease(1, 100), circle(1, 1), move(1)), (ease(300, 9),)])
def test_an_ease_short_of_its_shapes_is_no_drawing(bad):
    assert g.drawing(bytearray(W * H * 2), W, H, scene(300, *bad), 0, 0, 0, W, H) == -1


@pytest.mark.parametrize("late", (-60, 0, 40))
def test_a_next_pose_is_painted_in_the_places_that_differ_alone(late):
    """Poses that come before the last has arrived, as it does and after: what moved, jumped, turned or fades."""
    rng = random.Random(late)

    def pose(k):
        at = lambda i: circle(200 + 300 * (i % 2), 200 + 40 * i, 60, (250, 60 * (i % 4), 90))
        eye = circle(700 + 60 * (k // 2 % 2), 300, 20, (20, 20, 90))
        return scene(300, ease(3, 200), at(k), at(k + 1), eye, eye, circle(900, 800, 30), circle(900, 800, 30),
                     ease(1, 200, 600, 700, 500, 300), circle(680, 700, 25, (200, 40, 40)))
    a = pose(0)
    buf, was = bytearray(draw(a)), g.drawing_place(a, W, H, 0)
    for k in range(1, 9):
        for t in (rng.randint(20, 90), 130, 200 + late):
            for box in g.drawing_drift(a, W, H, 0, t, 24, was):
                g.drawing_at(buf, W, H, a, 0, g.drawing_place(a, W, H, t), box)
            was = g.drawing_place(a, W, H, t)
            assert buf == draw(a, t=t)
        b = pose(k)
        was, t = g.drawing_follow(a, was, b, W, H), rng.choice((0, 0, 15))
        boxes = g.drawing_drift(b, W, H, 0, t, 24, was)
        for box in boxes:
            g.drawing_at(buf, W, H, b, 0, g.drawing_place(b, W, H, t), box)
        assert buf == draw(b, t=t)
        assert t or late < 0 or len(boxes) <= 3, boxes      # the turned one, and the jump, there and here
        a, was = b, g.drawing_place(b, W, H, t)
    assert g.drawing_follow(a, was, scene(300, circle(1, 1)), W, H) is None


@pytest.mark.parametrize("file, why", [
    (scene(300, *[shape(CIRCLE, (1, 2, 3), (9, 9, 9))] * 254), "257 shapes in the drawing, at most 256 are drawn"),
    (scene(300, shape(CIRCLE, (1, 2, 3), (9, 9, 9), (8, 8, 8), mode=77)),
     "record 4 of the drawing can't be read: kind 2, paint 77, 2 stops, 3 numbers"),
    (scene(300, b"\2\0"), "the drawing is cut short in record 4"),
    (scene(300, ease(1, 90)),
     "an ease of the drawing lacks its shapes at record 5"),
])
def test_a_refused_drawing_says_what_is_wrong_with_it(file, why):
    assert g.drawing(bytearray(W * H * 2), W, H, file, 0, 0, 0, W, H) == -1
    assert g.drawing_fault(file) == why


# -- colour runs: across a shape at any angle, or round its middle, each stop with its own alpha --

ACROSS, ROUND = 4, 5
RRECT = 4


def ground(*more):
    return b"MSHP\1" + bytes((40, 40, 60)) + b"".join(more)


def run(kind, at, *stops, mode=ACROSS, steps=0, alpha=255):
    return (struct.pack("<BBBBBB", kind, mode, steps, alpha, len(stops), len(at))
            + b"".join(struct.pack("<hBBBB", t, *c) for t, c in stops) + struct.pack("<%dh" % len(at), *at))


def rgb(buf, x, y):
    v = buf[2 * (y * W + x)] | buf[2 * (y * W + x) + 1] << 8
    return v >> 11, v >> 5 & 63, v & 31


RED, BLUE = (255, 0, 0, 255), (0, 0, 255, 255)


@pytest.mark.parametrize("turn,first,last", [(0, (2, 40), (W - 3, 40)), (64, (60, 2), (60, H - 3)),
                                             (128, (W - 3, 40), (2, 40)), (192, (60, H - 3), (60, 2)),
                                             (32, (1, 1), (W - 2, H - 2))])
def test_a_run_goes_across_its_shape_by_its_angle(turn, first, last):
    got = draw(ground(run(FILL, (), (0, RED), (1000, BLUE), steps=turn)))
    a, b = rgb(got, *first), rgb(got, *last)
    assert a[0] >= 28 and a[2] <= 3 and b[0] <= 3 and b[2] >= 28, (a, b)
    middle = rgb(got, W // 2, H // 2)
    assert abs(middle[0] - 15) < 3 and abs(middle[2] - 15) < 3, middle


def test_a_round_run_fades_from_its_middle_and_leaves_what_is_round_it():
    bare = draw(ground())
    glow = draw(ground(run(3, (500, 500, 300, 450), (0, (255, 180, 100, 255)), (1000, (255, 180, 100, 0)), mode=ROUND)))
    along = [rgb(glow, x, H // 2)[0] for x in range(W // 2, W)]
    assert along[0] >= 30 and along[0] > along[12] > along[24]
    assert all(b <= a + 1 for a, b in zip(along, along[1:]))
    assert rgb(glow, 2, 2) == rgb(bare, 2, 2) and along[-1] == rgb(bare, W - 1, H // 2)[0]


def test_a_round_run_s_middle_moves_by_its_eighths():
    light = [(0, (255, 255, 255, 255)), (1000, (0, 0, 0, 255))]
    at = (500, 500, 400)
    up_left = draw(ground(run(2, at, *light, mode=ROUND, steps=(-3 & 15) << 4 | (-3 & 15))))
    r = 400 * H // 1000
    near, far = rgb(up_left, W // 2 - r // 3, H // 2 - r // 3), rgb(up_left, W // 2 + r // 3, H // 2 + r // 3)
    assert near[1] > far[1] + 20, (near, far)


def test_a_run_cut_short_draws_nothing_and_no_byte_of_one_breaks_it():
    whole = ground(run(POLY, (100, 100, 900, 200, 500, 900), (0, RED), (1000, BLUE), mode=ROUND, steps=0x8f))
    for n in range(len(ground()) + 1, len(whole)):
        assert g.drawing(bytearray(W * H * 2), W, H, whole[:n], 0, 0, 0, W, H) == -1
    for k in range(len(ground()), len(whole)):
        for v in (0, 1, 127, 128, 255):
            f = whole[:k] + bytes((v,)) + whole[k + 1:]
            assert g.drawing(bytearray(W * H * 2), W, H, f, 0, 0, 0, W, H) in (-1, 0, 1, 2)


def test_a_moved_run_redrawn_alone_meets_what_stands_about_it():
    def at(x):
        return ground(run(RRECT, (0, 600, 1000, 400, 0), (0, RED), (1000, BLUE), steps=20),
                     run(2, (x, 500, 300), (0, (255, 200, 120, 220)), (1000, (255, 200, 120, 0)), mode=ROUND))
    a, b = at(400), at(460)
    box = g.drawing_moved(a, b, W, H)
    assert box and draw(b, box[:4], draw(a)) == draw(b)
