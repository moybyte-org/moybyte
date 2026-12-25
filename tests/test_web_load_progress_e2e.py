"""On a slow link the page starts as a board does (page_core.html's THE
START): its first paint plays the boot animation while the console
downloads, holds the animation's last picture with the splash's bar filling
under it while the console is not ready, and hands the canvas to the
console, never before the animation has ended and never playing it twice.
Both ways a page boots: the page served whole (worker.js fetches the wasm)
and a board's loader (loader.html fetches the pack from its mirror, plays
the start itself and hands its clock and its bar to the page it writes),
each in the system Chrome through Playwright with the link throttled over
CDP. Each run prints its timings (`-s`).

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_load_progress_e2e.py -s
"""

import contextlib
import http.server
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

import web_e2e
from web_e2e import RUNNER

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome on a throttled link)")

# What the page shows now: [phase, words, the bar's permille, ms since the
# start's clock began, the start's frames (the loader's, then the page's),
# the console's, the glass, ms from the navigation to the start's clock].
# "loader" before the page is written, "page" while the start holds the
# canvas, "live" once the console has it.
SAMPLE = """() => {
  if (typeof START === 'undefined') { const s = document.getElementById('s'), st = self.moyStart;
    return ['loader', s ? s.textContent : '', st ? st.pm : -1,
            st ? Math.round(performance.now() - st.t0) : -1, st ? st.n : 0, 0, [0, 0],
            st ? Math.round(st.t0) : -1]; }
  const sh = window.__moyShown;
  return [START.holds ? 'page' : 'live', window.__moyLoading || '', START.pm,
          Math.round(performance.now() - START.t0), sh.boot, sh.console, [W, H],
          Math.round(START.t0)];
}"""

LINK = 400 * 1024           # bytes a second each way


@contextlib.contextmanager
def _serve(*extra):
    port = web_e2e.free_port()
    server = subprocess.Popen([sys.executable, "serve.py", str(port), "dist"] + list(extra),
                              cwd=RUNNER, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    base = "http://127.0.0.1:%d" % port
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/", timeout=1).read(64)
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                if server.poll() is not None:
                    pytest.fail("serve.py died on startup")
                time.sleep(0.1)
        yield base
    finally:
        server.terminate()
        server.wait(timeout=10)


def _watch(url, viewport=None, touch=False):
    """Every sample of what the page shows from `url` on a throttled link
    until the console has the canvas: [SAMPLE's list]."""
    from playwright.sync_api import sync_playwright
    seen = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            ctx = browser.new_context(viewport=viewport or {"width": 960, "height": 640},
                                      has_touch=touch, is_mobile=touch)
            page = ctx.new_page()
            cdp = ctx.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", {
                "offline": False, "latency": 40,
                "downloadThroughput": LINK, "uploadThroughput": LINK})
            page.goto(url, wait_until="commit")
            end = time.time() + 120
            while time.time() < end:
                try:
                    got = page.evaluate(SAMPLE)
                except Exception:       # noqa: BLE001 -- a document being written
                    got = None
                if got and (not seen or seen[-1][:6] != got[:6]):
                    seen.append(got)
                if got and got[0] == "live":
                    break
                time.sleep(0.03)
        finally:
            browser.close()
    return seen


def _timeline(seen, tag):
    """The start's story in `seen`, checked and printed: the first frame of
    the animation (the loader's where a loader played it), where the bar
    stood as it ended, the hand-over and the frames the start drew."""
    assert seen and seen[-1][0] == "live", seen[-6:]
    drew = [s for s in seen if s[0] != "live" and s[4] > 0]
    assert drew, ("the start drew nothing", seen[:6])
    assert all(s[5] == 0 for s in seen if s[0] != "live"), "the console showed under the start"
    first = drew[0][3]
    live = seen[-1]
    assert live[3] >= 3800, ("the console took the canvas before the animation ended", live)
    pms = [s[2] for s in seen if s[2] >= 0]
    assert pms == sorted(pms), ("the bar went back", pms)
    at_end = [s[2] for s in seen if s[0] != "live" and s[3] >= 3800]
    frames = max([s[4] for s in seen if s[0] == "loader"] or [0]) + live[4]
    page = [s[3] for s in seen if s[0] == "page"]
    print("\n%s: the start's clock began %d ms after the navigation; first start frame "
          "%d ms after it, animation ended at 3800 ms with the bar at %s/1000, page up "
          "at %s ms, console on the canvas at %d ms, %d start frames drawn" % (
              tag, drew[0][7], first, at_end[0] if at_end else "(ready)",
              page[0] if page else "-", live[3], frames))
    return at_end


def test_the_page_plays_the_start_while_the_console_downloads(tmp_path):
    web_e2e.require()
    with _serve() as base:
        seen = _watch(base + "/index.html")
    at_end = _timeline(seen, "page")
    loading = [s for s in seen if s[1].startswith("Loading the console")]
    assert len(set(s[2] for s in loading)) >= 3, ("the bar did not count the wasm's bytes", loading)
    assert all(s[2] <= 750 for s in loading), loading
    assert at_end and at_end[0] < 1000, ("a 400 KB/s link outlasts the animation", at_end)
    assert any(s[1] == "Starting the console" for s in seen), seen
    assert seen[-1][4] >= 150, ("the animation did not play through", seen[-1])


def test_a_board_s_loader_plays_the_start_and_the_page_goes_on(tmp_path):
    web_e2e.require("sync")
    store = tmp_path / "store"
    shutil.copytree(os.path.join(ROOT, "system_carts", "moybyte.star_catcher.moy"),
                    store / "moybyte.star_catcher.moy")
    web_e2e.warm_host_library()
    with _serve("--carts", str(store), "--loader") as base:
        seen = _watch(base + "/")
    loader = [s for s in seen if s[0] == "loader"]
    assert len(set(s[2] for s in loader)) >= 3, ("the loader's bar did not count the pack", loader)
    assert any(s[4] > 0 and s[3] < 1000 for s in loader), ("the loader's start was late", loader[:4])
    page = [s for s in seen if s[0] != "loader"]
    assert page and page[0][2] >= max(s[2] for s in loader), "the page's bar went back"
    assert page[0][3] >= loader[-1][3], "the page's start began its clock again"
    _timeline(seen, "loader")


@pytest.mark.parametrize("vp", [{"width": 390, "height": 844}, {"width": 844, "height": 390},
                                {"width": 1280, "height": 800}], ids=lambda v: "%dx%d" % (
                                    v["width"], v["height"]))
def test_the_start_draws_on_the_console_s_glass(tmp_path, vp):
    """A phone held either way and a desk: the start's glass is the one the
    console boots on, so the hand-over moves no pixel of the canvas."""
    web_e2e.require()
    with _serve() as base:
        seen = _watch(base + "/index.html", vp, vp["width"] < 1000)
    starts = {tuple(s[6]) for s in seen if s[0] == "page"}
    assert len(starts) == 1 and starts == {tuple(seen[-1][6])}, (starts, seen[-1])


def test_a_boot_whose_first_sign_in_meets_no_answer_asks_again(tmp_path):
    """A slow phone's first requests can meet a host still busy with its
    downloads: a sign-in that gets no answer at all is asked again, the
    page saying the boot's stage, and the console starts; it never says
    the console does not answer while the boot can still go on."""
    web_e2e.require()
    from playwright.sync_api import sync_playwright
    failed = []
    with _serve() as base, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 390, "height": 844})

            def drop(route):
                if len(failed) < 2:
                    failed.append(route.request.url)
                    route.abort("connectionreset")
                else:
                    route.continue_()
            ctx.route("**/auth", drop)
            page = ctx.new_page()
            page.goto(base + "/index.html", wait_until="commit")
            seen, end = [], time.time() + 60
            while time.time() < end:
                try:
                    got = page.evaluate(SAMPLE)
                except Exception:       # noqa: BLE001
                    got = None
                if got and (not seen or seen[-1][:2] != got[:2]):
                    seen.append(got)
                if got and got[0] == "live":
                    break
                time.sleep(0.05)
        finally:
            browser.close()
    assert len(failed) == 2, ("the sign-in was not asked again", failed, seen)
    assert seen and seen[-1][0] == "live", seen
    assert any(s[1] == "Loading your carts" for s in seen), seen
    assert not [s for s in seen if "does not answer" in s[1]], seen


def test_a_boot_whose_carts_do_not_come_whole_asks_again(tmp_path):
    """A pull of the carts that answers but does not come whole (a sealed
    record that does not open, a body cut short) is asked again: the console
    starts on its carts and edits one, never on an empty shelf that knows no
    cart (the T-Deck's two-writers check, 2026-12-19)."""
    web_e2e.require()
    from playwright.sync_api import sync_playwright
    cut, asked = [], []
    with _serve() as base, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 390, "height": 844})

            def half(route):
                asked.append(route.request.url)
                if not cut:
                    cut.append(route.request.url)
                    route.fulfill(status=200, content_type="application/json", body="{")
                else:
                    route.continue_()
            ctx.route("**/carts.json*", half)
            page = ctx.new_page()
            page.goto(base + "/index.html?dev=1", wait_until="commit")
            page.wait_for_function("window.__moyShown && window.__moyShown.console > 0",
                                   timeout=60000)
            page.evaluate("window.__moyEdited = null, "
                          "WORKER.postMessage({t: 'edit', cart: 'moybyte.coin_quest.moy'})")
            page.wait_for_function("window.__moyEdited != null", timeout=30000)
            edited = page.evaluate("window.__moyEdited")
        finally:
            browser.close()
    assert len(cut) == 1 and len(asked) >= 2, ("the carts were not asked again", asked)
    assert edited.startswith("editing "), edited


@contextlib.contextmanager
def _cutting(base, times):
    """A door to `base` that drops the first `times` downloads of the engine
    in the middle, as a board drops a client that took no bytes for
    MOY_HTTP_SEND_MS on a poor link: (its address, the sizes it sent)."""
    sent = []

    class Door(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self._pass(None)

        def do_POST(self):
            self._pass(self.rfile.read(int(self.headers.get("content-length") or 0)))

        def _pass(self, body):
            head = {k: v for k, v in self.headers.items() if k.lower() != "host"}
            try:
                r = urllib.request.urlopen(urllib.request.Request(
                    base + self.path, data=body, headers=head), timeout=30)
            except urllib.error.HTTPError as e:
                r = e
            data = r.read()
            self.send_response(r.status)
            for k, v in r.headers.items():
                if k.lower() not in ("content-length", "transfer-encoding", "connection"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            if "micropython.wasm" in self.path:
                if len(sent) < times:
                    data = data[:len(data) // 2]
                sent.append(len(data))
            self.wfile.write(data)
            self.close_connection = True

        def log_message(self, *_a):
            pass

    door = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % door.server_address[1], sent
    finally:
        door.shutdown()
        door.server_close()


def test_a_boot_whose_engine_breaks_off_asks_for_it_again(tmp_path):
    """The engine's download is most of a boot, and a board on a poor link
    drops it in the middle: the page asks again and starts, where it said
    "console crash" (guition_p4, 2026-12-24)."""
    web_e2e.require()
    from playwright.sync_api import sync_playwright
    with _serve() as base, _cutting(base, 2) as (door, sent), sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
            page.goto(door + "/index.html", wait_until="commit")
            page.wait_for_function("(window.__moyShown && window.__moyShown.console > 0)"
                                   " || window.__moyCrash", timeout=90000)
            crash = page.evaluate("window.__moyCrash || null")
        finally:
            browser.close()
    assert crash is None, crash
    assert len(sent) == 3 and sent[0] == sent[1] < sent[2], sent
