"""The radio service's two lanes (native/moy_net/moy_radio.h, #350): the
real-time lane's frame leaves first and the newest replaces an unsent one,
the reliable lane leaves in order only while the real-time lane is idle, a
peer's poll is answered at once unless it crossed the lane's last frame on
the air (REPLY_MS), and a frame that wants is resent on the lane's clock until a frame heard gives it.
The reliable lane's stream crosses an air that loses and reorders frames
whole and in order, in a ring of a fixed size, resending what the
receiver's acks name lost and finding its pace; the beam over it is
tests/test_link_beam.py's.
The match's half, its input packet's WANT and the peek that reads it, is
tests/test_espnow_link.py's."""

import ctypes
import os
import random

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
    part = native_build.Part("radio_lanes", ("moy_radio.h", "moy_radio.c", "moy_radio_stream.c",
                                             "moy_link.h", "lanes_shim.c"), (NET, SHIM))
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
        ("lanes_next_frame", [P, U32, ctypes.c_char_p, U32, ctypes.POINTER(U32)],
         ctypes.c_int),
        ("stream_new", [ctypes.c_int, U32, U32, U32], P),
        ("stream_free", [P], None),
        ("stream_room", [P], U32),
        ("stream_fill", [P, ctypes.c_char_p, U32], U32),
        ("stream_pump", [P, P, U32], None),
        ("stream_ack_due", [P, U32], ctypes.c_int),
        ("stream_ack", [P, P, U32], ctypes.c_int),
        ("stream_heard", [P, ctypes.c_char_p, U32], ctypes.c_int),
        ("stream_held", [P], U32),
        ("stream_take", [P, ctypes.c_char_p, U32], U32),
        ("stream_info", [P, ctypes.POINTER(U32)], None),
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


# -- the reliable lane's stream -------------------------------------------------

SEND, TAKE = 1, 2
PACE, PACE_MAX = 60, 4000
CHUNK = 233                     # a v1 frame's beam chunk
INFO = ("base", "next", "top", "limit", "rate", "sent", "resent", "refused", "bytes",
        "chunks", "w", "cap", "across")


class End:
    """One end of a stream over its console's lanes."""

    def __init__(self, lib, lanes, role, cap, size, chunk=CHUNK):
        self.lib, self.lanes = lib, lanes
        self.e = lib.stream_new(role, cap, size, chunk)
        self.inbox = []

    def close(self):
        self.lib.stream_free(self.e)

    def info(self):
        out = (U32 * len(INFO))()
        self.lib.stream_info(self.e, out)
        return dict(zip(INFO, out))


class Air:
    """Each console's radio hands the air `per_ms` frames a millisecond (the
    lanes' choice, as the service's task does). The air loses `drop` of
    them and holds `hold` of them back up to HOLD_MS past later ones, and a
    console's receive ring keeps `inbox` frames between two of its user's
    frames, losing the rest. The ack lies, so a sender never hears of a
    loss but from its receiver."""
    HOLD_MS = 12

    def __init__(self, drop=0.0, hold=0.0, per_ms=2, inbox=None, seed=1):
        self.drop, self.hold, self.per_ms, self.inbox = drop, hold, per_ms, inbox
        self.rnd = random.Random(seed)
        self.flying = []                # (lands, seq, to, frame)
        self.seq = 0

    def radio(self, lanes, to, now, rt_seen=None):
        buf = ctypes.create_string_buffer(1500)
        n = U32()
        for _ in range(self.per_ms):
            lane = lanes.lib.lanes_next_frame(lanes.r, now, buf, 1500, ctypes.byref(n))
            if lane == NONE:
                return
            lanes.lib.lanes_sent(lanes.r, lane, 1, now)
            if rt_seen is not None:
                rt_seen.append(lane)
            if lane == RT or self.rnd.random() < self.drop:
                continue                # a match's input is not this stream's
            late = self.rnd.randint(1, self.HOLD_MS) if self.rnd.random() < self.hold else 0
            self.seq += 1
            self.flying.append((now + late, self.seq, to, buf.raw[:n.value]))

    def land(self, now):
        due = sorted(f for f in self.flying if f[0] <= now)
        self.flying = [f for f in self.flying if f[0] > now]
        for _at, _seq, to, frame in due:
            if self.inbox is None or len(to.inbox) < self.inbox:
                to.inbox.append(frame)

    @staticmethod
    def drain(end):
        for frame in end.inbox:
            end.lib.stream_heard(end.e, frame, len(frame))
        end.inbox.clear()


def _cross(lib, size=200000, cap=CHUNK * 64, air=None, qcap=4096, frame_ms=16,
           limit_ms=120000, each=None, rt_every=None, seed=5):
    """A stream of `size` random bytes from A's console to B's: each user
    fills, pumps, takes and acks on its frame (every `frame_ms`), the
    radios run every millisecond, and each user reads what its console heard
    on its frame, as the match's poll does. The bytes B's user took, both
    ends and A's lanes' counts."""
    data = random.Random(seed).randbytes(size)
    air = air or Air()
    la, lb = Lanes(lib, qcap=qcap), Lanes(lib, qcap=qcap)
    a, b = End(lib, la.r, SEND, cap, size), End(lib, lb.r, TAKE, cap, size)
    fed, got = 0, bytearray()
    out = ctypes.create_string_buffer(cap)
    rt_seen = []
    try:
        for now in range(limit_ms):
            if now % frame_ms == 0:
                air.drain(a)
                air.drain(b)
                room = lib.stream_room(a.e)
                if room and fed < size:
                    fed += lib.stream_fill(a.e, data[fed:fed + room], min(room, size - fed))
                lib.stream_pump(a.e, la.r, now)
                k = lib.stream_take(b.e, out, cap)
                got += out.raw[:k]
                if lib.stream_ack_due(b.e, now):
                    lib.stream_ack(b.e, lb.r, now)
                if rt_every and now % rt_every == 0:
                    la.put_rt(now // rt_every & 0xFFFF, 0)
                    rt_seen.clear()
            air.radio(la, b, now, rt_seen if rt_every else None)
            if rt_every and now % rt_every == 0:
                assert rt_seen[:1] == [RT], "the real-time frame left first"
            air.radio(lb, a, now)
            air.land(now)
            if each is not None:
                each(a, b, now)
            if len(got) == size and a.info()["base"] == a.info()["chunks"]:
                return bytes(got), data, a.info(), b.info(), la.counts()
        raise AssertionError("the stream never crossed: %r %r" % (a.info(), b.info()))
    finally:
        a.close()
        b.close()
        la.close()
        lb.close()


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_a_stream_crosses_a_lossy_reordering_air_whole_and_in_order(lib, seed):
    got, data, a, _b, _c = _cross(lib, air=Air(drop=0.2, hold=0.15, seed=seed), seed=seed)
    assert got == data
    assert a["resent"] > 0, "what the acks named lost was sent again"


def test_the_holes_an_ack_names_are_resent_and_nothing_else(lib):
    """Over an air that loses nothing a stream resends nothing; over one that
    loses a fifth, it resends about what was lost, not the window."""
    _g, _d, clean, _b, _c = _cross(lib, air=Air())
    assert clean["resent"] == 0
    _g, _d, lossy, _b, _c = _cross(lib, air=Air(drop=0.2, seed=9))
    new = lossy["sent"] - lossy["resent"]
    assert new == lossy["chunks"]
    assert 0.1 * new < lossy["resent"] < 0.6 * new


def test_the_window_bounds_a_streams_ram(lib):
    """A megabyte through a 16-chunk ring: neither end ever holds more than
    its ring, and the sender never runs more than the window past the
    receiver's lowest lack."""
    cap = CHUNK * 16

    def check(a, b, now):
        ia, ib = a.info(), b.info()
        assert ia["w"] == 16 and ia["next"] - ia["base"] <= ia["w"]
        assert ia["bytes"] - min(ia["base"] * CHUNK, ia["bytes"]) <= cap
        assert ib["top"] - ib["bytes"] // CHUNK <= ib["w"]
        assert b.lib.stream_held(b.e) <= cap
    got, data, a, _b, _c = _cross(lib, size=1 << 20, cap=cap,
                                  air=Air(drop=0.1, hold=0.1, seed=4), each=check)
    assert got == data


def test_the_pace_rises_on_a_clean_air(lib):
    """A radio that clears four frames a millisecond under the console's
    16 KB lane: the pace climbs from its start. What is resent is the little
    an idle sender sends again of what is still on its way (an ack names
    every lack once nothing else is left)."""
    rates = []
    _g, _d, a, _b, _c = _cross(lib, size=600000, qcap=16 * 1024, air=Air(per_ms=4),
                               each=lambda a, b, now: rates.append(a.info()["rate"]))
    assert rates[0] == PACE
    assert max(rates) > 4 * PACE
    assert a["resent"] < a["chunks"] // 10


def test_the_pace_backs_off_when_the_lane_refuses(lib):
    """A radio that takes one frame every 5 ms under a lane whose ring holds
    eight: the lane refuses, and the pace settles near what the radio
    clears (200 a second), never the clean air's."""
    rates = []

    class Slow(Air):
        def radio(self, lanes, to, now, rt_seen=None):
            if now % 5 == 0:
                Air.radio(self, lanes, to, now, rt_seen)
    _g, _d, a, _b, counts = _cross(lib, size=300000, qcap=8 * (CHUNK + 1 + 4 + 8),
                                   air=Slow(per_ms=1),
                                   each=lambda a, b, now: rates.append(a.info()["rate"]))
    assert a["refused"] > 0 and counts["rel_full"] > 0
    tail = rates[len(rates) // 2:]
    assert max(tail) < 400 and sum(tail) / len(tail) < 300


def test_the_pace_backs_off_when_the_holes_grow(lib):
    """A receiver whose ring keeps 12 frames between its user's frames (750
    a second) under a radio that clears four a millisecond, which never
    refuses: past that rate the holes its acks name grow faster than a
    quarter of what was sent, and the pace falls back from its peak."""
    rates = []
    got, data, a, _b, _c = _cross(lib, size=1 << 20, cap=CHUNK * 512, qcap=16 * 1024,
                                  air=Air(per_ms=4, inbox=12),
                                  each=lambda a, b, now: rates.append(a.info()["rate"]))
    assert got == data
    peak = max(rates)
    assert 4 * PACE < peak < PACE_MAX
    assert min(rates[rates.index(peak):]) <= peak * 3 // 4
    tail = rates[len(rates) // 2:]
    assert sum(tail) / len(tail) < 1500


def test_the_real_time_frame_leaves_first_while_a_stream_runs(lib):
    """A match's input put every tick while a stream fills the reliable lane
    leaves at the radio's next frame, ahead of every chunk queued."""
    got, data, _a, _b, counts = _cross(lib, size=300000, rt_every=33,
                                       air=Air(drop=0.1, seed=2))
    assert got == data
    assert counts["rt_sent"] == counts["rt_puts"] > 0
