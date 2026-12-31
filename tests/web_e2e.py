"""What the browser end-to-end suites need, and what an absence MEANS.

The `tests/test_web_*_e2e.py` suites are the only checks in the tree that
drive the HOSTED CONSOLE -- the wasm head a visitor to moybyte.com touches,
and the same page a board serves over WiFi -- in a real browser. All are gated
on `MOYBYTE_WEB_E2E` because they cost a Chrome window and a couple of
minutes, and the first two used to carry their own copy of the same
prerequisite ladder (chrome, node, a dist/ new enough to have the thing under
test) with a bare `pytest.skip` at every rung.

The skip is RIGHT on a bench: a laptop with no emsdk build is a bench fact, not
a regression, and failing there would only teach people to stop running the
suite. In CI that same skip INVERTS into the hazard it was protecting against
-- a job that asks for these suites and then skips every one of them is a green
check that proves nothing, which is exactly how the compiled-vs-compiled raster
check was absent from every runner for months (tests/unix_mp.py's docstring).

So the absence is loud in the shape this repo already uses for the desktop
MicroPython (`MOYBYTE_REQUIRE_UNIX_MP`), the moy_flush harness
(`MOYBYTE_REQUIRE_MOY_FLUSH`) and the baked web bundle
(`MOYBYTE_REQUIRE_WEB_BUNDLE`): warn locally, FAIL under `CI` or
`MOYBYTE_REQUIRE_WEB_E2E`. Note the two switches are not the same one --
`MOYBYTE_WEB_E2E` asks for the suite to RUN, this one says a prerequisite for
it is a broken job rather than a missing toolchain.

The dist/ probes are STALENESS probes, and they are per-feature on purpose: a
build from before the pin prompt can still prove the sync loop, and reporting
it as unable to would be a false red on the half that works.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from net_ports import free_port  # noqa: F401 -- each suite's serve.py port

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "firmware" / "web_runner"
DIST = RUNNER / "dist"
DIST_SITE = RUNNER / "dist_site"            # build.sh --site: the site's, with the shell
CHROME = os.environ.get("MOY_CHROME", "google-chrome")

BUILD = "firmware/web_runner/build.sh"

# Feature -> (is it in this dist?, what its absence is). Every probe reads a
# file out of dist/, so `missing()` never reaches them without one.
FEATURES = {
    "sync": (lambda: "syncPump" in (DIST / "worker.js").read_text(),
             "dist/worker.js predates the sync client"),
    "store": (lambda: (DIST / "moy_store.mjs").exists(),
              "dist/ predates the browser store (no moy_store.mjs)"),
    # The apps' private folders as a sync root (the store takes the VM's
    # registry, which has it), and the worker's `open`.
    "apps": (lambda: ("roots_json" in (DIST / "worker.js").read_text()
                      and 'm.t === "open"' in (DIST / "worker.js").read_text()),
             "dist/ predates the apps root (no registry from the VM, or no "
             "open message in the worker)"),
    # The sign-in: the page's pairing prompt and the browser's end of the
    # crypto (native/moy_net/moy_seal_web.c) in the wasm.
    "signin": (lambda: ("__moySignIn" in (DIST / "index.html").read_text()
                        and "moy_sw_hello" in (DIST / "micropython.mjs").read_text()),
               "dist/ predates the sign-in (no pairing prompt, or no moy_sw_* in the wasm)"),
    # #194. Two halves, both of which can be stale on their own: the page has
    # to carry the report card, and the WASM has to carry the frozen converter.
    # A dist/ with the first and not the second imports nothing and says so in
    # a way that reads exactly like a broken feature.
    "p8": (lambda: ("__moyReport" in (DIST / "index.html").read_text()
                    and b"p8_writer" in (DIST / "micropython.wasm").read_bytes()),
           "dist/ predates the PICO-8 drop (no report card, or the frozen "
           "console has no p8 converter in it)"),
    # #41/#53: the firmware strip and the one link surface it hands off to.
    # Page-side only -- nothing about updating the board that serves this page
    # lives in the wasm, so the .wasm is not part of this probe.
    "update": (lambda: "__moyLinkLost" in (DIST / "index.html").read_text(),
               "dist/index.html predates the firmware strip (#41/#53)"),
    # #124: the worker's carts pump, the page's file question, and the
    # frozen bridge in the wasm -- three halves that go stale separately.
    "carts": (lambda: ("cartsPump" in (DIST / "worker.js").read_text()
                       and "pkSend" in (DIST / "index.html").read_text()
                       and b"carts_link" in (DIST / "micropython.wasm").read_bytes()),
              "dist/ predates Get Carts in the browser (no carts pump, no file "
              "question, or no carts_link frozen in the wasm)"),
    # A Zero's Get Carts: the worker asks the board's /official, and the
    # frozen bridge has the board's link.
    "official": (lambda: ("/official" in (DIST / "worker.js").read_text()
                          and b"BoardCarts" in (DIST / "micropython.wasm").read_bytes()),
                 "dist/ predates a Zero's Get Carts (no /official in the worker, "
                 "or no BoardCarts frozen in the wasm)"),
    # The first-run theme and the start option: the page reads the scheme and
    # hands it to the worker, and the frozen console has to know both.
    "firstrun": (lambda: ("moyScheme" in (DIST / "index.html").read_text()
                          and b"start_edit" in (DIST / "micropython.wasm").read_bytes()),
                 "dist/ predates the first-run theme and the start option"),
    # The web terminal: the page's socket pump, and a face of the board's
    # shell frozen into the wasm the boards bake.
    "term": (lambda: ("termPump" in (DIST / "worker.js").read_text()
                      and b"link_want" in (DIST / "micropython.wasm").read_bytes()),
             "dist/ predates the board-served Terminal (no term pump, or no link face)"),
    # Music (#251): the worker's media reads, and the media service with its
    # browser face frozen into the wasm.
    "media": (lambda: ("mediaGet" in (DIST / "worker.js").read_text()
                       and b"media_link" in (DIST / "micropython.wasm").read_bytes()),
              "dist/ predates Music in the browser (no media reads, or no media_link "
              "frozen in the wasm)"),
    # A backup kept on this computer (#480): the worker's end of it, and the
    # Backups page's browser half frozen into the wasm.
    "backup": (lambda: ("backupPoll" in (DIST / "worker.js").read_text()
                        and b"backup_link" in (DIST / "micropython.wasm").read_bytes()),
               "dist/ predates backups in the browser (no backup in the worker, or no "
               "backup_link frozen in the wasm)"),
    # The browser's microphone: the page's probe and stream, and the frozen
    # page link that makes it the driver's producer.
    "mic": (lambda: ("micProbe" in (DIST / "index.html").read_text()
                     and b"MicLink" in (DIST / "micropython.wasm").read_bytes()),
            "dist/ predates the browser's microphone (no micProbe in the page, or no "
            "MicLink frozen in the wasm)"),
    # The page's account of what its canvas shows: the boot animation's
    # frames or the console's (page_core.html's `__moyShown`).
    "bootshown": (lambda: "__moyShown" in (DIST / "index.html").read_text(),
                  "dist/ predates the page's __moyShown"),
    # The boot chime with the page's start (chime.js, page_core.html's THE CHIME).
    "chime": (lambda: "__moyChime" in (DIST / "index.html").read_text(),
              "dist/ predates the page's boot chime"),
    # The site's console runs the shell itself (build.sh --site, dist_site/).
    "site_shell": (lambda: ((DIST_SITE / "micropython.wasm").exists()
                            and b"neofetch" in (DIST_SITE / "micropython.wasm").read_bytes()),
                   "no dist_site/ with the shell in it -- build it with %s --site" % BUILD),
    # ...and its WASI commands: the worker's command engine, and the
    # adapter's rows exported from the site's wasm.
    "site_wasi": (lambda: ((DIST_SITE / "worker.js").exists()
                           and "moyCommand" in (DIST_SITE / "worker.js").read_text()
                           and "moy_web_cmd_row" in (DIST_SITE / "micropython.mjs").read_text()),
                  "dist_site/ predates WASI commands in the browser -- build it with "
                  "%s --site" % BUILD),
}


def missing(*features):
    """Every unmet prerequisite, as ready-to-print lines. Empty means ready."""
    out = []
    if shutil.which(CHROME) is None:
        out.append("no %s on PATH -- install Google Chrome, or point "
                   "MOY_CHROME at a Chromium binary" % CHROME)
    if shutil.which("node") is None:
        out.append("no node on PATH -- browsershot.mjs drives Chrome over the "
                   "DevTools Protocol with node 22's own WebSocket client")
    if not (DIST / "index.html").exists():
        out.append("no built firmware/web_runner/dist -- run %s (it clones "
                   "emsdk, ~1.7GB, the first time)" % BUILD)
        return out                  # every probe below reads a file in dist/
    for name in features:
        probe, why = FEATURES[name]
        if not probe():
            out.append("%s -- rebuild it with %s" % (why, BUILD))
    return out


def require(*features):
    """Ready to drive a real browser, or a LOUD absence."""
    import pytest                   # lazy, to match tests/unix_mp.py

    problems = missing(*features)
    if not problems:
        return
    text = "\n".join(["the browser end-to-end run did not happen:", ""]
                     + ["  - " + p for p in problems])
    if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_WEB_E2E"):
        pytest.fail(text + "\n\nMOYBYTE_WEB_E2E asked for this suite, so a "
                    "missing prerequisite here is a broken job and not a bench "
                    "fact: a run that skips every browser check is a green "
                    "tick over an untested hosted console.")
    warnings.warn(UserWarning(text), stacklevel=2)
    pytest.skip("browser e2e prerequisites missing (see the warning above)")


_WARM = [False]


def warm_host_library():
    """Compile the host's one native library now, in the test process.

    `serve.py --carts` runs the real `moy_webhost`, whose transport loads the
    library `runtime/host/host_native.py` compiles (`.build/host/moyhost-<hash>.so`).
    A cold cache -- a CI checkout, or any source edit -- costs seconds of C
    compiling, and under xdist several servers start together: the first
    compiles while the rest wait on its lock, which is longer than the 5 s a
    twin is given to answer. The build is content-addressed and locked, so
    asking here once makes every server start on a warm cache."""
    if _WARM[0]:
        return
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from runtime import host_native
    host_native.build()
    _WARM[0] = True


class Host:
    """A static host over `{path: bytes}`, with or without CORS, that writes
    down every path it was asked for. A single range (`bytes=a-b`) answers
    206 with those bytes and is written down in `ranges`, as GitHub Pages
    answers one; a preflight (OPTIONS) is refused with 405, as Pages refuses
    it, and written down in `preflights` -- a page that needed one could not
    have read the host. `referer` False refuses a request that names its
    page (a Referer) with an empty 403, as SomaFM's stations refuse one from a
    github.io or localhost page, and writes it down in `refused`.

    A station in `icy` ({path: (metaint, body with its metadata, name)})
    answers a request asking for its ICY metadata (`Icy-MetaData: 1`) with
    that body and its `icy-metaint` and `icy-name`, which the page can read
    where `expose`; with CORS it answers the preflight that asking makes, as
    Radio Paradise's do. `asked_icy` writes down whether each GET asked."""

    def __init__(self, cors, referer=True, expose=False):
        self.files = {}
        self.icy = {}
        self.asked_icy = []
        self.asked = []
        self.ranges = []
        self.preflights = []
        self.refused = []
        host = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_OPTIONS(self):
                host.preflights.append(self.path)
                if cors and host.icy:
                    self.send_response(204)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Headers", "Icy-MetaData")
                else:
                    self.send_response(405)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                host.asked.append(path)
                ask = self.headers.get("Icy-MetaData") == "1"
                host.asked_icy.append((path, ask))
                icy = host.icy.get(path) if ask else None
                if icy is not None and not (not referer and self.headers.get("Referer")):
                    metaint, body, name = icy
                    self.send_response(200)
                    if cors:
                        self.send_header("Access-Control-Allow-Origin", "*")
                    if expose:
                        self.send_header("Access-Control-Expose-Headers", "icy-metaint, icy-name")
                    self.send_header("icy-metaint", str(metaint))
                    self.send_header("icy-name", name)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if not referer and self.headers.get("Referer"):
                    host.refused.append((path, self.headers.get("Referer")))
                    self.send_response(403)
                    if cors:
                        self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = host.files.get(path)
                m = re.match(r"bytes=(\d+)-(\d+)$", self.headers.get("Range") or "")
                if body is not None and m:
                    a, b = int(m.group(1)), int(m.group(2))
                    host.ranges.append((path, a, b))
                    part = body[a:b + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, len(body)))
                    body = part
                else:
                    self.send_response(200 if body is not None else 404)
                if cors:
                    self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body or b"")))
                self.end_headers()
                if body:
                    self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def serve(site, port, *more):
    """serve.py over a static `site` (the page's own host), and its base URL;
    `more` its other arguments."""
    import pytest
    p = subprocess.Popen([sys.executable, "serve.py", str(port), str(site), *more],
                         cwd=RUNNER, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    base = "http://127.0.0.1:%d" % port
    for _ in range(50):
        try:
            urllib.request.urlopen(base + "/index.html", timeout=1).read(64)
            return p, base
        except OSError:
            if p.poll() is not None:
                pytest.fail("serve.py died on startup")
            time.sleep(0.1)
    p.terminate()
    pytest.fail("serve.py never answered")


def lan_address():
    """This machine's address on its network (not loopback), or None: a page
    there is not a secure context, as a dev server on the LAN is not."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if ip.startswith("127.") else ip


# What the page's audio played: a tap on its output after the sink
# (page_core.html, THE SINK) into `window.__pcm`, counting the blocks that
# carried sound, the loudest sample, and the zero crossings (a 1 kHz tone
# crosses zero about 2,000 times a second of what sounded, at the context's
# rate, which the console's output is made at). A context runs only after a
# gesture: a scenario without one launches Chrome with AUTOPLAY.
PCM_SPY = """(() => {
  const sp = actx.createScriptProcessor(4096, 1, 1);
  window.__pcm = {frames: 0, peak: 0, n: 0, cross: 0, last: 0, rate: actx.sampleRate};
  sp.onaudioprocess = (e) => {
    const d = e.inputBuffer.getChannelData(0), p = window.__pcm;
    let any = false;
    for (let i = 0; i < d.length; i++) {
      const v = Math.round(d[i] * 32768);
      if (!v) continue;
      any = true; p.n++; p.peak = Math.max(p.peak, Math.abs(v));
      if ((v < 0) !== (p.last < 0) && p.last) p.cross++;
      p.last = v;
    }
    if (any) p.frames++;
  };
  audioOut.connect(sp); sp.connect(actx.destination);
  window.__spy = sp;
  return 'spying';
})()"""
AUTOPLAY = {"MOY_CHROME_ARGS": json.dumps(["--autoplay-policy=no-user-gesture-required"])}


# How long a step may wait for what it waits on: the browser lane runs ten
# Chromes beside a preflight's builds, where a console that answers in a
# second on a quiet machine takes twenty. A ceiling costs nothing when the
# signal comes; one that runs out fails the scenario (browsershot's strict).
CEILING_MS = 60000


# A step that waits until the page has painted a console frame (the page's
# frame clock, HUD.last): the canvas is sized and shows the console, which
# "live" does not yet mean.
DRAWN = {"waitFor": "typeof HUD !== 'undefined' && HUD.last > 0"}


def shown(cond):
    """A step that holds until the state `s` makes `cond` (a JS expression)
    true and the console has drawn two frames since, which the page has
    then had an animation frame to put on its canvas: what a probe of the
    canvas's pixels reads is the console as `cond` left it."""
    return {"waitFor": "window.__moyState().then(s => { if (!(%s)) { window.__shownAt = null; "
                       "return false; } if (window.__shownAt == null) window.__shownAt = s.frames; "
                       "return s.frames >= window.__shownAt + 2 && new Promise(ok => "
                       "requestAnimationFrame(() => requestAnimationFrame(() => ok(true)))); })"
                       % cond}


def ceilinged(steps):
    """`steps` with every waitFor's, tab's and file chooser's ceiling at
    least CEILING_MS."""
    out = []
    for st in steps:
        if "waitFor" in st or "tab" in st or st.get("choose"):
            st = dict(st, timeout=max(st.get("timeout") or 0, CEILING_MS))
        out.append(st)
    return out


def told(text):
    """browsershot's output without the worker's line of timings a second,
    which bury what a page that never started said."""
    return "\n".join(ln for ln in text.splitlines() if "[moy worker] step " not in ln)


def run(tmp_path, name, query, steps, base, profile, env=None, boot_ms=15000,
        device=None, scheme=None, ua=None, init=None, timezone=None):
    """One browsershot scenario against `base` in the Chrome profile
    `profile`: (its stdout, every `js` step's value in order). `device` is
    browsershot's phone/tablet shape ({"width", "height", "dpr", "mobile"});
    `scheme` the browser's prefers-color-scheme ("dark" or "light"); `ua`
    its user agent; `init` script run before every document it loads;
    `timezone` the browser's time zone, an IANA name. The
    scenario is strict, its ceilings `ceilinged`: a waitFor that runs out
    fails the run at that step."""
    path = tmp_path / ("%s.json" % name)
    scenario = {"query": query, "boot_ms": boot_ms,
                "steps": ceilinged(steps), "strict": True}
    if device:
        scenario["device"] = device
    if scheme:
        scenario["scheme"] = scheme
    if ua:
        scenario["ua"] = ua
    if init:
        scenario["init"] = init
    if timezone:
        scenario["timezone"] = timezone
    path.write_text(json.dumps(scenario))
    r = subprocess.run(
        ["node", "browsershot.mjs", str(path), str(tmp_path / ("shots_" + name))],
        cwd=RUNNER, env=dict(os.environ, MOY_BASE=base, MOY_PROFILE=str(profile),
                             **(env or {})),
        capture_output=True, text=True, timeout=300)
    out = told(r.stdout)
    failed = [ln for ln in out.splitlines() if ln.startswith(("STEP FAILED", "boot -> "))
              or "waitFor ran out" in ln]
    assert r.returncode == 0, "browsershot %s failed:\n%s\n...\n%s\n%s" % (
        name, "\n".join(failed), out[-4000:], r.stderr[-500:])
    js = [json.loads(j) for j in re.findall(r"js -> (.*)$", r.stdout, re.M)]
    return r.stdout, js


def get_carts_taps(n=3):
    """Where a tap lands on Get Carts' 320x240 handheld pages, as the browser
    draws them: `cards` the centres of the first `n` cards of the shelf's
    first group (the games, by name), `verb` the cart page's one button (Get) and
    `agree` the licence page's I agree, each read off the page the app's
    host draws; the browser draws in the theme's fonts, which a host
    workstation installs into this process first."""
    import tempfile
    sys.path.insert(0, str(ROOT / "tests"))
    from cart_store_fixtures import MemNet, Repo
    from runtime import cart_index, host_app
    repo = Repo("https://mit.example/carts", "Test carts")
    for i in range(n):
        repo.add("c%d" % i, runtime="lua", modules=())

    def centre(r):
        return [r[0] + r[2] // 2, r[1] + r[3] // 2]
    with tempfile.TemporaryDirectory() as d:
        ws = host_app.build_workstation(os.path.join(d, "carts"))
        cart_index.save_sources(os.path.join(d, "carts"), [repo.url("index.json")])
        ws.cart_net = MemNet(repo.routes())
        app = ws.app("getcarts")
        ws.spine.open_app(app)
        for _ in range(60):
            ws.mark_dirty()
            ws.frame(1 / 30)
            if app.phase == "list":
                break
        for _ in range(3):
            ws.mark_dirty()
            ws.frame(1 / 30)
        assert app.phase == "list" and len(app.rows) == n, app.phase
        cv = ws.sys_canvas
        assert (cv.w, cv.h, app.desk) == (320, 240, False)
        host = app.page_host()
        cards = [centre(host.box(app._card_id(r))) for r in app.rows]

        def shown(phase):
            app._go(phase)
            for _ in range(3):
                ws.mark_dirty()
                ws.frame(1 / 30)
        app.cur = app.rows[0]
        shown("cart")
        verb = centre(host.box("get"))
        app.lic = [{"path": "x", "licence": {"name": "Its licence"}}]
        shown("licence")
        agree = centre(host.box("agree"))
        app.lic = None
        return {"cards": cards, "verb": verb, "agree": agree}


# JS functions for a step that drives the console and must see what it did:
# `taken()` resolves once the console has taken every input sent so far --
# the page's queue (`q`, posted to the worker on the page's next animation
# frame) flushed, then the state read behind it, and a frame stepped past
# that state with no input left queued (the state's `steps` and `queued`:
# a frame takes a gesture's press and release in frames of their own,
# web_input.frame_cut) -- and `press(code)` sends a key's press and release
# and resolves on `taken()`. A walk that reads the state to choose its
# next key reads what the last key did, however slow the frames come.
TAKEN_JS = ("function taken() { return new Promise(function (ok) { (function flushed() { "
            "if (q.length) return requestAnimationFrame(flushed); "
            "window.__moyState().then(function (s0) { (function stepped() { "
            "window.__moyState().then(function (s1) { "
            "if (s1.steps > s0.steps && !s1.queued) return ok(); "
            "setTimeout(stepped, 50); }); })(); }); })(); }); }")
# The step that holds until the console has taken every input sent so far.
TAKEN = {"waitFor": TAKEN_JS + "; taken().then(function () { return true; })"}
PRESS_JS = TAKEN_JS + ("; function press(c) { send({type: 'kd', code: c, mods: 0}); "
                       "return new Promise(function (ok) { setTimeout(function () { "
                       "send({type: 'ku', code: c, mods: 0}); taken().then(ok); }, 120); }); }")


def menu_pick(text, enter=True):
    """Steps that open the console's system menu (its key, `super`), walk
    its highlight to the row that reads `text` (a key a few frames apart,
    as a hand presses it) and, with `enter`, choose it
    with a real Enter -- a user's gesture, which the page's asks need
    (page_core.html, THE ASKS). A js step's value is "MENU <rows>"."""
    walk = ("window.__moyState().then(s => { var m = s.edit.menu || [], i = m.indexOf(%s), "
            "d = i - (s.edit.menu_at || 0); if (i < 0) return 'MENU ' + JSON.stringify(m); "
            "var c = d > 0 ? 275 : 274; return new Promise(function (ok) { "
            "(function step(k) { if (k >= Math.abs(d)) return ok('MENU ' + JSON.stringify(m)); "
            "send({type: 'kd', code: c, mods: 0}); setTimeout(function () { "
            "send({type: 'ku', code: c, mods: 0}); setTimeout(function () { step(k + 1); }, 120); "
            "}, 120); })(0); }); })" % json.dumps(text))
    steps = [{"js": "cv.focus(), send({type: 'super'}), 'menu'"},
             {"waitFor": "window.__moyState().then(s => s.edit.sysmenu)", "timeout": 5000},
             {"js": walk}, {"wait": 400}]
    if enter:
        steps.append({"key": "Enter"})
    return steps


def settings_row(key, enter=True):
    """Steps that walk Settings' focus down to the row whose key is `key`
    (the state's `settings.focus`: a row's own key, `update_online`), its
    section's row chosen on the way, a key a few frames apart, and, with
    `enter`, choose it. A js step's value is "ROW <the focused key>"."""
    from runtime.system.settings_rows import SECTIONS, SEC_OF
    order = list(SECTIONS[SEC_OF[key]][2])

    def walk(to):
        # beside the list (a wide window) Right goes into the section, then
        # Up or Down by the rows' order
        return {"js": "(function () { %s; var to = %s, order = %s; return new Promise(function (ok) { "
                      "(function step(k) { window.__moyState().then(function (s) { "
                      "var f = (s.settings || {}).focus || '', i = order.indexOf(f), n = order.indexOf(to); "
                      "if (f === to || k > 40) return ok('ROW ' + JSON.stringify(f)); "
                      "press(n < 0 || i >= 0 && i < n || !/section$/.test(f) && i < 0 ? 275 : i > n ? 274 : 273)"
                      ".then(function () { step(k + 1); }); }); })(0); }); })()"
                      % (PRESS_JS, json.dumps(to), json.dumps(order))}
    steps = [{"waitFor": "window.__moyState().then(s => s.stack.includes('settings'))",
              "timeout": 10000}, {"wait": 600}]
    if SEC_OF[key] != "general":
        steps += [walk(SEC_OF[key] + "/section"), {"wait": 400}, {"key": "Enter"}, {"wait": 600}]
    steps += [walk(key), {"wait": 400}]
    if enter:
        steps.append({"key": "Enter"})
    return steps


def settled(cond):
    """A step that holds until the state `s` makes `cond` (a JS expression)
    true and the console drew no frame for 300 ms: it has taken the last key
    and has nothing left to draw, where `shown` waits for frames to come."""
    return {"waitFor": "(async () => { const a = await window.__moyState(); "
                       "await new Promise(r => setTimeout(r, 300)); const s = await window.__moyState(); "
                       "return a.frames === s.frames && (%s); })()" % cond}


def page_stop(key):
    """Steps that walk the focus of the page in front down to the stop whose key
    is `key` (the state's `input.stop`, the key the page gives the row), so a
    row that moves is still found. A js step's value is "STOP <the focused
    key>"."""
    walk = ("(function () { %s; return new Promise(function (ok, no) { (function step(k) { "
            "window.__moyState().then(function (s) { var f = s.input.stop; "
            "if (f === %s) return ok('STOP ' + f); "
            "if (k > 60) return no('no stop ' + %s + ', at ' + f); "
            "press(275).then(function () { step(k + 1); }); }); })(0); }); })()"
            % (PRESS_JS, json.dumps(key), json.dumps(key)))
    return [settled("true"), {"js": walk}]


def name_a_theme(name):
    """Steps from the desk to a theme of one's own, as a person makes it: in
    Theme and wallpaper the next accent, which makes the look `custom`, then "Keep as
    a theme" with `name` typed as one-shot typed keys, each its own event, and
    ENTER as one more, the last event before the next draw. They end once the
    store's far end (the page's OPFS, or the board) holds what the name
    wrote. The last two js steps' values: the page's status word, and "THEME
    <the state's theme>"."""
    typed = "%s.split('').forEach(c => send({type: 'key', code: c.charCodeAt(0)})), 'typed'"
    return ([settled("s.stack.includes('desk')")] + menu_pick("Settings") + settings_row("appearance")
            + page_stop("accent")
            + [{"key": "ArrowRight"}, settled("s.theme.name === 'custom'")]
            + page_stop("name_ask")
            + [{"key": "Enter"}, settled("s.input.stop === 'name'"), {"shot": "name_open"},
               {"js": typed % json.dumps(name)}, TAKEN,
               {"js": "window.__moyState().then(s => { window.__n0 = s.sync.acked; return 'acked'; })"},
               {"js": "send({type: 'key', code: 13}), 'enter'"},
               settled("s.theme.name === %s" % json.dumps(name)),
               # a batch taken since ENTER, none on its way, and none for
               # longer than the sweep's 1 s pump
               {"waitFor": "(async () => { const a = await window.__moyState(); "
                           "await new Promise(r => setTimeout(r, 1500)); "
                           "const s = await window.__moyState(); return a.sync.acked > window.__n0 "
                           "&& !s.sync.busy && s.sync.acked === a.sync.acked; })()"},
               {"shot": "named"}, {"js": "document.getElementById('s').textContent"},
               {"js": "window.__moyState().then(s => 'THEME ' + JSON.stringify(s.theme))"}])
