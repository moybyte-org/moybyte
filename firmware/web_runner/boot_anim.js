// THE BOOT ANIMATION in the page (page_core.html's THE START, loader.html):
// the kernel's (native/moy_kernel/moy_boot_anim.c, its header the timeline)
// ported to this script, so the page plays it from its first paint while the
// console downloads. It is the smaller of the two ways over the wire: the C
// compiled alone to a wasm was larger (the measurement is the commit's).
// tests/test_web_boot_anim_js.py holds every frame of it to the C's, pixel
// for pixel, so a change to the C changes this file too.
//
// Every float is the C's float: each operation rounds through Math.fround
// (F) in the C's order, and sinf, cosf, tanf and expf are MicroPython's
// lib/libm (the float functions every tier computes alike), ported with them.
// Of the raster it carries what a frame draws: the flat triangles and discs
// of the full-frame pass, moy_scr's fill, its outline wordmark in Atkinson
// Hyperlegible Next Bold (moy_path_faces.h's glyphs for "moybyte" alone)
// and the rounded track of the splash's progress bar. A frame is RGB565 in
// canonical order (high bits red), w x h, unturned.
//
//   MoyBoot.frame(fb, w, h, t, pal)   the animation at t ms (from STILL on,
//                                     the splash); pal the splash palette's
//                                     six words (moy_scr.h), null Moy Day
//   MoyBoot.bar(fb, w, h, pal, pm)    the splash's progress bar, pm of 1000,
//                                     under the wordmark of a frame at STILL
//   MoyBoot.rgba(fb, out)             fb's pixels into out, a Uint32Array
//                                     over an ImageData's bytes
//   MoyBoot.kept(dark)                what the next start plays on: {pal,
//                                     anim, vol}, the splash palette, Settings'
//                                     Boot animation switch and the console's
//                                     volume (the chime's level, 0..7) the
//                                     console kept (page_link.py's keep,
//                                     MoyBoot.keep), else Moy Day's splash or,
//                                     `dark`, Moy Night's, the animation on and
//                                     the volume the console starts at, 7
//   MoyBoot.DURATION, STILL           the timeline's ends, ms
(function (G) {
"use strict";
const F = Math.fround;
const FB = new Float32Array(1), IB = new Int32Array(FB.buffer);
const bits = (x) => { FB[0] = x; return IB[0]; };
const fromBits = (i) => { IB[0] = i; return FB[0]; };

// ---- lib/libm's float functions -------------------------------------------------

const S1 = F(-1.6666667163e-01), S2 = F(8.3333337680e-03), S3 = F(-1.9841270114e-04),
    S4 = F(2.7557314297e-06), S5 = F(-2.5050759689e-08), S6 = F(1.5896910177e-10);
function ksin(x, y, iy) {
    if ((bits(x) & 0x7fffffff) < 0x32000000 && (x | 0) === 0) return x;
    const z = F(x * x), v = F(z * x);
    const r = F(S2 + F(z * F(S3 + F(z * F(S4 + F(z * F(S5 + F(z * S6))))))));
    if (iy === 0) return F(x + F(v * F(S1 + F(z * r))));
    return F(x - F(F(F(z * F(F(0.5 * y) - F(v * r))) - y) - F(v * S1)));
}
const C1 = F(4.1666667908e-02), C2 = F(-1.3888889225e-03), C3 = F(2.4801587642e-05),
    C4 = F(-2.7557314297e-07), C5 = F(2.0875723372e-09), C6 = F(-1.1359647598e-11);
function kcos(x, y) {
    const ix = bits(x) & 0x7fffffff;
    if (ix < 0x32000000 && (x | 0) === 0) return 1;
    const z = F(x * x);
    const r = F(z * F(C1 + F(z * F(C2 + F(z * F(C3 + F(z * F(C4 + F(z * F(C5 + F(z * C6)))))))))));
    if (ix < 0x3e99999a) return F(1 - F(F(0.5 * z) - F(F(z * r) - F(x * y))));
    const qx = ix > 0x3f480000 ? 0.28125 : fromBits(ix - 0x01000000);
    return F(F(1 - qx) - F(F(F(0.5 * z) - qx) - F(F(z * r) - F(x * y))));
}
const T = [3.3333334327e-01, 1.3333334029e-01, 5.3968254477e-02, 2.1869488060e-02,
    8.8632395491e-03, 3.5920790397e-03, 1.4562094584e-03, 5.8804126456e-04, 2.4646313977e-04,
    7.8179444245e-05, 7.1407252108e-05, -1.8558637748e-05, 2.5907305826e-05].map(F);
// tanf of what a frame asks (half a field of view): 2^-28 < |x| < 0.6744.
function tanf(x) {
    const z = F(x * x), w = F(z * z);
    let r = F(T[1] + F(w * F(T[3] + F(w * F(T[5] + F(w * F(T[7] + F(w * F(T[9] + F(w * T[11]))))))))));
    const v = F(z * F(T[2] + F(w * F(T[4] + F(w * F(T[6] + F(w * F(T[8] + F(w * F(T[10] + F(w * T[12])))))))))));
    const s = F(z * x);
    r = F(0 + F(z * F(F(s * F(r + v)) + 0)));
    r = F(r + F(T[0] * s));
    return F(x + r);
}
const NPIO2_HW = [0x3fc90f00, 0x40490f00, 0x4096cb00, 0x40c90f00, 0x40fb5300, 0x4116cb00,
    0x412fed00, 0x41490f00, 0x41623100, 0x417b5300, 0x418a3a00, 0x4196cb00, 0x41a35c00,
    0x41afed00, 0x41bc7e00, 0x41c90f00, 0x41d5a000, 0x41e23100, 0x41eec200, 0x41fb5300,
    0x4203f200, 0x420a3a00, 0x42108300, 0x4216cb00, 0x421d1400, 0x42235c00, 0x4229a500,
    0x422fed00, 0x42363600, 0x423c7e00, 0x4242c700, 0x42490f00];
const INVPIO2 = F(6.3661980629e-01), PIO2_1 = F(1.5707855225e+00), PIO2_1T = F(1.0804334124e-05),
    PIO2_2 = F(1.0804273188e-05), PIO2_2T = F(6.0770999344e-11), PIO2_3 = F(6.0770943833e-11),
    PIO2_3T = F(6.1232342629e-17);
const Y = [0, 0];
// __ieee754_rem_pio2f to |x| <= 2^7 pi/2 (a frame's arguments stay under 100):
// n, and x - n pi/2 in Y.
function rempio2(x) {
    const hx = bits(x), ix = hx & 0x7fffffff;
    let z, n;
    if (ix <= 0x3f490fd8) { Y[0] = x; Y[1] = 0; return 0; }
    if (ix < 0x4016cbe4) {
        const s = hx > 0 ? 1 : -1, near = (ix & 0xfffffff0) === 0x3fc90fd0;
        z = F(x - s * PIO2_1);
        if (near) z = F(z - s * PIO2_2);
        const lo = near ? PIO2_2T : PIO2_1T;
        Y[0] = F(z - s * lo);
        Y[1] = F(F(z - Y[0]) - s * lo);
        return s;
    }
    if (ix > 0x43490f80) throw new RangeError("rempio2");
    let t = Math.abs(x);
    n = F(F(t * INVPIO2) + 0.5) | 0;
    const fn = F(n);
    let r = F(t - F(fn * PIO2_1)), w = F(fn * PIO2_1T);
    Y[0] = F(r - w);
    if (!(n < 32 && (ix & 0xffffff00) !== NPIO2_HW[n - 1])) {
        const j = ix >> 23;
        if (j - ((bits(Y[0]) >>> 23) & 0xff) > 8) {
            t = r; w = F(fn * PIO2_2); r = F(t - w); w = F(F(fn * PIO2_2T) - F(F(t - r) - w));
            Y[0] = F(r - w);
            if (j - ((bits(Y[0]) >>> 23) & 0xff) > 25) {
                t = r; w = F(fn * PIO2_3); r = F(t - w); w = F(F(fn * PIO2_3T) - F(F(t - r) - w));
                Y[0] = F(r - w);
            }
        }
    }
    Y[1] = F(F(r - Y[0]) - w);
    if (hx < 0) { Y[0] = -Y[0]; Y[1] = -Y[1]; return -n; }
    return n;
}
function sinf(x) {
    if ((bits(x) & 0x7fffffff) <= 0x3f490fd8) return ksin(x, 0, 0);
    const n = rempio2(x) & 3;
    const v = n & 1 ? kcos(Y[0], Y[1]) : ksin(Y[0], Y[1], 1);
    return n & 2 ? -v : v;
}
function cosf(x) {
    if ((bits(x) & 0x7fffffff) <= 0x3f490fd8) return kcos(x, 0);
    const n = rempio2(x) & 3;
    const v = n & 1 ? ksin(Y[0], Y[1], 1) : kcos(Y[0], Y[1]);
    return n === 1 || n === 2 ? -v : v;
}
const LN2HI = F(6.9314575195e-1), LN2LO = F(1.4286067653e-6), INVLN2 = F(1.4426950216e+0),
    P1 = F(1.6666625440e-1), P2 = F(-2.7667332906e-3);
// expf of what a frame asks: -87 < x < 88.
function expf(x) {
    const hx = bits(x), sign = hx >>> 31, ax = hx & 0x7fffffff;
    let k = 0, hi = x, lo = 0;
    if (ax > 0x3eb17218) {
        k = ax > 0x3f851592 ? F(F(INVLN2 * x) + (sign ? -0.5 : 0.5)) | 0 : 1 - sign - sign;
        hi = F(x - F(k * LN2HI));
        lo = F(k * LN2LO);
        x = F(hi - lo);
    } else if (ax <= 0x39000000) {
        return F(1 + x);
    }
    const xx = F(x * x), c = F(x - F(xx * F(P1 + F(xx * P2))));
    const y = F(1 + F(F(F(F(x * c) / F(2 - c)) - lo) + hi));
    return k === 0 ? y : F(y * fromBits((0x7f + k) << 23));
}
const sqrtf = (x) => F(Math.sqrt(x));
const clampf = (x, a, b) => x < a ? a : (x > b ? b : x);
const clamp01 = (x) => x < 0 ? 0 : (x > 1 ? 1 : x);
const lerpf = (a, b, t) => F(a + F(F(b - a) * t));
const rnd = (v) => Math.floor(F(v + 0.5));

// ---- the scene ------------------------------------------------------------------

const PI = F(3.14159265358979323846), HALF_PI = F(1.57079632679489661923),
    TWO_PI = F(6.28318530717958647692);
const T_DA = F(0.80), T_E3 = F(T_DA + F(0.36)), T_G3 = F(T_DA + F(0.49)),
    T_B3 = F(T_DA + F(0.62));
const PX = F(0.116), DEPTH = F(0.36), W_HALF = F(7 * PX), H_HALF = F(7.5 * PX),
    STEP = F(W_HALF + H_HALF), ZF = F(DEPTH * 0.5);
const BLACK = 0x0000, WHITE = 0xFFFF, GRAPE = 0x83B3, RED = 0xF809, ORANGE = 0xFD00,
    YELLOW = 0xFF64, LIME = 0x0726, SKY = 0x2D7F, PINK = 0xFBB5;
const MOY_COL = [BLACK, 0x792A, 0xC618, 0xFF9D, GRAPE];
// moy_boot_anim.c's tables, flattened: MOY_RECTS (c, r, w, h, col),
// MOY_RIMS (dir, a, b, len), BRIDGE_SPECS, CREATION_SPECS, STAR_XY, HEX_XZ,
// HEART_BOXES and NOTE_BOXES (cx, cy, cz, hx, hy, hz).
const RECTS = [3, 1, 7, 1, 0, 2, 2, 1, 1, 0, 3, 2, 7, 1, 4, 10, 2, 1, 4, 0, 1, 3, 1, 10, 0,
    2, 3, 1, 10, 4, 3, 3, 2, 1, 2, 5, 3, 5, 3, 4, 3, 4, 2, 2, 4, 11, 5, 3, 1, 0, 3, 6, 1, 7, 4,
    4, 6, 2, 1, 3, 6, 6, 1, 4, 4, 7, 6, 2, 1, 3, 9, 6, 5, 7, 4, 14, 6, 1, 7, 0, 4, 7, 1, 1, 3,
    5, 7, 1, 1, 0, 7, 7, 1, 1, 3, 8, 7, 1, 1, 0, 4, 8, 2, 1, 4, 7, 8, 2, 1, 4, 4, 9, 1, 1, 0,
    5, 9, 1, 1, 4, 7, 9, 1, 1, 4, 8, 9, 1, 1, 0, 4, 10, 1, 3, 4, 5, 10, 3, 1, 0, 8, 10, 1, 3, 4,
    5, 11, 3, 2, 4, 2, 13, 1, 2, 0, 3, 13, 10, 1, 1, 13, 13, 1, 1, 0, 3, 14, 3, 1, 1, 6, 14, 3,
    1, 0, 9, 14, 3, 1, 1, 12, 14, 1, 1, 0, 3, 15, 3, 1, 0, 9, 15, 3, 1, 0];
const RIMS = [0, 3, 1, 7, 0, 2, 2, 1, 0, 10, 2, 1, 0, 1, 3, 1, 0, 11, 5, 3, 0, 14, 6, 1,
    1, 1, 13, 1, 1, 14, 13, 1, 1, 13, 14, 1, 1, 2, 15, 1, 1, 6, 15, 3, 1, 12, 15, 1, 1, 3, 16, 3,
    1, 9, 16, 3, 2, 1, 3, 10, 2, 2, 2, 1, 2, 2, 13, 2, 2, 3, 1, 1, 2, 3, 15, 1, 2, 9, 15, 1,
    3, 6, 15, 1, 3, 10, 1, 1, 3, 11, 2, 3, 3, 12, 15, 1, 3, 13, 14, 1, 3, 14, 5, 1, 3, 14, 13, 1,
    3, 15, 6, 7];
// col, bx, by, bz, tx, ty, tz, w, h, d, sy, rot_y, t_flip, t_hit
const BRIDGE = [
    [RED, F(-3 * STEP), -0.26, 0, -2.95, 0.14, -0.58, 1.48, 0.52, 0.92, 1.00, 0.16, -0.08, 0.000],
    [ORANGE, F(-2 * STEP), -0.26, 0, -2.55, 0.66, -0.68, 1.48, 0.52, 0.92, 1.00, 0.10, 0.10, 0.267],
    [YELLOW, F(-1 * STEP), -0.26, 0, -2.28, 1.15, -0.78, 1.48, 0.52, 0.92, 0.88, 0.06, 0.34, 0.533],
    [LIME, F(1 * STEP), -0.26, 0, 2.72, 0.20, -0.58, 1.48, 0.52, 0.92, 1.12, -0.16, 0.56, 0.800],
].map((r) => r.map(F));
// kind, col, t0, sx, sy, tx, ty, tz, rx, ry
const CREATIONS = [
    [0, YELLOW, T_E3, -2.2, 1.2, -2.72, 2.74, -0.10, 0.16, 0.60],
    [1, SKY, F(T_E3 + F(0.04)), -1.8, 1.3, -1.45, 2.92, -0.30, 0.50, 2.10],
    [2, RED, F(T_E3 + F(0.07)), -2.5, 0.8, -3.72, 1.75, 0.25, 0.10, -0.50],
    [3, ORANGE, T_G3, 2.2, 1.2, 2.65, 2.62, -0.10, -0.12, -0.60],
    [4, LIME, F(T_G3 + F(0.04)), 2.5, 0.8, 3.62, 1.72, 0.25, 0.30, 0.85],
    [5, PINK, F(T_G3 + F(0.07)), 1.8, 1.3, 1.45, 2.92, -0.30, 0.55, -2.00],
].map((r) => r.map(F));
const STAR = [0.0000, 0.4600, -0.1234, 0.1699, -0.4375, 0.1421, -0.1997, -0.0649, -0.2704,
    -0.3721, 0.0000, -0.2100, 0.2704, -0.3721, 0.1997, -0.0649, 0.4375, 0.1421, 0.1234,
    0.1699].map(F);
const HEX = [1.0000, 0.0000, 0.5000, -0.8660, -0.5000, -0.8660, -1.0000, 0.0000, -0.5000,
    0.8660, 0.5000, 0.8660].map(F);
const HEART = [-0.20, 0.165, 0, 0.10, 0.085, 0.10, 0.20, 0.165, 0, 0.10, 0.085, 0.10,
    0, 0, 0, 0.39, 0.080, 0.10, 0, -0.160, 0, 0.30, 0.080, 0.10, 0, -0.320, 0, 0.10, 0.080,
    0.10].map(F);
const NOTE = [0.04, 0.08, 0, 0.055, 0.33, 0.10, -0.14, -0.23, 0, 0.125, 0.115, 0.10, 0.205,
    0.33, 0, 0.110, 0.070, 0.10].map(F);
const KEY = [F(0.3441236), F(0.7570719), F(0.5505978)];
const DAY = [0xEF7E, 0x10A3, 0x5B2F, 0x49FA, 0xB5B8, 0xB5B8];

const sub = (a, b) => [F(a[0] - b[0]), F(a[1] - b[1]), F(a[2] - b[2])];
const dot = (a, b) => F(F(F(a[0] * b[0]) + F(a[1] * b[1])) + F(a[2] * b[2]));
const cross = (a, b) => [F(F(a[1] * b[2]) - F(a[2] * b[1])),
    F(F(a[2] * b[0]) - F(a[0] * b[2])), F(F(a[0] * b[1]) - F(a[1] * b[0]))];
function norm(v) {
    const len = sqrtf(dot(v, v));
    if (len < F(1e-6)) return [0, 0, 1];
    const inv = F(1 / len);
    return [F(v[0] * inv), F(v[1] * inv), F(v[2] * inv)];
}
function easeOutCubic(x) { const t = F(1 - clamp01(x)); return F(1 - F(F(t * t) * t)); }
function easeInCubic(x) { const t = clamp01(x); return F(F(t * t) * t); }
function easeInOutCubic(x) {
    const t = clamp01(x);
    if (t < 0.5) return F(F(F(4 * t) * t) * t);
    const u = F(F(-2 * t) + 2);
    return F(1 - F(F(F(u * u) * u) * 0.5));
}
const BACK1 = F(1.70158), BACK3 = F(BACK1 + 1);
function easeOutBack(x) {
    const t = F(clamp01(x) - 1);
    return F(F(1 + F(F(F(BACK3 * t) * t) * t)) + F(F(BACK1 * t) * t));
}
// The transform: R = Rx Ry Rz (m, 9), then the move and the scale.
function xform(tx, ty, tz, rx, ry, rz, sx, sy, sz) {
    const cx = cosf(rx), sxr = sinf(rx), cy = cosf(ry), syr = sinf(ry), cz = cosf(rz),
        szr = sinf(rz);
    return [F(cy * cz), F(-cy * szr), syr,
        F(F(cx * szr) + F(F(sxr * syr) * cz)), F(F(cx * cz) - F(F(sxr * syr) * szr)), F(-sxr * cy),
        F(F(sxr * szr) - F(F(cx * syr) * cz)), F(F(sxr * cz) + F(F(cx * syr) * szr)), F(cx * cy),
        tx, ty, tz, sx, sy, sz];
}
function pt(m, lx, ly, lz) {
    const x = F(lx * m[12]), y = F(ly * m[13]), z = F(lz * m[14]);
    return [F(F(F(F(m[0] * x) + F(m[1] * y)) + F(m[2] * z)) + m[9]),
        F(F(F(F(m[3] * x) + F(m[4] * y)) + F(m[5] * z)) + m[10]),
        F(F(F(F(m[6] * x) + F(m[7] * y)) + F(m[8] * z)) + m[11])];
}
function shade565(c, k) {
    if (k >= 256) return c;
    if (k <= 0) return 0;
    const r = Math.min(31, (((c >> 11) & 31) * k + 128) >> 8),
        g = Math.min(63, (((c >> 5) & 63) * k + 128) >> 8), b = Math.min(31, ((c & 31) * k + 128) >> 8);
    return (r << 11) | (g << 5) | b;
}
function mix(a, b, k) {
    const ar = a >> 11, ag = (a >> 5) & 63, ab = a & 31;
    return ((ar + (((b >> 11) - ar) * k + 128 >> 8)) << 11)
        | ((ag + ((((b >> 5) & 63) - ag) * k + 128 >> 8)) << 5) | (ab + (((b & 31) - ab) * k + 128 >> 8));
}
const luma = (c) => ((c >> 11) & 31) * 2 + ((c >> 5) & 63) * 5 + (c & 31);
const MAX_TRIS = 384, R = (v) => Math.floor(F(clampf(v, -2048, 4095) + 0.5));

// One CCW triangle, projected and kept where it faces the eye and meets the
// screen: [x0, y0, x1, y1, x2, y2 top to bottom, colour, depth key].
function tri(f, p0, p1, p2, col, unlit, flat, zb) {
    if (f.tris.length >= MAX_TRIS) return;
    const n = cross(sub(p1, p0), sub(p2, p0));
    if (dot(n, sub(f.eye, p0)) <= 0) return;
    const d0 = sub(p0, f.eye), d1 = sub(p1, f.eye), d2 = sub(p2, f.eye);
    const vz0 = dot(d0, f.fwd), vz1 = dot(d1, f.fwd), vz2 = dot(d2, f.fwd);
    if (vz0 < 0.25 || vz1 < 0.25 || vz2 < 0.25) return;
    const i0 = F(f.focal / vz0), i1 = F(f.focal / vz1), i2 = F(f.focal / vz2);
    const sx0 = F(f.hw + F(dot(d0, f.right) * i0)), sy0 = F(f.hh - F(dot(d0, f.up) * i0));
    const sx1 = F(f.hw + F(dot(d1, f.right) * i1)), sy1 = F(f.hh - F(dot(d1, f.up) * i1));
    const sx2 = F(f.hw + F(dot(d2, f.right) * i2)), sy2 = F(f.hh - F(dot(d2, f.up) * i2));
    if (Math.max(sx0, sx1, sx2) < 0 || Math.min(sx0, sx1, sx2) >= f.w
            || Math.max(sy0, sy1, sy2) < 0 || Math.min(sy0, sy1, sy2) >= f.h) return;
    const v = [[R(sx0), R(sy0)], [R(sx1), R(sy1)], [R(sx2), R(sy2)]];
    let lit = col;
    if (!unlit && col !== BLACK) {
        let ndl = dot(norm(n), KEY);
        if (ndl < 0) ndl = 0;
        let s = F(F(0.66) + F(F(0.38) * ndl));
        if (s > 1) s = 1;
        if (flat > 0) s = lerpf(s, 1, flat);
        lit = shade565(col, F(F(s * 256) + 0.5) | 0);
    }
    const zk = F(clampf(F(F(F(F(vz0 + vz1) + vz2) * F(1 / 3)) + zb), -30, 30) * 512) | 0;
    let t;
    if (v[0][1] > v[1][1]) { t = v[0]; v[0] = v[1]; v[1] = t; }
    if (v[0][1] > v[2][1]) { t = v[0]; v[0] = v[2]; v[2] = t; }
    if (v[1][1] > v[2][1]) { t = v[1]; v[1] = v[2]; v[2] = t; }
    f.tris.push([v[0][0], v[0][1], v[1][0], v[1][1], v[2][0], v[2][1], lit, zk]);
}
function quad(f, a, b, c, d, col, unlit, flat, zb) {
    tri(f, a, b, c, col, unlit, flat, zb);
    tri(f, a, c, d, col, unlit, flat, zb);
}
// [lo, hi) back to front, largest key first; insertion, as the C's, so equal
// keys keep their order.
function sortTris(t, lo) {
    for (let i = lo + 1; i < t.length; i++) {
        const k = t[i];
        let j = i - 1;
        while (j >= lo && t[j][7] < k[7]) { t[j + 1] = t[j]; j--; }
        t[j + 1] = k;
    }
}
function box(f, m, cx, cy, cz, hx, hy, hz, col, unlit, zb) {
    const xs = [F(cx - hx), F(cx + hx)], ys = [F(cy - hy), F(cy + hy)], zs = [F(cz - hz), F(cz + hz)];
    const v = [];
    for (let i = 0; i < 8; i++) v.push(pt(m, xs[i & 1], ys[(i >> 1) & 1], zs[(i >> 2) & 1]));
    quad(f, v[4], v[5], v[7], v[6], col, unlit, 0, zb);
    quad(f, v[1], v[0], v[2], v[3], col, unlit, 0, zb);
    quad(f, v[5], v[1], v[3], v[7], col, unlit, 0, zb);
    quad(f, v[0], v[4], v[6], v[2], col, unlit, 0, zb);
    quad(f, v[6], v[7], v[3], v[2], col, unlit, 0, zb);
    quad(f, v[0], v[1], v[5], v[4], col, unlit, 0, zb);
}
const gx = (c) => F(F(c - 8) * PX), gy = (r) => F(F(8 - r) * PX);
// The 16x16 Moy as a thin slab: its rim, the grape backing, then its rects.
function slab(f, m, flat) {
    const zb = -ZF;
    for (let i = 0; i < RIMS.length; i += 4) {
        const dir = RIMS[i], a = RIMS[i + 1], b = RIMS[i + 2], len = RIMS[i + 3];
        let p;
        if (dir < 2) {
            const x0 = gx(a), x1 = gx(a + len), y = gy(b);
            p = dir === 0 ? [pt(m, x0, y, ZF), pt(m, x1, y, ZF), pt(m, x1, y, zb), pt(m, x0, y, zb)]
                : [pt(m, x0, y, zb), pt(m, x1, y, zb), pt(m, x1, y, ZF), pt(m, x0, y, ZF)];
        } else {
            const x = gx(a), yt = gy(b), yb = gy(b + len);
            p = dir === 2 ? [pt(m, x, yb, zb), pt(m, x, yb, ZF), pt(m, x, yt, ZF), pt(m, x, yt, zb)]
                : [pt(m, x, yb, ZF), pt(m, x, yb, zb), pt(m, x, yt, zb), pt(m, x, yt, ZF)];
        }
        quad(f, p[0], p[1], p[2], p[3], BLACK, 1, 0, 0);
    }
    const fc = pt(m, 0, 0, ZF), fx = pt(m, 1, 0, ZF), fy = pt(m, 0, 1, ZF);
    const front = dot(cross(sub(fx, fc), sub(fy, fc)), sub(f.eye, fc)) > 0;
    const face = (c, r, w, h, col) => {
        const x0 = gx(c), x1 = gx(c + w), yt = gy(r), yb = gy(r + h);
        if (front) {
            quad(f, pt(m, x0, yb, ZF), pt(m, x1, yb, ZF), pt(m, x1, yt, ZF), pt(m, x0, yt, ZF),
                col, 0, flat, 0);
        } else {
            quad(f, pt(m, x1, yb, zb), pt(m, x0, yb, zb), pt(m, x0, yt, zb), pt(m, x1, yt, zb),
                col, 0, 0, 0);
        }
    };
    face(2, 2, 8, 11, GRAPE);
    face(10, 6, 4, 7, GRAPE);
    for (let i = 0; i < RECTS.length; i += 5) {
        face(RECTS[i], RECTS[i + 1], RECTS[i + 2], RECTS[i + 3], MOY_COL[RECTS[i + 4]]);
    }
}
function creation(f, m, kind, col) {
    const start = f.tris.length;
    if (kind === 0) {
        const hz = F(0.10), cf = pt(m, 0, 0, hz), cb = pt(m, 0, 0, -hz), pf = [], pb = [];
        for (let i = 0; i < 20; i += 2) {
            pf.push(pt(m, STAR[i], STAR[i + 1], hz));
            pb.push(pt(m, STAR[i], STAR[i + 1], -hz));
        }
        for (let i = 0; i < 10; i++) {
            const j = (i + 1) % 10;
            tri(f, cf, pf[i], pf[j], col, 0, 0, 0);
            tri(f, cb, pb[j], pb[i], col, 0, 0, 0);
            quad(f, pf[i], pb[i], pb[j], pf[j], col, 0, 0, 0);
        }
    } else if (kind === 1) {
        const r = F(0.35), px = pt(m, r, 0, 0), nx = pt(m, -r, 0, 0), py = pt(m, 0, r, 0),
            ny = pt(m, 0, -r, 0), pz = pt(m, 0, 0, r), nz = pt(m, 0, 0, -r);
        for (const [a, b, c] of [[pz, px, py], [px, nz, py], [nz, nx, py], [nx, pz, py],
            [px, pz, ny], [nz, px, ny], [nx, nz, ny], [pz, nx, ny]]) tri(f, a, b, c, col, 0, 0, 0);
        return;
    } else if (kind === 2 || kind === 3) {
        const B = kind === 2 ? HEART : NOTE;
        for (let i = 0; i < B.length; i += 6) {
            box(f, m, B[i], B[i + 1], B[i + 2], B[i + 3], B[i + 4], B[i + 5], col, 0, 0);
        }
    } else if (kind === 4) {
        box(f, m, 0, 0, 0, F(0.32), F(0.165), F(0.175), col, 0, 0);
        const r = F(0.095), y0 = F(0.165), y1 = F(0.275), zb = F(-0.02);
        for (const sx of [F(-0.18), F(0.18)]) {
            const top = pt(m, sx, y1, 0), b = [], t = [];
            for (let k = 0; k < 12; k += 2) {
                const x = F(sx + F(HEX[k] * r)), z = F(HEX[k + 1] * r);
                b.push(pt(m, x, y0, z));
                t.push(pt(m, x, y1, z));
            }
            for (let k = 0; k < 6; k++) {
                const j = (k + 1) % 6;
                tri(f, top, t[k], t[j], col, 0, 0, zb);
                quad(f, b[k], b[j], t[j], t[k], col, 0, 0, zb);
            }
        }
    } else {
        const h = F(0.21);
        box(f, m, 0, 0, 0, h, h, h, col, 0, 0);
        return;
    }
    sortTris(f.tris, start);
}

// The scene at t_ms: the camera, the backdrop's discs, the triangles back to
// front and where the wordmark and its stripe stand (moy_boot_anim.c's
// build_frame).
function scene(w, h, pal, tMs) {
    const f = { w, h, hw: F(w * 0.5), hh: F(h * 0.5), tris: [], word: false, stripeW: 0 };
    let t = F(F(tMs) * F(0.001));
    if (t > F(3.80)) t = F(3.80);
    const bg = pal[0], ink = pal[1], dim = pal[2], accent = pal[3];
    f.bg = bg; f.ink = ink; f.accent = accent;
    let c1b, c2b, shadowCol, whiteSurf;
    if (bg === DAY[0]) {
        c1b = 0xE73D; c2b = 0xE71E; shadowCol = 0xCE9C; whiteSurf = WHITE;
    } else if (luma(bg) > 190) {
        c1b = mix(bg, dim, 16); c2b = mix(bg, accent, 14); shadowCol = mix(bg, dim, 48);
        whiteSurf = WHITE;
    } else {
        c1b = mix(bg, dim, 24); c2b = mix(bg, accent, 20); shadowCol = mix(bg, accent, 64);
        whiteSurf = mix(bg, ink, 52);
    }
    const desk = w >= 800 || (w >= 600 && h >= 800);
    const spScale = Math.max(3, Math.trunc(Math.min(w, h) / 56)), spN = 16 * spScale;
    const spFw = desk ? 40 : (w > 320 ? 26 : 22), spCap = Math.trunc((spFw * 7 + 5) / 10);
    const spGap = Math.trunc(spN / 4), spTop = Math.trunc((h - (spN + spGap + spCap)) / 2);
    const spWordY = spTop + spN + spGap + spCap;

    const aspect = F(F(w) / F(h > 0 ? h : 1)), deg = F(PI / 360);
    let tanHalf;
    if (aspect >= F(1.7066)) {
        tanHalf = tanf(F(28 * deg));
    } else if (aspect >= F(1.3333)) {
        const u = F(F(aspect - F(1.3333)) / F(F(1.7066) - F(1.3333)));
        tanHalf = tanf(F(lerpf(34, 28, u) * deg));
    } else {
        tanHalf = F(F(tanf(F(34 * deg)) * F(1.3333)) / (aspect > 0.25 ? aspect : 0.25));
    }
    f.focal = F(f.hh / tanHalf);

    const rollU = clamp01(F(t / T_DA));
    const flatten = easeInOutCubic(F(F(t - F(2.55)) / F(0.95)));
    const trackX = lerpf(F(-2.4), 0, easeOutCubic(rollU)), io = easeInOutCubic(rollU);
    const camX = lerpf(lerpf(F(trackX - F(0.6)), F(1.35), io), 0, flatten);
    const camY = lerpf(lerpf(F(1.75), F(2.35), io), F(1.05), flatten);
    const camZ = lerpf(lerpf(F(10.8), F(12.6), io), F(10.6), flatten);
    f.eye = [camX, camY, camZ];
    f.fwd = norm(sub([lerpf(F(trackX * F(0.72)), 0, flatten), lerpf(F(0.85), F(1.05), flatten), 0], f.eye));
    f.right = norm(cross(f.fwd, [0, 1, 0]));
    f.up = cross(f.right, f.fwd);

    const cMix = F(F(flatten * 256) + 0.5) | 0;
    f.c1 = mix(c1b, bg, cMix);
    f.c2 = mix(c2b, bg, cMix);
    f.circles = cMix < 252 && (f.c1 !== bg || f.c2 !== bg);
    const ps = F(f.focal / 26), ps2 = F(f.focal / F(25.9));
    f.c1x = rnd(F(f.hw + F(F(5.4) * ps))); f.c1y = rnd(F(f.hh + F(F(3.2) * ps)));
    f.c1r = rnd(F(F(4.9) * ps));
    f.c2x = rnd(F(f.hw - F(F(5.7) * ps2))); f.c2y = rnd(F(f.hh + F(F(2.8) * ps2)));
    f.c2r = rnd(F(F(3.8) * ps2));

    const stageOut = easeInCubic(F(F(t - F(2.55)) / F(0.55)));
    let recoil = 0;
    if (t >= T_DA) {
        const dt = F(t - T_DA);
        recoil = F(F(F(-0.24) * expf(F(-dt * F(10.5)))) * sinf(F(dt * 26)));
    }
    if (t >= T_DA && t < F(T_DA + F(0.34))) {
        const sc = F(F(0.82) + F(easeOutCubic(F(F(t - T_DA) / F(0.34))) * F(1.05)));
        const y = F(F(-0.42) + recoil), ri = F(F(1.48) * sc), ro = F(F(1.72) * sc);
        const o = [[0, y, ro], [ro, y, 0], [0, y, -ro], [-ro, y, 0]],
            n = [[0, y, ri], [ri, y, 0], [0, y, -ri], [-ri, y, 0]];
        for (let k = 0; k < 4; k++) quad(f, o[k], o[(k + 1) & 3], n[(k + 1) & 3], n[k], accent, 1, 0, 0);
    }

    const morphU = easeOutBack(clamp01(F(F(t - T_E3) / F(0.36))));
    const morphLin = easeInOutCubic(clamp01(F(F(t - T_E3) / F(0.34))));
    if (stageOut < F(0.99)) {
        const start = f.tris.length;
        for (let i = 0; i < 4; i++) {
            const s = BRIDGE[i];
            if (t < s[12]) continue;
            const flipU = easeOutBack(clamp01(F(F(t - s[12]) / F(0.24))));
            let dip = 0;
            if (t >= s[13] && t < T_E3) {
                const dt = F(t - s[13]);
                dip = F(F(F(-0.18) * expf(F(-dt * 12))) * sinf(F(dt * 28)));
            }
            const flipY = lerpf(F(-2.2), s[2], clampf(flipU, 0, F(1.08)));
            const flipRx = lerpf(F(PI * F(0.65)), 0, clamp01(flipU));
            const bx = lerpf(s[1], s[4], morphLin);
            const by = F(lerpf(F(flipY + dip), s[5], morphLin) - F(stageOut * F(3.8)));
            const bz = lerpf(s[3], s[6], morphLin);
            const sy = lerpf(1, s[10], clampf(morphU, 0, F(1.08)));
            let sc = F(1 - F(stageOut * F(0.7)));
            if (sc < F(0.01)) sc = F(0.01);
            const m = xform(bx, by, bz, F(flipRx * F(1 - morphLin)), F(s[11] * morphLin), 0, sc, F(sy * sc), sc);
            const bias = F(F(-i * F(0.04)) * morphLin);
            box(f, m, 0, 0, 0, F(s[7] * 0.5), F(s[8] * 0.5), F(s[9] * 0.5), s[0], 0, bias);
            const ihw = F(s[7] * F(0.21)), ihh = F(0.035), iz = F(F(s[9] * 0.5) + F(0.015));
            quad(f, pt(m, -ihw, -ihh, iz), pt(m, ihw, -ihh, iz), pt(m, ihw, ihh, iz),
                pt(m, -ihw, ihh, iz), WHITE, 1, 0, F(bias - F(0.08)));
        }
        if (morphLin < 0.5) sortTris(f.tris, start);
        const capSc = () => { const sc = F(1 - F(stageOut * F(0.75))); return sc < F(0.01) ? F(0.01) : sc; };
        if (t >= T_G3) {
            const u = easeOutBack(clamp01(F(F(t - T_G3) / F(0.28))));
            const cy = F(lerpf(F(3.4), F(0.49), clampf(u, 0, F(1.04))) - F(stageOut * 4)), sc = capSc();
            const m = xform(F(2.52), cy, F(-0.68), 0, F(-0.10), 0, sc, sc, sc);
            box(f, m, 0, F(0.31), 0, F(0.59), F(0.31), F(0.41), SKY, 0, 0);
            box(f, m, F(-0.22), F(0.83), 0, F(0.38), F(0.21), F(0.36), accent, 0, 0);
        }
        const tg = F(T_G3 + F(0.04));
        if (t >= tg) {
            const u = easeOutBack(clamp01(F(F(t - tg) / F(0.28))));
            const cy = F(lerpf(F(4.1), F(1.38), clampf(u, 0, F(1.04))) - F(stageOut * 4)), sc = capSc();
            const m = xform(F(-2.45), cy, F(-0.78), 0, F(0.08), 0, sc, sc, sc);
            box(f, m, 0, F(0.28), 0, F(0.36), F(0.28), F(0.36), accent, 0, 0);
            box(f, m, 0, F(0.63), 0, F(0.39), F(0.07), F(0.38), whiteSurf, 0, 0);
        }
    }

    if (t >= F(0.50) && stageOut < F(0.99)) {
        const kb = easeOutBack(clamp01(F(F(t - F(0.50)) / F(0.24))));
        const ky = F(F(lerpf(F(-2.2), 0, clampf(kb, 0, F(1.08))) + recoil) - F(stageOut * F(3.8)));
        const m = xform(0, ky, 0, lerpf(F(PI * F(0.6)), 0, clamp01(kb)), 0, 0, 1, 1, 1);
        box(f, m, 0, F(-0.325), 0, F(0.94), F(0.215), F(0.59), whiteSurf, 0, 0);
        box(f, m, 0, F(-0.050), 0, F(0.96), F(0.060), F(0.61), accent, 1, 0);
    }

    const biteOut = easeInCubic(F(F(t - F(2.55)) / F(0.45)));
    const showBite = t >= T_B3 && biteOut < F(0.99);
    let biteX = 0, biteY = 0, biteZ = 0, biteSc = 0, biteDt = 0;
    if (showBite) {
        biteDt = F(t - T_B3);
        const u = clamp01(F(biteDt / F(0.34)));
        const hop = F(sinf(F(u * PI)) * F(0.62)), bob = F(sinf(F(biteDt * 5)) * F(0.06));
        biteX = lerpf(0, F(0.72), easeOutCubic(u));
        biteY = F(F(lerpf(F(1.4), F(2.38), easeOutBack(u)) + hop) + bob);
        biteZ = lerpf(F(-0.4), F(0.05), easeOutCubic(u));
        biteSc = F(easeOutBack(clamp01(F(biteDt / F(0.18)))) * F(1 - biteOut));
        if (biteSc < F(0.01)) biteSc = F(0.01);
    }
    const bite = () => {
        const m = xform(biteX, biteY, biteZ, F(biteDt * F(1.6)), F(biteDt * F(2.4)), 0, biteSc, biteSc, biteSc);
        const s = F(0.18);
        box(f, m, 0, 0, 0, s, s, s, YELLOW, 0, 0);
    };
    if (showBite && biteZ < 0) bite();

    let moyX = 0, moyY = 0, moyRz = 0, moyRy = 0, moySx = 1, moySy = 1, moySz = 1;
    let shadow = false, shX = 0, shY = F(0.02), shSc = 1;
    if (t < T_DA) {
        const stepDur = F(T_DA / 3);
        const step = Math.min(2, F(t / stepDur) | 0);
        const localU = clamp01(F(F(t - F(step * stepDur)) / stepDur));
        const a = step === 1 ? W_HALF : H_HALF, b = step === 1 ? H_HALF : W_HALF;
        const pivotX = F(F(-(3 - step) * STEP) + a);
        const theta = F(easeInOutCubic(localU) * HALF_PI);
        const ct = cosf(theta), st = sinf(theta);
        moyX = F(pivotX + F(F(-a * ct) + F(b * st)));
        const hop = F(sinf(F(localU * PI)) * F(0.16));
        moyY = F(F(F(a * st) + F(b * ct)) + hop);
        moyRz = F(F((3 - step) * HALF_PI) - theta);
        shadow = true;
        shX = moyX;
        shSc = F(1 - F(hop * F(1.5)));
        if (shSc < F(0.65)) shSc = F(0.65);
    } else {
        const dt = F(t - T_DA);
        if (dt < F(0.42)) {
            const env = expf(F(-dt * F(9.5))), wave = cosf(F(dt * 24));
            moySy = F(1 - F(F(F(0.25) * env) * wave));
            moySx = F(1 + F(F(F(0.17) * env) * wave));
            moySz = F(1 + F(F(F(0.11) * env) * wave));
        }
        let lift = 0;
        if (t >= T_B3) {
            const bdt = F(t - T_B3), bobT = bdt > F(0.36) ? F(bdt - F(0.36)) : 0;
            lift = F(F(easeOutBack(clamp01(F(bdt / F(0.36)))) * F(0.56))
                + F(F(sinf(F(bobT * F(4.2))) * F(0.05)) * F(1 - flatten)));
            moyRy = F(easeOutCubic(clamp01(F(bdt / F(0.54)))) * TWO_PI);
        }
        const baseY = F(F(H_HALF + F(recoil * F(1 - stageOut))) + lift);
        const finalSc = F(F(spScale * F(10.6)) / F(F(f.focal * PX) + F(spScale * ZF)));
        const dz = F(F(10.6) - F(ZF * finalSc));
        const tcx = F(Math.trunc((w - spN) / 2) + F(8 * spScale)), tcy = F(spTop + F(8 * spScale));
        const finalX = F(F(F(tcx - f.hw) * dz) / f.focal);
        const finalY = F(F(1.05) + F(F(F(f.hh - tcy) * dz) / f.focal));
        const sc = lerpf(1, finalSc, flatten);
        moyX = lerpf(0, finalX, flatten);
        moyY = lerpf(baseY, finalY, flatten);
        moySx = F(moySx * sc); moySy = F(moySy * sc); moySz = F(moySz * sc);
        if (flatten < F(0.65) && stageOut < F(0.85)) {
            shadow = true;
            shX = 0;
            shY = F(F(0.02) + recoil);
            shSc = F(F(F(1 - flatten) * F(1 - F(lift * F(0.45)))) * F(1 - stageOut));
            if (shSc < F(0.01)) shadow = false;
        }
    }
    if (shadow) {
        const hx = F(F(0.74) * shSc), hz = F(F(0.24) * shSc);
        quad(f, [F(shX - hx), shY, F(F(shSc * 0) + hz)], [F(shX + hx), shY, hz],
            [F(shX + hx), shY, -hz], [F(shX - hx), shY, -hz], shadowCol, 1, 0, 0);
    }
    slab(f, xform(moyX, moyY, 0, 0, moyRy, moyRz, moySx, moySy, moySz), flatten);

    const itemsOut = easeInCubic(F(F(t - F(2.52)) / F(0.48)));
    if (itemsOut < F(0.99)) {
        for (let i = 0; i < 6; i++) {
            const s = CREATIONS[i];
            if (t < s[2]) continue;
            const dt = F(t - s[2]), u = clamp01(F(dt / F(0.34))), pop = easeOutBack(u);
            const arc = F(sinf(F(u * PI)) * F(0.68));
            const bob = F(sinf(F(F(dt * F(4.4)) + F(i * F(1.2)))) * F(0.08));
            const shrink = F(1 - itemsOut);
            const px = F(lerpf(s[3], s[5], pop) * F(1 - F(itemsOut * F(0.30))));
            const py = F(F(F(lerpf(s[4], s[6], pop) + arc) + bob) - F(itemsOut * F(1.4)));
            const sc = F(clampf(pop, F(0.01), F(1.12)) * shrink);
            if (sc < F(0.01)) continue;
            const m = xform(px, py, F(s[7] * pop), F(s[8] + F(dt * F(0.85))), F(F(s[9] * dt) * F(0.8)),
                F(sinf(F(F(dt * 2) + i)) * F(0.14)), sc, sc, sc);
            creation(f, m, s[0], s[1]);
        }
    }
    if (showBite && biteZ >= 0) bite();

    const tw = F(T_B3 + F(0.04));
    if (t >= tw) {
        const uIn = easeOutBack(clamp01(F(F(t - tw) / F(0.25))));
        let yClimax = h - (desk ? 58 : (h > 240 ? 32 : 24));
        if (yClimax < spWordY) yClimax = spWordY;
        const yEnter = F(yClimax + F(F(1 - uIn) * (spCap + 12)));
        const baseY = rnd(lerpf(yEnter, spWordY, flatten));
        f.word = true;
        f.wordFw = spFw;
        f.wordX = Math.trunc((w - width(spFw)) / 2);
        f.wordY = baseY;
        const smax = desk ? 88 : (w > 320 ? 52 : 40);
        const sw = rnd(F(F(smax * clamp01(uIn)) * F(1 - flatten)));
        if (sw > 0) {
            f.stripeW = sw;
            f.stripeH = desk ? 4 : 2;
            f.stripeX = Math.trunc((w - sw) / 2);
            f.stripeY = baseY + (desk ? 12 : 6);
        }
    }
    return f;
}

// ---- the raster -----------------------------------------------------------------

function span(fb, w, y, xa, xb, v) {
    if (xa < 0) xa = 0;
    if (xb >= w) xb = w - 1;
    if (xb >= xa) fb.fill(v, y * w + xa, y * w + xb + 1);
}
function fill(fb, w, h, x, y, rw, rh, c) {
    if (x < 0) { rw += x; x = 0; }
    if (y < 0) { rh += y; y = 0; }
    if (x + rw > w) rw = w - x;
    if (y + rh > h) rh = h - y;
    for (let j = y; j < y + rh; j++) if (rw > 0) fb.fill(c, j * w + x, j * w + x + rw);
}
// moy_circ's disc.
function disc(fb, w, h, cx, cy, r, v) {
    const ya = Math.max(cy - r, 0), yb = Math.min(cy + r, h - 1);
    if (r < 0 || ya > yb) return;
    let s = sqrtf(F(r * r - (ya - cy) * (ya - cy))) | 0;
    for (let y = ya; y <= yb; y++) {
        const q = r * r - (y - cy) * (y - cy);
        while ((s + 1) * (s + 1) <= q) s++;
        while (s > 0 && s * s > q) s--;
        span(fb, w, y, cx - s, cx + s, v);
    }
}
// moy_tri's triangle (corners already top to bottom): each edge's x is its
// start plus floor(k * dx / dy) on its k-th row.
function triangle(fb, w, h, x1, y1, x2, y2, x3, y3, v) {
    const ya = Math.max(y1, 0), yb = Math.min(y3, h - 1);
    if (ya > yb) return;
    if (y3 === y1) {
        span(fb, w, y1, Math.min(x1, x2, x3), Math.max(x1, x2, x3), v);
        return;
    }
    for (let y = ya; y <= yb; y++) {
        const xa = x1 + Math.floor((y - y1) * (x3 - x1) / (y3 - y1));
        let xb;
        if (y < y2) xb = x1 + Math.floor((y - y1) * (x2 - x1) / (y2 - y1));
        else if (y3 > y2) xb = x2 + Math.floor((y - y2) * (x3 - x2) / (y3 - y2));
        else xb = x3;
        span(fb, w, y, Math.min(xa, xb), Math.max(xa, xb), v);
    }
}

// moy_path's coverage raster over 26.6 edges [x0, y0, x1, y1, dir], y0 < y1,
// into rows [0, h) and columns [bx0, bx1) of fb, blended in colour c.
const ONE = 64, FULL = 2 * ONE * ONE;
function phi2(X, xa, xb) {
    if (X <= xa) return 0;
    if (X >= xb) return 2 * X - xa - xb;
    return Math.trunc((X - xa) * (X - xa) / (xb - xa));
}
const xAt = (e, y) => e[0] + Math.trunc((e[2] - e[0]) * (y - e[1]) / (e[3] - e[1]));
function edge(E, x0, y0, x1, y1) {
    if (y0 !== y1) E.push(y0 < y1 ? [x0, y0, x1, y1, 1] : [x1, y1, x0, y0, -1]);
}
function raster(fb, w, h, E, cx0, c) {
    if (!E.length) return;
    let xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    for (const e of E) {
        xmax = Math.max(xmax, e[0], e[2]);
        ymin = Math.min(ymin, e[1]);
        ymax = Math.max(ymax, e[3]);
    }
    const bx0 = Math.max(cx0, 0), bx1 = Math.min(((xmax + ONE - 1) >> 6) + 1, w);
    const by0 = Math.max(ymin >> 6, 0), by1 = Math.min((ymax + ONE - 1) >> 6, h);
    const n = bx1 - bx0;
    if (n <= 0 || by1 <= by0) return;
    const acc = new Int32Array(n + 2), cr = c >> 11, cg = (c >> 5) & 63, cb = c & 31;
    for (let ry = by0; ry < by1; ry++) {
        const top = ry * ONE, bot = top + ONE;
        let any = false, lo = n, hi = 0;
        for (const e of E) {
            if (e[3] <= top || e[1] >= bot) continue;
            if (!any) { acc.fill(0); any = true; }
            const ya = Math.max(e[1], top), yb = Math.min(e[3], bot), d = (yb - ya) * e[4];
            let xa = xAt(e, ya), xb = xAt(e, yb);
            if (xa > xb) { const s = xa; xa = xb; xb = s; }
            let prev = 0;
            for (let k = xa >> 6, k1 = (xb >> 6) + 1; k <= k1; k++) {
                const cov = d * (phi2((k + 1) * ONE, xa, xb) - phi2(k * ONE, xa, xb));
                let at = k - bx0;
                if (at >= n) break;
                if (at < 0) at = 0;
                acc[at] += cov - prev;
                if (at < lo) lo = at;
                if (at > hi) hi = at;
                prev = cov;
            }
        }
        if (!any) continue;
        let sum = 0;
        for (let x = lo; x < n; x++) {
            sum += acc[x];
            if (x > hi && sum === 0) break;
            const a = Math.abs(sum);
            if (a === 0) continue;
            const at = ry * w + bx0 + x;
            if (a >= FULL) { fb[at] = c; continue; }
            const al = Math.trunc(a * 256 / FULL), p = fb[at];
            const pr = p >> 11, pg = (p >> 5) & 63, pb = p & 31;
            fb[at] = ((pr + ((cr - pr) * al + 128 >> 8)) << 11)
                | ((pg + ((cg - pg) * al + 128 >> 8)) << 5) | (pb + ((cb - pb) * al + 128 >> 8));
        }
    }
}

// Atkinson Hyperlegible Next Bold's glyphs for "moybyte" (moy_path_faces.h:
// the advance, then the glyph's program, make_outline_faces._program), its
// kerning pairs among them, and its em.
const GLYPHS = {
    b: [596, "02150d052226262707231133113636363332161615140606273236353426232206151416165d011d3a321014778b10323a1d3e63393963692f44442f31431f340c12241b45c402e6fe1c24133e735151773f6d5149484d494f344320"],
    e: [563, "021a09052226263534363633321616160721161616163332363717060603332626262322060628015078424777473c61421f058bfe061922291424340f712472c1f3011f32211d36250c4076504f74402d506d401f2b1b0c16112837363601212f1a152d"],
    m: [882, "0128331133173636363332161736363332161615112311342626232206151123113426262322060615113977140b2a3c253a47111d58343f481f8b0a22272f2f8c082226202a15f001441424192b292a2a305c41d0fe0d01233c244544f9fe0d01233c24213d2dfbfe"],
    o: [576, "0214100522262626353436363633321616161514060606273236363534262623220606151416162001335c492a2a495c33325c492b2b495c321f351f1f351f20342020340c1f4062434462401f1f4062444362401f6e1d423738421d1d423837421d"],
    t: [376, "0115332226263535233533353315331523151416333315f93a441d52528b6c6c1a242e153b39fc6b7c7c6bd9241573"],
    y: [521, "01131735333236363737033313133303060606062342241e21150705bc96666495bb11212c3e2ea2670615150dee01bdfe43010cfe2e3d240f"],
};
const KERN = { be: 1, bo: 1, bt: -2, by: -18, et: -2, ey: -13, mt: -7, my: -19, oe: 1, oo: 1,
    ot: -2, oy: -18, te: -14, to: -14, ty: -3, ye: -18, yo: -18, yt: 16, yy: 25 };
const UPM = 1000, WORD = "moybyte";
for (const k in GLYPHS) {
    const s = GLYPHS[k][1], u = new Uint8Array(s.length / 2);
    for (let i = 0; i < u.length; i++) u[i] = parseInt(s.substr(2 * i, 2), 16);
    GLYPHS[k][1] = u;
}
const scale = (v, size) => Math.trunc(v * size / UPM);
const fdiv = (a, n) => Math.floor(a / n);
// A quadratic curve as lines, more of them the more it bends.
function curve(E, lx, ly, mx, my, tx, ty) {
    const dd = Math.abs(lx - 2 * mx + tx) + Math.abs(ly - 2 * my + ty);
    let steps = 1;
    while (steps < 16 && steps * steps * 16 < dd) steps++;
    let ax = lx, ay = ly;
    const nn = steps * steps;
    for (let i = 1; i <= steps; i++) {
        const u = steps - i;
        const bx = fdiv(u * u * lx + 2 * i * u * mx + i * i * tx, nn);
        const by = fdiv(u * u * ly + 2 * i * u * my + i * i * ty, nn);
        edge(E, ax, ay, bx, by);
        ax = bx; ay = by;
    }
}
// A glyph's contours as edges, its origin at (x, y) (26.6, y down).
function glyphEdges(E, g, size, x, y) {
    const p = GLYPHS[g][1];
    let at = 0;
    const nend = p[at++], ends = [];
    let npt = 0;
    for (let c = 0; c < nend; c++) { npt += p[at++]; ends.push(npt); }
    const fl = at, P = [];
    at += npt;
    const read = (f, shrt, same, v) => {
        if (f & shrt) return v + ((f & same) ? p[at++] : -p[at++]);
        if (!(f & same)) { const d = (p[at] | (p[at + 1] << 8)) << 16 >> 16; at += 2; return v + d; }
        return v;
    };
    let v = 0;
    for (let i = 0; i < npt; i++) { v = read(p[fl + i], 0x02, 0x10, v); P.push([v, 0, p[fl + i] & 1]); }
    v = 0;
    for (let i = 0; i < npt; i++) { v = read(p[fl + i], 0x04, 0x20, v); P[i][1] = v; }
    const X = (vx) => x + scale(vx, size), Yd = (vy) => y - scale(vy, size);
    let start = 0;
    for (const end of ends) {
        const cnt = end - start;
        if (cnt < 2) { start = end; continue; }
        let k0 = -1;
        for (let k = 0; k < cnt; k++) if (P[start + k][2]) { k0 = k; break; }
        let sx, sy;
        if (k0 >= 0) {
            sx = P[start + k0][0]; sy = P[start + k0][1];
        } else {
            k0 = 0;
            sx = Math.trunc((P[start][0] + P[start + 1][0]) / 2);
            sy = Math.trunc((P[start][1] + P[start + 1][1]) / 2);
        }
        const fx = X(sx), fy = Yd(sy);
        let lx = fx, ly = fy, ctl = false, qx = 0, qy = 0;
        for (let s = 1; s <= cnt; s++) {
            const q = P[start + (k0 + s) % cnt];
            if (!q[2]) {
                if (ctl) {
                    const tx = X(Math.trunc((qx + q[0]) / 2)), ty = Yd(Math.trunc((qy + q[1]) / 2));
                    curve(E, lx, ly, X(qx), Yd(qy), tx, ty);
                    lx = tx; ly = ty;
                }
                qx = q[0]; qy = q[1]; ctl = true;
                continue;
            }
            const tx = X(q[0]), ty = Yd(q[1]);
            if (ctl) curve(E, lx, ly, X(qx), Yd(qy), tx, ty);
            else edge(E, lx, ly, tx, ty);
            lx = tx; ly = ty; ctl = false;
        }
        if (ctl) curve(E, lx, ly, X(qx), Yd(qy), fx, fy);
        else edge(E, lx, ly, fx, fy);
        start = end;
    }
}
// The wordmark's advance at `fw` pixels (moy_scr_width), and the wordmark
// drawn with its baseline at y (moy_scr_text).
function width(fw) {
    let pen = 0, prev = "";
    for (const b of WORD) {
        if (prev) pen += scale(KERN[prev + b] || 0, fw * ONE);
        pen += scale(GLYPHS[b][0], fw * ONE);
        prev = b;
    }
    return (pen + 32) >> 6;
}
function text(fb, w, h, fw, x, base, c) {
    const size = fw * ONE, ox = x * ONE, oy = base * ONE, cx0 = Math.max(x - 4, 0);
    if (base - fw >= h || base + (fw >> 1) < 0) return;
    if (!(oy + scale(316, size) + ONE > 0 && oy - scale(984, size) - ONE < h * ONE)) return;
    let pen = 0, prev = "";
    for (const b of WORD) {
        if (prev) pen += scale(KERN[prev + b] || 0, size);
        const gxo = ox + pen, adv = scale(GLYPHS[b][0], size);
        if (gxo + adv + 2 * ONE > cx0 * ONE && gxo - 2 * ONE < w * ONE) {
            const E = [];
            glyphEdges(E, b, size, gxo, oy);
            raster(fb, w, h, E, cx0, c);
        }
        pen += adv;
        prev = b;
    }
}
// moy_scr_rrect: a rounded rect, a ring of t pixels where t > 0.
const COS = [1024, 989, 887, 724, 512, 265, 0];
function contour(E, x, y, w, h, r, rev) {
    const cx = [x + r, x + w - r, x + w - r, x + r], cy = [y + r, y + r, y + h - r, y + h - r];
    const p = [];
    for (let c = 0; c < 4; c++) {
        for (let k = 0; k < 7; k++) {
            const a = Math.trunc(r * COS[k] / 1024), b = Math.trunc(r * COS[6 - k] / 1024);
            const d = [[-a, -b], [b, -a], [a, b], [-b, a]][c];
            p.push([cx[c] + d[0], cy[c] + d[1]]);
        }
    }
    if (rev) p.reverse();
    for (let i = 0; i < p.length; i++) {
        const j = (i + 1) % p.length;
        edge(E, p[i][0], p[i][1], p[j][0], p[j][1]);
    }
}
function rrect(fb, w, h, x, y, rw, rh, r, t, c) {
    if (rw <= 0 || rh <= 0 || y >= h || y + rh <= 0 || x >= w || x + rw <= 0) return;
    r = Math.min(r, rw >> 1, rh >> 1);
    if (r <= 0 && t <= 0) { fill(fb, w, h, x, y, rw, rh, c); return; }
    const E = [];
    contour(E, x * ONE, y * ONE, rw * ONE, rh * ONE, r * ONE, false);
    if (t > 0 && 2 * t < rw && 2 * t < rh) {
        contour(E, (x + t) * ONE, (y + t) * ONE, (rw - 2 * t) * ONE, (rh - 2 * t) * ONE,
            Math.max(r - t, 0) * ONE, true);
    }
    raster(fb, w, h, E, Math.max(x, 0), c);
}

// moy_scr.c's splash: its layout (with no bar under it), and its picture.
function layout(w, h) {
    const desk = w >= 800 || (w >= 600 && h >= 800), scale = Math.max(3, Math.trunc(Math.min(w, h) / 56)), n = 16 * scale;
    const fw = desk ? 40 : (w > 320 ? 26 : 22), cap = Math.trunc((fw * 7 + 5) / 10);
    const top = Math.trunc((h - (n + Math.trunc(n / 4) + cap)) / 2);
    return { desk, scale, n, fw, top, y: top + n + Math.trunc(n / 4) + cap };
}
const ART = ["................", "...0000000......", "..0ddddddd0.....", ".0d66ddddd0.....",
    ".0dddddddd0.....", ".0dddddddd0000..", ".0dd77d77ddddd0.", ".0dd70d70ddddd0.",
    ".0dddddddddddd0.", ".0dd0ddd0ddddd0.", ".0ddd000dddddd0.", ".0dddddddddddd0.",
    ".0dddddddddddd0.", "..022222222220..", "..02220002220...", "...000...000...."];
const ART_COL = { 0: BLACK, 2: 0x792A, 6: 0xC618, 7: 0xFF9D, d: GRAPE };
function splash(fb, w, h, pal) {
    const L = layout(w, h), x0 = Math.trunc((w - L.n) / 2);
    fb.fill(pal[0]);
    for (let j = 0; j < 16; j++) {
        for (let i = 0; i < 16; i++) {
            const c = ART_COL[ART[j][i]];
            if (c !== undefined) fill(fb, w, h, x0 + i * L.scale, L.top + j * L.scale, L.scale, L.scale, c);
        }
    }
    text(fb, w, h, L.fw, Math.trunc((w - width(L.fw)) / 2), L.y, pal[1]);
}

function frame(fb, w, h, t, pal) {
    pal = pal || DAY;
    if (t >= 3550) { splash(fb, w, h, pal); return; }
    const f = scene(w, h, pal, t);
    fb.fill(f.bg);
    if (f.circles) {
        if (f.c1 !== f.bg) disc(fb, w, h, f.c1x, f.c1y, f.c1r, f.c1);
        if (f.c2 !== f.bg) disc(fb, w, h, f.c2x, f.c2y, f.c2r, f.c2);
    }
    for (const q of f.tris) triangle(fb, w, h, q[0], q[1], q[2], q[3], q[4], q[5], q[6]);
    if (f.word) {
        if (f.wordY + (f.wordFw >> 1) + 4 >= 0 && f.wordY - f.wordFw - 4 < h) {
            text(fb, w, h, f.wordFw, f.wordX, f.wordY, f.ink);
        }
        if (f.stripeW > 0) fill(fb, w, h, f.stripeX, f.stripeY, f.stripeW, f.stripeH, f.accent);
    }
}

// The splash's bar (moy_scr.c's splash_paint with a permille) where it stands
// under the wordmark of the splash drawn with none, so the logo keeps its
// place while it fills.
function bar(fb, w, h, pal, pm) {
    pal = pal || DAY;
    const L = layout(w, h), tw = L.desk ? 320 : Math.trunc(w * 3 / 8), th = L.desk ? 6 : 4;
    const y = L.y + (L.desk ? 28 : 18), tx = Math.trunc((w - tw) / 2), r = th >> 1;
    rrect(fb, w, h, tx, y, tw, th, r, 0, pal[4]);
    if (pal[5] !== pal[4]) rrect(fb, w, h, tx, y, tw, th, r, 1, pal[5]);
    pm = Math.max(0, Math.min(1000, pm | 0));
    const fillW = Math.trunc(tw * pm / 1000);
    if (pm > 0) rrect(fb, w, h, tx, y, Math.max(fillW, th), th, r, 0, pal[3]);
}

function rgba(fb, out) {
    const n = Math.min(fb.length, out.length);
    for (let i = 0; i < n; i++) {
        const p = fb[i], r = p >> 11, g = (p >> 5) & 63, b = p & 31;
        out[i] = 0xff000000 | (((b << 3) | (b >> 2)) << 16) | (((g << 2) | (g >> 4)) << 8) | ((r << 3) | (r >> 2));
    }
}
// The start's storage: this origin's, where the console's page keeps it.
const STORE = "moy.start", NIGHT = [0x0884, 0xEF9F, 0xA539, 0xB55E, 0x52AF, 0x52AF];
function stored() {
    try {
        const o = JSON.parse(G.localStorage.getItem(STORE) || "{}");
        return o && typeof o === "object" ? o : {};
    } catch (e) {
        return {};
    }
}
function kept(dark) {
    const o = stored();
    return { pal: Array.isArray(o.pal) && o.pal.length === 6 ? o.pal : dark ? NIGHT : DAY,
        anim: o.anim !== false, vol: o.vol >= 0 && o.vol <= 7 ? o.vol | 0 : 7 };
}
function keep(k, v) {
    const o = stored();
    o[k] = v;
    try { G.localStorage.setItem(STORE, JSON.stringify(o)); } catch (e) { }
}

G.MoyBoot = { DURATION: 3800, STILL: 3550, DAY, NIGHT, frame, bar, rgba, kept, keep };
})(typeof self !== "undefined" ? self : globalThis);
