"""Moybyte Island's sound as a cart's bank (tools/island_sound.py): the
viewer's voices (MOY_SCENE.voices()) mapped onto four channels and at most 64
sounds of at most 64 notes.

  * the whole film's mix fits the bank, every sound within libmoy's limits,
    and loads as the console's bank does;
  * every cue fires at its voice's time: each phrase starts with a voice, at
    that voice's ms, on a channel no other phrase holds then;
  * phrases share the bank's sounds, each played from its offset for its
    length (SPEC.md 8.2's sfx), so a click lasts the viewer's length;
  * the chime is one clip, and it and the burst's gems always win a channel;
  * no cue goes unheard for another cue's layers: a cue keeps its loudest
    layer, and the film has no cue none of whose voices play;
  * a glide is slides along its pitches, a decay ends in a fade;
  * the boot chime's clip is the kernel's chime, at the clip rate, 2 s.
"""

import json
import os

import pytest

from test_island_convert import _node
from tools import island_convert, island_sound

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tone(t, freq, dur, label="", **o):
    return {"t": t, "label": label, "voice": "tone", "args": [freq, dur, o]}


def _noise(t, dur, label="", **o):
    return {"t": t, "label": label, "voice": "noise", "args": [dur, o]}


@pytest.fixture(scope="module")
def film():
    """The film's voices, from the viewer in node."""
    _node()
    return json.loads(island_convert._node("process.stdout.write(JSON.stringify(window.MOY_SCENE.voices()));"))


def test_the_film_s_mix_fits_the_bank(film):
    from runtime.run.audio import AudioBank
    got = island_sound.build(film)
    sfx = got["bank"]["sfx"]
    assert 0 < len(sfx) <= island_sound.SFX_MAX
    assert all(len(s.get("steps", [])) <= island_sound.STEPS_MAX for s in sfx)
    assert all(0 <= n[0] <= 95 or n[0] == -1 for s in sfx for n in s.get("steps", []))
    assert sum(1 for s in sfx if "clip" in s) == 1
    bank = AudioBank.from_dict(got["bank"])
    assert len(bank.sfx) == len(sfx)
    assert got["voices"] > 0.9 * len(film) and not got["silent"]


def test_every_phrase_starts_on_its_voice_s_time_and_holds_its_channel_alone(film):
    got = island_sound.build(film)
    starts = {int(round((r["t"] + (r["args"][-1].get("delay", 0) if r["args"] and isinstance(r["args"][-1], dict)
                                   else 0)) * 1000)) for r in film}
    sfx = got["bank"]["sfx"]
    busy = {}
    for ms, n, ch, offset, length in got["cues"]:
        assert ms in starts or n < 0
        if n < 0:
            busy.clear()
            continue
        s = sfx[n]
        assert "clip" in s or (length > 0 and offset + length <= len(s["steps"]))
        end = ms + (2000 if "clip" in s else 1000 * length / s["speed"])
        assert busy.get(ch, 0) <= ms + 1, (ms, ch)
        busy[ch] = end
    assert [c[0] for c in got["cues"]] == sorted(c[0] for c in got["cues"])


def test_the_chime_and_the_gems_win_a_channel_over_the_film_s_quieter_voices():
    rec = [_tone(0.0, 220 + 20 * i, 3.0, vol=0.2) for i in range(4)]
    rec += [{"t": 1.0, "label": "BOOT CHIME", "voice": "chime", "args": [1.5]},
            _tone(1.1, 440, 0.1, "gem pop", vol=0.05, bus="sfx")]
    got = island_sound.build(rec)
    assert all(label == "" for _t, label in got["silent"])
    assert any("clip" in got["bank"]["sfx"][n] for _ms, n, _c, _o, _l in got["cues"] if n >= 0)
    played = {lbl for _t, lbl in got["lost"]}
    assert "BOOT CHIME" not in played and "gem pop" not in played


def test_no_cue_goes_unheard_for_another_cue_s_layers():
    """Shot 05's bolt rattle: a held kettle, a clack of three layers, a climb's note and the quiet rattle
    start together on four channels; the clack gives its quieter layers, the rattle and the climb play."""
    rec = [_tone(0.0, 680, 1.0, "kettle", type="sine", vol=0.14, bus="sfx"),
           _tone(0.5, 940, 0.05, "clack", type="square", endFreq=360, vol=0.17, bus="sfx"),
           _noise(0.5, 0.03, "clack", vol=0.16, filterFreq=2760),
           {"t": 0.5, "label": "clack", "voice": "chip", "args": [1800, 0.06, {"endFreq": 300, "vol": 0.05,
                                                                              "duty": 0.5}]},
           _tone(0.5, 261.6, 0.07, "climb", type="square", vol=0.18),
           _noise(0.5, 0.02, "rattle", vol=0.06, filterFreq=5200, q=4)]
    got = island_sound.build(rec)
    assert got["silent"] == []
    lost = [lbl for _t, lbl in got["lost"]]
    assert lost.count("clack") == 2 and "rattle" not in lost and "climb" not in lost and "kettle" not in lost


def test_a_glide_slides_and_a_decay_fades():
    got = island_sound.build([_tone(0.0, 220, 0.5, endFreq=880, vol=0.25)])
    steps = got["bank"]["sfx"][0]["steps"]
    assert steps[0][0] == 45 and steps[-1][0] == 69                   # A3 up to A5
    assert [s[0] for s in steps] == sorted(s[0] for s in steps)
    assert all(s[3:] == [island_sound.SLIDE] for a, s in zip(steps, steps[1:]) if s[0] != a[0])
    assert [s[2] for s in steps] == sorted((s[2] for s in steps), reverse=True)
    held = island_sound.build([_tone(0.0, 440, 0.4, vol=0.25)])["bank"]["sfx"][0]["steps"]
    assert held[-1][3:] == [island_sound.FADE_OUT]


def test_a_stop_ends_every_voice_and_is_a_cue():
    rec = [_tone(0.0, 440, 2.0), {"t": 0.5, "label": "HARD CUT", "voice": "stop", "args": []},
           _noise(0.6, 0.2, vol=0.2)]
    got = island_sound.build(rec)
    assert (500, -1, -1, 0, 0) in got["cues"]
    _ms, n, _c, offset, length = got["cues"][0]
    first = got["bank"]["sfx"][n]
    tone = [s for s in first["steps"][offset:offset + length] if s[1] == island_sound.TRIANGLE]
    assert len(tone) / first["speed"] <= 0.5 + 1 / first["speed"]


def test_short_voices_share_a_sound_and_each_plays_its_own_length():
    """Clicks a beat apart: each its own phrase, packed back to back in one sound of the bank and played
    from its offset for its length, so each lasts what the viewer's does (to a step) and none plays its
    neighbour's notes."""
    rec = [_noise(0.5 * i, 0.02 + 0.01 * (i % 3), "click", vol=0.2, filterFreq=3000) for i in range(6)]
    got = island_sound.build(rec)
    cues = [c for c in got["cues"] if c[1] >= 0]
    assert len(cues) == 6 and len({c[1] for c in cues}) == 1
    sound = got["bank"]["sfx"][cues[0][1]]
    spans = sorted({(c[3], c[3] + c[4]) for c in cues})                  # equal clicks are one phrase
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))            # no two overlap
    for ms, _n, _ch, offset, length in cues:
        dur = 0.02 + 0.01 * (ms // 500 % 3)
        assert abs(length / sound["speed"] - dur) <= 1 / sound["speed"], (ms, length)


def test_the_chime_clip_is_the_kernel_s_chime_at_the_clip_rate():
    pcm = island_sound.chime_pcm(os.path.join(ROOT, "native", "moy_kernel", "moy_chime_data.h"))
    assert len(pcm) == 2 * int(island_sound.CLIP_S * island_sound.CLIP_RATE)
    assert max(abs(int.from_bytes(pcm[i:i + 2], "little", signed=True)) for i in range(0, 8000, 2)) > 1000


def test_textured_and_held_noise_stay_audible_without_crackle_slides():
    """A held rumble sustains across its full length; a crackle produces irregular FADE_OUT grains with no
    pitch slides; a downward endFreq noise glide never inverts its pitch across dampen bands."""
    rec = [
        _noise(0.0, 2.0, "rumble", vol=0.14, filterFreq=360, filterType="lowpass", q=0.7, hold=True,
               texture={"kind": "rumble", "seed": 101, "span": 6, "vBase": 1, "swell": 0.2, "release": 0.15}),
        _noise(0.0, 0.55, "crackle", vol=0.14, filterFreq=2800, filterType="highpass", q=0.7,
               texture={"kind": "crackle", "seed": 211, "pLo": 80, "pHi": 95, "gap": 0.05, "vLo": 1, "vHi": 2}),
        _noise(2.2, 0.5, "down", vol=0.18, filterFreq=1350, endFreq=1050),
    ]
    got = island_sound.build(rec)
    by_ms = {ms: got["bank"]["sfx"][n] for ms, n, _c, _o, _l in got["cues"] if n >= 0}
    rumble = next(s for s in got["bank"]["sfx"] if s["speed"] < 40)
    assert len(rumble["steps"]) >= 60 and all(st[2] >= 1 for st in rumble["steps"])
    crackle = next(s for s in got["bank"]["sfx"] if s["speed"] > 100)
    sounded = [st for st in crackle["steps"] if st[0] >= 0]
    rests = [st for st in crackle["steps"] if st[0] < 0]
    assert sounded and rests
    assert all(st[3:] == [island_sound.FADE_OUT] for st in sounded)
    down = by_ms[2200]["steps"]
    assert down[0][0] >= down[-1][0]
