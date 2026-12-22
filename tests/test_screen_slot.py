"""native/moy_kernel/moy_screen_slot.c on the host's threads: a program's
frame is TAKEN by the console's frame call and stays taken, its pixels
readable in the slot, until a present waits with a newer one. A native
wallpaper's desk scales the kept frame from there (runtime/run/elf_run.py's
`kept`), so a paint that took no new frame shows the last one again.
While the console lends (the kernel's front), a present hands its pixels
over where they lie and returns once the console reads them no more."""

import ctypes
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
    ("moy_screen_slot_await", [ctypes.c_uint32, ctypes.c_uint32], ctypes.c_int),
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


def _present_in_thread(slot, buf, n):
    rc = []
    t = threading.Thread(target=lambda: rc.append(slot.moy_screen_slot_present(PID, buf, n)))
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
