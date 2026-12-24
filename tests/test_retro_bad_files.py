"""A bad ROM file makes no Retro module read or write outside its memory
(experiments/retro_go/check_bad.py, which makes the files and says more). The
modules an ESP32-S3 runs, where a game's stray read restarts the board: here
the files cut short, too long and made to poke everywhere, a second of each."""

import hashlib
import os
import shutil
import sys

import pytest

RETRO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "retro_go")


@pytest.fixture(scope="module")
def check():
    sys.path.insert(0, RETRO)
    try:
        import check_bad
    finally:
        sys.path.remove(RETRO)
    return check_bad


@pytest.mark.parametrize("system", ["gbc", "nes", "sms", "pce"])
def test_a_bad_file_plays_or_is_refused(check, system, tmp_path):
    stamp = os.path.join(RETRO, ".src", ".git", "patched")
    with open(os.path.join(RETRO, "moybyte.patch"), "rb") as f:
        patch = hashlib.sha256(f.read()).hexdigest()
    if shutil.which("cc") is None or not os.path.exists(stamp) or patch not in open(stamp).read():
        pytest.skip("no C compiler, or fetch.sh has not made today's .src")
    exe = check.compile_all(system, str(tmp_path))
    files = [f for f in check.files(system) if f[0].startswith(("good", "empty", "cut", "poker")) or "over" in f[0]
             or f[0].endswith("banks")][:60]
    wrong = {f[0]: check.play(exe, 60, None, *f)[0] for f in files}
    assert not {k: v for k, v in wrong.items() if v}


@pytest.mark.parametrize("system", ["gbc", "nes", "sms", "pce", "gba", "gen", "snes", "ps1"])
def test_the_files_are_the_same_every_time_and_none_is_anybodys(check, system):
    def names():
        return [(f[0], f[1], hashlib.sha256(f[2]).digest()) for f in check.files(system)]
    first = names()
    assert first == names() and len(first) > 80
    assert {"good", "empty", "poker 0"} <= {n for n, _, _ in first}
