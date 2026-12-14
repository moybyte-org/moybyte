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
# at performance.now() 5000, 5060, 5120 and 5520 until it answers, its "da"
# due at `at` on that clock. The output's timestamp says context time 9.9 is
# heard at 4990: its time 0 at -4910, so a sound started at 10 is heard
# 10 ms after the 5000 call. `jitter` is an output whose timestamps scatter
# (Firefox's), `moving` one whose timestamps climb as a starting device's do.
DRIVE = r"""
const vm = require("node:vm");
let NOW = 0;
Object.defineProperty(globalThis, "performance", {value: {now: () => NOW}, configurable: true});
vm.runInThisContext(require("node:fs").readFileSync(0, "utf-8"));
const C = globalThis.MoyChime, out = {};
const pcm = C.pcm();
out.frames = C.FRAMES; out.rate = C.RATE; out.at = C.AT; out.ms = C.MS;
out.pcm = Array.from(pcm, (v) => Math.round(v * 32768));
const STAMPS = { steady: [0, 0, 0, 0], jitter: [8, -8, 6, 0], moving: [0, 60, 120, 520] };
function ctx(state, stamp) {
    const log = [];
    let n = 0;
    const c = { log, state, currentTime: 10, outputLatency: 0.02, baseLatency: 0.01,
        createBuffer(ch, k, rate) { const d = new Float32Array(k); log.push(["buffer", ch, k, rate]);
            return { getChannelData: () => d }; },
        createBufferSource() { return { connect() {}, start(when, off) { log.push(["start", when, off]); } }; },
        createGain() { const g = { gain: { value: 1 }, connect() { log.push(["gain", g.gain.value]); } };
            return g; } };
    if (stamp) c.getOutputTimestamp = () => ({ contextTime: 9.9, performanceTime: 4990 + STAMPS[stamp][n++] });
    return c;
}
const kind = (r) => r === false ? "wait" : r ? "played" : "none";
out.cases = {};
for (const [name, state, stamp, at, level] of [
        ["early", "running", "steady", 5550, 7], ["late", "running", "steady", 4550, 3],
        ["jitter", "running", "jitter", 5550, 7], ["moving", "running", "moving", 5550, 7],
        ["nostamp", "running", null, 5550, 7],
        ["over", "running", "steady", 5050 - 3100, 7], ["mute", "running", "steady", 5550, 0],
        ["held", "suspended", "steady", 5550, 7]]) {
    const c = ctx(state, stamp), asked = [];
    for (const t of [5000, 5060, 5120, 5520]) {
        NOW = t;
        asked.push(kind(C.play(c, {}, at, level)));
        if (asked[asked.length - 1] !== "wait") break;
    }
    out.cases[name] = { asked, log: c.log };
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
    # its timestamps hold over 100 ms: the third ask, 120 ms after the first
    early = c["early"]
    assert early["asked"] == ["wait", "wait", "played"]
    assert ["buffer", 1, got["frames"], 22050] in early["log"]
    # the "da" 550 ms after the first ask: heard at 5550, context time 10.46
    start = next(e for e in early["log"] if e[0] == "start")
    assert start[1] == pytest.approx(10.46) and start[2] is None
    assert ["gain", 1] in early["log"]
    # scattered timestamps hold within their spread, and their median is the
    # clock (+6 ms of the three)
    jitter = c["jitter"]
    start = next(e for e in jitter["log"] if e[0] == "start")
    assert jitter["asked"] == ["wait", "wait", "played"] and start[1] == pytest.approx(10.454)
    # climbing ones never hold, and are taken 500 ms after the first anyway:
    # the one reading left says context time 0 is heard at -4390, so the
    # "da" was due at 9.94 and the chime starts 60 ms in
    moving = c["moving"]
    start = next(e for e in moving["log"] if e[0] == "start")
    assert moving["asked"] == ["wait", "wait", "wait", "played"]
    assert start[1] == 10 and start[2] == pytest.approx(0.06)
    # without a timestamp, at once: currentTime 10 is heard both latencies
    # after the 5000 call, at 5030, so the "da" is 520 ms on
    start = next(e for e in c["nostamp"]["log"] if e[0] == "start")
    assert c["nostamp"]["asked"] == ["played"] and start[1] == pytest.approx(10.52)
    # 500 ms past the "da": now, from the sample heard now, at 3 of 7
    late = c["late"]
    start = next(e for e in late["log"] if e[0] == "start")
    assert late["asked"][-1] == "played" and start[1] == 10 and start[2] == pytest.approx(0.54)
    assert ["gain", pytest.approx(3 / 7)] in late["log"]
    # nothing past its end, at level 0, or on a context the browser holds
    for name in ("over", "mute", "held"):
        assert c[name] == {"asked": ["none"], "log": []}, name
