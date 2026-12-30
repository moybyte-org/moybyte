"""A first run's theme and the start option, in a real browser (OPFS and all).

  * The console's theme VARIANT on a first run -- no saved theme in the browser's
    store -- follows the page's colour scheme: dark is Moy Night, light is Moy
    Day. The scheme is the browser's own `prefers-color-scheme`, or the url's
    `?scheme=` which the project site passes to its embedded console. A choice
    the visitor saved in Settings wins on every later visit.
  * `?edit=<cart>&tab=code` boots into the Editor on that cart's Code tab, where
    a plain visit boots to the home; it opens the cart the browser's store holds,
    so a visitor's edits are kept, never re-seeded over.
  * `?demo=1`: a page that keeps nothing past its tab does not toast it on
    arrival; Settings' Carts row still says In this tab only, and a page that
    stops keeping later toasts it as any page does.
  * `?handheld=1&size=480x320`: the full-screen tier on a 3:2 glass, as the
    Guition S3 runs it, which fills a 3:2 frame; `?handheld=1` alone stays the
    320x240 console (the query parsing is tests/test_web_page_boot.py's).
  * framed as moybyte.com frames it (`?demo=1&size=1024x600` in a box
    of fractional CSS size), the canvas covers the frame edge to edge, and
    the frame's outermost rows and columns are the console's own pixels: no
    focus ring, page ground or seam of the host page shows along an edge.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_first_run_e2e.py

Env-gated like its siblings (`tests/web_e2e.py`: a missing toolchain skips on a
bench and fails under CI). The profile and the port are pinned where a second
load has to see the first's store (OPFS is per origin, in the profile).
"""

import json
import os
import subprocess
import sys
import time
import urllib.request

import pytest

import web_e2e
from web_e2e import RUNNER

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

CART = "moybyte.star_catcher.moy"
EDIT = "&edit=%s&tab=code" % CART
STATE = ("window.__moyState().then(s => 'STATE ' + JSON.stringify("
         "{variant: s.theme.variant, name: s.theme.name, tab: s.edit.tab, "
         "screen: s.screen, code: s.edit.code}))")


@pytest.fixture
def base():
    web_e2e.require("store", "firstrun")
    port = web_e2e.free_port()          # fixed for the test: OPFS is per origin
    p = subprocess.Popen([sys.executable, "serve.py", str(port), "dist"], cwd=RUNNER,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = "http://127.0.0.1:%d" % port
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(url + "/index.html", timeout=1).read(64)
                break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("serve.py never answered")
        yield url
    finally:
        p.terminate()
        p.wait(timeout=10)


def _load(tmp_path, base, profile, query, scheme, tag, steps=(), tier="desktop"):
    """One boot of `query` under `scheme` in `profile`: the console's state,
    after `steps` (which run first, once it is up). `tier` is "desktop" or
    "handheld"."""
    out, js = web_e2e.run(
        tmp_path, tag, "?%s=1" % tier + query,
        [{"wait": 3000}] + list(steps) + [{"js": STATE}], base, profile,
        boot_ms=60000, scheme=scheme)
    for j in reversed(js):
        if isinstance(j, str) and j.startswith("STATE "):
            return json.loads(j[6:]), out
    pytest.fail("no state reported:\n" + out[-3000:])


@pytest.mark.parametrize("scheme,variant", [("dark", "dark"), ("light", "light")])
def test_a_first_run_follows_the_browsers_scheme(tmp_path, base, scheme, variant):
    got, out = _load(tmp_path, base, tmp_path / "chrome", "", scheme, "first_" + scheme)
    assert (got["name"], got["variant"]) == ("moy", variant), out[-2000:]


def test_the_url_scheme_is_what_the_site_passes(tmp_path, base):
    """The embedded console is told its page's scheme, whatever the frame's."""
    got, out = _load(tmp_path, base, tmp_path / "chrome", "&scheme=light", "dark", "url")
    assert got["variant"] == "light", out[-2000:]


def _until(cond):
    """A step that waits for the console to show `cond` (over `s`, its
    state) and to have drawn no frame for 300 ms."""
    return {"waitFor": "(async () => { const a = await window.__moyState(); "
                       "await new Promise(r => setTimeout(r, 300)); "
                       "const s = await window.__moyState(); "
                       "return a.frames === s.frames && (%s); })()" % cond,
            "timeout": 15000}


def _focus(stop):
    """A step that goes down the page in front until its stop `stop` has the
    focus: a row's place moves with what stands over it."""
    return {"js": "(async () => { for (let i = 0; i < 20; i++) { "
                  "if ((await window.__moyState()).input.stop === '%s') return '%s'; "
                  "for (const t of ['keydown', 'keyup']) { "
                  "cv.dispatchEvent(new KeyboardEvent(t, {key: 'ArrowDown', bubbles: true})); "
                  "await new Promise(r => setTimeout(r, 150)); } } "
                  "return 'no stop'; })()" % (stop, stop)}


def test_a_saved_choice_wins_over_the_scheme(tmp_path, base):
    """Day picked in Settings -> Appearance on a dark browser's first run: the
    next visit, still dark, is Day -- and an unpicked first run is not saved,
    so before the pick the scheme still decided."""
    profile = tmp_path / "chrome"
    got, _ = _load(tmp_path, base, profile, "", "dark", "pick", steps=[
        {"note": "Settings from the system menu, Appearance (General's first "
                 "row: the browser has no Wi-Fi), Mode: Day"},
        {"click": [16, 14]}, {"wait": 600},
        {"click": [77, 134]}, _until("s.stack.includes('settings')"),
        {"click": [443, 193]}, _until("s.stack.includes('appearance')"),
        _focus("mode"), {"key": "ArrowLeft"}, _until("s.theme.variant === 'light'"),
        {"wait": 3000}])            # the pick kept
    assert got["variant"] == "light", "the Day pick did not take"
    again, out = _load(tmp_path, base, profile, "", "dark", "after_pick")
    assert again["variant"] == "light", \
        "a dark browser overrode the saved Day choice:\n" + out[-2000:]
    # ...and the url's scheme does not override it either.
    url, out = _load(tmp_path, base, profile, "&scheme=dark", "dark", "after_url")
    assert url["variant"] == "light", out[-2000:]


def test_the_start_option_opens_the_editor_on_code(tmp_path, base):
    home, _ = _load(tmp_path, base, tmp_path / "chrome_home", "", "dark", "home")
    assert home["tab"] != "code", "a plain visit must boot to the home: %r" % home["tab"]
    got, out = _load(tmp_path, base, tmp_path / "chrome_edit", EDIT, "dark", "edit")
    assert got["tab"] == "code", out[-2000:]
    assert got["code"][0].startswith("# STAR CATCHER"), got["code"]


def test_the_start_option_works_on_the_handheld_and_leaves_to_the_home(tmp_path, base):
    """Both tiers open on Code, and the way out is the console's own: Escape on
    the handheld goes to its launcher, the editor's X on the desk to the desk."""
    hand, out = _load(tmp_path, base, tmp_path / "chrome_h", EDIT, "dark", "hand",
                      tier="handheld")
    assert (hand["tab"], hand["screen"]) == ("code", "menu"), out[-2000:]
    left, out = _load(tmp_path, base, tmp_path / "chrome_h2", EDIT, "dark", "hand_esc",
                      tier="handheld", steps=[{"key": "Escape"}, {"wait": 900}])
    assert left["screen"] == "launcher", out[-2000:]
    desk, out = _load(tmp_path, base, tmp_path / "chrome_d", EDIT, "dark", "desk_x",
                      steps=[{"click": [1000, 70]}, {"wait": 900}])   # the Editor window's X
    assert desk["screen"] == "desk", out[-2000:]


def test_esc_over_a_handheld_playtest_pauses_and_quit_returns_to_the_editor(tmp_path, base):
    """Owner report 2026-10-31: PLAY from the handheld Editor had no keyboard
    way out. The page sent Esc as the console's key only for a cart with an
    `input` hint, which Star Catcher has not; the console routes Esc now
    (`ConsoleDriver.escape`), so over the game it opens the pause menu, and
    its Quit (the fourth row) lands back in the Editor."""
    got, out = _load(tmp_path, base, tmp_path / "chrome", "&edit=%s&tab=cards" % CART,
                     "dark", "playtest", tier="handheld", steps=[
                         {"click": [234, 13]}, {"wait": 1500},       # the bar's PLAY
                         {"key": "Escape"}, {"wait": 600},
                         {"key": "ArrowDown"}, {"key": "ArrowDown"}, {"key": "ArrowDown"},
                         {"key": "Enter"}, {"wait": 900}])
    assert (got["screen"], got["tab"]) == ("menu", "cards"), out[-2000:]


def test_the_start_option_opens_the_visitors_edits(tmp_path, base):
    """An edited Star Catcher in the browser's store is what opens, never the
    seed again."""
    profile = tmp_path / "chrome"
    typed, _ = _load(tmp_path, base, profile, EDIT, "dark", "typed", steps=[
        {"js": "document.getElementById('cv').focus(), 'focused'"},
        {"key": "q"}, {"key": "q"}, {"wait": 400},
        {"key": "s", "mods": ["ctrl"]}, {"wait": 6000}])
    assert typed["code"][0].startswith("qq# STAR CATCHER"), typed["code"]
    back, out = _load(tmp_path, base, profile, EDIT, "dark", "kept")
    assert back["code"][0].startswith("qq# STAR CATCHER"), \
        "the visitor's edit was replaced by the seed:\n" + out[-2000:]


def test_an_unknown_cart_leaves_the_home(tmp_path, base):
    got, out = _load(tmp_path, base, tmp_path / "chrome", "&edit=nothing.here&tab=code",
                     "dark", "unknown")
    assert got["tab"] != "code", out[-2000:]


# A page with no storage, at the page's seam: the worker's first account of
# where the carts went reads "none" (worker.js seedRoot, with no OPFS), and
# the site store's later accounts never come.
NO_STORE = """(() => {
  let attach;
  Object.defineProperty(window, "__moyAttach", {configurable: true,
    set(f) { attach = f; },
    get() { return function (w) { attach(w); const h = w.onmessage; let said = false;
      w.onmessage = function (e) { let d = e.data;
        if (d && d.t === "persist" && d.mode === "site") {
          if (said) return;
          said = true;
          d = {t: "persist", mode: "none", s: "This tab keeps nothing"};
        }
        return h.call(w, {data: d}); }; }; }});
})();"""
NOTICE = ("window.__moyState().then(s => '%s ' + JSON.stringify("
          "{notice: s.notice_up, kept: s.page && s.page.kept, mode: PZMODE}))")
FRAME = {"width": 600, "height": 400, "dpr": 2, "mobile": False}
COVER = ("window.__moyState().then(s => { const b = cv.getBoundingClientRect(); "
         "return 'COVER ' + JSON.stringify({W: W, H: H, w: b.width, h: b.height, "
         "iw: innerWidth, ih: innerHeight, glass: s.glass}); })")


def _tagged(js, tag):
    return next(json.loads(j[len(tag) + 1:]) for j in js if j.startswith(tag + " "))


@pytest.mark.parametrize("demo", [False, True], ids=["plain", "demo"])
def test_a_demo_keeps_the_arrival_warning_to_its_settings_row(tmp_path, base, demo):
    query = "?demo=1" if demo else "?"
    steps = [{"wait": 3000}, {"js": NOTICE % "ARRIVED"},
             {"js": "pzMode('none', 'this browser stopped saving'), 'stopped'"},
             {"wait": 400}, {"js": NOTICE % "STOPPED"}]
    _out, js = web_e2e.run(tmp_path, "demo", query, steps, base, tmp_path / "chrome",
                           boot_ms=30000, init=NO_STORE)
    arrived, stopped = _tagged(js, "ARRIVED"), _tagged(js, "STOPPED")
    assert arrived["mode"] == "none" and arrived["kept"] == "In this tab only", arrived
    if demo:
        assert arrived["notice"] is None, arrived
    else:
        assert arrived["notice"][0] == "This tab keeps nothing", arrived
    assert stopped["notice"][0] == "this browser stopped saving", stopped


@pytest.mark.parametrize("query,glass", [("?handheld=1&size=480x320", (480, 320)),
                                         ("?handheld=1", (320, 240))],
                         ids=["3:2", "4:3"])
def test_a_sized_handheld_fills_its_frame(tmp_path, base, query, glass):
    _out, js = web_e2e.run(tmp_path, "held", query, [{"wait": 3000}, {"js": COVER}], base,
                           tmp_path / "chrome", device=FRAME, boot_ms=30000)
    st = _tagged(js, "COVER")
    assert (st["W"], st["H"]) == glass, st
    assert st["glass"]["cls"] == "handheld", st
    if glass == (480, 320):
        # The 3:2 glass fills the 3:2 frame edge to edge.
        assert abs(st["w"] - st["iw"]) <= 1 and abs(st["h"] - st["ih"]) <= 1, st
    else:
        assert st["h"] >= st["ih"] - 1 and st["w"] < st["iw"] - 20, ("pillarboxed", st)


# moybyte.com's box for the player, in CSS pixels: fractional, as its layout is.
EMBED_BOX = (1202.8, 704.8)
EMBED = ("(() => { const d = document.createElement('div');"
         " d.style.cssText = 'position:fixed;inset:0;z-index:99999;background:#fff';"
         " const f = document.createElement('iframe'); f.id = 'frm';"
         " f.style.cssText = 'position:absolute;left:40px;top:30px;width:%spx;height:%spx;"
         "border:0;display:block';"
         " f.src = '/?demo=1&scheme=%s&size=1024x600';"
         " d.appendChild(f); document.body.appendChild(d); return 'framed'; })()")
# The frame's box and viewport, the canvas's rect in it, and the colours of
# the canvas's two outermost rows and columns on each side (a scaled canvas
# pixel lands on one screen line or two).
EDGES = """(() => { const f = document.getElementById('frm'), w = f.contentWindow,
  c = w.document.getElementById('cv'), x = c.getContext('2d'), b = c.getBoundingClientRect(),
  r = f.getBoundingClientRect(), W = c.width, H = c.height;
  const hex = (d) => { const s = new Set();
    for (let i = 0; i < d.length; i += 4) s.add((d[i] << 16 | d[i + 1] << 8 | d[i + 2]).toString(16));
    return [...s]; };
  return 'EDGES ' + JSON.stringify({frame: [r.left, r.top, r.width, r.height],
    iw: w.innerWidth, ih: w.innerHeight, cv: [b.left, b.top, b.right, b.bottom],
    top: hex(x.getImageData(0, 0, W, 2).data), bottom: hex(x.getImageData(0, H - 2, W, 2).data),
    left: hex(x.getImageData(0, 0, 2, H).data), right: hex(x.getImageData(W - 2, 0, 2, H).data)});
})()"""


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_an_embedded_player_fills_its_frame_edge_to_edge(tmp_path, base, scheme):
    from PIL import Image
    steps = [{"js": EMBED % (EMBED_BOX + (scheme,))},
             {"waitFor": "(() => { const w = document.getElementById('frm').contentWindow;"
                         " return w.GLASS !== undefined && w.document.getElementById('s')"
                         ".textContent === 'live'; })()", "timeout": 30000},
             # past the page's start, its boot animation: the edges and
             # the screenshot read the console's frame (the page's __moyShown)
             {"waitFor": "document.getElementById('frm').contentWindow.__moyShown.last"
                         " === 'console'", "timeout": 30000},
             {"js": EDGES}, {"page": "embed"}]
    _out, js = web_e2e.run(tmp_path, "embed", "?demo=1", steps, base,
                           tmp_path / "chrome", scheme=scheme, boot_ms=30000,
                           device={"width": 1300, "height": 780, "dpr": 1, "mobile": False})
    st = _tagged(js, "EDGES")
    left, top, right, bottom = st["cv"]
    assert left <= 0 and top <= 0 and right >= st["iw"] and bottom >= st["ih"], st
    shot = Image.open(tmp_path / "shots_embed" / "embed.png").convert("RGB")
    x0, y0 = round(st["frame"][0]), round(st["frame"][1])
    x1, y1 = x0 + st["iw"] - 1, y0 + st["ih"] - 1
    lines = {"top": [(x, y0) for x in range(x0, x1 + 1)],
             "bottom": [(x, y1) for x in range(x0, x1 + 1)],
             "left": [(x0, y) for y in range(y0, y1 + 1)],
             "right": [(x1, y) for y in range(y0, y1 + 1)]}
    for edge, at in lines.items():
        own = set(st[edge])
        stray = {"%x" % (r << 16 | g << 8 | b) for r, g, b in map(shot.getpixel, at)} - own
        assert not stray, (edge, sorted(stray), st["frame"], st["iw"], st["ih"])
