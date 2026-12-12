"""The page's boot chime (firmware/web_runner/chime.js) is the board's: the
script build.sh writes the image's IMA-ADPCM into (tools/gen_chime.py
--page) decodes every frame as moy_chime.c does (gen_chime.adpcm_decode,
the reference the C matches), and `play` starts it so that its "da" sounds
at MoyChime.AT of the animation, joins it where the animation already is,
and plays nothing once the chime is over or the level is 0."""

import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import gen_chime  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

# A stand-in AudioContext: what `play` asked of it.
DRIVE = r"""
const vm = require("node:vm");
vm.runInThisContext(require("node:fs").readFileSync(0, "utf-8"));
const C = globalThis.MoyChime, out = {};
const pcm = C.pcm();
out.frames = C.FRAMES; out.rate = C.RATE; out.at = C.AT; out.ms = C.MS;
out.pcm = Array.from(pcm, (v) => Math.round(v * 32768));
function ctx(state) {
    const log = [];
    return { log, state, currentTime: 10, outputLatency: 0.02,
        createBuffer(ch, n, rate) { const d = new Float32Array(n); log.push(["buffer", ch, n, rate]);
            return { getChannelData: () => d }; },
        createBufferSource() { return { connect() {}, start(when, off) { log.push(["start", when, off]); } }; },
        createGain() { const g = { gain: { value: 1 }, connect() { log.push(["gain", g.gain.value]); } };
            return g; } };
}
out.cases = {};
for (const [name, state, t, level] of [["early", "running", 300, 7], ["late", "running", 1300, 3],
        ["over", "running", 3900, 7], ["mute", "running", 300, 0], ["held", "suspended", 300, 7]]) {
    const c = ctx(state);
    out.cases[name] = { played: !!C.play(c, {}, t, level), log: c.log };
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got():
    js = gen_chime.page_script(os.path.join(ROOT, "firmware", "web_runner", "chime.js"))
    r = subprocess.run(["node", "-e", DRIVE], input=js, capture_output=True, text=True,
                       timeout=60, check=True)
    return json.loads(r.stdout)


def test_the_page_decodes_the_images_chime_as_the_c_does(got):
    data, frames = gen_chime.header_chime()
    assert got["frames"] == frames and got["rate"] == gen_chime.RATE == 22050
    assert got["pcm"] == gen_chime.adpcm_decode(data, frames)
    assert got["at"] == 800 and got["ms"] == -(-frames * 1000 // gen_chime.RATE)


def test_it_starts_with_the_animation_and_joins_it_where_it_is(got):
    c = got["cases"]
    # 300 ms in: the "da" 500 ms ahead, less the output's 20 ms
    early = c["early"]
    assert early["played"] and ["buffer", 1, got["frames"], 22050] in early["log"]
    start = next(e for e in early["log"] if e[0] == "start")
    assert start[1] == pytest.approx(10 + 0.48) and start[2] is None
    assert ["gain", 1] in early["log"]
    # 1300 ms in: now, from the sample the animation has reached, at 3 of 7
    late = c["late"]
    start = next(e for e in late["log"] if e[0] == "start")
    assert late["played"] and start[1] == 10 and start[2] == pytest.approx(0.5 + 0.02)
    assert ["gain", pytest.approx(3 / 7)] in late["log"]
    # nothing past its end, at level 0, or on a context the browser holds
    for name in ("over", "mute", "held"):
        assert not c[name]["played"] and c[name]["log"] == [], name
