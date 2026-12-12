"""A cart's sound reaches the speaker after the visitor's first tap, on both
of the page's sinks (page_core.html, THE SINK), with the browser's own
autoplay policy (no flag that lifts it).

A browser makes the page's AudioContext suspended until a user's gesture.
Moy's Jump plays its music from `_init`, so the cart is opened with no
gesture (the worker's `open`, as `?cart=` does at boot): the console mixes
and sends its samples, the context holds them, and the console says to tap
(the worker's `sounds`, the page's `audioWanted`). A click resumes the
context: it runs, the sink plays what it is sent, the page's output carries
the music, and the notice is taken down.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_sound_e2e.py
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import web_e2e  # noqa: E402

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

INSECURE = "board.test"         # a name with no secure context, as a board's page has
CART = "moybyte.moys_jump.moy"
ASK = "Tap to turn on the sound"

# The page's output after its gain: the samples it heard and the loudest.
TAP = r"""(() => {
  const sp = actx.createScriptProcessor(4096, 1, 1);
  const T = window.__out = {n: 0, sound: 0, peak: 0};
  sp.onaudioprocess = (e) => {
    const d = e.inputBuffer.getChannelData(0);
    for (let i = 0; i < d.length; i++) {
      const v = Math.round(d[i] * 32768);
      T.n++;
      if (v) { T.sound++; T.peak = Math.max(T.peak, Math.abs(v)); }
    }
  };
  audioOut.connect(sp); sp.connect(actx.destination);
  window.__keep = sp;
  return 'tapped ' + SINK;
})()"""
STATE = ("__moyState().then(s => 'SOUND ' + JSON.stringify({ctx: actx.state, sink: s.sink,"
         " pcm: s.pcm, out: Object.assign({}, window.__out), cart: s.cart,"
         " notice: s.notice_up}))")


def _states(js):
    return [json.loads(j[6:]) for j in js if isinstance(j, str) and j.startswith("SOUND ")]


@pytest.mark.parametrize("page_sink", [False, True], ids=["worklet", "page"])
def test_a_carts_music_plays_after_the_first_tap(tmp_path, page_sink):
    server, base = web_e2e.serve(web_e2e.DIST, web_e2e.free_port())
    env = None
    if page_sink:
        base = base.replace("127.0.0.1", INSECURE)
        env = {"MOY_CHROME_ARGS": json.dumps(["--host-resolver-rules=MAP %s 127.0.0.1" % INSECURE])}
    try:
        out, js = web_e2e.run(
            tmp_path, "sound", "?dev=1&desktop=1",
            [{"waitFor": "typeof WORKER !== 'undefined' && !!WORKER && SINK !== 'none'",
              "timeout": 30000},
             {"js": TAP},
             {"js": "WORKER.postMessage({t: 'open', cart: %s}), 1" % json.dumps(CART)},
             {"waitFor": "__moyState().then(s => s.pcm && s.pcm.sent > 0 && !!s.notice_up)",
              "timeout": 30000},
             {"js": STATE},
             {"click": [600, 400]},
             {"waitFor": "__moyState().then(s => s.sink && s.sink.played > 22050"
                         " && window.__out.sound > 0 && !s.notice_up)", "timeout": 30000},
             {"js": STATE}],
            base, tmp_path / "chrome", boot_ms=40000, env=env)
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert ("tapped page" if page_sink else "tapped worklet") in js, (js, out[-3000:])
    held, heard = _states(js)
    print(held, heard)
    # before the tap: the music mixed and sent, the context holding it, the ask up
    assert held["cart"] == "Moy's Jump", held
    assert held["ctx"] != "running" and held["out"]["sound"] == 0, held
    assert held["pcm"]["sent"] > 0, held
    assert held["notice"] and held["notice"][0] == ASK, held
    # after it: the context runs, the sink plays what it was sent, the music is heard
    assert heard["ctx"] == "running", heard
    assert heard["sink"]["played"] > held["pcm"]["sent"], heard
    assert heard["out"]["sound"] > heard["pcm"]["rate"] // 4 and heard["out"]["peak"] > 1000, heard
    assert heard["notice"] is None, heard
