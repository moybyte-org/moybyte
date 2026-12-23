"""The speaker's output beside a microphone on its clocks, executed: the real
`native/moy_audio/moy_aud_out.c`, built as a board with one builds it, against
`tests/moy_aud_out_harness/`'s fake of ESP-IDF's I2S driver. A recording holds
a receive ring and gives it back at its end, and nothing of it stops the
speaker's channel or the codec's master clock."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "tests" / "moy_aud_out_harness"

BOARDS = {
    # the P4s with an ES8311: 44.1 kHz stereo to a mono DAC
    "stereo": ["-DMOY_AUDIO_STEREO=1", "-DMOY_AUDIO_DAC_MONO=1"],
    # the CoreS3: 22.05 kHz mono, its master clock a whole division
    "mono": [],
}


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_a_recording_takes_its_ring_and_gives_it_back_under_a_playing_speaker(board, tmp_path):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    exe = tmp_path / "aud_out"
    subprocess.run(
        [cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
         "-DMOY_ON_BOARD=1", "-DMOY_HAS_SPEAKER_BCK=1", "-DMOY_API_MIC=1", "-DMOY_HAS_MIC_DIN=1",
         *BOARDS[board], "-I", str(HARNESS / "stubs"), "-I", str(ROOT / "native" / "moy_audio"),
         str(HARNESS / "main.c"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout == "PASS\n", out.stdout + out.stderr
