// THE CHIME in the page (page_core.html's THE START): the boot chime a board
// plays beside its boot animation (native/moy_kernel/moy_chime.h), from the
// same bytes: moy_chime_data.h's IMA-ADPCM, which build.sh writes into DATA
// below as base64 (tools/gen_chime.py --page), decoded as
// moy_chime.c decodes it and played on the page's AudioContext, its first
// frame (the "da") HEARD at AT of the animation's time, as a board's is at
// MOY_BOOT_ANIM_CHIME_MS. When a context's sound is heard is its output's own
// timestamp (getOutputTimestamp), taken once its readings hold (`heard`): it
// moves while the output device starts, and the page makes its context as it
// loads, just before the start's first frame. tests/test_web_chime.py
// holds the decode to the C's reference (gen_chime.adpcm_decode).
//
//   MoyChime.pcm()                      the chime's samples, a Float32Array at RATE
//   MoyChime.heard(ctx)                 when ctx's time 0 is heard, on
//                                       performance.now()'s clock, asked once a
//                                       frame: the median of its output's
//                                       timestamps once they hold for 100 ms, and
//                                       500 ms after the first whether they hold
//                                       or not; NaN until then (a browser with
//                                       none: until the context has run 300 ms,
//                                       from currentTime and its two latencies)
//   MoyChime.play(ctx, out, at, level)  the chime on the running AudioContext ctx
//                                       into node `out`, its "da" heard at `at`
//                                       (performance.now()'s clock): whole where
//                                       that is still ahead, else from the sample
//                                       heard now, so it is heard with the
//                                       animation and never after it; at `level`
//                                       0..7, the console's (linear, level / 7, as
//                                       every stream's). The source node; false
//                                       while `heard` is NaN (ask again a frame
//                                       later); null where none of it is left
//   MoyChime.AT, RATE, FRAMES, MS       its onset, its rate, its length in frames
//                                       and in ms
(function (G) {
"use strict";
const DATA = "@MOY_CHIME@", RATE = 22050, FRAMES = +"@MOY_CHIME_FRAMES@" || 0, AT = 800;
const STEPS = [
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230,
    253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963,
    1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
    3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442,
    11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794,
    32767];
const INDEX = [-1, -1, -1, -1, 2, 4, 6, 8];
let PCM = null;

// moy_chime.c's decode, every frame: the predictor and its step index from 0.
function pcm() {
    if (PCM) return PCM;
    const raw = G.atob ? G.atob(DATA) : "", out = new Float32Array(FRAMES);
    let pred = 0, idx = 0;
    for (let i = 0; i < FRAMES && (i >> 1) < raw.length; i++) {
        const nib = (raw.charCodeAt(i >> 1) >> (4 * (i & 1))) & 15, step = STEPS[idx];
        let diff = step >> 3;
        if (nib & 1) diff += step >> 2;
        if (nib & 2) diff += step >> 1;
        if (nib & 4) diff += step;
        pred = nib & 8 ? pred - diff : pred + diff;
        pred = pred < -32768 ? -32768 : pred > 32767 ? 32767 : pred;
        idx += INDEX[nib & 7];
        idx = idx < 0 ? 0 : idx > 88 ? 88 : idx;
        out[i] = pred / 32768;
    }
    return (PCM = out);
}

// The output's clock as read: {ctx, first: the first reading's moment, rs:
// the readings of the last KEEP ms, [moment, context time 0 heard at]}.
// Readings HOLD where they span SPAN ms within SPREAD ms of each other:
// Chrome's hold to a fraction of a millisecond once its device runs,
// Firefox's scatter by about 8 ms either way, and while a device starts
// either climbs a millisecond each millisecond. Their median is the clock,
// and after BOUND ms it is taken whether they hold or not.
const KEEP = 150, SPAN = 100, SPREAD = 25, BOUND = 500;
let CLK = null;

function heard(ctx) {
    const now = G.performance.now(), o = ctx.getOutputTimestamp ? ctx.getOutputTimestamp() : null;
    if (!o || !(o.performanceTime > 0)) {
        return ctx.currentTime < 0.3 ? NaN
            : now + ((ctx.outputLatency || 0) + (ctx.baseLatency || 0) - ctx.currentTime) * 1000;
    }
    if (!CLK || CLK.ctx !== ctx) CLK = { ctx, first: now, rs: [] };
    const rs = CLK.rs;
    rs.push([now, o.performanceTime - o.contextTime * 1000]);
    while (now - rs[0][0] > KEEP) rs.shift();
    const hs = rs.map((r) => r[1]).sort((a, b) => a - b);
    return (now - rs[0][0] >= SPAN && hs[hs.length - 1] - hs[0] <= SPREAD) || now - CLK.first >= BOUND
        ? hs[hs.length >> 1] : NaN;
}

function play(ctx, out, at, level) {
    const len = FRAMES / RATE;
    if (!ctx || ctx.state !== "running" || !(level > 0) || !FRAMES
        || G.performance.now() >= at + len * 1000) return null;
    const h = heard(ctx);
    if (h !== h) return false;
    // The context's time the "da" is heard at, and how far into the chime the
    // output is where it starts now.
    const c = (at - h) / 1000, now = ctx.currentTime, from = now - c;
    if (from >= len) return null;
    const buf = ctx.createBuffer(1, FRAMES, RATE);
    buf.getChannelData(0).set(pcm());
    const src = ctx.createBufferSource(), g = ctx.createGain();
    src.buffer = buf;
    g.gain.value = Math.min(7, level) / 7;
    src.connect(g);
    g.connect(out);
    if (from <= 0) src.start(c);
    else src.start(now, from);
    return src;
}

G.MoyChime = { AT, RATE, FRAMES, MS: Math.ceil(FRAMES * 1000 / RATE), pcm, heard, play };
})(typeof self !== "undefined" ? self : globalThis);
