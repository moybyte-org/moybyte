"""The radio service's two lanes (native/moy_net/moy_radio.h, #350): the
real-time lane's frame leaves first and the newest replaces an unsent one,
the reliable lane leaves in order only while the real-time lane is idle, a
peer's poll is answered at once unless it crossed the lane's last frame on
the air (REPLY_MS), and a frame that wants is resent on the lane's clock until a frame heard gives it.
The match's half, its input packet's WANT and the peek that reads it, is
tests/test_espnow_link.py's."""

import ctypes
import os

import pytest

import native_build

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NET = os.path.join(ROOT, "native", "moy_net")
SHIM = os.path.join(ROOT, "tests", "radio_lanes")
CACHE = os.path.join(ROOT, ".build", "radio_lanes")

NONE, RT, REL = 0, 1, 2
REPLY_MS = RESEND_MS = 8
RESEND_MAX = 4
U32 = ctypes.c_uint32
P = ctypes.c_void_p


@pytest.fixture(scope="module")
def lib():
    part = native_build.Part("radio_lanes", ("moy_radio.h", "moy_radio.c", "moy_link.h",
                                             "lanes_shim.c"), (NET, SHIM))
    path = native_build.build_parts("radio_lanes", [part], CACHE,
                                    cflags=native_build.BASE_CFLAGS + ["-DMOY_NET_LINK=1"])
    if path is None:
        pytest.skip("no C compiler")
    return native_build.load_cdll(path, [
        ("lanes_new", [U32], P),
        ("lanes_free", [P], None),
        ("lanes_put_rt", [P, ctypes.c_uint8, ctypes.c_int, ctypes.c_uint16, ctypes.c_uint16,
                          U32, ctypes.c_uint8], ctypes.c_int),
        ("lanes_put", [P, U32, ctypes.c_uint8], ctypes.c_int),
        ("lanes_heard", [P, ctypes.c_uint8, ctypes.c_int, ctypes.c_uint16, ctypes.c_uint16, U32],
         ctypes.c_int),
        ("lanes_next", [P, U32, ctypes.POINTER(U32)], ctypes.c_int),
        ("lanes_sent", [P, ctypes.c_int, ctypes.c_int, U32], None),
        ("lanes_wait_ms", [P, U32], U32),
        ("lanes_counts", [P, ctypes.POINTER(U32)], None),
    ])


class Lanes:
    """One console's lanes and the radio under them: `step` hands the radio
    every frame the lanes choose at `now`, as moy_link.c's task does."""

    def __init__(self, lib, qcap=4096):
        self.lib = lib
        self.r = lib.lanes_new(qcap)

    def close(self):
        self.lib.lanes_free(self.r)

    def put_rt(self, newest, wait, want=False, session=7, tag=0xA0, n=26):
        return self.lib.lanes_put_rt(self.r, session, int(want), newest, wait, n, tag)

    def put(self, tag, n=40):
        return self.lib.lanes_put(self.r, n, tag)

    def heard(self, newest, wait, want, now, session=7):
        return self.lib.lanes_heard(self.r, session, int(want), newest, wait, now)

    def next(self, now, ok=True):
        out = (U32 * 2)()
        lane = self.lib.lanes_next(self.r, now, out)
        if lane != NONE:
            self.lib.lanes_sent(self.r, lane, int(ok), now)
        return lane, out[0]

    def step(self, now):
        sent = []
        while True:
            lane, tag = self.next(now)
            if lane == NONE:
                return sent
            sent.append((lane, tag))

    def wait_ms(self, now):
        return self.lib.lanes_wait_ms(self.r, now)

    def counts(self):
        out = (U32 * 9)()
        self.lib.lanes_counts(self.r, out)
        keys = ("rt_puts", "rt_sent", "rt_replaced", "rt_replies", "rt_resent", "rt_failed",
                "rel_sent", "rel_full", "rel_failed")
        return dict(zip(keys, out))


@pytest.fixture
def lanes(lib):
    made = []

    def make(**kw):
        made.append(Lanes(lib, **kw))
        return made[-1]
    yield make
    for x in made:
        x.close()


def test_the_real_time_frame_leaves_before_the_reliable_lane(lanes):
    a = lanes()
    assert a.put(1) and a.put(2)
    assert a.put_rt(10, 9, tag=0xA0)
    assert a.step(0) == [(RT, 0xA0), (REL, 1), (REL, 2)]
    assert a.step(1) == []


def test_the_newest_real_time_frame_replaces_an_unsent_one(lanes):
    a = lanes()
    a.put_rt(10, 9, tag=0xA0)
    a.put_rt(11, 10, tag=0xA1)
    assert a.step(0) == [(RT, 0xA1)]
    assert a.counts()["rt_replaced"] == 1
    a.put_rt(12, 11, tag=0xA2)          # the last one left: nothing replaced
    assert a.step(1) == [(RT, 0xA2)]
    assert a.counts()["rt_replaced"] == 1


def test_a_real_time_frame_put_between_two_reliable_frames_goes_next(lanes):
    a = lanes()
    for tag in (1, 2, 3):
        a.put(tag)
    assert a.next(0) == (REL, 1)
    a.put_rt(10, 9, tag=0xA0)
    assert a.step(0) == [(RT, 0xA0), (REL, 2), (REL, 3)]


def test_a_full_reliable_lane_refuses_and_keeps_its_order(lanes):
    a = lanes(qcap=200)
    took = [a.put(t, n=40) for t in range(8)]
    assert took == [1, 1, 1, 1, 0, 0, 0, 0], "a 48-byte record, four in 200 bytes"
    assert a.counts()["rel_full"] == 4
    assert a.step(0) == [(REL, 0), (REL, 1), (REL, 2), (REL, 3)]


def test_a_poll_for_a_frame_the_lane_carries_is_answered_at_once(lanes):
    a = lanes()
    a.put_rt(20, 17)
    assert a.step(0) == [(RT, 0xA0)]
    t = REPLY_MS
    assert not a.heard(18, 19, False, t), "a peer that wants nothing is not answered"
    assert not a.heard(18, 21, True, t), "nor one that wants a frame this lane lacks"
    assert a.heard(18, 19, True, t), "the peer stuck on 19, which frame 20's packet carries"
    assert a.step(t) == [(RT, 0xA0)]
    assert not a.heard(18, 19, True, 2 * t - 1), "a poll that crossed the reply on the air"
    assert a.heard(18, 19, True, 2 * t), "...and the next, once the reply could have landed"
    assert a.step(2 * t) == [(RT, 0xA0)]
    assert a.counts()["rt_replies"] == 2


def test_a_poll_that_crossed_the_lanes_frame_is_not_answered(lanes):
    """The peer's tick sends its packet before this console's lands: its
    want is answered by the frame already on the air."""
    a = lanes()
    a.put_rt(20, 17)
    a.step(100)
    assert not a.heard(18, 19, True, 103)
    assert a.step(103) == []


def test_a_poll_from_another_session_is_not_answered(lanes):
    a = lanes()
    a.put_rt(20, 17, session=7)
    a.step(0)
    assert not a.heard(18, 19, True, 5, session=8)


def test_a_frame_that_wants_is_resent_on_the_lanes_clock_until_it_is_given(lanes):
    a = lanes()
    a.put_rt(20, 17, want=True)
    assert a.step(0) == [(RT, 0xA0)]
    assert a.wait_ms(0) == RESEND_MS
    assert a.step(RESEND_MS - 1) == []
    assert a.step(RESEND_MS) == [(RT, 0xA0)]
    a.heard(16, 18, False, RESEND_MS + 1)        # the peer's newest is 16: still wanting
    assert a.step(2 * RESEND_MS) == [(RT, 0xA0)]
    a.heard(17, 18, False, 2 * RESEND_MS + 1)    # 17 arrived: given
    assert a.wait_ms(2 * RESEND_MS + 1) == 0xFFFFFFFF
    assert a.step(10 * RESEND_MS) == []
    assert a.counts()["rt_resent"] == 2


def test_the_resends_of_one_put_are_bounded(lanes):
    a = lanes()
    a.put_rt(20, 17, want=True)
    sent = [len(a.step(t * RESEND_MS)) for t in range(10)]
    assert sum(sent) == 1 + RESEND_MAX
    assert a.wait_ms(10 * RESEND_MS) == 0xFFFFFFFF
    a.put_rt(21, 17, want=True)                  # the console's next frame: the clock again
    assert a.step(10 * RESEND_MS) == [(RT, 0xA0)]
    assert a.wait_ms(10 * RESEND_MS) == RESEND_MS


def test_a_frame_that_does_not_want_is_never_resent(lanes):
    a = lanes()
    a.put_rt(20, 17, want=False)
    a.step(0)
    assert a.wait_ms(0) == 0xFFFFFFFF
    assert a.step(100) == []


def test_a_real_time_frame_the_radio_refused_is_due_again(lanes):
    a = lanes()
    a.put_rt(20, 17)
    assert a.next(0, ok=False) == (RT, 0xA0)
    assert a.counts()["rt_failed"] == 1
    assert a.step(1) == [(RT, 0xA0)]
    a.put(5)
    assert a.next(2, ok=False) == (REL, 5)
    assert a.step(3) == [], "a refused reliable frame is gone"
    assert a.counts()["rel_failed"] == 1


def test_poll_and_reply_heals_a_lost_input_in_a_round_trip(lanes):
    """Two consoles' lanes over an air that loses the host's packet for frame
    5: the guest's next packet says WANT 5, the host's lane answers at once,
    and the guest holds 5 the same millisecond, with no frame of the host's."""
    host, guest = lanes(), lanes()
    host.put_rt(5, 4, session=3, tag=0x05)       # host: frame 5's input, waiting for 4
    host.step(0)                                 # ...lost on the air
    guest.put_rt(5, 5, want=True, session=3, tag=0x15)
    (lane, _), = guest.step(20)                  # the guest's tick for frame 5
    assert lane == RT
    assert host.heard(5, 5, True, 21, session=3), "the guest's poll reaches the host's lane"
    assert host.step(21) == [(RT, 0x05)], "...which hands its frame to the radio at once"
    guest.heard(5, 4, False, 22, session=3)
    assert guest.wait_ms(22) == 0xFFFFFFFF, "the guest holds 5: it resends nothing more"
