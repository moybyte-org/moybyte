"""A recorded sound plays in a real browser (SPEC.md 8.4, #70): a cart whose
sounds.json names a clip file beside it, served on the site's shelf, plays
the clip from sfx(n) through the console's audio to the page's.

The cart plays sound 1, a clip whose file it lacks (silence, the spec's
rule), until button A, then sound 0, a square wave's clip: the page's audio
is silent before the press and carries the square after it, so what is
heard is the clip and nothing else the cart could play.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_clip_e2e.py
"""

import base64
import json
import os
import sys
from array import array

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import web_e2e  # noqa: E402
from web_e2e import DIST  # noqa: E402

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

CART = "clip_cart.moy"
MAIN = """\
heard = False


def _update(dt):
    global heard
    if btnp("a"):
        heard = True
    sfx(0 if heard else 1, 0)


def _draw():
    cls(1)
"""


def _square(frames, period=50, amp=20000):
    """A square wave of 11,025 / `period` Hz as a clip's 16-bit PCM."""
    return array("h", [amp if i % period < period // 2 else -amp for i in range(frames)]).tobytes()


def _site(tmp_path):
    """dist/ as a static site whose shelf also carries the clip cart."""
    site = tmp_path / "site"
    site.mkdir()
    for name in os.listdir(DIST):
        if name != "carts.json":
            os.symlink(DIST / name, site / name)
    bundle = json.loads((DIST / "carts.json").read_text())
    files = {
        "manifest.json": json.dumps({"format": "moy-1", "title": "Clip Cart", "id": "test.clip_cart",
                                     "runtime": "python", "main": "main.py", "canvas": "320x240",
                                     "moybyte": {"type": "game"}}),
        "main.py": MAIN,
        "sounds.json": json.dumps({"sfx": [{"clip": "clip_00.pcm", "loop": True},
                                           {"clip": "clip_01.pcm", "loop": True}],
                                   "music": []}),
        "clip_00.pcm": {"b": base64.b64encode(_square(11025)).decode()},
    }
    for rel, data in files.items():
        bundle[CART + "/" + rel] = data
    (site / "carts.json").write_text(json.dumps(bundle))
    return site


_STATE = "__moyState().then(s => JSON.stringify({cart: s.cart, err: s.cart_error}))"
_PCM = "JSON.stringify(window.__pcm)"
_PRESS_A = """(async () => {
  const c = document.getElementById('cv');
  c.dispatchEvent(new KeyboardEvent('keydown', {key: 'z', bubbles: true}));
  await new Promise(r => setTimeout(r, 250));
  c.dispatchEvent(new KeyboardEvent('keyup', {key: 'z', bubbles: true}));
  return 'pressed';
})()"""


def test_a_carts_recorded_sound_plays_in_the_browser(tmp_path):
    web_e2e.require("store")
    site = _site(tmp_path)
    server, base = web_e2e.serve(site, web_e2e.free_port())
    try:
        out, js = web_e2e.run(tmp_path, "clip", "?handheld=1&dev=1&cart=" + CART, [
            {"js": web_e2e.PCM_SPY},
            {"note": "sound 1: a clip with no file, silent", "wait": 2000},
            {"js": _STATE},
            {"js": _PCM},
            {"note": "A: sound 0, the square's clip", "js": _PRESS_A},
            {"wait": 2000},
            {"js": _PCM},
        ], base, tmp_path / "chrome_clip", env=web_e2e.AUTOPLAY)
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert len(js) == 5, "the scenario did not run to its end:\n%s" % out[-4000:]
    state, before, after = json.loads(js[1]), json.loads(js[2]), json.loads(js[4])
    assert state["cart"] == "Clip Cart" and state["err"] is None, (state, out[-3000:])
    assert before["peak"] == 0, "a clip with no file sounded: %r" % before
    assert after["frames"] > 0 and after["peak"] > 1000, \
        "the clip's samples did not reach the page's audio: %r\n%s" % (after, out[-3000:])
    # 220 Hz for about two seconds crosses zero hundreds of times; noise or
    # a click would not
    assert after["cross"] > 200, after
