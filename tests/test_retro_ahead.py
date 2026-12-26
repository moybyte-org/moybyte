"""The emulator's own thread on an S3 (experiments/retro_go/port/ahead.h, the
Super Nintendo's and the Game Boy Advance's), the port's file over a frontend
that counts (tests/retro_ahead_harness/). An update waits for the picture that
is being made, so one comes back with it: an update that shows nothing holds
the console for its whole wait, and the picture that was ready a moment later
is a console's frame late.
"""

import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, "tests", "retro_ahead_harness", "harness.c")
PORT = os.path.join(ROOT, "experiments", "retro_go", "port")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler (tried $CC, cc, gcc)")
    out = tmp_path_factory.mktemp("retro_ahead") / "ahead"
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-O1",
                    "-g", "-pthread", "-I", PORT, HARNESS, "-o", str(out)], check=True)
    return out


def _run(harness, frame_us, console_us, drawer, updates=40, skipped=0):
    got = subprocess.run([str(harness)] + [str(n) for n in (frame_us, console_us, drawer, updates, skipped)],
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stdout
    _updates, due, ran, told, with_picture, skips = map(int, got.stdout.split())
    assert ran == due, "the thread ran each frame it was asked for"
    return told, with_picture, skips


@pytest.mark.parametrize("drawer", (0, 1))
def test_an_update_comes_back_with_the_picture_being_made(harness, drawer):
    """The harness ends on one that was said to come and did not."""
    told, with_picture, _ = _run(harness, 14000, 5000, drawer)
    assert told > 6 and with_picture >= told


@pytest.mark.parametrize("drawer", (0, 1))
def test_a_game_too_heavy_for_the_console_still_ends_each_update(harness, drawer):
    _, with_picture, _ = _run(harness, 25000, 5000, drawer)
    assert with_picture > 3


def test_a_picture_the_core_did_not_draw_holds_no_update(harness):
    _, with_picture, skips = _run(harness, 14000, 5000, 0, skipped=3)
    assert skips > 2 and with_picture > 6
