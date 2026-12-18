#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   pitch                    a frequency as the bank's pitch
#   Voice                    one of the viewer's voices, as the bank reads it
#   _moy_noise               the console's noise spectrum, to place a viewer noise on
#   _noise                   a filtered noise voice as the closest bank noise
#   _voice                   one viewer voice record as a Voice
#   _channels                the voices laid onto the four channels
#   _textured_notes          a paper texture's notes: irregular crackle over a body
#   _notes                   a voice's notes at a phrase's speed
#   _phrase                  a channel's run of voices as one phrase
#   _pack                    the phrases packed into the bank's sounds
#   chime_pcm                the boot chime's clip
#   build                    the whole film's bank, from the viewer's records
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Moybyte Island's sound as a cart's sound bank: the viewer's mix
(docs/design/moy_island_look/index.html, AnimaticAudio), voice by voice,
mapped onto the console's four channels.

The viewer synthesises its mix in WebAudio; MOY_SCENE.voices() gives every
sound it makes as the call that makes it (tools/island_convert.py writes them
into scene.json as `voices`). A cart has no stream: its bank (sounds.json) is
at most SFX_MAX sounds of at most STEPS_MAX notes each, and four channels
(native/moy_audio/libmoy/moy_audio.h). So:

  * each voice becomes notes (`_voice`): a tone its wave (a sine is the
    triangle, the bank having no sine), a noise the noise wave pitched at its
    filter, the screen's hum a quiet held triangle, a chip note the pulse (or
    the square at half duty); a glide is a run of slides along its pitches;
    each note's volume is the voice's envelope over its step (`_amp`: the
    viewer's linear attack, then its exponential fall to silence at the
    voice's end, so a struck note is loud for its first steps alone), a decay
    ending in a fade; the boot chime is one clip (its first CLIP_S seconds at
    the clip rate). A sine under 2 kHz wants the bank's dampen (its high
    shelf, `_damp`), so the triangle loses the overtones a sine has not. A
    noise is the bank's noise at the pitch and dampen whose spectrum is
    nearest its filter's, as loud against the tones as the viewer's
    (`_noise`: both spectra from their formulas, the viewer's biquad over
    white noise and libmoy's walk, moy_audio.c);
  * the voices take the four channels in film order (`_channels`): a voice
    takes a free channel whose last voice wants its dampen where one is free,
    else the free one whose last voice ended latest; with no channel free it
    takes the quietest layer (`_layers`: a voice of a cue that sounds on
    another channel too) it outranks, or any where its own cue sounds
    nowhere, so a cue keeps its loudest layer and none goes unheard for
    another's layers; else the one of the quietest voice sounding (the
    oldest of equals) if it outranks it (the chime, the burst and the gems
    always do; a noise ranks under a tone as loud) or that voice has sounded
    STALE seconds and ranks at most a step above it, cutting it there, or is
    lost; a stop (the film's hard cuts) ends every voice;
  * each channel's voices are cut into phrases (`_phrases`): from a voice,
    the voices after it that end within STEPS_MAX steps of it at the phrase
    rate, played at that rate (a longer voice alone, at the most steps a
    second that fit it in STEPS_MAX notes), its dampen its voices' (weighted
    by loudness and length); equal phrases are one;
  * the phrases share the bank's sounds (`_pack`): those of one speed and
    dampen back to back in a sound of STEPS_MAX notes, each played from its
    offset for its length (SPEC.md 8.2's sfx), so a click is as short as the
    viewer's however many sounds the film needs. The phrase rate is the
    highest, from SPEED_MAX down by RATE_STEP, whose bank holds at most
    SFX_MAX sounds: the finer the steps, the closer each voice's start,
    length and envelope;
  * the cart's cue table is each phrase's start (ms of film), its sound, its
    channel, its offset and its length, and each stop's time.
"""

import math
import struct

SFX_MAX = 64                    # sounds in a bank (libmoy's MOY_A_SFX_MAX)
STEPS_MAX = 64                  # notes in a sound (MOY_A_STEPS_MAX)
CHANNELS = 4
SPEED_MAX = 120                 # a phrase's most steps a second (PICO-8's fastest, 1/120 s a step)
RATE_STEP = 0.94                # the phrase rate tried next, as a fraction of the last
GAP = 4                         # a phrase's rests between two voices, at most (steps): a longer one starts a phrase
CLIP_RATE = 11025               # a clip's samples a second (SPEC.md 8.4)
CLIP_S = 2.0                    # ...and its most seconds
CHIME = "chime.pcm"
BUS = {"music": 0.52, "sfx": 0.90}
LOUD = 0.20                     # a voice this loud (gain times its bus) is a note's vol 7
QUIET = 0.2                     # ...one under this vol is not heard; one over it is at least vol 1
NOISE_QUIET = 0.1               # ...a noise's: the viewer's clicks and ticks, a bank's vol 1 at their loudest
STALE = 0.1                     # a voice that has sounded this long (s) gives its channel to a newer one of its rank
WAVE = {"triangle": 1, "sine": 1, "square": 0, "sawtooth": 2}
SOFT = {1: 0.6}                 # the triangle family is twice the square's loudness on the console
SQUARE, TRIANGLE, SAW, NOISE, PULSE = 0, 1, 2, 3, 4
FADE_IN, FADE_OUT, SLIDE = 4, 5, 1
DAMPEN = 72                     # the filter byte's dampen unit (SPEC.md 8.1: dampen is filters // 72 % 3)
SILENCE = 0.0001                # the viewer's envelopes fall to this gain at a voice's end
CHIP_FALL = 4                   # ...a chip note's to exp(-CHIP_FALL)
HEARD = 0.1                     # a note within this gain of its voice's peak (20 dB) is at least vol 1


def pitch(freq):
    """The bank's pitch (57 is A4, 440 Hz) nearest `freq`, as a float."""
    return 57 + 12 * math.log2(max(freq, 1.0) / 440.0)


class Voice:
    """One sound of the mix as the bank plays it: start and length (s), wave, pitch from p0 to p1, peak vol
    (0..7), its envelope (a linear attack of `attack` s, then a fall of `fall` dB to its end; 0: held), the
    dampen it wants (0..2), whether a noise wants noiz, optional step-level `texture` dict (rumble/crackle),
    its rank among the voices it meets, its cue's label."""

    def __init__(self, t, dur, wave, p0, p1, vol, attack, fall, damp, label, noiz=False, texture=None):
        self.t, self.dur, self.wave, self.p0, self.p1, self.vol = t, dur, wave, p0, p1, vol
        self.attack, self.fall, self.damp, self.noiz = attack, fall, damp, noiz
        self.texture = texture
        self.label = label
        self.rank = vol - (wave == NOISE) + (100 if wave == "clip" else 50 if ("BURST" in label or "gem" in label) else 0)

    @property
    def end(self):
        return self.t + self.dur


def _vol(gain, bus, wave):
    return 7 * gain * BUS[bus] * SOFT.get(wave, 1.0) / LOUD


def _fall(gain):
    """The dB a viewer envelope falls from `gain` to SILENCE."""
    return 20 * math.log10(max(gain, SILENCE) / SILENCE)


def _damp(freq):
    """The dampen a sine or a filtered noise at `freq` wants: the strong shelf (above 1 kHz) under 700 Hz, the
    light one (above 2.4 kHz) under 2 kHz, none above."""
    return 2 if freq < 700 else 1 if freq < 2000 else 0


# libmoy's noise (moy_audio.c): white noise (lcg_unit, -1..1) through a one-pole walk whose scale is
# freq / rate * NOISE_SCALE, lifted 1.5 * (1 + factor^2) (factor 1 - (pitch - 24) / 63, 0..1), then the
# channel's dampen: a high shelf of DAMP_SHELF's (Hz, A, sqrt A). Its triangle peaks at TRI_PEAK. The spectra are
# compared in octave BANDS (Hz) at the boards' rate, the viewer's at its context's.
NOISE_SCALE = 8.858923
DAMP_SHELF = {1: (2400.0, 0.70794578, 0.84139514), 2: (1000.0, 0.50118723, 0.70794578)}
TRI_PEAK = 0.5
MOY_RATE, VIEWER_RATE = 22050, 48000
BANDS = (125, 250, 500, 1000, 2000, 4000, 8000)
SPREAD = 0.25                   # a noise's spread of octaves counts this much against where its power sits
NOIZ = 2                        # the filter byte's noiz (SPEC.md 8.1: f & 2)
NOIZ_K = 8                      # the saw's harmonics either side a noiz spectrum counts
_SPECTRA = {}


def _biquad(b, a, freq, rate):
    """|H|^2 of the biquad (b, a) at `freq` Hz."""
    w = 2 * math.pi * freq / rate
    z = complex(math.cos(w), -math.sin(w))
    return abs((b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)) ** 2


def _shelf(d, rate):
    """moy_audio.c's biquad_highshelf for dampen d, as (b, a)."""
    freq, A, sqrtA = DAMP_SHELF[d]
    w0 = min(2 * math.pi * freq / rate, 2.5)
    cw, alpha = math.cos(w0), math.sin(w0) * 0.70710678
    sq = 2 * sqrtA * alpha
    a0 = (A + 1) - (A - 1) * cw + sq
    return ([A * ((A + 1) + (A - 1) * cw + sq) / a0, -2 * A * ((A - 1) + (A + 1) * cw) / a0,
             A * ((A + 1) + (A - 1) * cw - sq) / a0],
            [1.0, 2 * ((A - 1) - (A + 1) * cw) / a0, ((A + 1) - (A - 1) * cw - sq) / a0])


def _spectrum(power, rate):
    """(the power in each of BANDS, its density times its width, and the mean power over 0..Nyquist) of a
    response `power(freq)` to white noise."""
    bands = [c * sum(power(c * 2 ** ((k + 0.5) / 8 - 0.5)) for k in range(8)) / 8 if c < rate / 2 else 0.0
             for c in BANDS]
    n = 256
    return bands, sum(power(rate / 2 * (k + 0.5) / n) for k in range(n)) / n


def _moy_noise(p, d, z=0):
    """(band powers, RMS a vol unit) of libmoy's noise at pitch p through dampen d, with noiz where z: the
    walk times a saw at the note (moy_audio.c's wave_sample), whose harmonic k carries 1 / (pi k)^2 of its
    power, so the walk's spectrum is shifted onto each of NOIZ_K harmonics either side."""
    key = ("moy", p, d, z)
    if key not in _SPECTRA:
        f0 = 440 * 2 ** ((p - 57) / 12)
        s = f0 / MOY_RATE * NOISE_SCALE
        a, b = 1 / (1 + s), s / (1 + s)
        shelf = _shelf(d, MOY_RATE) if d else None

        def walk(f):
            w = 2 * math.pi * f / MOY_RATE
            return b * b / (1 - 2 * a * math.cos(w) + a * a)

        def power(f):
            g = (sum(walk(f - k * f0) / (math.pi * k) ** 2 for k in range(-NOIZ_K, NOIZ_K + 1) if k) if z
                 else walk(f))
            return g * (_biquad(*shelf, f, MOY_RATE) if shelf else 1.0)
        bands, mean = _spectrum(power, MOY_RATE)
        lift = 1.5 * (1 + (1 - min(63, max(0, p - 24)) / 63) ** 2)
        _SPECTRA[key] = (bands, lift * math.sqrt(mean / 3) / 7)
    return _SPECTRA[key]


def _filtered(freq, q, kind):
    """(band powers, mean power) of the viewer's white noise through its BiquadFilter (WebAudio's cookbook
    formulas: a bandpass's Q as it is, a lowpass/highpass's in dB)."""
    key = ("viewer", round(freq, 1), q, kind)
    if key not in _SPECTRA:
        w0 = 2 * math.pi * min(freq, VIEWER_RATE / 2 - 1) / VIEWER_RATE
        cw = math.cos(w0)
        if kind == "lowpass":
            alpha = math.sin(w0) / (2 * 10 ** (q / 20))
            b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]
        elif kind == "highpass":
            alpha = math.sin(w0) / (2 * 10 ** (q / 20))
            b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]
        else:
            alpha = math.sin(w0) / (2 * q)
            b = [alpha, 0.0, -alpha]
        a0 = 1 + alpha
        bq = ([x / a0 for x in b], [1.0, -2 * cw / a0, (1 - alpha) / a0])
        _SPECTRA[key] = _spectrum(lambda f: _biquad(*bq, f, VIEWER_RATE), VIEWER_RATE)
    return _SPECTRA[key]


def _noise(freq, q, kind, fix=None):
    """(pitch, dampen, noiz, the noise's vol over a sine's of the same gain) for the viewer's noise through its
    filter at `freq`: the bank's noise, plain or with noiz (which narrows it about its pitch, as a band-pass
    does), whose power sits where the filter's does (the band-weighted mean of log frequency, `_place`, and
    its spread, by SPREAD), as loud against a sine as the viewer's, whose sine of gain g is g / sqrt(2) and
    whose noise is uniform, a third of a unit's power. `fix`, when given as (dampen, noiz), holds those fixed."""
    want, mean = _filtered(freq, q, kind)
    at, spread = _place(want)
    best = None
    zs = (fix[1],) if fix is not None else (0, 1)
    ds = (fix[0],) if fix is not None else (0, 1, 2)
    for z in zs:
        for d in ds:
            for p in range(96):
                m, w = _place(_moy_noise(p, d, z)[0])
                err = (m - at) ** 2 + SPREAD * (w - spread) ** 2
                if best is None or err < best[0] - 1e-9:
                    best = (err, p, d, z)
    _err, p, d, z = best
    sine = 1 / math.sqrt(2)
    tri = TRI_PEAK / math.sqrt(3) / 7
    return p, d, z, math.sqrt(mean / 3) / sine * tri / _moy_noise(p, d, z)[1]


def _place(bands):
    """(the power-weighted mean of the octave index over BANDS, and its standard deviation)."""
    total = sum(bands)
    m = sum(k * b for k, b in enumerate(bands)) / total
    return m, math.sqrt(sum((k - m) ** 2 * b for k, b in enumerate(bands)) / total)


def _voice(rec):
    """The Voice a voices() record makes, None for one the bank cannot hear (too quiet, too high), "stop" for
    a stop."""
    v, a, label = rec["voice"], rec["args"], rec["label"]
    o = a[-1] if a and isinstance(a[-1], dict) else {}
    t = rec["t"] + o.get("delay", 0)
    if v == "stop":
        return "stop"
    if v == "chime":
        return Voice(t, CLIP_S, "clip", 0, 0, 7, 0, 0, 0, label)
    damp, noiz = 0, 0
    if v == "tone":
        freq, dur = a[0], a[1]
        kind = o.get("type", "triangle")
        wave = WAVE[kind]
        gain = o.get("vol", 0.25)
        vol = _vol(gain, o.get("bus", "music"), wave)
        attack, fall = min(o.get("attack", 0.008), dur), _fall(gain)
        end = o.get("endFreq")
        if kind == "sine":
            damp = _damp(freq)
    elif v == "hum":
        freq, dur, wave = a[0], a[1], TRIANGLE
        vol, end = _vol(o.get("vol", 0.02), "sfx", wave), None
        attack, fall, damp = min(o.get("attack", 0.2), dur), 0, 2
    elif v == "chip":
        freq, dur = a[0], a[1]
        wave = SQUARE if o.get("duty", 0.25) >= 0.5 else PULSE
        vol = _vol(o.get("vol", 0.07), "sfx", wave)
        attack, fall = 0, (0 if o.get("hold") else 20 * CHIP_FALL / math.log(10))
        end = o.get("endFreq")
    else:                                                       # noise: its colour and loudness, `_noise`
        dur, wave = a[0], NOISE
        kind, q = o.get("filterType", "bandpass"), o.get("q", 1.2)
        tex = o.get("texture")
        fix = None
        if isinstance(tex, dict):
            if tex.get("kind") == "rumble":
                fix = (2, 1) if tex.get("distant") else (_damp(o.get("filterFreq", 300)), 0)
            elif tex.get("kind") == "crackle":
                fix = (1, 1 if kind == "highpass" else 0)
        elif kind == "lowpass" and o.get("filterFreq", 1200) < 500:
            fix = (2, 0)
        p0, damp, noiz, k = _noise(o.get("filterFreq", 1200), q, kind, fix=fix)
        p1 = _noise(o["endFreq"], q, kind, fix=(damp, noiz))[0] if o.get("endFreq") is not None else p0
        gain = o.get("vol", 0.22)
        vol = _vol(gain, "sfx", TRIANGLE) * k
        attack = min(o.get("attack", 0.01), dur)
        fall = 0 if (o.get("hold") or isinstance(tex, dict)) else _fall(gain)
    if wave != NOISE:
        p0 = pitch(freq)
        p1 = pitch(end) if end is not None else p0
        tex = None
    if vol < (NOISE_QUIET if wave == NOISE else QUIET) or min(p0, p1) < 0 or max(p0, p1) > 95.5:
        return None
    return Voice(t, dur, wave, p0, p1, min(7.0, max(1.0, vol)), attack, fall, damp, label,
                 wave == NOISE and bool(noiz), texture=tex if isinstance(tex, dict) else None)


def _layers(chans, sounding):
    """The channels of `sounding` whose voice is a layer: its cue (its label) sounds on another channel too,
    and it is no chime, burst or gem."""
    labels = [chans[c][-1].label for c in sounding]
    return {c for c in sounding if chans[c][-1].label and labels.count(chans[c][-1].label) > 1
            and chans[c][-1].rank < 50}


def _channels(voices, stops):
    """[[Voice]] per channel, each list in time order with no two sounding at once, and the voices lost."""
    chans, lost = [[] for _ in range(CHANNELS)], []
    events = sorted([(t, 0, None) for t in stops] + [(v.t, 1, v) for v in voices], key=lambda e: (e[0], e[1]))
    for t, kind, v in events:
        sounding = [c for c in range(CHANNELS) if chans[c] and chans[c][-1].end > t + 1e-6]
        if kind == 0:
            for c in sounding:
                chans[c][-1].dur = t - chans[c][-1].t
            continue
        free = [c for c in range(CHANNELS) if c not in sounding]
        if free:
            # a channel whose last voice wants this one's dampen, so a phrase's voices share theirs; of those,
            # the one whose last voice ended latest, so a phrase gathers what follows it
            c = max(free, key=lambda c: (bool(chans[c]) and (chans[c][-1].damp, chans[c][-1].noiz)
                                         == (v.damp, v.noiz),
                                         chans[c][-1].end if chans[c] else -1))
        else:
            # a layer of a cue that keeps another (`_layers`) where it outranks one or its own cue sounds
            # nowhere, the quietest of them (the oldest of equals); else the quietest voice sounding, where it
            # outranks it or that one has sounded STALE and ranks at most a step above it
            alone = v.label and v.label not in {chans[c][-1].label for c in sounding}
            layers = [c for c in _layers(chans, sounding) if alone or chans[c][-1].rank < v.rank]
            c = min(layers or sounding, key=lambda c: (chans[c][-1].rank, chans[c][-1].t))
            old = chans[c][-1]
            if not (layers or old.rank < v.rank or (old.rank <= v.rank + 1 and t - old.t >= STALE)):
                lost.append(v)
                continue
            old.dur = t - old.t
            if old.dur <= 0:
                chans[c].pop()
                lost.append(old)
        chans[c].append(v)
    return chans, lost


def _amp(v, tau, step):
    """Voice v's gain (0..1 of its peak) `tau` seconds after its start: the attack's ramp, then the fall; an
    attack under one `step` (s) is the note's first edge, which the bank's own slew softens."""
    attack = v.attack if v.attack >= step else 0.0
    if tau < 0 or tau > v.dur:
        return 0.0
    if tau < attack:
        return tau / attack
    if v.fall <= 0:
        return 1.0
    return 10 ** (-v.fall / 20 * (tau - attack) / max(1e-3, v.dur - attack))


def _lcg(seed):
    """Deterministic uniform generator [0, 1) for textured noise steps."""
    s = seed & 0xFFFFFFFF
    while True:
        s = (s * 1664525 + 1013904223) & 0xFFFFFFFF
        yield (s >> 8) / 16777216.0


def _textured_notes(v, n, speed):
    """Step-level synthesis for textured noise voices (`rumble`: smooth cutoff walk + gentle weight swells;
    `crackle`: irregular Poisson-spaced 1-step FADE_OUT broadband snaps, no slides)."""
    tex = v.texture
    rng = _lcg(int(tex.get("seed", 1)))
    kind = tex.get("kind")
    if kind == "rumble":
        span = float(tex.get("span", 7.0))
        p_lo = max(0.0, v.p0 - span)
        p_hi = min(95.0, v.p0 + span)
        v_base = max(1, min(7, int(round(tex.get("vBase", v.vol)))))
        swell = float(tex.get("swell", 0.18))
        boost_at = tex.get("boostAt")
        boost_i = int(round(n * boost_at)) if boost_at is not None else None
        fade_out = max(1, min(n, int(round(tex.get("release", 0.16) * speed))))
        fade_in = int(round(v.attack * speed)) >= 1
        out, p, vel = [], v.p0, 0.0
        for i in range(n):
            target = p_lo + (p_hi - p_lo) * next(rng)
            vel = 0.68 * vel + 0.32 * (target - p) * 0.42
            p = max(p_lo, min(p_hi, p + vel))
            pi = int(round(p))
            prob = swell * (1.5 if boost_i is not None and i >= boost_i else 1.0)
            vol = min(7, v_base + (1 if next(rng) < prob else 0))
            if i == 0 and fade_in:
                eff = FADE_IN
            elif i >= n - fade_out:
                u_left = (n - i) / fade_out
                pi = max(0, int(round(p - (1.0 - u_left) * 5)))
                vol = max(1, int(round(v_base * u_left)))
                eff = FADE_OUT if i == n - 1 else (SLIDE if i > 0 and pi != out[-1][0] else 0)
            elif i > 0 and pi != out[-1][0]:
                eff = SLIDE
            else:
                eff = 0
            out.append([pi, NOISE, vol, eff] if eff else [pi, NOISE, vol])
        return out
    # crackle: irregular Poisson-spaced dry high-band 1-step snaps (FADE_OUT, zero SLIDEs)
    p_lo = int(round(max(0.0, tex.get("pLo", min(80.0, v.p0)))))
    p_hi = int(round(min(95.0, tex.get("pHi", 95.0))))
    mean_gap = max(1.0, float(tex.get("gap", 0.055)) * speed)
    floor_prob = float(tex.get("floor", 0.0))
    v_lo = max(1, int(tex.get("vLo", 1)))
    v_hi = max(v_lo, min(7, int(tex.get("vHi", 2))))
    fade_tail = int(round(tex.get("fadeTail", 0.0) * speed))
    start_burst = bool(tex.get("burst", False))

    def exp_gap(mean, lo=1, hi=28):
        return max(lo, min(hi, int(round(-mean * math.log(max(1e-6, 1.0 - next(rng)))))))

    out, wait, burst_rem = [], exp_gap(max(1.5, mean_gap * 0.45), 1, 5), 0
    for i in range(n):
        if start_burst and i < 3:
            p = int(round(p_lo + (p_hi - p_lo) * (0.35 + 0.55 * next(rng))))
            out.append([p, NOISE, v_hi if i == 0 else v_lo, FADE_OUT])
            continue
        if fade_tail > 0 and i >= n - fade_tail:
            if next(rng) > (n - i) / fade_tail * 0.7:
                out.append([-1, 0, 0])
                continue
        if burst_rem > 0:
            p = int(round(p_lo + (p_hi - p_lo) * next(rng)))
            out.append([p, NOISE, v_lo, FADE_OUT])
            burst_rem -= 1
            continue
        if wait <= 0:
            p = int(round(p_lo + (p_hi - p_lo) * next(rng)))
            vol = v_lo if next(rng) < 0.65 else v_hi
            out.append([p, NOISE, vol, FADE_OUT])
            if next(rng) < 0.14:
                burst_rem = 1
            wait = exp_gap(mean_gap, 1, int(mean_gap * 3.8) + 4)
        else:
            wait -= 1
            if floor_prob > 0.0 and next(rng) < floor_prob:
                p = int(round(p_lo + (p_hi - p_lo) * 0.65 * next(rng)))
                out.append([p, NOISE, 1, FADE_OUT])
            else:
                out.append([-1, 0, 0])
    return out


def _notes(v, n, speed):
    """Voice v as n notes at `speed` a second: its pitches walked by slides, each note's volume its envelope's
    power over the note's step (the first note heard, and every one within HEARD of the voice's peak: the
    bank's quietest note is vol 1, so a quiet voice holds it while the viewer's would still be heard; a later
    one under half a volume step a keyed rest)."""
    if v.texture:
        return _textured_notes(v, n, speed)
    out = []
    for i in range(n):
        u = (i + 1) / n
        p = v.p0 + (v.p1 - v.p0) * u if n > 1 else v.p1
        p = int(round(min(95, max(0, p if i else v.p0 if n > 1 else v.p1))))
        gain = math.sqrt(sum(_amp(v, (i + (k + 0.5) / 8) / speed, 1 / speed) ** 2 for k in range(8)) / 8)
        vol = int(round(v.vol * gain))
        if i == 0 or gain >= HEARD:                # a quiet voice is heard until its fall is past HEARD
            vol = max(1, vol)
        eff = 0
        if i and out and p != out[-1][0]:
            eff = SLIDE
        elif i == 0 and v.attack >= 0.1 and n > 1:
            eff = FADE_IN
        elif i == n - 1 and (v.fall > 0 or v.wave == NOISE):
            eff = FADE_OUT
        out.append([p, v.wave, vol, eff] if eff else [p, v.wave, vol])
    return out


def _phrase(run, rate, until=None):
    """(speed, notes, filters) of a channel's voices `run`: `rate` steps a second where its STEPS_MAX notes
    span them, else the most that do, each voice from the step its start falls in, none past `until` (s:
    the channel's next phrase); its filter byte: the dampen its voices want, weighted by loudness and length,
    and noiz where most of its noise (by the same weight) wants it."""
    t0 = run[0].t
    span = max(v.end for v in run) - t0
    cap = float(SPEED_MAX) if (len(run) == 1 and run[0].texture and run[0].texture.get("kind") == "crackle") else rate
    speed = min(cap, STEPS_MAX / max(span, 1e-3))
    speed = math.floor(speed * 4) / 4                   # quarter steps a second: an equal phrase is equal
    steps = [None] * STEPS_MAX
    last = 0
    for v in run:
        s = min(STEPS_MAX - 1, int(round((v.t - t0) * speed)))
        n = max(2 if abs(v.p1 - v.p0) >= 1 else 1, int(round(v.dur * speed)))
        n = min(n, STEPS_MAX - s)
        steps[s:s + n] = _notes(v, n, speed)
        last = max(last, s + n)
    if until is not None:
        last = max(1, min(last, int((until - t0) * speed)))
    weight = sum(v.vol * v.dur for v in run)
    damp = int(round(sum(v.damp * v.vol * v.dur for v in run) / weight)) if weight > 0 else 0
    noise = [v for v in run if v.wave == NOISE]
    noiz = sum(v.vol * v.dur for v in noise if v.noiz) * 2 > sum(v.vol * v.dur for v in noise)
    return speed, [st if st is not None else [-1, 0, 0] for st in steps[:last]], damp * DAMPEN + NOIZ * noiz


def _pack(phrases):
    """The sounds that hold `phrases` ((speed, filters, notes) each, a clip ("clip",)), and where each is in
    them, {phrase: (sound, offset, length)}: phrases of one speed and filters share a sound of STEPS_MAX
    notes, back to back, the longest placed first, each in the first sound with room, so a phrase is
    played from its offset for its length (SPEC.md 8.2's sfx)."""
    sounds, fill, place = [], [], {}
    for key in sorted(phrases, key=lambda k: (k[0] == "clip", -len(k[2]) if k[0] != "clip" else 0, k)):
        if key[0] == "clip":
            place[key] = (len(sounds), 0, 0)
            sounds.append({"clip": CHIME})
            fill.append(None)
            continue
        speed, filters, notes = key
        for i, s in enumerate(sounds):
            if fill[i] == (speed, filters) and len(s["steps"]) + len(notes) <= STEPS_MAX:
                break
        else:
            i = len(sounds)
            sounds.append({"speed": speed, "loop": False, "steps": []})
            if filters:
                sounds[i]["filters"] = filters
            fill.append((speed, filters))
        place[key] = (i, len(sounds[i]["steps"]), len(notes))
        sounds[i]["steps"].extend(list(n) for n in notes)
    return sounds, place


def _phrases(chan, speed):
    """[(start s, [Voice])] of one channel's voices: each phrase a voice and those after it that end within
    STEPS_MAX steps at `speed` of its start, each starting within GAP steps of the end of the one before (a
    longer voice, a textured noise, and the chime, alone)."""
    out, i = [], 0
    while i < len(chan):
        j = i + 1
        while (j < len(chan) and (chan[j].end - chan[i].t) * speed <= STEPS_MAX
               and (chan[j].t - chan[j - 1].end) * speed <= GAP
               and "clip" not in (chan[i].wave, chan[j].wave)             # a clip is a sound of its own
               and not chan[i].texture and not chan[j].texture):          # a textured noise holds its own step rate
            j += 1
        out.append((chan[i].t, chan[i:j]))
        i = j
    return out


def chime_pcm(header_path):
    """The boot chime's first CLIP_S seconds as a clip: signed 16-bit little-endian mono at CLIP_RATE, decoded
    from the kernel's IMA-ADPCM (native/moy_kernel/moy_chime_data.h) as native/moy_kernel/moy_chime.c decodes
    it, each pair of samples averaged, the last 50 ms faded."""
    import re
    with open(header_path, encoding="utf-8") as f:
        src = f.read()
    rate = int(re.search(r"#define MOY_CHIME_RATE (\d+)", src).group(1))
    frames = int(re.search(r"#define MOY_CHIME_FRAMES (\d+)u", src).group(1))
    body = src[src.index("moy_chime_adpcm["):]
    data = bytes(int(h, 16) for h in re.findall(r"0x([0-9a-fA-F]{2})", body[body.index("{"):body.index("}")]))
    steps = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80,
             88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598,
             658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
             3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289,
             16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
    index = [-1, -1, -1, -1, 2, 4, 6, 8]
    pred, idx, pcm = 0, 0, []
    for i in range(frames):
        nib = (data[i >> 1] >> (4 * (i & 1))) & 15
        step = steps[idx]
        diff = step >> 3
        if nib & 1:
            diff += step >> 2
        if nib & 2:
            diff += step >> 1
        if nib & 4:
            diff += step
        pred = max(-32768, min(32767, pred - diff if nib & 8 else pred + diff))
        idx = max(0, min(88, idx + index[nib & 7]))
        pcm.append(pred)
    k = rate // CLIP_RATE
    out = [sum(pcm[i:i + k]) // k for i in range(0, len(pcm) - k + 1, k)][:int(CLIP_S * CLIP_RATE)]
    fade = int(0.05 * CLIP_RATE)
    for i in range(fade):
        out[-1 - i] = out[-1 - i] * i // fade
    return struct.pack("<%dh" % len(out), *out)


def build(records):
    """The bank for the voices() records: {bank: sounds.json's dict, cues: [(ms, sound, channel, offset,
    length)] in time order (sound -1: a stop), rate: the phrase rate (steps a second) the bank holds, lost: [(t, label)] the
    voices no channel kept, silent: the cues none of whose voices play, dropped: [(t, label)] the voices the
    bank cannot hear, voices: how many play}."""
    voices, stops, dropped = [], [], []
    for rec in records:
        v = _voice(rec)
        if v == "stop":
            stops.append(rec["t"])
        elif v is None:
            dropped.append((rec["t"], rec["label"]))
        else:
            voices.append(v)
    chans, lost = _channels(voices, stops)
    rate = float(SPEED_MAX)
    while True:
        phrases, cues = {}, []
        for c, chan in enumerate(chans):
            runs = _phrases([v for v in chan if v.dur > 0], rate)
            for i, (t, run) in enumerate(runs):
                if run[0].wave == "clip":
                    key = ("clip",)
                else:
                    speed, notes, filters = _phrase(run, rate, runs[i + 1][0] if i + 1 < len(runs) else None)
                    key = (speed, filters, tuple(map(tuple, notes)))
                phrases[key] = None
                cues.append((int(round(t * 1000)), key, c))
        sounds, place = _pack(phrases)
        if len(sounds) <= SFX_MAX:
            break
        rate *= RATE_STEP
    cues = [(ms, place[key][0], c) + place[key][1:] for ms, key, c in cues]
    cues += [(int(round(t * 1000)), -1, -1, 0, 0) for t in stops]
    cues.sort(key=lambda c: (c[0], c[1] >= 0))
    playing = {(v.t, v.label) for c in chans for v in c if v.dur > 0}
    return {"bank": {"sfx": sounds, "music": []}, "cues": cues, "rate": rate,
            "lost": [(v.t, v.label) for v in lost], "dropped": dropped,
            "silent": sorted({(v.t, v.label) for v in lost} - playing),
            "voices": sum(len(c) for c in chans)}
