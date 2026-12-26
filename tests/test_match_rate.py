"""A match's rate (docs/netplay_v1.md, THE RATE), over the real session on a
simulated clock: two consoles whose loops are busy as long as a tick's frame
takes on their board, an air with a lag, a jitter and losses. The frame times
are the pass's records of 2026-12-26."""

import random

import pytest

import test_netplay as netplay_test

IN_STEPS = 4            # moy_match.h's MOY_MATCH_IN_STEPS, in an input packet's byte 22


def _play(costs, secs=20, seed=1, loss=0.02, cost_at=None, outage=None, older=False, whole=False):
    """The match of a host and a guest whose drawn ticks take `costs` ms:
    (host, guest, the host's [(ms, frame)]). `cost_at(i, frame)` is a tick's
    extra ms, `outage` a (from, to) in ms in which the air carries nothing;
    `older` a guest that never says it takes a step after a step."""
    rng, air, t, ticks = random.Random(seed), ([], []), [0.0, 0.0], []

    class Air:
        def sender(self, i):
            def send(p):
                if rng.random() < loss or (outage and outage[0] <= t[i] < outage[1]):
                    return
                p = bytearray(p)
                if older and i == 1:
                    p[22] &= ~IN_STEPS & 0xFF
                air[1 - i].append((t[i] + 3 + 3 * rng.random(), bytes(p)))
            return send
    ends = [e[0] for e in netplay_test._match(Air(), tick_hz=60)]
    ends[0]._m._m.s.whole = whole
    while min(t) < secs * 1000:
        i = 0 if t[0] <= t[1] else 1
        s, now = ends[i], 1000 + int(t[i])
        for at, p in sorted(q for q in air[i] if q[0] <= t[i]):
            s.on_packet(p, now)
        air[i][:] = [q for q in air[i] if q[0] > t[i]]
        due, ran = s.due(now), False
        if s.gate(now, due):
            if due or s.waiting:
                ran = s.advance(rng.getrandbits(4), now)
            else:
                s.resend()
        if ran:
            t[i] += costs[i] * (0.97 + 0.06 * rng.random())
            t[i] += cost_at(i, s.frame) if cost_at else 0
            if i == 0:
                ticks.append((t[0], s.frame))
        else:
            t[i] += 2
    host, guest = ends
    assert host.desync < 0 and guest.desync < 0 and host.checks > 5
    assert (host.step_from, host.tick_hz) == (guest.step_from, guest.tick_hz)
    return host, guest, ticks


def _rate(ticks, last_ms=5000):
    tail = [k for k in ticks if k[0] > ticks[-1][0] - last_ms]
    return (tail[-1][1] - tail[0][1]) * 1000 / (tail[-1][0] - tail[0][0])


@pytest.mark.parametrize("costs,hz", [
    ((12.0, 19.1), 50),         # Harpoon Pop, a P4 with a Guition S3
    ((19.1, 19.1), 50),
    ((17.1, 21.2), 45),         # Brick Siege, the same pair
    ((21.2, 21.2), 45),
    ((17.95, 17.95), 50),       # two Guition P4s
    ((23.5, 8.0), 40),
    ((12.0, 32.5), 30),         # a CoreS3
    ((17.1, 17.1), 60),         # two Waveshare P4s: 58 a second is a match at 60
    ((8.7, 12.6), 60),          # Brick Siege Lua
])
def test_a_match_plays_at_the_highest_rate_its_slower_console_holds(costs, hz):
    """Under STEP_BAR% of 60 the match steps to the highest of 50, 45, 40 and
    30 it ticks at, soon (a second to settle, one and a half to read), and
    holds it: the game keeps its speed, a tick's dt being the rate's."""
    for seed in range(4):
        host, guest, ticks = _play(costs, seed=seed)
        assert host.tick_hz == hz, (seed, host.tick_hz)
        assert _rate(ticks) > hz * 0.95, (seed, _rate(ticks))
        if hz == 60:
            assert host.step_from is None
            continue
        at = next(ms for ms, f in ticks if f >= host.step_from)
        near = costs == (17.95, 17.95)      # at the bar itself: a later window may say it
        assert at < (15000 if near else 4200), (seed, at)
        assert host.dt_at(host.frame) == guest.dt_at(host.frame) == 1 / hz


@pytest.mark.parametrize("where", [0, 1])
def test_one_long_tick_is_no_rate(where):
    """A hitch of either console, or a moment of a dead air, leaves the match
    at its rate: a window's longest tick is left out of the reading."""
    for f in range(70, 200, 13):
        host, _g, _t = _play((8.7, 12.6), secs=8, seed=f,
                             cost_at=lambda i, frame: 400 if (i, frame) == (where, f) else 0)
        assert host.step_from is None, f
        host, _g, _t = _play((8.7, 12.6), secs=8, seed=f, outage=(f * 17, f * 17 + 300))
        assert host.step_from is None, f


def test_a_scene_that_grows_heavier_steps_the_match_down_again():
    """A step after a step, at a frame both name alike: the match's clock runs
    on over both, with no jump and the same on the two consoles."""
    host, guest, ticks = _play((12.0, 19.1), cost_at=lambda i, f: 9.5 if i and f > 400 else 0)
    assert host.tick_hz == guest.tick_hz == 30 and host.step_from > 400
    assert _rate(ticks) > 29
    f = host.step_from
    was = round(1 / host.dt_at(f - 1))      # 40 where a window saw both scenes
    assert was in (50, 45, 40) and host.dt_at(f) == 1 / 30
    ms = [host.ms(k) for k in range(f - 60, f + 60)]
    assert ms == [guest.ms(k) for k in range(f - 60, f + 60)]
    assert {b - a for a, b in zip(ms[:60], ms[1:61])} <= {1000 // was, -(-1000 // was)}
    assert {b - a for a, b in zip(ms[60:], ms[61:])} == {33, 34}


@pytest.mark.parametrize("kw", [{"older": True}, {"whole": True}])
def test_a_guest_that_takes_one_step_and_a_match_on_a_file_go_to_thirty(kw):
    """A console of before the steps in between hears 30 and nothing after
    it, and an emulator's tick is one or two whole frames."""
    host, _guest, ticks = _play((12.0, 19.1), **kw)
    assert host.tick_hz == 30 and _rate(ticks) > 29
