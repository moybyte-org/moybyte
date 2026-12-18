"""The page holds a screen wake lock as a board's idle ladder keeps its light
(firmware/web_runner/page_core.html, SCREEN WAKE LOCK): asked for at an
input and held until the blank rung's seconds pass with none, given back
while the page is hidden and asked for again when it shows, and after a
failed ask, again at a tap, a key or a pad press, never at a pointer move.
Here a stand-in for `navigator.wakeLock` records every ask and release, and
it releases a held lock when the page hides, as a browser does. The window
is the console's (`web_boot._blank_after`, the assets' `blank`); the test
shortens it with the page's `__moyWakeMs`.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_wake_lock_e2e.py
"""

import json
import os
import sys

import pytest

from web_host import import_web_boot

import web_e2e

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E2E = pytest.mark.skipif(not os.environ.get("MOYBYTE_WEB_E2E"),
                         reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

WINDOW_MS = 3000

# The stand-in: `__wake.held` is the lock the page holds (null when none),
# `asked` and `released` count, `failNext` makes the next ask reject;
# `__hide(on)` hides or shows the page, releasing a held lock on a hide.
STUB = """
window.__moyWakeMs = %d;
window.__wake = {held: null, asked: 0, released: 0, failNext: false};
const wakeRelease = (s) => { if (s.released) return; s.released = true;
  window.__wake.released++; if (window.__wake.held === s) window.__wake.held = null;
  (s.on || []).forEach((f) => f()); };
Object.defineProperty(Navigator.prototype, "wakeLock", {configurable: true, get() { return {
  request(kind) { window.__wake.asked++;
    if (window.__wake.failNext) { window.__wake.failNext = false;
      return Promise.reject(new DOMException("no gesture", "NotAllowedError")); }
    const s = {type: kind, released: false, on: [],
      addEventListener(t, f) { if (t === "release") s.on.push(f); },
      release() { wakeRelease(s); return Promise.resolve(); }};
    window.__wake.held = s; return Promise.resolve(s); } }; }});
let wakeHidden = false;
Object.defineProperty(Document.prototype, "hidden", {configurable: true, get() { return wakeHidden; }});
Object.defineProperty(Document.prototype, "visibilityState", {configurable: true,
  get() { return wakeHidden ? "hidden" : "visible"; }});
window.__hide = function (on) { wakeHidden = on;
  if (on && window.__wake.held) wakeRelease(window.__wake.held);
  document.dispatchEvent(new Event("visibilitychange")); };
""" % WINDOW_MS

# Every leg in one script, so the page's own clock times it: a tap and a
# pointer move dispatched at the window (the page's capture listeners hear
# them; the console gets nothing), each state read a moment after.
LEGS = """
(async () => {
  const w = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const st = () => ({held: !!window.__wake.held, asked: window.__wake.asked,
                     released: window.__wake.released});
  const tap = () => window.dispatchEvent(new PointerEvent("pointerdown"));
  const move = () => window.dispatchEvent(new PointerEvent("pointermove"));
  const out = {};
  await w(%(idle)d); out.idle = st();
  tap(); await w(300); out.tap = st();
  await w(%(half)d); move(); await w(%(half)d); out.moved = st();
  await w(%(idle)d); out.idle_again = st();
  tap(); await w(300); out.tap_again = st();
  window.__hide(true); await w(300); out.hidden = st();
  window.__hide(false); await w(300); out.shown = st();
  window.__hide(true); await w(300);
  window.__wake.failNext = true; window.__hide(false); await w(300); out.refused = st();
  move(); await w(300); out.refused_move = st();
  tap(); await w(300); out.refused_tap = st();
  return "WAKE " + JSON.stringify(out);
})()
""" % {"idle": WINDOW_MS + 500, "half": WINDOW_MS * 2 // 3}


def test_the_window_is_the_ladders_blank_rung():
    """The page's window is the seconds after which the idle ladder blanks a
    board, carried by the assets."""
    for p in ("firmware/web_runner", "device", "runtime"):
        d = os.path.join(ROOT, p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        web_boot = import_web_boot()
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    import idle_ladder
    blank = [d for k, _r, _l, d in idle_ladder.ROWS if k == "idle_blank"]
    assert web_boot._blank_after() == blank[0] > 0
    src = open(os.path.join(ROOT, "firmware/web_runner/web_boot.py")).read()
    assert '"blank": _blank_after()' in src
    page = open(os.path.join(ROOT, "firmware/web_runner/page_core.html")).read()
    assert "wakeBlank(a.blank)" in page


@E2E
def test_the_lock_follows_input_idle_and_visibility(tmp_path):
    web_e2e.require()
    server, base = web_e2e.serve("dist", web_e2e.free_port())
    try:
        out, js = web_e2e.run(tmp_path, "wake", "?dev=1", [
            {"note": "the console up", "wait": 2000},
            {"js": LEGS},
        ], base, tmp_path / "chrome_wake", init=STUB, boot_ms=30000)
    finally:
        server.terminate()
        server.wait(timeout=10)
    got = [j for j in js if isinstance(j, str) and j.startswith("WAKE ")]
    assert got, out[-3000:]
    s = json.loads(got[0][5:])

    assert not s["idle"]["held"], "no input for the window: the page held on %s" % s
    assert s["tap"]["held"], "a tap asked for no lock: %s" % s
    assert s["moved"]["held"] and s["moved"]["asked"] == s["tap"]["asked"], \
        "a move inside the window keeps the one lock: %s" % s
    assert not s["idle_again"]["held"] and s["idle_again"]["released"] > s["moved"]["released"], \
        "the window passed with no input and the lock stayed: %s" % s
    assert s["tap_again"]["held"], s
    assert not s["hidden"]["held"], s
    assert s["shown"]["held"] and s["shown"]["asked"] == s["tap_again"]["asked"] + 1, \
        "showing the page again asked for no lock: %s" % s
    assert not s["refused"]["held"], s
    assert s["refused_move"]["asked"] == s["refused"]["asked"], \
        "a pointer move asked again after a refusal: %s" % s
    assert s["refused_tap"]["held"], "a tap after a refusal asked for no lock: %s" % s
