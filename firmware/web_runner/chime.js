// THE CHIME in the page (page_core.html's THE START): the boot chime a board
// plays beside its boot animation (native/moy_kernel/moy_chime.h), from the
// same bytes: moy_chime_data.h's IMA-ADPCM, which build.sh writes into DATA
// below as base64 (tools/gen_chime.py --page), decoded as
// moy_chime.c decodes it and played on the page's AudioContext, its first
// frame (the "da") sounding at AT of the animation's time, as a board's does
// at MOY_BOOT_ANIM_CHIME_MS. tests/test_web_chime.py holds the decode to the
// C's reference (gen_chime.adpcm_decode).
//
//   MoyChime.pcm()                     the chime's samples, a Float32Array at RATE
//   MoyChime.play(ctx, out, t, level)  the chime on the running AudioContext ctx
//                                      into node `out`, the animation at t ms:
//                                      whole where t is before AT, else from the
//                                      sample the animation has reached, so it is
//                                      heard with the animation and never after
//                                      it; at `level` 0..7, the console's (linear,
//                                      level / 7, as every stream's). The source
//                                      node, or null where none of it is left
//   MoyChime.AT, RATE, FRAMES, MS      its onset, its rate, its length in frames
//                                      and in ms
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

function play(ctx, out, t, level) {
    const from = (t - AT) / 1000, len = FRAMES / RATE;
    if (!ctx || ctx.state !== "running" || !(level > 0) || !FRAMES || from >= len) return null;
    const buf = ctx.createBuffer(1, FRAMES, RATE);
    buf.getChannelData(0).set(pcm());
    const src = ctx.createBufferSource(), g = ctx.createGain();
    src.buffer = buf;
    g.gain.value = Math.min(7, level) / 7;
    src.connect(g);
    g.connect(out);
    // The output's own delay is taken off, so the note is heard with its frame.
    const late = ctx.outputLatency || ctx.baseLatency || 0;
    if (from < 0) src.start(ctx.currentTime + Math.max(0, -from - late));
    else src.start(ctx.currentTime, Math.min(len, from + late));
    return src;
}

G.MoyChime = { AT, RATE, FRAMES, MS: Math.ceil(FRAMES * 1000 / RATE), pcm, play };
})(typeof self !== "undefined" ? self : globalThis);
