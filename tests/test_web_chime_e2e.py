"""The boot chime with the page's start (page_core.html's THE CHIME,
firmware/web_runner/chime.js) heard in Chrome, under the browser's own
autoplay policy (no flag that lifts it), from the entries a visitor starts
the console by:

  * the project site's play button (site/build.py's CONSOLE_JS), a click
    that makes the player's frame: the frame's AudioContext runs as the page
    loads, and the whole chime is heard, its "da" at the animation's
    MoyChime.AT;
  * a page of the same site on another origin that frames the player when
    its own start has played a while (moybyte.com's power button, with its
    ?startat= clock): the chime joins where the animation is and is heard
    with it;
  * a tab nobody's click opened: its context is held, and a tap once the
    animation is over plays no chime late;
  * a console that kept its volume at 0: no chime.

What the page's output carried is a spy on its output node, installed
before the page's own script runs out (`SPY`), on the animation's clock.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_chime_e2e.py
"""

import json
import os
import shutil
import subprocess
import sys

import pytest

import web_e2e
from web_e2e import DIST, ROOT

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

AT = 800                    # MoyChime.AT: the "da" on the animation's clock, ms
SITE = "moy.test"           # one site, two origins: www. frames os.
RULES = {"MOY_CHROME_ARGS": json.dumps(["--host-resolver-rules=MAP *.%s 127.0.0.1" % SITE])}

# Every document: once the page's script has made its context, a spy on its
# output (`__heard`: the samples that sounded, the loudest, and the
# animation's ms when the first did), and in a frame its findings posted to
# the page that framed it. `__da()` is when the chime's first sample is heard
# on the animation's clock, by the output's own timestamp read now (a chime
# that joined late: when it would have been, which is where it is in step).
SPY = r"""(() => {
const S0 = AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start = function (when, off) {
  window.__chimeStart = [when || 0, off || 0]; return S0.apply(this, arguments); };
window.__da = () => { const s = window.__chimeStart, o = actx.getOutputTimestamp();
  return s ? Math.round(o.performanceTime + (s[0] - s[1] - o.contextTime) * 1000 - START.t0) : null; };
addEventListener("DOMContentLoaded", () => {
  if (typeof actx === "undefined" || !actx || typeof audioOut === "undefined") return;
  const H = window.__heard = {n: 0, peak: 0, first: -1};
  const sp = actx.createScriptProcessor(1024, 1, 1);
  sp.onaudioprocess = (e) => {
    const d = e.inputBuffer.getChannelData(0);
    for (let i = 0; i < d.length; i++) {
      const v = Math.round(d[i] * 32768);
      if (!v) continue;
      if (H.first < 0) H.first = Math.round(PT() - START.t0);
      H.n++; H.peak = Math.max(H.peak, Math.abs(v));
    }
  };
  audioOut.connect(sp); sp.connect(actx.destination); window.__spy = sp;
  if (parent !== window) setInterval(() => parent.postMessage({chimeSpy: {heard: H,
    chime: window.__moyChime, ctx: actx.state, da: window.__da()}}, "*"), 200);
}); })()"""
# A page that frames the player once its own start has played 900 ms, as
# moybyte.com's power button does after its zoom (its clock in ?startat=).
FRAMER = """<!doctype html><title>framer</title>
<button id=power style="display:block;width:240px;height:80px">power</button><div id=stage></div>
<script>
window.__spy = null;
addEventListener("message", (e) => { if (e.data && e.data.chimeSpy) window.__spy = e.data.chimeSpy; });
document.getElementById("power").onclick = () => {
  const at = Date.now();
  setTimeout(() => {
    const f = document.createElement("iframe");
    f.setAttribute("allow", "autoplay; screen-wake-lock; fullscreen");
    f.style.cssText = "width:1100px;height:700px;border:0";
    f.src = "http://os.%s:" + location.port + "/player/index.html?startat=" + at
      + "&start=" + (Date.now() - at);
    document.getElementById("stage").appendChild(f);
  }, 900);
};
</script>""" % SITE
FRAME = "document.querySelector('#stage iframe')"
HEARD = "'CHIME ' + JSON.stringify({heard: window.__heard, chime: window.__moyChime, ctx: actx.state})"


def _said(js):
    for j in js:
        if isinstance(j, str) and j.startswith("CHIME "):
            return json.loads(j[6:])
    pytest.fail("no CHIME line: %r" % js)


def _on_the_beat(tmp_path, name, page, steps, base, **kw):
    """What the page says of its chime: of up to three starts, the first whose
    "da" is on the beat, else the last. The start reads the output's clock
    once, and a busy machine puts that reading some ms off; a chime scheduled
    wrong is off in each of them."""
    for n in range(3):
        _out, js = web_e2e.run(tmp_path, "%s%d" % (name, n), page, steps, base,
                               tmp_path / ("chrome%d" % n), boot_ms=500, init=SPY, **kw)
        st = _said(js)
        if abs((st["da"] or 0) - AT) <= 5:
            break
    return st


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The project site built from this tree, its player this tree's dist/,
    with the framing page beside it, served from a port of its own."""
    web_e2e.require("chime")
    out = tmp_path_factory.mktemp("site")
    r = subprocess.run([sys.executable, "site/build.py", "--out", str(out), "--no-stills",
                        "--firmware", str(out / "none")],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    shutil.rmtree(out / "player", ignore_errors=True)
    shutil.copytree(DIST, out / "player")
    (out / "framer.html").write_text(FRAMER)
    port = web_e2e.free_port()
    p, _base = web_e2e.serve(out, port)
    try:
        yield port
    finally:
        p.terminate()
        p.wait(timeout=10)


@pytest.mark.serial            # the beat needs an audio thread nothing starves
def test_the_sites_play_button_plays_the_whole_chime_with_the_animation(tmp_path, site):
    steps = [{"press": "#go"},
             {"waitFor": "(() => { const w = %s && %s.contentWindow;"
                         " return !!(w && w.__heard && w.__heard.n > 22050); })()" % (FRAME, FRAME),
              "timeout": 30000},
             {"js": "(() => { const w = %s.contentWindow; return 'CHIME ' + JSON.stringify("
                    "{heard: w.__heard, chime: w.__moyChime, ctx: w.actx.state,"
                    " late: (w.actx.outputLatency || 0) + (w.actx.baseLatency || 0), da: w.__da()}); })()" % FRAME}]
    st = _on_the_beat(tmp_path, "hero", "index.html", steps, "http://127.0.0.1:%d" % site)
    assert st["ctx"] == "running" and st["chime"]["why"] == "", st
    assert 0 <= st["chime"]["at"] < AT and st["chime"]["level"] == 7, st
    # the "da" is heard on the beat, by the output's own clock
    assert abs(st["da"] - AT) <= 5, st
    # the spy sees the samples the output's own delay ahead of the speaker
    lead = AT - round(st["late"] * 1000)
    assert lead - 100 <= st["heard"]["first"] <= lead + 300 and st["heard"]["peak"] > 3000, st


@pytest.mark.serial            # the beat needs an audio thread nothing starves
def test_a_page_of_the_same_site_that_frames_the_player_late_hears_the_rest(tmp_path, site):
    steps = [{"press": "#power"},
             {"waitFor": "!!(window.__spy && window.__spy.heard.n > 11025)", "timeout": 30000},
             {"js": "'CHIME ' + JSON.stringify(window.__spy)"}]
    st = _on_the_beat(tmp_path, "framer", "framer.html", steps,
                      "http://www.%s:%d" % (SITE, site), env=RULES)
    assert st["ctx"] == "running" and st["chime"]["why"] == "", st
    assert AT < st["chime"]["at"] < 3800, ("it joined where the animation was", st)
    assert abs(st["da"] - AT) <= 5, ("in step with the animation", st)
    assert st["heard"]["first"] >= st["chime"]["at"] - 50, st


def test_a_tab_no_click_opened_plays_no_chime_late(tmp_path):
    web_e2e.require("chime")
    server, base = web_e2e.serve(DIST, web_e2e.free_port())
    try:
        _out, js = web_e2e.run(
            tmp_path, "typed", "?desktop=1",
            [{"waitFor": "typeof START !== 'undefined' && PT() - START.t0 > 4200", "timeout": 30000},
             {"js": "'held ' + actx.state"},
             {"click": [600, 400]},
             {"waitFor": "actx.state === 'running'", "timeout": 10000},
             {"wait": 600},
             {"js": HEARD}],
            base, tmp_path / "chrome", boot_ms=500, init=SPY)
    finally:
        server.terminate()
    assert "held suspended" in js, js
    st = _said(js)
    assert st["chime"]["why"] == "over" and st["chime"]["at"] == -1, st


def test_a_console_kept_at_volume_0_plays_no_chime(tmp_path):
    web_e2e.require("chime")
    server, base = web_e2e.serve(DIST, web_e2e.free_port())
    mute = "localStorage.setItem('moy.start', JSON.stringify({vol: 0}));" + SPY
    try:
        _out, js = web_e2e.run(
            tmp_path, "mute", "?desktop=1",
            [{"waitFor": "typeof START !== 'undefined' && PT() - START.t0 > 1500", "timeout": 30000},
             {"js": HEARD}],
            base, tmp_path / "chrome", boot_ms=500, init=mute, env=web_e2e.AUTOPLAY)
    finally:
        server.terminate()
    st = _said(js)
    assert st["ctx"] == "running" and st["chime"]["why"] == "silent", st
    assert st["chime"]["level"] == 0 and st["heard"]["n"] == 0, st
