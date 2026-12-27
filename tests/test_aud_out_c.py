"""The speaker's output beside a microphone on its clocks, executed: the real
`native/moy_audio/moy_aud_out.c`, built as a board with one builds it, against
`tests/moy_aud_out_harness/`'s fake of ESP-IDF's I2S driver. A recording holds
a receive ring and gives it back at its end, and nothing of it stops the
speaker's channel or the codec's master clock. An S3 makes the speaker's memory
at the boot with its clock, codec and amplifier off until a first sound."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "tests" / "moy_aud_out_harness"

BOARDS = {
    # the P4s with an ES8311: 44.1 kHz stereo to a mono DAC
    "stereo": ["-DMOY_AUDIO_STEREO=1", "-DMOY_AUDIO_DAC_MONO=1", "-DCONFIG_IDF_TARGET_ESP32P4=1"],
    # ...and in a game's start with no console, whose ring is half as long (moy_l2.h)
    "game": ["-DMOY_AUDIO_STEREO=1", "-DMOY_AUDIO_DAC_MONO=1", "-DCONFIG_IDF_TARGET_ESP32P4=1",
             "-DH_GAME=1"],
    # the CoreS3: 22.05 kHz mono, its master clock a whole division
    "mono": ["-DCONFIG_IDF_TARGET_ESP32S3=1"],
}


@pytest.fixture(params=sorted(BOARDS))
def exe(request, tmp_path):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    out = tmp_path / "aud_out"
    subprocess.run(
        [cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
         "-DMOY_ON_BOARD=1", "-DMOY_HAS_SPEAKER_BCK=1", "-DMOY_API_MIC=1", "-DMOY_HAS_MIC_DIN=1",
         *BOARDS[request.param], "-I", str(HARNESS / "stubs"),
         "-I", str(ROOT / "native" / "moy_audio"), str(HARNESS / "main.c"), "-o", str(out)],
        check=True)
    return out


def _passes(*argv):
    out = subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout == "PASS\n", out.stdout + out.stderr


def test_a_recording_takes_its_ring_and_gives_it_back_under_a_playing_speaker(exe):
    """...after a start that found no memory, which the next one makes good."""
    _passes(exe)


def test_a_codec_that_does_not_answer_is_asked_once(exe):
    _passes(exe, "no codec")


OUT = """
#include "moy_aud.h"
#include "moy_audio_snd.h"
static int starts, dead;
int moy_aud_out_start(void) { starts++; return dead ? MOY_AUD_OUT_FAILED : MOY_AUD_OUT_RUNNING; }
int moy_aud_out_plays(void) { return starts && !dead; }
void moy_aud_out_shallow(int on) { (void)on; }
int moy_aud_out_rate(void) { return 22050; }
int moy_aud_out_channels(void) { return 1; }
void moy_aud_lock(void) {}
int moy_aud_trylock(void) { return 1; }
void moy_aud_unlock(void) {}
uint64_t moy_aud_now_us(void) { return 0; }
int main(int argc, char **argv) {
    (void)argv;
    dead = argc > 1;
    int s = moy_audio_snd_open(0);
    return starts == 1 && (dead ? s == 0 : s > 0) ? 0 : 1;
}
"""


def test_a_stream_starts_the_speaker_and_opens_on_none_that_failed(tmp_path):
    """A compiled cart's stream may be a boot's first sound."""
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    from runtime import audio_binding
    sources = audio_binding._sources()
    del sources["moy_aud_out.c"]
    sources["main.c"] = OUT
    for name, text in sources.items():
        (tmp_path / name).write_text(text)
    exe = tmp_path / "snd"
    subprocess.run([cc, "-std=gnu99", "-I", str(tmp_path),
                    *(str(tmp_path / n) for n in sorted(sources) if n.endswith(".c")),
                    "-lm", "-o", str(exe)], check=True)
    assert subprocess.run([str(exe)]).returncode == 0
    assert subprocess.run([str(exe), "dead"]).returncode == 0
