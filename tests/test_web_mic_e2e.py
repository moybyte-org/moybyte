"""Recording a sound in a real browser (SPEC.md 8.4): Editor Junior's Record
tile in the browser console takes the page's microphone (page_core.html,
THE MICROPHONE; firmware/web_runner/page_link.py, MicLink) through the
recorder the boards use (runtime/editors/clip_record.py), and keeps a clip
in the cart. Chrome's fake media stream stands in for the microphone: a
tone file it plays as the input, its permission prompt answered yes. A
browser with no microphone, and one whose prompt says no, show the tile
disabled.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_mic_e2e.py
"""

import json
import math
import os
import struct
import sys
import wave

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import web_e2e  # noqa: E402

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

QUERY = "?dev=1&edit=moybyte.moys_jump.moy"
CLIP_BYTES = 2 * 2 * 11025          # a whole take: 2 s of 16-bit samples at 11,025 Hz


def _tone(path, seconds=4, hz=440, rate=44100):
    """A tone as the fake microphone's input (Chrome loops it)."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * hz * i / rate)))
                               for i in range(seconds * rate)))


def _chrome(*extra):
    return {"MOY_CHROME_ARGS": json.dumps(["--autoplay-policy=no-user-gesture-required",
                                           "--use-fake-ui-for-media-stream",
                                           "--use-fake-device-for-media-stream"] + list(extra))}


def _target(kind):
    return ("window.__moyState().then(function (s) { var j = s.junior; "
            "return !!(j && j.targets.some(function (t) { return t[0] === %s; })); })"
            % json.dumps(kind))


def _tap(kind):
    """Steps that wait for Junior's first target of `kind` (`_junior_state`'s
    names) to be there, then press its centre, wait until the console has
    taken the press (web_e2e's `taken`), release, and wait until it has
    taken the release: Junior takes a tap from a press and a release in
    frames of their own, and the next tap reads the targets this one left."""
    return [{"waitFor": _target(kind)}, {"js": web_e2e.TAKEN_JS + "; " + (
        "window.__moyState().then(function (s) { var j = s.junior; "
        "if (!j) return {tap: %(k)s, missing: 'junior'}; "
        "var t = j.targets.filter(function (t) { return t[0] === %(k)s; })[0]; "
        "if (!t) return {tap: %(k)s, missing: j.targets.map(function (t) { return t[0]; })}; "
        "var x = t[1] + (t[3] >> 1), y = t[2] + (t[4] >> 1); "
        "send({type: 'down', x: x, y: y, mods: 0}); return taken().then(function () { "
        "send({type: 'up'}); return taken(); }).then(function () { return {tap: %(k)s}; }); })"
        % {"k": json.dumps(kind)})}]


# Level 1 holds no sound tile: one added to Moy's first rule, then tapped
_SOUND_TILE = _tap("page:moy") + _tap("add") + _tap("pick:sfx") + _tap("tile:sfx")
_STATE = {"js": ("window.__moyState().then(function (s) { var j = s.junior || {}; "
                 "return {mic: s.mic, rec: j.rec, err: j.rec_error, recording: j.recording, "
                 "clips: j.clips, kinds: (j.targets || []).map(function (t) { return t[0]; })}; })")}
_JUNIOR = {"waitFor": "window.__moyState().then(s => s.junior && s.mic && s.mic.can !== undefined)"}


def _taps(js):
    for v in js:
        if isinstance(v, dict) and "tap" in v:
            assert "missing" not in v, "no %s target to tap: %r" % (v["tap"], v["missing"])


def _run(tmp_path, name, steps, env, init=None):
    web_e2e.require("store", "mic")
    server, base = web_e2e.serve(web_e2e.DIST, web_e2e.free_port())
    try:
        out, js = web_e2e.run(tmp_path, name, QUERY, steps, base, tmp_path / ("chrome_" + name),
                              env=env, init=init, boot_ms=20000)
    finally:
        server.terminate()
        server.wait(timeout=10)
    _taps(js)
    return out, [v for v in js if not (isinstance(v, dict) and "tap" in v)]


def test_juniors_record_tile_keeps_a_clip_from_the_browsers_microphone(tmp_path):
    wav = tmp_path / "tone.wav"
    _tone(wav)
    out, js = _run(tmp_path, "mic", [
        _JUNIOR,
        {"note": "a play-sound tile added to Moy's first rule opens the Sounds picker"},
        *_SOUND_TILE, {"waitFor": _target("rec")}, _STATE,
        *_tap("rec"), *_tap("rgo"),
        {"waitFor": "window.__moyState().then(s => s.junior.rec[1] && !s.junior.rec[0])"},
        _STATE, *_tap("rkeep"),
        {"waitFor": "window.__moyState().then(s => !s.junior.recording)"}, _STATE,
    ], _chrome("--use-file-for-fake-audio-capture=%s" % wav))
    assert len(js) == 3, "the scenario did not run to its end:\n%s" % out[-4000:]
    picker, taken, kept = js
    assert picker["mic"]["can"] and picker["mic"]["present"], picker
    assert picker["mic"]["rate"] == 11025, picker
    assert "rec" in picker["kinds"], "the Record tile is disabled: %r" % picker
    assert taken["rec"][:3] == [False, True, 100], taken
    assert taken["mic"]["holder"] == 0 and not taken["mic"]["streaming"], \
        "the take let the microphone go at 2 s: %r" % taken
    assert not kept["recording"] and len(kept["clips"]) == 1, kept
    name, size = kept["clips"][0]
    assert name.endswith(".pcm"), kept
    # a steady tone loses only what came before the fake device's first
    # loud sample (about 55 ms in Chrome's)
    assert CLIP_BYTES * 0.85 <= size <= CLIP_BYTES, kept


def test_a_refusal_at_the_browsers_prompt_takes_the_microphone_away(tmp_path):
    refuse = ("navigator.mediaDevices.getUserMedia = function () { return Promise.reject("
              "new DOMException('refused', 'NotAllowedError')); };")
    out, js = _run(tmp_path, "refused", [
        _JUNIOR, *_SOUND_TILE, {"waitFor": _target("rec")}, _STATE, *_tap("rec"), *_tap("rgo"),
        # the refusal landed: the device gone, the take's error said
        {"waitFor": "window.__moyState().then(s => !s.mic.can && !s.mic.present "
                    "&& s.junior.rec_error)"},
        _STATE,
    ], _chrome(), init=refuse)
    assert len(js) == 2, "the scenario did not run to its end:\n%s" % out[-4000:]
    before, after = js
    assert before["mic"]["can"] and "rec" in before["kinds"], before
    assert not after["mic"]["present"] and after["mic"]["holder"] == 0, after
    assert after["err"] == "No microphone" and not after["rec"][0], after


def test_a_browser_with_no_microphone_shows_the_record_tile_disabled(tmp_path):
    none = ("navigator.mediaDevices.enumerateDevices = function () { "
            "return Promise.resolve([]); };")
    out, js = _run(tmp_path, "nomic", [
        _JUNIOR, {"wait": 1500}, *_SOUND_TILE, _STATE,
    ], _chrome(), init=none)
    assert len(js) == 1, "the scenario did not run to its end:\n%s" % out[-4000:]
    st = js[0]
    assert st["mic"]["can"] is False and not st["mic"]["present"], st
    assert "rec" not in st["kinds"] and "ready" in st["kinds"], st
