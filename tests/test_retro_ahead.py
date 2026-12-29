"""The emulator's own thread on an S3 (experiments/retro_go/port/ahead.h), the
port's file over a frontend that counts (tests/retro_ahead_harness/). A Super
Nintendo's update waits for the picture that is being made, so one comes back with it: an update that shows nothing holds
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


def _run(harness, frame_us, console_us, drawer, updates=40):
    got = subprocess.run([str(harness)] + [str(n) for n in (frame_us, console_us, drawer, updates)],
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stdout
    _updates, due, ran, told, with_picture = map(int, got.stdout.split())
    assert ran == due, "the thread ran each frame it was asked for"
    return told, with_picture


@pytest.mark.parametrize("drawer", (0, 1))
def test_an_update_comes_back_with_the_picture_being_made(harness, drawer):
    """The harness never ends on one that was said to come and did not."""
    told, with_picture = _run(harness, 14000, 5000, drawer)
    assert told > 6 and with_picture >= told


@pytest.mark.parametrize("drawer", (0, 1))
def test_a_game_too_heavy_for_the_console_still_ends_each_update(harness, drawer):
    _, with_picture = _run(harness, 25000, 5000, drawer)
    assert with_picture > 3


def test_a_game_on_time_has_a_picture_in_every_update(harness):
    """A console that comes round once a frame and a game with time to spare:
    a frame has its picture as soon as the console has the last one."""
    _, with_picture = _run(harness, 3000, 16000, 0)
    assert with_picture >= 32


def test_a_late_game_draws_every_third_frame_at_the_most(harness):
    """Behind the console's clock the frames go before the pictures: a few may
    fall in the start, before the thread is late."""
    updates, frame_us = 40, 25000
    got = subprocess.run([str(harness)] + [str(n) for n in (frame_us, 5000, 0, updates)],
                         capture_output=True, text=True, timeout=60)
    _updates, _due, ran, _told, with_picture = map(int, got.stdout.split())
    assert ran // 3 - 3 <= with_picture <= ran // 3 + 3


def test_the_emulator_s_thread_reads_its_core_at_every_look(tmp_path):
    """port/cores.h's wait for core 1, as the S3's compiler makes it: the core's
    number is read inside the loop. Read once before it, the thread waits the
    whole time out and stays on whichever core it is on then."""
    from tools import elf_cart
    if not elf_cart.available("esp32s3"):
        pytest.skip("no esp32s3 toolchain")
    src = tmp_path / "c.c"
    src.write_text('#include "cores.h"\nvoid take(void) { cores_take(); }\nvoid hold(void) { cores_hold(); }\n')
    out = subprocess.run([elf_cart.toolchain("esp32s3")[0], "-O2", "-S", "-o", "-", "-I" + PORT, str(src)],
                         capture_output=True, text=True, check=True).stdout
    lines = [ln.split() for ln in out[out.index("\ntake:"):out.index("\nhold:")].splitlines() if ln.strip()]
    at = {ln[0][:-1]: i for i, ln in enumerate(lines) if ln[0].endswith(":")}
    loops = [(at[ln[-1]], i) for i, ln in enumerate(lines) if at.get(ln[-1], i) < i]
    reads = [i for i, ln in enumerate(lines) if ln[0] == "rsr.prid"]
    assert loops and any(a <= r <= b for a, b in loops for r in reads), out
