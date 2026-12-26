"""Retro's sound of a game that runs behind its clock (experiments/retro_go/
port/longer.h), compiled on its own: a frame's samples made longer by a repeat
of the last ones, and given as they are where it is not asked to."""
import array
import ctypes
import math
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.path.join(ROOT, "experiments", "retro_go", "port")
RATE = 22050
FRAME = 368                             # a frame's samples at 60 a second
LEAST, MOST = 184, 440                  # LONGER_LEAST, LONGER_MOST


@pytest.fixture
def longer(tmp_path):
    cc = shutil.which("cc")
    if cc is None:
        pytest.skip("no C compiler")
    src, lib = str(tmp_path / "longer.c"), str(tmp_path / "longer.so")
    with open(src, "w") as f:
        f.write('#include "longer.h"\n'
                "int run(int16_t *out, const int16_t *x, int n, int more) { return longer(out, x, n, more); }\n")
    subprocess.check_call([cc, "-O2", "-Wall", "-Werror", "-shared", "-fPIC", "-I", PORT, "-o", lib, src, "-lm"])
    run = ctypes.CDLL(lib).run

    def frame(x, more):
        out = (ctypes.c_int16 * (len(x) + MOST))()
        n = run(out, (ctypes.c_int16 * len(x))(*x), len(x), more)
        return array.array("h", out[:n])
    return frame


def _tone(hz, frames):
    return [int(9000 * math.sin(2 * math.pi * hz * i / RATE)) for i in range(FRAME * frames)]


def test_a_game_that_keeps_up_is_heard_to_the_sample(longer):
    x = _tone(220, 20)
    got = array.array("h")
    for k in range(20):
        got += longer(x[k * FRAME:(k + 1) * FRAME], 0)
    assert list(got) == x


@pytest.mark.parametrize("hz", [60, 110, 220, 441, 1000])
def test_a_repeat_lengthens_a_tone_without_a_click(longer, hz):
    """Every second frame longer: more samples, each repeat between LEAST and
    MOST, and no step between two samples a clean tone does not have."""
    frames = 40
    x = _tone(hz, frames)
    got = array.array("h")
    for k in range(frames):
        out = longer(x[k * FRAME:(k + 1) * FRAME], k > 1 and k % 2)
        assert len(out) == FRAME or LEAST <= len(out) - FRAME <= MOST
        got += out
    assert len(got) >= len(x) + LEAST * (frames // 2 - 1)
    step = max(abs(a - b) for a, b in zip(x, x[1:]))
    assert max(abs(a - b) for a, b in zip(got, got[1:])) <= step * 1.1 + 2
    # its pitch: as often through zero a second as the tone
    ups = sum(1 for a, b in zip(got, got[1:]) if a < 0 <= b)
    assert abs(ups * RATE / len(got) - hz) <= 0.04 * hz + 1


def test_a_short_frame_is_given_as_it_is(longer):
    assert list(longer([5] * 100, 1)) == [5] * 100
    assert len(longer([], 1)) == 0
