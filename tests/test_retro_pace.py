"""How fast a game plays in Retro (experiments/retro_go/port/moy_sdl.c, every
Retro-Go core's hooks; its README, The step): the port's own file built here
over a console and a step that only count (tests/retro_pace_harness/), its
clock the test's. A console comes round as often as it likes, and the
emulator runs sixty frames a second of it.
"""

import ctypes
import itertools
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, "tests", "retro_pace_harness")
PORT = os.path.join(ROOT, "experiments", "retro_go", "port")
# The clock and the sleep are the harness's (harness.c).
CFLAGS = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O1", "-g", "-shared", "-fPIC",
          "-Dusleep=h_usleep", "-Dclock_gettime=h_clock_gettime",
          '-DMOY_RG_CORE="gbc"', "-DSTATS_FRAMES=300"]
LOADS = itertools.count()


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler (tried $CC, cc, gcc)")
    out = tmp_path_factory.mktemp("retro_pace") / "pace.so"
    subprocess.run([cc] + CFLAGS + ["-I", HARNESS, "-I", PORT,
                                    os.path.join(PORT, "moy_sdl.c"),
                                    os.path.join(HARNESS, "harness.c"), "-o", str(out)], check=True)
    return out


class Game:
    """One run of the port, a load of its library."""

    def __init__(self, library, match=0):
        own = library.with_name("pace%d.so" % next(LOADS))
        shutil.copy(library, own)
        self.lib = ctypes.CDLL(str(own))
        self.lib.update.argtypes = [ctypes.c_float]
        self.lib.update.restype = None
        ctypes.c_int.in_dll(self.lib, "h_match").value = match
        self.lib.init()

    def __getattr__(self, name):
        return ctypes.c_int.in_dll(self.lib, "h_" + name).value

    @property
    def now(self):
        return ctypes.c_int64.in_dll(self.lib, "h_now").value

    def play(self, work_us, seconds=60):
        """`seconds` on a console whose frame takes `work_us` beside the
        update: the frames each update ran, and the seconds it took. The
        update's time is the console's, whole milliseconds of its clock."""
        now = ctypes.c_int64.in_dll(self.lib, "h_now")
        ran, start, last = [], now.value, now.value // 1000
        while now.value - start < seconds * 1000000:
            now.value += work_us
            ms = now.value // 1000
            before = self.frames
            self.lib.update((ms - last) / 1000.0)
            self.lib.draw()
            ran.append(self.frames - before)
            last = ms
        return ran, (now.value - start) / 1000000.0


# A console's frame beside the update, from the fastest loop seen on a P4 to
# an S3's thirty a second and one that misses it.
@pytest.mark.parametrize("work_us", (10000, 11100, 12500, 14400, 16667, 20000, 33333, 41000))
def test_a_game_keeps_its_speed_however_often_the_console_comes_round(library, work_us):
    g = Game(library)
    ran, took = g.play(work_us)
    assert sum(ran) / took == pytest.approx(60, abs=0.1)
    sound = ctypes.c_int64.in_dll(g.lib, "h_snd").value
    assert sound / took == pytest.approx(22050, rel=0.002), "the sound keeps the game's speed"
    assert g.waits_locked == 0
    if work_us >= 20000:
        assert g.waits == 0, "a console slower than the game never waits"


@pytest.mark.parametrize("samples", (532, 533, 534))
def test_the_sound_is_a_sixtieth_a_frame_whatever_a_core_rounds_it_to(library, samples):
    """A stream fed fewer samples than it plays runs dry, a few at a time,
    for as long as the game does."""
    g = Game(library)
    ctypes.c_int.in_dll(g.lib, "h_samples").value = samples
    ran, _took = g.play(16667)
    sound = ctypes.c_int64.in_dll(g.lib, "h_snd").value
    ahead = 22050 // 20
    # the last frame's sound goes with the frame after it here
    assert sound == ahead + (sum(ran) - 1) * 22050 // 60


def test_a_stream_emptied_at_the_start_gets_its_lead_again_and_only_once(library):
    """A page takes its whole depth the moment a sound begins."""
    g = Game(library)
    held = ctypes.c_int.in_dll(g.lib, "h_held")
    g.play(16667, seconds=0.1)
    for want in (22050 // 20, 0, 0):
        held.value, before = 0, ctypes.c_int64.in_dll(g.lib, "h_snd").value
        ran, _took = g.play(16667, seconds=0.016)
        assert sum(ran) == 1
        got = ctypes.c_int64.in_dll(g.lib, "h_snd").value - before
        assert got - want in (367, 368)


@pytest.mark.parametrize("work_us", (10000, 12500, 14400))
def test_a_console_faster_than_the_game_shows_each_picture_once(library, work_us):
    ran, took = Game(library).play(work_us)
    assert set(ran) == {1}, "an update ran no frame, and the last picture was shown again"


@pytest.mark.parametrize("hz, ms", ((60, (16, 17, 17)), (30, (33, 33, 34))))
def test_a_match_runs_its_ticks_and_never_waits(library, hz, ms):
    """A match's update is its tick, which a native module is told in whole
    milliseconds and a wasm module as a fraction: each runs the tick's own
    frames, no more and no fewer, whatever its console's clock does."""
    told = {"native": lambda tick: ms[tick % 3] / 1000.0, "wasm": lambda tick: 1.0 / hz}
    for said, dt in told.items():
        for work_us in (3000, 16000):
            g = Game(library, match=1)
            now = ctypes.c_int64.in_dll(g.lib, "h_now")
            for tick in range(600):
                now.value += work_us
                before, at = g.frames, g.now
                g.lib.update(dt(tick))
                g.lib.draw()
                assert g.now == at, "a match's update waited"
                assert g.frames - before == 60 // hz, (said, tick)


def test_the_log_says_what_was_run_and_what_was_drawn(library, capfd):
    """tools/retro_speed.py reads a system's speed from these lines: a console
    that comes round thirty times a second runs sixty frames and draws half."""
    game = Game(library)
    game.play(33333, seconds=11)
    lines = [ln for ln in capfd.readouterr().err.splitlines() if ln.startswith("gbc: ")]
    got = [tuple(int(w) for w in re.findall(r"\d+", ln)) for ln in lines]
    assert len(got) == 2, lines
    for frames, drawn, ms in got:
        assert frames == pytest.approx(300, abs=3) and ms == pytest.approx(5000, abs=60)
        assert drawn == pytest.approx(150, abs=2)
