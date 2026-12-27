"""native/moy_kernel/moy_screen_slot.c on the host's threads: a program's
frame is TAKEN by the console's frame call and stays taken, its pixels
readable in the slot, until a present waits with a newer one. A native
wallpaper's desk scales the kept frame from there (runtime/run/elf_run.py's
`kept`), so a paint that took no new frame shows the last one again.
While the console lends (the kernel's front), a present hands its pixels
over where they lie and returns once the console reads them no more."""

import array
import ctypes
import random
import threading

import pytest

from runtime import moy_evq

face_ctypes = pytest.importorskip("runtime.face_ctypes")

_SIGS = (
    ("moy_screen_slot_open", [ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_int],
     ctypes.c_int),
    ("moy_screen_slot_close", [ctypes.c_uint32], None),
    ("moy_screen_slot_present", [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t],
     ctypes.c_int),
    ("moy_screen_slot_present_lut", [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t,
                                     ctypes.c_char_p], ctypes.c_int),
    ("moy_screen_slot_lend", [ctypes.c_uint32, ctypes.c_int], None),
    ("moy_screen_slot_shown", [ctypes.c_uint32, ctypes.c_char_p], None),
    ("moy_screen_slot_let_go", [ctypes.c_uint32], None),
    ("moy_screen_slot_glass", [ctypes.c_uint32, ctypes.c_int], None),
    ("moy_screen_slot_await", [ctypes.c_uint32, ctypes.c_uint32], ctypes.c_int),
    ("moy_screen_slot_sized", [ctypes.c_uint32] + [ctypes.c_int] * 6, ctypes.c_int),
    ("moy_screen_slot_sized_frame", [ctypes.c_uint32, ctypes.POINTER(ctypes.c_int * 6)],
     ctypes.c_void_p),
    ("moy_screen_slot_wire", [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                              ctypes.c_int], ctypes.c_int),
)
SHOWN = 2
PID = 7341


@pytest.fixture
def slot():
    try:
        lib = face_ctypes.lib(_SIGS)
    except ImportError as exc:
        pytest.skip(str(exc))
    assert lib.moy_screen_slot_open(PID, 4, 2, 1) == 0
    try:
        yield lib
    finally:
        lib.moy_screen_slot_close(PID)


def _frame(max_ms):
    return moy_evq.screen_frame(PID, 0, 0, 0, max_ms) & SHOWN


def test_the_frame_taken_stays_until_a_newer_one_waits(slot):
    px = moy_evq.screen_pixels(PID)
    a, b = bytes(range(8)), bytes(range(8, 16))
    assert slot.moy_screen_slot_present(PID, a, 8) == 0     # a free slot takes it at once
    assert _frame(50)
    assert bytes(px) == a
    for wait in (0, 5):                     # nothing newer: still the frame taken
        assert not _frame(wait)
        assert bytes(px) == a

    rc = []
    t = threading.Thread(target=lambda: rc.append(slot.moy_screen_slot_present(PID, b, 8)))
    t.start()
    try:
        t.join(0.1)
        assert t.is_alive()                 # it waits for a frame call to let `a` go
        assert bytes(px) == a
        assert _frame(1000)
    finally:
        t.join(5)
    assert rc == [0] and bytes(px) == b


def test_a_frame_call_that_lets_go_waits_for_the_frame_past_its_time(slot):
    px = moy_evq.screen_pixels(PID)
    assert slot.moy_screen_slot_present(PID, bytes(8), 8) == 0
    assert _frame(50)
    rc = []
    t = threading.Thread(target=lambda: rc.append(
        slot.moy_screen_slot_present(PID, b"\x07" * 8, 8)))
    t.start()
    try:
        t.join(0.1)
        # a call of no time still takes the frame it let go for
        assert _frame(0)
    finally:
        t.join(5)
    assert rc == [0] and bytes(px) == b"\x07" * 8


def _present_in_thread(slot, buf, n, pid=PID):
    rc = []
    t = threading.Thread(target=lambda: rc.append(slot.moy_screen_slot_present(pid, buf, n)))
    t.start()
    return t, rc


def test_a_lent_frame_is_read_where_it_lies_until_the_console_keeps_a_copy(slot):
    slot.moy_screen_slot_lend(PID, 1)
    buf = ctypes.create_string_buffer(bytes(range(8)), 8)
    kept = ctypes.create_string_buffer(bytes(range(8)), 8)
    t, rc = _present_in_thread(slot, buf, 8)
    try:
        assert _frame(1000)
        t.join(0.1)
        assert t.is_alive()                 # the console still reads its pixels
        buf[0] = b"\x63"
        assert bytes(moy_evq.screen_pixels(PID))[0] == 0x63     # where they lie
        slot.moy_screen_slot_shown(PID, kept)   # its show fenced, with a copy of its own
        t.join(5)
        assert not t.is_alive()             # which lets the program go at once
        assert not _frame(0)
    finally:
        t.join(5)
    assert rc == [0]
    buf[0] = b"\x09"                       # the program's again
    assert bytes(moy_evq.screen_pixels(PID)) == bytes(range(8))  # the console's copy
    newer = ctypes.create_string_buffer(b"\x0b" * 8, 8)
    t, rc = _present_in_thread(slot, newer, 8)
    try:
        t.join(0.1)
        assert t.is_alive()                 # the frame taken stays until a call lets it go
        assert bytes(moy_evq.screen_pixels(PID)) == bytes(range(8))
        assert _frame(1000)
        assert bytes(moy_evq.screen_pixels(PID)) == b"\x0b" * 8
        slot.moy_screen_slot_shown(PID, kept)
    finally:
        t.join(5)
    assert rc == [0]
    kept[1] = b"\x2a"
    slot.moy_screen_slot_lend(PID, 0)       # the lend's end: the frame shown is the slot's
    kept[1] = b"\x00"
    assert bytes(moy_evq.screen_pixels(PID)) == bytes([0, 0x2a, 2, 3, 4, 5, 6, 7])


def test_a_lent_frame_the_console_keeps_no_copy_of_is_copied_in(slot):
    slot.moy_screen_slot_lend(PID, 1)
    buf = ctypes.create_string_buffer(b"\x05" * 8, 8)
    t, rc = _present_in_thread(slot, buf, 8)
    try:
        assert _frame(1000)
        slot.moy_screen_slot_shown(PID, None)
        t.join(5)
        assert rc == [0]                    # back at once, the frame copied in
        buf[0] = b"\x01"
        assert bytes(moy_evq.screen_pixels(PID)) == b"\x05" * 8
        assert not _frame(0)
        assert bytes(moy_evq.screen_pixels(PID)) == b"\x05" * 8
    finally:
        t.join(5)
        slot.moy_screen_slot_lend(PID, 0)


def test_a_lent_frame_let_go_is_the_program_s_with_nothing_copied(slot):
    first = ctypes.create_string_buffer(b"\x03" * 8, 8)
    assert slot.moy_screen_slot_present(PID, first, 8) == 0 and _frame(50)     # copied in
    slot.moy_screen_slot_lend(PID, 1)
    buf = ctypes.create_string_buffer(b"\x05" * 8, 8)
    for _ in range(2):
        t, rc = _present_in_thread(slot, buf, 8)
        try:
            assert _frame(1000)
            assert bytes(moy_evq.screen_pixels(PID)) == b"\x05" * 8     # where it lies
            t.join(0.05)
            assert t.is_alive()
        finally:
            slot.moy_screen_slot_let_go(PID)
            t.join(5)
        assert rc == [0]
        assert bytes(moy_evq.screen_pixels(PID)) == b"\x03" * 8         # the slot's own, as before
    slot.moy_screen_slot_lend(PID, 0)
    assert bytes(moy_evq.screen_pixels(PID)) == b"\x03" * 8


def test_a_lent_frame_still_lent_when_the_lend_ends_is_copied_in(slot):
    slot.moy_screen_slot_lend(PID, 1)
    buf = ctypes.create_string_buffer(b"\x06" * 8, 8)
    t, rc = _present_in_thread(slot, buf, 8)
    try:
        assert _frame(1000)
        slot.moy_screen_slot_lend(PID, 0)
        t.join(5)
        assert rc == [0]
    finally:
        t.join(5)
    buf[0] = b"\x01"
    assert bytes(moy_evq.screen_pixels(PID)) == b"\x06" * 8


def test_a_closed_slot_answers_a_lent_present(slot):
    slot.moy_screen_slot_lend(PID, 1)
    buf = ctypes.create_string_buffer(8)
    t, rc = _present_in_thread(slot, buf, 8)
    assert _frame(1000)
    slot.moy_screen_slot_close(PID)
    t.join(5)
    assert not t.is_alive()
    assert slot.moy_screen_slot_open(PID, 4, 2, 1) == 0   # the fixture closes it


def test_a_sized_frame_is_each_dot_of_it_by_nearest(slot):
    """Dot (x, y) of the rectangle is the frame's (x * fw // w, y * fh // h):
    smaller and larger frames, screens of both orientations, and frames that
    lie at any even address."""
    rng = random.Random(467)
    pid = PID + 2
    cases = [((320, 240), (256, 224), (14, 8, 292, 224)),       # the consoles Retro plays
             ((320, 240), (240, 160), (0, 13, 320, 213)),
             ((320, 240), (256, 224), (0, 8, 320, 224)),
             ((240, 320), (256, 224), (0, 40, 240, 210)),
             ((320, 240), (1024, 1024), (0, 0, 320, 240)),
             ((320, 240), (1, 1), (319, 239, 1, 1))]
    for i in range(60):
        sw, sh = ((320, 240), (240, 320), (160, 128), (128, 160))[i % 4]
        w, h = rng.randint(1, sw), rng.randint(1, sh)
        cases.append(((sw, sh), (rng.randint(1, 400), rng.randint(1, 400)),
                      (rng.randint(0, sw - w), rng.randint(0, sh - h), w, h)))
    for (sw, sh), (fw, fh), (x, y, w, h) in cases:
        assert slot.moy_screen_slot_open(pid, sw, sh, 2) == 0
        try:
            words = array.array("H", rng.randbytes(2 * fw * fh))
            want = array.array("H", bytes(2 * sw * sh))
            cols = [i * fw // w for i in range(w)]
            for j in range(h):
                row = words[(j * fh // h) * fw:][:fw]
                at = (y + j) * sw + x
                want[at:at + w] = array.array("H", [row[c] for c in cols])
            assert slot.moy_screen_slot_sized(pid, fw, fh, x, y, w, h) == 0
            assert slot.moy_screen_slot_present(pid, words.tobytes(), 2 * fw * fh) == 0
            assert moy_evq.screen_frame(pid, 0, 0, 0, 50) & SHOWN
            assert bytes(moy_evq.screen_pixels(pid)) == want.tobytes(), (sw, sh, fw, fh, x, y, w, h)
        finally:
            slot.moy_screen_slot_close(pid)


MIXED, PALETTE = 3, 8


def test_a_palette_frame_whose_colours_lie_apart_is_one_with_them_after_it(slot):
    w, h = 32, 16                           # 512 pixels: the smallest with palette frames
    assert slot.moy_screen_slot_open(PID + 1, w, h, MIXED) == 0
    try:
        idx = bytes(i & 0xFF for i in range(w * h))
        lut = bytes(range(256)) * 2
        assert slot.moy_screen_slot_present_lut(PID + 1, idx, w * h, lut) == 0
        got = moy_evq.screen_frame(PID + 1, 0, 0, 0, 50)
        assert got & SHOWN and got & PALETTE
        assert bytes(moy_evq.screen_pixels(PID + 1))[:w * h + 512] == idx + lut
        assert slot.moy_screen_slot_present_lut(PID + 1, idx, w * h + 512, lut) < 0
        assert slot.moy_screen_slot_present_lut(PID, idx[:8], 8, lut) < 0   # not MIXED
    finally:
        slot.moy_screen_slot_close(PID + 1)


def test_a_lent_frame_taken_and_not_shown_is_copied_in_by_the_next_frame_call(slot):
    slot.moy_screen_slot_lend(PID, 1)
    buf = ctypes.create_string_buffer(b"\x04" * 8, 8)
    t, rc = _present_in_thread(slot, buf, 8)
    try:
        assert _frame(1000)
        t.join(0.1)
        assert t.is_alive()
        assert not _frame(0)
        t.join(5)
        assert rc == [0]
        buf[0] = b"\x01"
        assert bytes(moy_evq.screen_pixels(PID)) == b"\x04" * 8
    finally:
        t.join(5)
        slot.moy_screen_slot_lend(PID, 0)


def test_the_wait_alone_takes_the_present_of_a_frame_already_asked_for(slot):
    """A frame call with no wait posts the message; moy_screen_slot_await is
    its wait, later: the console's work in between runs beside the program's
    frame. Its mask never says SENT: it posts nothing."""
    assert not _frame(0)                    # the message, and no wait
    assert slot.moy_screen_slot_await(PID, 0) == 0     # nothing presented: no SENT, no SHOWN
    buf = ctypes.create_string_buffer(b"\x05" * 8, 8)
    t, rc = _present_in_thread(slot, buf, 8)
    try:
        assert slot.moy_screen_slot_await(PID, 1000) & SHOWN
    finally:
        t.join(5)
    assert rc == [0]
    assert bytes(moy_evq.screen_pixels(PID)) == b"\x05" * 8
    assert slot.moy_screen_slot_await(PID + 1, 0) < 0  # no such slot


# -- A SIZED FRAME (moy_screen_slot.h) ------------------------------------------
#
# An 8x4 RGB565 screen; the program's frames 2x2 words, shown in the rectangle
# (2, 1, 4, 2): each of its pixels is 2x1 of the screen's, the rest black.

BIG = 7342


@pytest.fixture
def big():
    try:
        lib = face_ctypes.lib(_SIGS)
    except ImportError as exc:
        pytest.skip(str(exc))
    assert lib.moy_screen_slot_open(BIG, 8, 4, 2) == 0
    try:
        yield lib
    finally:
        lib.moy_screen_slot_close(BIG)


def _words(*v):
    return b"".join(int(x).to_bytes(2, "little") for x in v)


def _screen(pid=BIG):
    raw = bytes(moy_evq.screen_pixels(pid))
    return [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]


SIZED = [0] * 8 + [0, 0, 1, 1, 2, 2, 0, 0] + [0, 0, 3, 3, 4, 4, 0, 0] + [0] * 8


def test_a_sized_frame_is_scaled_into_its_rectangle_for_every_reader(big):
    assert big.moy_screen_slot_present(BIG, _words(*([9] * 32)), 64) == 0
    assert moy_evq.screen_frame(BIG, 0, 0, 0, 0) & SHOWN
    assert big.moy_screen_slot_sized(BIG, 2, 2, 2, 1, 4, 2) == 0
    frame = _words(1, 2, 3, 4)
    assert big.moy_screen_slot_present(BIG, _words(*([9] * 32)), 64) < 0   # the screen's size no more
    t, rc = _present_in_thread(big, frame, len(frame), BIG)
    try:
        assert moy_evq.screen_frame(BIG, 0, 0, 0, 1000) & SHOWN
    finally:
        t.join(5)
    assert rc == [0]
    assert _screen() == SIZED               # the old frame's edge is gone with it
    assert not big.moy_screen_slot_sized_frame(BIG, (ctypes.c_int * 6)())   # copied in: none held
    assert big.moy_screen_slot_sized(BIG, 0, 0, 0, 0, 0, 0) == 0
    t, rc = _present_in_thread(big, _words(*range(32)), 64, BIG)
    try:
        assert moy_evq.screen_frame(BIG, 0, 0, 0, 1000) & SHOWN
    finally:
        t.join(5)
    assert rc == [0]
    assert _screen() == list(range(32))


def test_a_sized_frame_lent_is_read_through_its_own_call_and_settles_scaled(big):
    assert big.moy_screen_slot_present(BIG, _words(*([9] * 32)), 64) == 0
    assert moy_evq.screen_frame(BIG, 0, 0, 0, 0) & SHOWN
    big.moy_screen_slot_lend(BIG, 1)
    assert big.moy_screen_slot_sized(BIG, 2, 2, 2, 1, 4, 2) == 0
    buf = ctypes.create_string_buffer(_words(1, 2, 3, 4), 8)
    kept = ctypes.create_string_buffer(_words(1, 2, 3, 4), 8)
    t, rc = _present_in_thread(big, buf, 8, BIG)
    try:
        assert moy_evq.screen_frame(BIG, 0, 0, 0, 1000) & SHOWN
        g = (ctypes.c_int * 6)()
        at = big.moy_screen_slot_sized_frame(BIG, g)
        assert at == ctypes.addressof(buf) and list(g) == [2, 2, 2, 1, 4, 2]
        assert _screen() == [9] * 32        # the slot's layout: the frame before it
        out = (ctypes.c_uint16 * 32)()
        assert big.moy_screen_slot_wire(BIG, out, 8, None, 0) == 0
        assert list(out) == SIZED           # the canvas reads it scaled where it lies
        big.moy_screen_slot_shown(BIG, kept)     # the console's copy, its size too
        t.join(5)
        assert not t.is_alive()
        assert big.moy_screen_slot_sized_frame(BIG, g) == ctypes.addressof(kept)
    finally:
        t.join(5)
    assert rc == [0]
    big.moy_screen_slot_lend(BIG, 0)        # the lend's end copies it in, scaled
    assert _screen() == SIZED
    assert not big.moy_screen_slot_sized_frame(BIG, (ctypes.c_int * 6)())


def test_a_sized_frame_is_refused_where_it_cannot_lie(big, slot):
    assert big.moy_screen_slot_sized(BIG, 2, 2, 6, 1, 4, 2) == -22      # past the right edge
    assert big.moy_screen_slot_sized(BIG, 2, 2, 0, 0, 0, 2) == -22
    assert big.moy_screen_slot_sized(BIG, 2000, 2, 0, 0, 8, 4) == -22
    assert slot.moy_screen_slot_sized(PID, 2, 2, 0, 0, 4, 2) == -22     # an indexed screen
    assert big.moy_screen_slot_sized(BIG + 9, 2, 2, 0, 0, 4, 2) == -19


def test_a_sized_frame_reads_as_the_nearest_scale_a_module_made_itself():
    """240x160 in the rows 13 to 226 of a 320x240 screen, lent and copied in:
    each pixel is the one the Retro cart's own scale picks
    (experiments/retro_go/port/gba.c: row y * 160 / 213, column x * 240 / 320)."""
    try:
        lib = face_ctypes.lib(_SIGS)
    except ImportError as exc:
        pytest.skip(str(exc))
    pid, w, h, fw, fh, top, rows = BIG + 1, 320, 240, 240, 160, 13, 213
    assert lib.moy_screen_slot_open(pid, w, h, 2) == 0
    try:
        src = [(x * 7 + y * 131) & 0xFFFF for y in range(fh) for x in range(fw)]
        want = [0] * (w * h)
        for y in range(rows):
            for x in range(w):
                want[(top + y) * w + x] = src[(y * fh // rows) * fw + x * fw // w]
        assert lib.moy_screen_slot_sized(pid, fw, fh, 0, top, w, rows) == 0
        lib.moy_screen_slot_lend(pid, 1)
        buf = ctypes.create_string_buffer(_words(*src), 2 * fw * fh)
        t, rc = _present_in_thread(lib, buf, 2 * fw * fh, pid)
        try:
            assert moy_evq.screen_frame(pid, 0, 0, 0, 1000) & SHOWN
            out = (ctypes.c_uint16 * (w * h))()
            assert lib.moy_screen_slot_wire(pid, out, w, None, 0) == 0
            assert list(out) == want
            lib.moy_screen_slot_shown(pid, None)
        finally:
            t.join(5)
        assert rc == [0]
        assert _screen(pid) == want
    finally:
        lib.moy_screen_slot_close(pid)


class _Sized(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int16) for n in ("x", "y", "w", "h", "sx", "sy")]


# What Retro's modules name on a 320x240 screen, and a module of any size.
GLASS = [(256, 224, 14, 8, 292, 224), (240, 160, 0, 13, 320, 213), (320, 224, 0, 8, 320, 224),
         (256, 224, 0, 8, 320, 224), (368, 240, 0, 0, 320, 240), (250, 190, 3, 5, 301, 229)]


@pytest.mark.parametrize("scale", [1, 1.875, 2, 2.5, 3])
@pytest.mark.parametrize("g", GLASS)
def test_the_slots_copy_lies_where_the_glass_has_the_picture(slot, g, scale):
    """Under the pause card the picture is the slot's copy, `scale` times: each
    edge of it within half a screen pixel of the glass's own (moy_sized_place),
    and the same edge where that one is a whole pixel."""
    slot.moy_sized_place.argtypes = [ctypes.POINTER(ctypes.c_int)] + [ctypes.c_int] * 3 + [
        ctypes.POINTER(_Sized)]
    slot.moy_sized_place.restype = ctypes.c_bool
    p, pid = _Sized(), PID + 3
    assert slot.moy_sized_place((ctypes.c_int * 6)(*g), 0, 0, int(scale * 16), ctypes.byref(p))
    assert slot.moy_screen_slot_open(pid, 320, 240, 2) == 0
    try:
        assert slot.moy_screen_slot_sized(pid, *g) == 0
        for glass in (0, int(scale * 16)):            # the glass is bound over a frame of before
            slot.moy_screen_slot_glass(pid, glass)
            frame = b"\xff\xff" * (g[0] * g[1])
            t, rc = _present_in_thread(slot, frame, len(frame), pid)
            try:
                assert moy_evq.screen_frame(pid, 0, 0, 0, 1000) & SHOWN
            finally:
                t.join(5)
            assert rc == [0]
        px = memoryview(bytes(moy_evq.screen_pixels(pid))).cast("H", (240, 320))
        lit = [(x, y) for y in range(240) for x in range(320) if px[y, x]]
    finally:
        slot.moy_screen_slot_close(pid)
    x0, y0 = lit[0]
    x1, y1 = lit[-1][0] + 1, lit[-1][1] + 1
    assert len(lit) == (x1 - x0) * (y1 - y0)
    for at, want in ((x0, p.x), (y0, p.y), (x1, p.x + p.w), (y1, p.y + p.h)):
        assert abs(2 * (at * scale - want)) <= scale
        assert want % scale or at * scale == want
