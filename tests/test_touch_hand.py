"""THE HAND (native/moy_input/moy_touch.h): palm rejection for a chip that
reports no size, by how a hand arrives -- contacts the chip drops and finds
again, several at once. Driven through the host's binding of the GSL3680's
driver (moy_touchdev.c) over a fake chip; the board's knobs are the Guition
P4's mpconfigboard.h MOY_INPUT_TOUCH_HAND_*, and the owner's traces on its
glass (`tools/board.py guition_p4 touches --trace`) replay from
tests/fixtures/touch_traces/."""

import json
import os
import re

import pytest

from runtime import moy_input as mi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACES = os.path.join(ROOT, "tests", "fixtures", "touch_traces")
BOARD_H = os.path.join(ROOT, "firmware", "guition_jc8012p4a1c", "boards", "MOYBYTE_GUITION_P4",
                       "mpconfigboard.h")
FRAME_MS = 16


def _knob(name):
    with open(BOARD_H) as f:
        m = re.search(r"#define MOY_INPUT_TOUCH_HAND_%s\s+\((\d+)\)" % name, f.read())
    assert m, "the Guition P4 sets MOY_INPUT_TOUCH_HAND_%s" % name
    return int(m.group(1))


HAND = tuple(_knob(k) for k in ("BOUNCE_MS", "QUIET_MS", "NEAR", "BOUNCES", "CROWD"))


class _GSL:
    """A GSL3680 answering register 0x80 with `pts`: (x, y, track id)."""

    def __init__(self):
        self.t = 1000
        self.pts = []

    def ms(self):
        return self.t

    def us(self):
        return self.t * 1000

    def sleep_ms(self, n):
        self.t += n

    def readfrom_mem(self, _a, reg, n, addrsize=8):
        b = bytes([len(self.pts), 0, 0, 0])
        for x, y, tid in self.pts:
            b += bytes([y & 0xFF, y >> 8, x & 0xFF, (x >> 8) | (tid << 4)])
        return b[:n]

    def writeto(self, _a, _d):
        pass


class Glass:
    """The Guition P4's touch, its knobs as the board sets them, read one
    frame at a time: `taps` are the presses that ended in a plain lift,
    `cancels` those that ended in a cancel."""

    def __init__(self, hand=HAND):
        self.fake = _GSL()
        self.t = mi.TouchDriver(self.fake, mi.GSL3680, 1280, 800)
        self.t.probe()
        self.t.available = True
        if hand:
            self.t.hand(*hand)
        self.down = False
        self.presses = []
        self.taps = []
        self.cancels = []

    def frame(self, pts=None):
        if pts is not None:
            self.fake.pts = pts
        self.fake.t += FRAME_MS
        self.t.pass_()
        got = self.t.poll(self.fake.t)
        if got is not None and got[2]:
            self.presses.append(got[:2])
        if got is None and self.down:
            (self.cancels if self.t.cancel else self.taps).append(self.presses[-1])
        self.down = got is not None
        return got

    def hold(self, pts, ms):
        for _ in range(max(1, ms // FRAME_MS)):
            self.frame(pts)

    def bare(self, ms=600):
        self.hold([], ms)


def replay(name, hand=HAND):
    """A trace's sets, each held until the next one's time, as the chip's
    reports: each contact's trace id is its track id."""
    g = Glass(hand)
    with open(os.path.join(TRACES, name)) as f:
        rows = [json.loads(line) for line in f]
    for k, row in enumerate(rows):
        pts = [(c[0], c[1], c[2] % 15 + 1) for c in row["c"]]
        until = rows[k + 1]["ms"] if k + 1 < len(rows) else row["ms"] + 600
        g.hold(pts, until - row["ms"])
    g.bare()
    return g


# -- fingers stay fingers -----------------------------------------------------------


def test_a_tap_is_a_tap():
    g = Glass()
    g.hold([(400, 300, 1)], 80)
    g.bare()
    assert g.taps == [(400, 300)] and not g.cancels


def test_a_double_tap_is_two_taps():
    g = Glass()
    g.hold([(400, 300, 1)], 80)
    g.hold([], 120)
    g.hold([(404, 302, 2)], 80)
    g.bare()
    assert len(g.taps) == 2 and not g.cancels


def test_two_fingers_are_two_contacts_not_a_hand():
    g = Glass()
    g.hold([(300, 300, 1)], 48)
    g.hold([(300, 300, 1), (700, 340, 2)], 400)
    assert len(g.t.table_contacts()) == 2


def test_a_board_without_the_hand_taps_each_bounce():
    g = Glass(hand=None)
    for k in range(4):
        g.hold([(607, 697, k + 1)], 48)
        g.hold([], 16)
    g.bare()
    assert len(g.taps) == 4


# -- a hand taps nothing ---------------------------------------------------------------


def test_a_contact_the_chip_drops_and_finds_again_is_one_press():
    g = Glass()
    g.hold([(607, 697, 1)], 48)
    g.hold([], 16)
    g.hold([(607, 697, 2)], 48)
    assert len(g.presses) == 1 and not g.taps


def test_the_side_of_a_hand_bouncing_in_place_taps_nothing():
    g = Glass()
    for k in range(10):
        g.hold([(607, 697, k % 15 + 1)], 48)
        g.hold([], 16)
    g.bare()
    assert not g.taps


def test_a_crowd_of_contacts_is_a_hand():
    g = Glass()
    g.hold([(402, 368, 1)], 32)
    g.hold([(402, 368, 1), (34, 153, 2)], 32)
    g.hold([(402, 368, 1), (34, 153, 2), (210, 93, 3)], 32)
    assert g.t.table_contacts() == []
    g.bare()
    assert not g.taps
