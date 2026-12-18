"""The browser page's start (page_core.html's THE START) on the pages that
embed it, in Chrome.

  * The project site's hero (site/build.py's CONSOLE_JS) starts the console
    in a frame it sizes once the player says what it needs, which resizes the
    page's glass on its first frames. The boot animation plays through that,
    to its end, from the player's first paint, in a desktop shape with no
    gesture inside the player (its AudioContext held suspended, as desktop
    Chrome's autoplay gate holds it) and in a phone's shape, on a fresh
    profile and again on the same profile's second visit.
  * The hero's stills (site/build.py's capture_stills) are shot once the
    canvas shows the console again: the page's `__moyShown` says the boot
    animation drew its frames first and the console drew the last.
  * A page of another origin that played the start first hands its clock
    over in the address (`?startat=<epoch ms>`, or the older
    `?start=<ms>`, with `&startpm=<pm>`): the player's start goes on from
    there, whenever its own clock began, and takes no clock that does not
    hold, nor a `start` a reload carries.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_boot_anim_e2e.py

Env-gated like its siblings (`tests/web_e2e.py`).
"""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest

import web_e2e
from web_e2e import DIST, ROOT

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

# Desktop Chrome's autoplay gate, which headless Chrome does not keep: the
# page's AudioContext stays suspended, whatever resumes it, as one does in a
# frame no gesture reached.
NO_GESTURE = ("(() => { const A = window.AudioContext; if (!A) return;"
              " window.AudioContext = class extends A {"
              " constructor(o) { super(o); super.suspend(); }"
              " resume() { return Promise.resolve(); } }; })()")
DESKTOP = {"width": 1400, "height": 1000, "dpr": 1, "mobile": False}
PHONE = {"width": 390, "height": 844, "dpr": 3, "mobile": True}
# At 60 frames a second the animation's 3.8 s are about 230 frames; one that
# ended on a resize drew none or one.
FULL = 150

FRAME = "document.querySelector('#stage iframe')"
SHOWN = ("(() => { const f = %s; const w = f && f.contentWindow;"
         " return 'SHOWN ' + JSON.stringify({shown: w.__moyShown, glass: [w.W, w.H],"
         " audio: w.actx ? w.actx.state : null}); })()" % FRAME)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The project site's page built from this tree, its player this tree's
    dist/, served from a port of its own."""
    web_e2e.require("bootshown")
    out = tmp_path_factory.mktemp("site")
    r = subprocess.run([sys.executable, "site/build.py", "--out", str(out), "--no-stills",
                        "--firmware", str(out / "none")],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    shutil.rmtree(out / "player", ignore_errors=True)
    shutil.copytree(DIST, out / "player")
    p, base = web_e2e.serve(out, web_e2e.free_port())
    try:
        yield base
    finally:
        p.terminate()
        p.wait(timeout=10)


def _hero(tmp_path, site, profile, device, tag):
    """Start the hero's console as a visitor does (a click on its still,
    which is no gesture here) and read what its canvas showed once it shows
    the console."""
    steps = [{"js": "document.getElementById('still').click(); 'started'"},
             {"waitFor": "(() => { const f = %s; const s = f && f.contentWindow.__moyShown;"
                         " return !!s && s.last === 'console'; })()" % FRAME,
              "timeout": 60000},
             {"js": SHOWN}]
    out, js = web_e2e.run(tmp_path, tag, "index.html", steps, site, profile,
                          boot_ms=500, device=device, scheme="dark",
                          init=NO_GESTURE if device is DESKTOP else None)
    for j in js:
        if isinstance(j, str) and j.startswith("SHOWN "):
            return json.loads(j[6:])
    pytest.fail("the hero's player never showed the console:\n" + out[-3000:])


@pytest.mark.parametrize("device", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_heros_console_plays_the_boot_animation_on_every_visit(tmp_path, site, device):
    profile = tmp_path / "chrome"
    for visit in ("first", "second"):
        st = _hero(tmp_path, site, profile, device, visit)
        assert st["shown"]["boot"] >= FULL, (visit, st)
        assert st["shown"]["console"] > 0, (visit, st)
        if device is DESKTOP:
            assert st["audio"] == "suspended", ("the desk's page held no sound", st)


def test_the_stills_show_the_console(tmp_path):
    """The site build's own capture, from this tree's player: it waits for the
    console's picture and checks it is the one shot (capture_stills exits the
    build otherwise), and the boot animation drew before it."""
    web_e2e.require("bootshown")
    sys.path.insert(0, str(ROOT / "site"))
    try:
        import build as site_build
    finally:
        sys.path.remove(str(ROOT / "site"))
    site_build.capture_stills(str(DIST), str(tmp_path / "media"))
    for name, _scheme in site_build.STILLS:
        assert (tmp_path / "media" / ("console-%s.png" % name)).stat().st_size > 0
    # The same capture with what the page drew before the shot read back.
    shown = ("'SHOWN ' + JSON.stringify(window.__moyShown)")
    steps = [{"js": site_build.STILL_TAKE},
             {"waitFor": site_build.STILL_WAIT, "timeout": 20000},
             site_build.STILL_SHOT, {"js": shown}]
    p, base = web_e2e.serve(DIST, web_e2e.free_port())
    try:
        _out, js = web_e2e.run(tmp_path, "still", site_build.STILL_QUERY, steps, base,
                               tmp_path / "chrome", boot_ms=60000, scheme="dark")
    finally:
        p.terminate()
        p.wait(timeout=10)
    st = json.loads(next(j[6:] for j in js if isinstance(j, str) and j.startswith("SHOWN ")))
    assert st["last"] == "console" and st["boot"] >= FULL, st


# What the start took, read as the page's scripts have run (before any word
# from the worker moves its bar).
START_READ = ("document.addEventListener('DOMContentLoaded', function () {"
              " window.__start0 = {t0: START.t0, pm: START.pm, clock: PT() - START.t0,"
              " wall: Date.now()}; })")
# A browser whose frame clock starts a second late: performance.now() reads
# 1 s less than it would.
LATE = ("(() => { const real = performance.now.bind(performance);"
        " performance.now = () => real() - 1000; })();")
START_SAID = "'START ' + JSON.stringify(window.__start0)"


def _start(tmp_path, tag, query, steps=(), init=""):
    web_e2e.require("bootshown")
    p, base = web_e2e.serve(DIST, web_e2e.free_port())
    try:
        _out, js = web_e2e.run(tmp_path, tag, "index.html?" + query,
                               [{"js": START_SAID}, *steps], base, tmp_path / "chrome",
                               boot_ms=500, scheme="dark", init=init + START_READ)
    finally:
        p.terminate()
        p.wait(timeout=10)
    return [json.loads(j[6:]) for j in js if isinstance(j, str) and j.startswith("START ")]


def test_a_framing_page_hands_over_its_clock_and_its_bar(tmp_path):
    """The clock reads 2.5 s in at the document's time origin, the bar from
    the page's; the same address reloaded takes no clock."""
    reload = [{"js": "location.reload(); 'reloading'"},
              {"waitFor": "!!window.__start0 && window.__start0.t0 >= 0", "timeout": 20000},
              {"js": START_SAID}]
    first, again = _start(tmp_path, "handed", "start=2500&startpm=300", reload)
    assert (first["t0"], first["pm"]) == (-2500, 300), first
    assert again["t0"] >= 0 and again["pm"] < 300, again


def _ms():
    return int(time.time() * 1000)


@pytest.mark.parametrize("late", [False, True], ids=["on_time", "late_clock"])
def test_a_framing_page_hands_over_its_wall_clock(tmp_path, late):
    """?startat= is the start's moment 0 on the wall clock: the player's clock
    reads Date.now() - startat, also where its own clock started a second
    late (which ?start= alone replays) and where a ?start= says otherwise."""
    at = _ms() - 2500
    (st,) = _start(tmp_path, "wall", "startat=%d&start=100&startpm=300" % at,
                   init=LATE if late else "")
    assert abs(st["clock"] - (st["wall"] - at)) < 50 and st["clock"] >= 2500, st
    assert st["pm"] == 300, st
    if late:
        (old,) = _start(tmp_path, "late", "start=2500", init=LATE)
        assert old["clock"] < 2500 - 500, ("the late clock no longer shows", old)


@pytest.mark.parametrize("startat", ["ahead", "stale", "soon", "Infinity", ""])
def test_a_wall_clock_that_does_not_hold_is_not_taken(tmp_path, startat):
    """Ahead of the page's clock past the rounding, behind it past the
    animation and its slack, or not a number: no clock, and a ?start= beside
    it is not taken either."""
    v = {"ahead": _ms() + 5000, "stale": _ms() - 20000}.get(startat, startat)
    (st,) = _start(tmp_path, "badwall", "startat=%s&start=2500&startpm=500" % v)
    assert st["clock"] < 1000 and st["pm"] < 500, st


@pytest.mark.parametrize("start", ["-5", "soon", "Infinity", "13801", ""])
def test_a_clock_that_does_not_hold_is_not_taken(tmp_path, start):
    """Not a number, negative, or past the animation and its slack
    (MoyBoot.DURATION + START_SLACK): the start runs from its own first paint."""
    (st,) = _start(tmp_path, "bad", "start=%s&startpm=500" % start)
    assert st["t0"] >= 0 and st["pm"] < 500, st
