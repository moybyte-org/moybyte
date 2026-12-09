#!/usr/bin/env python3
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
    the square at half duty); a glide is a run of slides along its pitches, a
    decay a falling volume ending in a fade, an attack a fade in; the boot
    chime is one clip (its first CLIP_S seconds at the clip rate);
  * the voices take the four channels in film order (`_channels`): a voice
    with no channel free takes the one of the quietest voice sounding (the
    oldest of equals) if it outranks it (the chime, the burst and the gems
    always do; a noise ranks under a tone as loud) or that voice has sounded
    STALE seconds and ranks at most a step above it, cutting it there, or is
    lost; a stop (the film's hard cuts) ends every voice;
  * each channel's voices are cut into phrases (`_phrases`), each one sound
    of the bank: the voices starting within WINDOW seconds of its first, at
    the most steps a second that fit its span in STEPS_MAX notes (at most
    SPEED_MAX); equal phrases are one sound. A bank that would hold more than
    SFX_MAX takes longer windows;
  * the cart's cue table is each phrase's start (ms of film), its sound and
    its channel, and each stop's time.
"""

import math
import struct

SFX_MAX = 64                    # sounds in a bank (libmoy's MOY_A_SFX_MAX)
STEPS_MAX = 64                  # notes in a sound (MOY_A_STEPS_MAX)
CHANNELS = 4
SPEED_MAX = 60                  # a phrase's most steps a second
WINDOW = 3.2                    # a phrase's first span tried, in seconds
CLIP_RATE = 11025               # a clip's samples a second (SPEC.md 8.4)
CLIP_S = 2.0                    # ...and its most seconds
CHIME = "chime.pcm"
BUS = {"music": 0.52, "sfx": 0.90}
LOUD = 0.27                     # a voice this loud (gain times its bus) is a note's vol 7
QUIET = 0.2                     # ...one under this vol is not heard; one over it is at least vol 1
STALE = 0.1                     # a voice that has sounded this long (s) gives its channel to a newer one of its rank
WAVE = {"triangle": 1, "sine": 1, "square": 0, "sawtooth": 2}
SOFT = {1: 0.6}                 # the triangle family is twice the square's loudness on the console
SQUARE, TRIANGLE, SAW, NOISE, PULSE = 0, 1, 2, 3, 4
FADE_IN, FADE_OUT, SLIDE = 4, 5, 1


def pitch(freq):
    """The bank's pitch (57 is A4, 440 Hz) nearest `freq`, as a float."""
    return 57 + 12 * math.log2(max(freq, 1.0) / 440.0)


class Voice:
    """One sound of the mix as the bank plays it: start and length (s), wave, pitch from p0 to p1, vol (0..7),
    its envelope ("decay", "hold" or "swell"), its rank among the voices it meets, its cue's label."""

    def __init__(self, t, dur, wave, p0, p1, vol, env, label):
        self.t, self.dur, self.wave, self.p0, self.p1, self.vol, self.env = t, dur, wave, p0, p1, vol, env
        self.label = label
        self.rank = vol - (wave == NOISE) + (100 if wave == "clip" else 50 if ("BURST" in label or "gem" in label) else 0)

    @property
    def end(self):
        return self.t + self.dur


def _vol(gain, bus, wave):
    return 7 * gain * BUS[bus] * SOFT.get(wave, 1.0) / LOUD


def _voice(rec):
    """The Voice a voices() record makes, None for one the bank cannot hear (too quiet, too high), "stop" for
    a stop."""
    v, a, label = rec["voice"], rec["args"], rec["label"]
    o = a[-1] if a and isinstance(a[-1], dict) else {}
    t = rec["t"] + o.get("delay", 0)
    if v == "stop":
        return "stop"
    if v == "chime":
        return Voice(t, CLIP_S, "clip", 0, 0, 7, "hold", label)
    if v == "tone":
        freq, dur = a[0], a[1]
        wave = WAVE[o.get("type", "triangle")]
        vol = _vol(o.get("vol", 0.25), o.get("bus", "music"), wave)
        env = "swell" if o.get("attack", 0.008) >= 0.1 else "decay"
        end = o.get("endFreq")
    elif v == "hum":
        freq, dur, wave = a[0], a[1], TRIANGLE
        vol, env, end = _vol(o.get("vol", 0.02), "sfx", wave), "swell", None
    elif v == "chip":
        freq, dur = a[0], a[1]
        wave = SQUARE if o.get("duty", 0.25) >= 0.5 else PULSE
        vol = _vol(o.get("vol", 0.07), "sfx", wave)
        env, end = ("hold" if o.get("hold") else "decay"), o.get("endFreq")
    else:                                                       # noise, pitched at its filter
        dur, wave = a[0], NOISE
        freq = o.get("filterFreq", 1200) * (0.5 if o.get("filterType") == "lowpass" else 1.0)
        vol = _vol(o.get("vol", 0.22), "sfx", wave)
        env = "swell" if o.get("attack", 0.01) >= 0.1 else "decay"
        end = o.get("endFreq")
        if end is not None and o.get("filterType") == "lowpass":
            end *= 0.5
    p0 = pitch(freq)
    p1 = pitch(end) if end is not None else p0
    if wave == NOISE:                                           # a noise's pitch is its colour: kept in range
        p0, p1 = min(95.0, max(0.0, p0)), min(95.0, max(0.0, p1))
    if vol < QUIET or min(p0, p1) < 0 or max(p0, p1) > 95.5:
        return None
    return Voice(t, dur, wave, p0, p1, min(7.0, max(1.0, vol)), env, label)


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
            # the channel whose last voice ended latest, so a phrase gathers what follows it
            c = max(free, key=lambda c: chans[c][-1].end if chans[c] else -1)
        else:
            c = min(sounding, key=lambda c: (chans[c][-1].rank, chans[c][-1].t))
            old = chans[c][-1]
            if not (old.rank < v.rank or (old.rank <= v.rank + 1 and t - old.t >= STALE)):
                lost.append(v)
                continue
            old = chans[c][-1]
            old.dur = t - old.t
            if old.dur <= 0:
                chans[c].pop()
                lost.append(old)
        chans[c].append(v)
    return chans, lost


def _notes(v, n, speed):
    """Voice v as n notes at `speed` a second: its pitches walked by slides, its envelope as volumes."""
    out = []
    for i in range(n):
        u = (i + 1) / n
        p = v.p0 + (v.p1 - v.p0) * u if n > 1 else v.p1
        p = int(round(min(95, max(0, p if i else v.p0 if n > 1 else v.p1))))
        if v.env == "decay":
            vol = v.vol * (1 - i / n)
        elif v.env == "swell":
            vol = v.vol * min(1.0, (i + 1) / max(1, min(n - 1, round(0.3 * speed))))
        else:
            vol = v.vol
        vol = max(1, int(round(vol)))
        eff = 0
        if i and out and p != out[-1][0]:
            eff = SLIDE
        elif i == 0 and v.env == "swell" and n > 1:
            eff = FADE_IN
        elif i == n - 1 and v.env == "decay":
            eff = FADE_OUT
        out.append([p, v.wave, vol, eff] if eff else [p, v.wave, vol])
    return out


def _phrase(run, until=None):
    """(speed, notes) of a channel's voices `run`: the most steps a second (to SPEED_MAX) whose STEPS_MAX
    notes span them, each voice from the step its start falls in, none past `until` (s: the channel's next
    phrase)."""
    t0 = run[0].t
    span = max(v.end for v in run) - t0
    speed = min(float(SPEED_MAX), STEPS_MAX / max(span, 1e-3))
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
    return speed, [st if st is not None else [-1, 0, 0] for st in steps[:last]]


def _phrases(chan, window):
    """[(start s, [Voice])] of one channel's voices: each phrase the voices that start and end within
    `window` of its first (a longer voice, and the chime, alone)."""
    out, i = [], 0
    while i < len(chan):
        j = i + 1
        while (j < len(chan) and chan[j].end - chan[i].t <= window
               and "clip" not in (chan[i].wave, chan[j].wave)):            # a clip is a sound of its own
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
    """The bank for the voices() records: {bank: sounds.json's dict, cues: [(ms, sound, channel)] in time
    order (sound -1: a stop), lost: [(t, label)] the voices no channel kept, silent: the cues none of whose
    voices play, dropped: [(t, label)] the voices the bank cannot hear, voices: how many play}."""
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
    window = WINDOW
    while True:
        sounds, ids, cues = [], {}, []
        for c, chan in enumerate(chans):
            runs = _phrases([v for v in chan if v.dur > 0], window)
            for i, (t, run) in enumerate(runs):
                if run[0].wave == "clip":
                    key = ("clip",)
                    sound = {"clip": CHIME}
                else:
                    speed, notes = _phrase(run, runs[i + 1][0] if i + 1 < len(runs) else None)
                    key = (speed, tuple(map(tuple, notes)))
                    sound = {"speed": speed, "loop": False, "steps": notes}
                if key not in ids:
                    ids[key] = len(sounds)
                    sounds.append(sound)
                cues.append((int(round(t * 1000)), ids[key], c))
        if len(sounds) <= SFX_MAX:
            break
        window *= 1.25
    cues += [(int(round(t * 1000)), -1, -1) for t in stops]
    cues.sort(key=lambda c: (c[0], c[1] >= 0))
    playing = {(v.t, v.label) for c in chans for v in c if v.dur > 0}
    return {"bank": {"sfx": sounds, "music": []}, "cues": cues, "window": window,
            "lost": [(v.t, v.label) for v in lost], "dropped": dropped,
            "silent": sorted({(v.t, v.label) for v in lost} - playing),
            "voices": sum(len(c) for c in chans)}
