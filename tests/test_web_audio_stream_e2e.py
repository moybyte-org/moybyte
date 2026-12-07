"""A live station plays in real headless Chrome for a minute with no
underrun and no starved decode but the machine's (_underruns), no gap and
no repeat, on both of the page's sinks (page_core.html, THE SINK): the
AudioWorklet a secure page has, and the page's own AudioBufferSource
schedule a board serves over plain HTTP (the page served from a name that
is not localhost stands in for one). And starved on purpose, it plays
silence and says so.

The station is `web_station.LiveStation`: the 1 kHz fixture (44.1 kHz stereo
128 kbps, SomaFM's shape) looped with no Content-Length at its own byte rate
after a 64 KB connect burst. The page is the P4's 1024x600 desk, which is
what the owner heard stutter: before the sink took the samples off the
frame slot, the page dropped every frame a newer one superseded before its
next paint, samples and all, and the pull, steered by a depth that did not
count them, drained the decoder faster than real time until a live stream's
lead ran out.

And metered (?meter=1), the station's frames and the loop around them
allocate no more than a stated bound of the VM's heap.

What is read: the sink's counters (`__moyState().sink`), the pull's
(`state.pcm`: samples sent, the sink's played), the decoder's (`media`:
`decoded`, `pulled`, `starved`), and the page's output itself, tapped after
the sink's gain node: its level, its tone and its runs of silence. A failure
prints every snapshot, so the interval that held it shows, and names the
stall: the sink's longest wait between chunks (`lull`) beside the worker
loop's longest frame, step, collect, sweep, send and count
(`__moyState().loop`), each with the play time it ended at.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_audio_stream_e2e.py
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import web_e2e  # noqa: E402
import web_station  # noqa: E402

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

PLAY_S = 60
# The page served from a name that is not localhost has no secure context, so
# no AudioWorklet: the page's own sink, as on a board-served page.
INSECURE = "board.test"
SILENCE = 4096                  # samples: ~90 ms, twice the stream's own seam
SEAM = 1767

# The page's output after the sink: zero-runs of SILENCE samples or more once
# the tone began are silences (`longest` the longest zero-run of all); the
# 1 kHz tone crosses zero about 2,000 times a second of what sounded. The
# stream carries a run of its own each loop: the fixture's Info frame and
# encoder delay, which minimp3 plays as 1,767 zeros at 44.1 kHz.
TAP = r"""(() => {
  const sp = actx.createScriptProcessor(4096, 1, 1);
  const T = window.__out = {n: 0, sound: 0, peak: 0, cross: 0, last: 0, run: 0,
                            silences: 0, silent: 0, longest: 0, rate: actx.sampleRate};
  sp.onaudioprocess = (e) => {
    const d = e.inputBuffer.getChannelData(0);
    for (let i = 0; i < d.length; i++) {
      const v = Math.round(d[i] * 32768);
      T.n++;
      if (v === 0) { if (T.sound) T.run++; continue; }
      if (T.run >= %d) { T.silences++; T.silent += T.run; }
      T.longest = Math.max(T.longest, T.run);
      T.run = 0; T.sound++; T.peak = Math.max(T.peak, Math.abs(v));
      if ((v < 0) !== (T.last < 0) && T.last) T.cross++;
      T.last = v;
    }
  };
  audioOut.connect(sp); sp.connect(actx.destination);
  window.__keep = sp;
  return 'tapped ' + (actx.audioWorklet ? 'worklet' : 'page');
})()""" % SILENCE

# One snapshot of every counter, the wall clock with it.
SNAP = ("__moyState().then(s => 'SNAP ' + JSON.stringify({t: performance.now() / 1000,"
        " sink: s.sink, loop: s.loop, pcm: s.pcm, media: s.media,"
        " out: Object.assign({}, window.__out)}))")


def _snaps(js):
    return [json.loads(j[5:]) for j in js if isinstance(j, str) and j.startswith("SNAP ")]


def _show(snaps):
    """Every snapshot, one line each: pytest prints them when the test fails."""
    for s in snaps:
        media = s.get("media") or {}
        print("t %.1f sink %s loop %s pcm %s starved %s out %s" % (
            s["t"], json.dumps(s["sink"]), json.dumps(s["loop"]), json.dumps(s["pcm"]),
            media.get("starved"), json.dumps({k: s["out"].get(k) for k in
                                              ("silences", "silent", "longest", "sound")})))


def _music_station(url):
    """Music from the desk (its tile: the desk column's second column, second
    row, under Get carts), its Add a station by keys: the address, a name."""
    return ([{"click": [143, 154]}, {"wait": 2500}, {"key": "Enter"}, {"wait": 800}]
            + [{"key": c} for c in url] + [{"wait": 300}, {"key": "Enter"}, {"wait": 300}]
            + [{"key": c} for c in "Test FM"] + [{"wait": 300}, {"key": "Enter"}]
            + [{"waitFor": "__moyState().then(s => s.media && s.media.state === 'playing'"
                           " && s.sink && s.sink.played > 0)", "timeout": 20000}])


def _run(tmp_path, name, steps, page_sink, query="?dev=1&desktop=1"):
    station = web_station.LiveStation()
    server, base = web_e2e.serve(web_e2e.DIST, web_e2e.free_port())
    env = None
    if page_sink:
        base = base.replace("127.0.0.1", INSECURE)
        env = {"MOY_CHROME_ARGS": json.dumps(["--host-resolver-rules=MAP %s 127.0.0.1" % INSECURE])}
    try:
        out, js = web_e2e.run(
            tmp_path, name, query,
            [{"wait": 2500}] + _music_station(station.base + "/live") + [{"js": TAP}]
            + steps(station),
            base, tmp_path / "chrome", boot_ms=40000,
            env=env)
    finally:
        station.stop()
        server.terminate()
        server.wait(timeout=10)
    assert ("tapped page" if page_sink else "tapped worklet") in js, (js, out[-3000:])
    return out, _snaps(js)


def _delta(a, b, key):
    return b[key] - a[key]


# A page whose threads the machine holds past the sink's depth underruns
# whatever the player does, and a machine that runs other browsers and suites
# beside this one holds them that long now and then. The worker's meter counts
# those holds (`__moyState().loop`'s `holds` and `held`, worker.js HOLD_MS):
# an underrun, and a decoder starved of bytes the station's thread was late
# with, is the machine's while the holds cover it, one hold an underrun and
# the silence no longer than the holds were (and the page's sink's own 20 ms
# restart each). Any other is the player's: the depth ran out while every
# thread ran, which is how a pull that read the sink's count late (worker.js,
# playedNow) or drained the decoder faster than real time sounded.
def _underruns(a, b, starves=False):
    """The silence (samples) the sink's underruns from snapshot `a` to `b`
    played, asserted to be the machine's holds'; the decoder's starving too
    unless the test `starves` it."""
    rate = b["pcm"]["rate"]
    under = _delta(a["sink"], b["sink"], "under")
    dry = _delta(a["sink"], b["sink"], "dry")
    starved = 0 if starves else _delta(a["media"], b["media"], "starved")
    holds = _delta(a["loop"], b["loop"], "holds")
    held = _delta(a["loop"], b["loop"], "held") * rate // 1000
    assert under <= holds and dry <= held + under * rate // 50 and starved <= held, \
        ("not the machine's holds", under, dry, starved, holds, held, b["loop"], b["sink"])
    return dry


@pytest.mark.parametrize("page_sink", [False, True], ids=["worklet", "page"])
def test_a_live_station_plays_a_minute_at_the_sinks_rate_with_no_underrun(tmp_path, page_sink):
    steps = lambda station: (                                   # noqa: E731
        [{"wait": 3000}, {"js": SNAP}, {"js": "(window.__out.longest = 0, 'from here')"}]
        + [s for _ in range(PLAY_S // 10) for s in ({"wait": 10000}, {"js": SNAP})])
    out, snaps = _run(tmp_path, "minute", steps, page_sink)
    _show(snaps)
    assert len(snaps) == PLAY_S // 10 + 1, out[-3000:]
    a, b = snaps[0], snaps[-1]
    sink, pcm, media, tap = b["sink"], b["pcm"], b["media"], b["out"]
    rate = pcm["rate"]
    assert rate == tap["rate"], "the console mixes at the context's rate: %r" % b
    assert media["rate"] == 44100 and media["state"] == "playing", media
    # Everything is counted from the first snapshot on: the frames that start a
    # stream are the console's heaviest (web_boot._AUDIO_MEDIA_TARGET), and a
    # loaded machine stalls a page over them past the depth.
    # nothing lost, skipped, repeated or refused between the pull and the speaker,
    # and the decoder never ran dry, but for the machine's holds
    dry = _underruns(a, b)
    # the worker's own collect waits for the stream to end (worker.js,
    # STREAM_FRAMES): its pause would come out of the sink's lead
    assert b["loop"]["gc"] == 0, b["loop"]
    assert sink["gap"] == 0 and sink["dup"] == 0 and sink["over"] == 0, sink
    assert sink["got"] == pcm["sent"] or pcm["sent"] - sink["got"] < rate // 10, (sink, pcm)
    # taken at the sink's own rate: a minute of wall clock is a minute of samples
    wall = b["t"] - a["t"]
    took = _delta(a["sink"], b["sink"], "played") / rate
    assert abs(took - wall) < 0.02 * wall, (took, wall)
    pulled = _delta(a["media"], b["media"], "pulled") / rate
    assert abs(pulled - wall) < 0.02 * wall, (pulled, wall)
    # what came out is the tone, unbroken but for the machine's underruns
    assert _delta(a["out"], tap, "silences") == 0 or dry >= SILENCE, (dry, a["out"], tap)
    assert tap["longest"] <= max(SEAM * tap["rate"] // 44100, dry) + 8, (dry, tap)
    hz = _delta(a["out"], b["out"], "cross") / 2 / wall
    assert abs(hz - 1000) < 60, (hz, tap)
    assert tap["peak"] > 1000, tap


def test_a_station_that_stalls_plays_silence_and_counts_it(tmp_path):
    """The station stops for 12 s, past the lead its burst gave: the decoder
    runs dry (`starved`) and the page plays silence, never the stream again;
    when the bytes come back the tone does."""
    steps = lambda station: (                                   # noqa: E731
        [{"wait": 3000}, {"js": SNAP},
         {"js": "fetch(%s).then(() => 'stalled')" % json.dumps(station.base + "/stall?s=12")}]
        + [s for _ in range(6) for s in ({"wait": 5000}, {"js": SNAP})])
    out, snaps = _run(tmp_path, "stall", steps, False)
    _show(snaps)
    assert len(snaps) == 7, out[-3000:]
    a, b = snaps[0], snaps[-1]
    assert b["media"]["starved"] > 0, "the stall never reached the decoder: %r" % b["media"]
    assert b["out"]["silences"] >= 1 and b["out"]["silent"] > 0, b["out"]
    # the sink itself never ran dry through the stall but for the machine's holds:
    # the silence is what the mix sent (counted from the first snapshot, so a page that started slow under a
    # loaded machine's other browsers is not the stall's)
    _underruns(a, b, starves=True)
    assert all(b["sink"][k] == a["sink"][k] for k in ("dup", "gap")), (a["sink"], b["sink"])
    assert b["out"]["sound"] > snaps[-2]["out"]["sound"], "the tone did not come back: %r" % b


def test_a_page_sink_starved_on_purpose_plays_silence_and_counts_the_underrun(tmp_path):
    """The page's own sink, its main thread held for 600 ms: what it had
    scheduled plays out, the sink runs dry, and the next chunk counts the
    underrun and the dry samples it played as silence, the wait its `lull`."""
    hold = "(() => { const e = performance.now() + 600; while (performance.now() < e); return 'held'; })()"
    steps = lambda station: [                                   # noqa: E731
        {"wait": 3000}, {"js": SNAP}, {"js": hold}, {"wait": 2000}, {"js": SNAP}]
    out, snaps = _run(tmp_path, "starve", steps, True)
    _show(snaps)
    a, b = snaps[0], snaps[-1]
    # counted from the first snapshot, as the minute's are: the stream's start is not the hold's
    assert _delta(a["sink"], b["sink"], "under") >= 1, (a["sink"], b["sink"])
    assert _delta(a["sink"], b["sink"], "dry") > 0.2 * b["pcm"]["rate"], (a["sink"], b["sink"])
    assert b["sink"]["dup"] == 0 and b["sink"]["gap"] == 0, b["sink"]
    # and the wait it starved through is its longest
    assert b["sink"]["lull"] >= 500 and a["sink"]["lull"] < 500, (a["sink"], b["sink"])


# The VM heap's allocation while the station plays on behind the desk, as the
# page meters it (?meter=1, web_boot.step_frame_json). A frame's step (the
# console's frame, the pull, the media face's pump) keeps what the boards'
# own frame keeps nothing of: the face's status is a tuple each pump, and the
# key and pointer routing over the desk's windows answers in objects. The
# worker's loop around the steps is the
# store's sweep once a second (moy_sync_watch.StoreWatcher.sweep: every file's name
# and stat, its bytes read only where they changed) and what its pumps hand
# across. The bounds keep the VM's 4 MB collect threshold half a minute away.
# The face's pump (dev_media._pump, about 150 B) wakes every PUMP_MS and at
# most once a frame, so below 20 fps every frame carries one: the step bound
# holds down to the 5 fps the test asks for.
STEP_ALLOC_MAX = 768            # bytes a frame
LOOP_ALLOC_MAX = 160 * 1024     # bytes a second

# The metered window opens once the console's start-up work is over, which
# lasts a number of frames, not of seconds: the desk's quiet frames warm one
# cover each (CoverCache.prefetch_tick, a cover's base about 33 KB) and mint
# the retained buffers (Workstation.frame's idle branch). At 40 fps that is
# done within a second of the station playing; at 5 fps it ran on into a
# window opened three seconds in, and a few of its frames among a hundred of
# half a kilobyte lifted the mean past the bound. Settled: two seconds of at
# least ten frames whose steps allocated STEP_ALLOC_MAX a frame or less.
SETTLED = r"""__moyState().then(s => {
  const w = window.__settled || (window.__settled = []), a = s.alloc, t = performance.now();
  w.push([t, a.frames, a.step]);
  while (w.length > 1 && t - w[1][0] >= 2000) w.shift();
  const frames = a.frames - w[0][1];
  return t - w[0][0] >= 2000 && frames >= 10 && a.step - w[0][2] <= frames * %d;
})""" % STEP_ALLOC_MAX


def test_a_station_playing_on_behind_the_desk_allocates_within_its_bounds(tmp_path):
    """Twenty seconds of the station playing behind a still desk, metered
    once the console has SETTLED: the frames' steps allocate at most
    STEP_ALLOC_MAX each and the loop around them LOOP_ALLOC_MAX a second."""
    snap = ("__moyState().then(s => 'SNAP ' + JSON.stringify({t: performance.now() / 1000,"
            " alloc: s.alloc, media: s.media, media_last: s.media_last, sink: s.sink}))")
    steps = lambda station: [                                   # noqa: E731
        {"waitFor": SETTLED, "timeout": 60000}, {"js": snap}, {"wait": 20000}, {"js": snap}]
    out, snaps = _run(tmp_path, "alloc", steps, False, "?dev=1&desktop=1&meter=1")
    assert len(snaps) == 2, out[-3000:]
    a, b = snaps[0]["alloc"], snaps[1]["alloc"]
    assert (snaps[1]["media"] or {}).get("state") == "playing", \
        (snaps[1]["media"], snaps[1]["media_last"], snaps[1]["sink"])
    wall = snaps[1]["t"] - snaps[0]["t"]
    frames = b["frames"] - a["frames"]
    step = (b["step"] - a["step"]) / max(frames, 1)
    loop = (b["loop"] - a["loop"]) / wall
    print("%d frames in %.1f s: a step %.0f B, the loop %.0f B/s" % (frames, wall, step, loop))
    assert frames > 5 * wall, (frames, wall)
    assert step <= STEP_ALLOC_MAX, (step, a, b)
    assert loop <= LOOP_ALLOC_MAX, (loop, a, b)


def test_audio_off_makes_no_context_and_the_hud_says_so(tmp_path):
    """?audio=0 on a page served over plain HTTP: no context, so the console
    has no sink (`played` -1) and sends no samples; ?hud=1 shows the HUD from
    the load, its lines the page's rate, the worker's report and the sound."""
    server, base = web_e2e.serve(web_e2e.DIST, web_e2e.free_port())
    base = base.replace("127.0.0.1", INSECURE)
    env = {"MOY_CHROME_ARGS": json.dumps(["--host-resolver-rules=MAP %s 127.0.0.1" % INSECURE])}
    try:
        out, js = web_e2e.run(
            tmp_path, "audio_off", "?desktop=1&audio=0&hud=1",
            [{"waitFor": "/worker step/.test(document.getElementById('hud').textContent)",
              "timeout": 15000},
             {"js": "__moyState().then(s => JSON.stringify({actx: actx === null,"
                    " played: s.pcm ? s.pcm.played : null,"
                    " hud: document.getElementById('hud').textContent,"
                    " shown: getComputedStyle(document.getElementById('hud')).display}))"}],
            base, tmp_path / "chrome", boot_ms=40000, env=env)
    finally:
        server.terminate()
        server.wait(timeout=10)
    got = json.loads(js[-1])
    assert got["actx"] and got["played"] == -1, got
    assert got["shown"] == "block", got
    assert "sound off http" in got["hud"] and "steps" in got["hud"], got


# WebKit's "interrupted": the state iOS leaves a page's context in once its
# audio session was taken, which only a resume inside a gesture ends. The
# page's context answers it until the page resumes it; `__resumed` counts the
# resumes.
INTERRUPTED = r"""(() => {
  const AC = window.AudioContext;
  window.__resumed = 0;
  window.AudioContext = class extends AC {
    constructor(o) { super(o); this.__held = true; }
    get state() { return this.__held ? "interrupted" : super.state; }
    resume() { window.__resumed++; this.__held = false; return super.resume(); }
  };
})()"""


def test_a_context_left_interrupted_resumes_on_the_next_tap(tmp_path):
    """The page's context reads "interrupted" from the start, and the first
    tap on the page resumes it."""
    server, base = web_e2e.serve(web_e2e.DIST, web_e2e.free_port())
    read = ("Promise.resolve('CTX ' + JSON.stringify({state: actx.state, "
            "resumed: window.__resumed}))")
    try:
        out, js = web_e2e.run(
            tmp_path, "interrupted", "?dev=1&desktop=1",
            [{"wait": 2500}, {"js": read}, {"click": [600, 300]}, {"wait": 500},
             {"js": read}],
            base, tmp_path / "chrome", boot_ms=40000, init=INTERRUPTED)
    finally:
        server.terminate()
        server.wait(timeout=10)
    got = [json.loads(j[4:]) for j in js if isinstance(j, str) and j.startswith("CTX ")]
    assert len(got) == 2, out[-3000:]
    assert got[0] == {"state": "interrupted", "resumed": 0}, got
    assert got[1]["resumed"] >= 1 and got[1]["state"] == "running", got
