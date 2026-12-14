"""The page's boot chime (firmware/web_runner/chime.js) is the board's: the
script build.sh writes the image's IMA-ADPCM into (tools/gen_chime.py
--page) decodes every frame as moy_chime.c does (gen_chime.adpcm_decode,
the reference the C matches), and `play` starts it so that its "da" is
heard at the moment it is given, by the output's own clock once that holds
still, joins where the animation already is, and plays nothing once the
chime is over or the level is 0."""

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

# A stand-in AudioContext and clock: what `play` asked of the context, asked
# twice 50 ms apart (performance.now() 5000, then 5050), its "da" due at
# `at` on that clock. The output's timestamp says context time 9.9 is heard
# at 4990: its time 0 at -4910, so a sound started at 10 is heard 10 ms
# after the 5050 call. `moving` is an output whose timestamp still moves.
DRIVE = r"""
const vm = require("node:vm");
let NOW = 0;
Object.defineProperty(globalThis, "performance", {value: {now: () => NOW}, configurable: true});
vm.runInThisContext(require("node:fs").readFileSync(0, "utf-8"));
const C = globalThis.MoyChime, out = {};
const pcm = C.pcm();
out.frames = C.FRAMES; out.rate = C.RATE; out.at = C.AT; out.ms = C.MS;
out.pcm = Array.from(pcm, (v) => Math.round(v * 32768));
function ctx(state, stamp) {
    const log = [];
    let n = 0;
    const c = { log, state, currentTime: 10, outputLatency: 0.02, baseLatency: 0.01,
        createBuffer(ch, k, rate) { const d = new Float32Array(k); log.push(["buffer", ch, k, rate]);
            return { getChannelData: () => d }; },
        createBufferSource() { return { connect() {}, start(when, off) { log.push(["start", when, off]); } }; },
        createGain() { const g = { gain: { value: 1 }, connect() { log.push(["gain", g.gain.value]); } };
            return g; } };
    if (stamp === "moving") c.getOutputTimestamp = () => ({ contextTime: 9.9, performanceTime: 4990 + 10 * n++ });
    else if (stamp) c.getOutputTimestamp = () => ({ contextTime: 9.9, performanceTime: 4990 });
    return c;
}
const kind = (r) => r === false ? "wait" : r ? "played" : "none";
out.cases = {};
for (const [name, state, stamp, at, level] of [
        ["early", "running", true, 5550, 7], ["late", "running", true, 4550, 3],
        ["nostamp", "running", false, 5550, 7], ["moving", "running", "moving", 5550, 7],
        ["over", "running", true, 5050 - 3100, 7], ["mute", "running", true, 5550, 0],
        ["held", "suspended", true, 5550, 7]]) {
    const c = ctx(state, stamp);
    NOW = 5000; const first = kind(C.play(c, {}, at, level));
    NOW = 5050; const second = kind(C.play(c, {}, at, level));
    out.cases[name] = { first, second, log: c.log };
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


def test_it_waits_for_the_outputs_clock_then_lands_the_da_on_the_beat(got):
    c = got["cases"]
    # the first read of the output's timestamp is not yet trusted
    assert c["early"]["first"] == "wait" and c["moving"] == {"first": "wait", "second": "wait",
                                                              "log": []}
    # the "da" 500 ms ahead: heard at 5550, context time 10.46
    early = c["early"]
    assert early["second"] == "played" and ["buffer", 1, got["frames"], 22050] in early["log"]
    start = next(e for e in early["log"] if e[0] == "start")
    assert start[1] == pytest.approx(10.46) and start[2] is None
    assert ["gain", 1] in early["log"]
    # without a timestamp, at once: currentTime 10 is heard both latencies
    # after the 5000 call, at 5030, so the "da" is 520 ms on
    start = next(e for e in c["nostamp"]["log"] if e[0] == "start")
    assert c["nostamp"]["first"] == "played" and start[1] == pytest.approx(10.52)
    # 500 ms past the "da": now, from the sample heard now, at 3 of 7
    late = c["late"]
    start = next(e for e in late["log"] if e[0] == "start")
    assert late["second"] == "played" and start[1] == 10 and start[2] == pytest.approx(0.54)
    assert ["gain", pytest.approx(3 / 7)] in late["log"]
    # nothing past its end, at level 0, or on a context the browser holds
    for name in ("over", "mute", "held"):
        assert c[name] == {"first": "none", "second": "none", "log": []}, name
