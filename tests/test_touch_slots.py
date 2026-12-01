"""A cart's touch(1)..touch(4) (moy-spec SPEC.md 7.3): the input table's cart
slots (native/moy_input/moy_input.h, CART SLOTS) against moy-spec's cases,
vendored in tests/touch_vectors/, and the reader's rules beside them: a
contact first seen OUT is never the cart's, a tap no tick read stays one
tick, and the state is plain words a run keeps.

Each case's tick becomes the frames a board would merge: the contacts down,
PRIMARY on the one the pointer binds (moy_touch.h's THE PRIMARY: it presses
while the pointer is free), the set capped at CONTACTS, the earliest kept
and every edge spent, and a tap as a frame it is down, EDGE, then one it
is gone, before the tick reads the slots and slots_tick follows.
"""

import json
from array import array
from pathlib import Path

import pytest

from runtime import moy_input as mi

CASES = json.loads((Path(__file__).resolve().parent / "touch_vectors" / "touch.json")
                   .read_text(encoding="utf-8"))["cases"]


def _answers(st):
    out = []
    for k in range(mi.SLOTS):
        x, y, f = st[k * 4 + 1], st[k * 4 + 2], st[k * 4 + 3]
        out.append(None if not f else [x, y, bool(f & mi.P_CLICK), bool(f & mi.P_HELD)])
    return out


class _Glass:
    """The contacts as the input table hands them: ids, EDGE on the first
    frame of each, PRIMARY on the one the pointer is bound to."""

    def __init__(self):
        self.seen = set()
        self.ptr = None

    def rows(self, down):
        ids = [c[0] for c in down]
        if self.ptr not in ids:
            self.ptr = None
        rows = []
        for cid, x, y in down:
            f = 0
            if cid not in self.seen:
                f |= mi.C_EDGE
                self.seen.add(cid)
                if self.ptr is None:
                    self.ptr = cid
            if cid == self.ptr:
                f |= mi.C_PRIMARY
            rows.append([x, y, cid, f])
        return rows[:mi.CONTACTS]       # the merge keeps the earliest, its edges spent


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_slots_are_moy_specs(case):
    w, h = case.get("canvas", (320, 240))
    st = array("i", [0] * mi.SLOT_WORDS)
    glass = _Glass()
    for n, tick in enumerate(case["ticks"]):
        down = [tuple(c) for c in tick["down"]]
        if tick["taps"]:
            rows = glass.rows(down + [tuple(c) for c in tick["taps"]])
            mi.slots_frame(st, rows, len(rows), w, h)
        rows = glass.rows(down)
        mi.slots_frame(st, rows, len(rows), w, h)
        assert _answers(st) == tick["touch"][1:], "tick %d" % n
        mi.slots_tick(st)


def test_a_contact_first_seen_out_is_never_the_carts():
    """Pressed outside the game (or on a pad control), a contact stays not
    the cart's for its whole life, even dragged into the game."""
    st = array("i", [0] * mi.SLOT_WORDS)
    mi.slots_frame(st, [[5, 5, 7, mi.C_EDGE | mi.C_OUT]], 1, 320, 240)
    mi.slots_tick(st)
    mi.slots_frame(st, [[50, 50, 7, 0]], 1, 320, 240)
    assert _answers(st) == [None] * 4
    mi.slots_tick(st)
    mi.slots_frame(st, [[50, 50, 7, 0], [60, 60, 8, mi.C_EDGE]], 2, 320, 240)
    assert _answers(st)[0] == [60, 60, True, True]


def test_a_contact_seen_without_its_press_is_not_the_carts():
    """One already down when the reader first looks pressed before the cart
    could see it (a run started under a finger, a sixth finger the set had no
    room for): not the cart's until it lifts."""
    st = array("i", [0] * mi.SLOT_WORDS)
    mi.slots_frame(st, [[50, 50, 7, 0]], 1, 320, 240)
    assert _answers(st) == [None] * 4


def test_frames_without_a_tick_keep_the_press_and_the_tap():
    """A paced cart's frame that runs no tick: the press edge waits for the
    next tick, and a contact lifted before any tick read it is there for that
    one tick, tapped and not held."""
    st = array("i", [0] * mi.SLOT_WORDS)
    mi.slots_frame(st, [[1, 1, 3, mi.C_EDGE | mi.C_PRIMARY], [9, 9, 4, mi.C_EDGE]], 2, 320, 240)
    mi.slots_frame(st, [[1, 1, 3, mi.C_PRIMARY], [10, 9, 4, 0]], 2, 320, 240)
    assert _answers(st)[0] == [10, 9, True, True]
    mi.slots_tick(st)
    assert _answers(st)[0] == [10, 9, False, True]
    mi.slots_tick(st)
    mi.slots_frame(st, [[1, 1, 3, mi.C_PRIMARY], [20, 20, 5, mi.C_EDGE]], 2, 320, 240)
    mi.slots_frame(st, [[1, 1, 3, mi.C_PRIMARY]], 1, 320, 240)
    assert _answers(st)[0] == [20, 20, True, False]
    mi.slots_tick(st)
    assert _answers(st)[0] is None
