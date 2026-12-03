"""The browser's boot animation (firmware/web_runner/web_boot.py's _BootPlay):
its frames are the page's until it ends, the chime goes into the mix at the
sample the sink will play at the "da", and from then the animation's clock
is the sink's count of played samples; with a sink that does not move it
keeps its own clock and the chime never starts."""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Boot:
    """moy_boot's face (native/moy_kernel/modmoy_boot.c)."""
    DURATION, CHIME, STILL = 3800, 800, 3550

    def __init__(self):
        self.frames = []
        self.chimed = []
        self.over = False

    def frame(self, buf, w, h, swap, t, pal):
        assert len(buf) == w * h * 2
        self.frames.append(t)
        return 0

    def chime(self, rate):
        self.chimed.append(rate)
        return True

    def chime_over(self):
        return self.over


class _Cv:
    w, h = 32, 24


class _Pump:
    rate = 48000

    def __init__(self):
        self.sent = 0
        self.n = 0


@pytest.fixture
def web(monkeypatch):
    for p in ("firmware/web_runner", "device", "runtime"):
        d = os.path.join(ROOT, p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        import web_boot
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    mb = _Boot()
    now = [1000]
    monkeypatch.setattr(web_boot, "_MB", mb)
    monkeypatch.setattr(web_boot, "_ticks_ms", lambda: now[0])
    return web_boot, mb, now


def test_silent_it_plays_on_its_own_clock_and_ends(web):
    wb, mb, now = web
    play = wb._BootPlay(_Cv(), b"\0" * 12, 1)
    assert play.step(_Cv(), None, -1)
    for ms in (100, 900, 2500):
        now[0] = 1000 + ms
        assert play.step(_Cv(), None, -1)
    assert mb.frames == [0, 100, 900, 2500]
    now[0] = 1000 + 3800
    assert not play.step(_Cv(), None, -1) and not play.shows
    assert mb.chimed == []


def test_the_chime_sets_the_clock_once_the_sink_plays(web):
    wb, mb, now = web
    pump = _Pump()
    play = wb._BootPlay(_Cv(), b"\0" * 12, 0)
    pump.sent, played = 4800, 0                 # the sink 100 ms behind the mix
    play.step(_Cv(), pump, played)
    now[0] += 650                               # 800 - 100 ms not reached yet
    play.step(_Cv(), pump, played + 1)
    assert mb.chimed == []
    now[0] += 60
    pump.sent += 3000
    play.step(_Cv(), pump, played + 2)
    assert mb.chimed == [48000] and play.at == 7800 and play.sounds
    # 50 ms of the chime played: the animation stands 50 ms past the "da".
    now[0] += 30
    play.step(_Cv(), pump, 7800 + 2400)
    assert mb.frames[-1] == 850
    # the clock never goes back, whatever the count says
    now[0] += 10
    play.step(_Cv(), pump, 7800 + 2399)
    assert mb.frames[-1] == 850
    # past the end the page shows the console again; the chime's tail keeps it
    play.step(_Cv(), pump, 7800 + 48 * 3000)
    assert not play.shows and play.sounds
    mb.over = True
    assert not play.step(_Cv(), pump, 7800 + 48 * 3100)


def test_a_sink_that_stands_still_never_starts_the_chime(web):
    wb, mb, now = web
    pump = _Pump()
    play = wb._BootPlay(_Cv(), b"\0" * 12, 0)
    play.step(_Cv(), pump, 0)
    for _ in range(4):
        now[0] += 300
        play.step(_Cv(), pump, 0)
    assert mb.chimed == [] and mb.frames[-1] == 1200


def test_the_switch_and_the_module_decide_whether_it_plays(web, monkeypatch):
    wb, _mb, _now = web

    class _Ws:
        boot_anim = False
        theme_colors = None

    assert wb._boot_made(_Ws(), _Cv()) is None
    monkeypatch.setattr(wb, "_MB", None)
    _Ws.boot_anim = True
    assert wb._boot_made(_Ws(), _Cv()) is None


def test_it_follows_the_glass_through_a_resize(web):
    """A page that resizes the console while it plays (the site's hero sizes
    its frame once the player says what it needs) keeps the animation, at
    the new size and the same point of its timeline."""
    wb, mb, now = web

    class _Big:
        w, h = 40, 30

    play = wb._BootPlay(_Cv(), b"\0" * 12, 1)
    assert play.step(_Cv(), None, -1)
    now[0] += 500
    assert play.step(_Big(), None, -1) and play.shows
    assert (play.w, play.h) == (40, 30) and len(play.buf) == 40 * 30 * 2
    assert mb.frames == [0, 500]
    now[0] += 3300
    assert not play.step(_Big(), None, -1) and not play.shows


def test_a_sink_that_starts_after_the_chime_leaves_it_silent(web):
    """A context resumed mid-play (the page's first tap) starts no chime past
    its moment: the animation goes on on its own clock, never held back
    until a late chime catches up."""
    wb, mb, now = web
    pump = _Pump()
    play = wb._BootPlay(_Cv(), b"\0" * 12, 0)
    play.step(_Cv(), pump, -1)
    for _ in range(4):
        now[0] += 300
        play.step(_Cv(), pump, -1)
    played = 0
    for _ in range(5):
        now[0] += 100
        pump.sent += 4800
        played += 4800
        play.step(_Cv(), pump, played)
    assert mb.chimed == [] and not play.sounds
    assert mb.frames[-5:] == [1300, 1400, 1500, 1600, 1700]
