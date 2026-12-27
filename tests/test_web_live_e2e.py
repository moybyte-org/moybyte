"""A match in a real browser: the page a Zero serves plays a console.

The board is real C: the web terminal's host harness built with the live
socket and its radio over a UDP air (tests/test_live_link.py's twin), and
serve.py --board serves the bundle in front of it. The console is
test_espnow_link's on the same air, in real time on a thread of its own: it
announces the cart, offers, and simulates each frame the match lets it. The
page opens the cart, its Player brings the board's radio up through the live
socket, and both sides simulate one match, a Lua cart's and a Python one's
(the page's Python computes as a board's: tests/test_web_lockstep_floats.py).
The page's lobby shows the console's signal as the board's radio measured
it, and when the page goes (navigated away) the board says its goodbye for
it: the console sees it leave the game at once.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_live_e2e.py
"""

import hashlib
import json
import os
import random
import shutil
import sys
import threading
import time

import pytest

import web_e2e
from web_e2e import ROOT

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, str(ROOT / "tools"))

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

CARTS = ("Brick Siege Lua", "Brick Siege")


@pytest.fixture(scope="module")
def live_exe(tmp_path_factory):
    web_e2e.require("term", "signin")
    import test_moy_tty as T
    out = tmp_path_factory.mktemp("live")
    return T._build(out, extra=[os.path.join(T.NET, "moy_live.c"),
                                os.path.join(T.NET, "moy_link_host.c")],
                    defines=("MOY_NET_LIVE=1", "MOY_NET_LINK=1"))


class Console:
    """A console on the air, playing `cart`: test_espnow_link's link, polled
    and advanced every 16 ms with random held buttons."""

    def __init__(self, air, cart):
        import test_espnow_link as E
        from runtime.run import players as P
        self.P = P
        radio, wlan = E._FakeRadio(air, bytes.fromhex("020000000003")), \
            E._FakeWlan(bytes.fromhex("020000000003"))
        radio.wlan = wlan
        self.link = P.EspNowLink(board="tdeck", name="Deck", radio=radio, wlan=wlan,
                                 launch=lambda ws, title, path: True, on_end=self._ended)
        self.ended = None                # (monotonic time, why) of the match's end
        self.ws = E._Ws()
        self.cart = cart
        self.alive = True
        self.frames = 0
        self.stalls = 0
        self.t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        P, lk, ws = self.P, self.link, self.ws
        lk.start()
        lk.lobby_host(ws, self.cart, cart_id="", version=1)
        rng = random.Random(5)
        while self.alive:
            lk.poll(ws)
            if ws.netplay is None:
                lob = lk.lobby_info()
                if lob is not None and lob.has_guest and lob.guest_ready:
                    lk.lobby_start(ws)
            np = ws.netplay
            if np is not None:
                ws.input.down = {b for b in ("left", "right", "a") if rng.random() < 0.3}
                f = np.frame
                np.advance(P.mask_of(ws.input, P.CART_BUTTONS))
                if np.frame == f:
                    self.stalls += 1
                self.frames = np.frame
            time.sleep(0.016)

    def _ended(self, ws, title, why):
        if self.ended is None:
            self.ended = (time.monotonic(), why)

    def end(self):
        self.alive = False
        self.t.join(2)


@pytest.mark.parametrize("loader", [False, True], ids=["page", "loader"])
@pytest.mark.parametrize("cart", CARTS)
def test_a_page_a_zero_serves_plays_a_console(cart, loader, live_exe, tmp_path, monkeypatch):
    """`loader`: the board's root is the loader (an online console, the C3's),
    whose worker runs from the pack it fetched, not from the board's origin."""
    import gen_web_blob
    import test_live_link as L
    import test_moy_tty as T
    import test_web_term_e2e as W
    air = L.Air()
    monkeypatch.setenv("MOY_AIR", str(air.port))
    monkeypatch.setenv("MOY_AIR_MAC", "020000000001")
    monkeypatch.setenv("MOY_AIR_RSSI", "-58")
    root = W.tempfile.mkdtemp(prefix="moyl")
    page = None
    if loader:
        data, body = gen_web_blob.pack(gen_web_blob.collect(str(ROOT / "firmware" / "web_runner"
                                                                / "dist"))[0])
        page = (body.hex(), hashlib.sha256(data).hexdigest())
    host = T.Host(live_exe, W.pathlib.Path(root), page=page)
    store = host.tree / "sd" / "moybyte" / "carts"
    for src in sorted((ROOT / "system_carts").glob("*.moy")):
        shutil.copytree(src, store / src.name)
    server, base = W._serve(tmp_path, host.port, extra=["--loader"] if loader else [])
    console = Console(air, cart)
    console.t.start()
    st = ("window.__moyState().then(s => '%s ' + JSON.stringify({link: s.link, "
          "cart: s.cart, notice: s.notice, stats: s.link_stats, live: s.live && "
          "{opens: s.live.opens, drops: s.live.drops, up: s.live.up, down: s.live.down}}))")
    try:
        # The page joins the console's lobby as a kid does: the game's title
        # (Enter), its MULTIPLAYER row (down, Enter) opens the Multiplayer
        # screen, and the console's game, the row under Host a game once its
        # beacon is heard, is joined (down, Enter); the console then starts.
        keys = [{"key": "Enter"}, {"wait": 500}, {"key": "ArrowDown"}, {"wait": 300},
                {"key": "Enter"}, {"wait": 3000}, {"key": "ArrowDown"}, {"wait": 300},
                {"key": "Enter"}]
        steps = [{"waitFor": "window.__moyState().then(s => s.cart === %r)" % cart,
                  "timeout": 30000},
                 {"wait": 1000},
                 {"js": st % "OPEN"}] + keys + [
                 {"waitFor": "window.__moyState().then(s => s.link && s.link[2])",
                  "timeout": 30000},
                 {"wait": 4000},
                 {"js": st % "PLAYED"},
                 # the page goes: its pagehide ends the worker, and the
                 # socket with it, the browser still up
                 {"js": "setTimeout(() => { location.href = 'about:blank'; }, 0); 1"},
                 {"wait": 3000}]
        query = ("?dev=1&desktop=1&linkcheck=1&cart=" + cart.replace(" ", "%20")
                 + W._qr_fragment(host))
        out, js = web_e2e.run(tmp_path, "live_match", query, steps, base,
                              tmp_path / "chrome", boot_ms=30000)
        browsed = time.monotonic()
        played = W._tagged(js, "PLAYED")
        why = "\n%s\n-- console: frames %d stalls %d peers %s\n%s" % (
            js, console.frames, console.stalls, console.link.peers,
            W._sides(host, tmp_path, out))
        print("%s: page %s | console frames %d, stalled %d" % (
            cart, (played or {}).get("stats", {}).get("match"), console.frames, console.stalls))
        assert played and played["link"][2], "the match formed on the page" + why
        assert played["link"][3] > 60, "the page simulated the match" + why
        assert console.frames > 60, "the console simulated the match" + why
        assert played["stats"]["world_check"], "?linkcheck=1 armed the world check" + why
        assert played["stats"]["match"]["desync"] is None, "the checkpoints agreed" + why
        deck = [r for r in played["stats"]["peers"] if r[0] == "Deck"]
        assert deck and deck[0][4] == -58, "the console's signal as the board measured it" + why
        assert console.ended and console.ended[0] < browsed, \
            "the page's leaving ended the console's match before the browser closed" + why
        assert "left the game" in console.ended[1], console.ended[1] + why
    finally:
        console.end()
        server.terminate()
        host.end()
        air.close()
        shutil.rmtree(root, ignore_errors=True)


def _on_cue(cue, then, timeout=120.0):
    """A thread that runs `then` once the page asks `cue` (a web_e2e.Host)
    for /cue, which the steps do with `_cue`: what a test does to the board
    lands where the steps put it. A timer started at the board's first
    session races the page's boot, and on a busy machine it fired before the
    page had taken the state it compares against."""
    def wait():
        end = time.monotonic() + timeout
        while "/cue" not in cue.asked and time.monotonic() < end:
            time.sleep(0.05)
        if "/cue" in cue.asked:
            then()
    t = threading.Thread(target=wait, daemon=True)
    t.start()
    return t


def _cue(cue):
    """The step that cues `_on_cue`'s thread."""
    return {"js": "fetch(%r, {mode: 'no-cors'}).then(() => 1, () => 0)" % (cue.base + "/cue")}


def test_the_live_socket_comes_back_after_the_board_restarts(live_exe, tmp_path, monkeypatch):
    """The board resets under an open page: its sessions are gone, so it
    refuses the page's reopened socket with a 401 the browser cannot read.
    The page opens the next one in the clear, signs in on it again with the
    key it paired, and seals it, the page never loaded again; meanwhile it
    says it reconnects, and once the socket is back that it is live."""
    import test_live_link as L
    import test_moy_tty as T
    import test_web_term_e2e as W
    air = L.Air()
    monkeypatch.setenv("MOY_AIR", str(air.port))
    monkeypatch.setenv("MOY_AIR_MAC", "020000000001")
    root = W.tempfile.mkdtemp(prefix="moyl")
    host = T.Host(live_exe, W.pathlib.Path(root))
    store = host.tree / "sd" / "moybyte" / "carts"
    for src in sorted((ROOT / "system_carts").glob("*.moy")):
        shutil.copytree(src, store / src.name)
    server, base = W._serve(tmp_path, host.port)
    cue = web_e2e.Host(cors=True)
    restarted = []

    def reset():
        host.restart()
        restarted.append(time.monotonic())

    t = _on_cue(cue, reset)
    st = ("window.__moyState().then(s => '%s ' + JSON.stringify({stay: window.__stay || 0, "
          "opens: s.live && s.live.opens, drops: s.live && s.live.drops, "
          "said: window.__said}))")
    said = ("(window.__said = [], new MutationObserver(() => window.__said.push("
            "document.getElementById('s').textContent)).observe(document.getElementById('s'), "
            "{childList: true, characterData: true, subtree: true}), 1)")
    try:
        steps = [{"waitFor": "window.__moyState().then(s => s.live && s.live.opens >= 1)",
                  "timeout": 60000},
                 {"js": "(window.__stay = 1, 1)"}, {"js": said}, {"js": st % "BEFORE"},
                 _cue(cue),
                 {"waitFor": "window.__moyState().then(s => s.live && s.live.opens >= 2)",
                  "timeout": 90000},
                 {"waitFor": "document.getElementById('s').textContent === 'live'",
                  "timeout": 30000},
                 {"js": st % "AFTER"}]
        query = "?dev=1&desktop=1" + W._qr_fragment(host)
        out, js = web_e2e.run(tmp_path, "live_restart", query, steps, base,
                              tmp_path / "chrome", boot_ms=30000)
        t.join(5)
        before, after = W._tagged(js, "BEFORE"), W._tagged(js, "AFTER")
        why = "\n%s\n%s" % (js, W._sides(host, tmp_path, out))
        assert restarted, "the board never restarted" + why
        assert before and before["opens"] == 1, why
        assert after and after["opens"] >= 2 and after["drops"] >= 1, why
        assert after["stay"] == 1, "the page loaded again" + why
        assert "the console's connection dropped -- reconnecting..." in after["said"], why
        assert after["said"][-1] == "live", "it said so once the socket was back" + why
    finally:
        cue.stop()
        server.terminate()
        host.end()
        air.close()
        shutil.rmtree(root, ignore_errors=True)


# A cart whose frame holds the page's worker HOLD_MS once, three seconds in:
# a slow phone's cart launch or frame, past the page's LIVE_LOST_MS and short
# of the board's MOY_LIVE_IDLE_MS.
HOLD_MS = 4000
STALL_MAIN = """
held = false

function _update()
  if not held and time() > 3000 then
    held = true
    local stop = time() + %d
    while time() < stop do end
  end
end

function _draw()
  cls(held and 1 or 0)
end
""" % HOLD_MS


def test_a_frame_that_holds_the_worker_keeps_the_live_socket(live_exe, tmp_path,
                                                             monkeypatch):
    """What the board said while one frame held the worker was waiting
    unread, not missing: the page keeps its socket through the frame, and
    the board ends no session."""
    import json as _json
    import test_live_link as L
    import test_moy_tty as T
    import test_web_term_e2e as W
    air = L.Air()
    monkeypatch.setenv("MOY_AIR", str(air.port))
    monkeypatch.setenv("MOY_AIR_MAC", "020000000001")
    root = W.tempfile.mkdtemp(prefix="moyl")
    host = T.Host(live_exe, W.pathlib.Path(root))
    store = host.tree / "sd" / "moybyte" / "carts"
    for src in sorted((ROOT / "system_carts").glob("*.moy")):
        shutil.copytree(src, store / src.name)
    cart = store / "test.stall.moy"
    cart.mkdir()
    (cart / "main.lua").write_text(STALL_MAIN)
    (cart / "manifest.json").write_text(_json.dumps({
        "format": "moy-1", "version": 1, "title": "Stall", "id": "test.stall",
        "runtime": "lua", "main": "main.lua", "canvas": "320x240", "input": ["touch"],
        "moybyte": {"type": "game", "permissions": ["graphics", "input"]}}))
    server, base = W._serve(tmp_path, host.port)
    st = ("window.__moyState().then(s => '%s ' + JSON.stringify({cart: s.cart, "
          "opens: s.live && s.live.opens, drops: s.live && s.live.drops}))")
    try:
        steps = [{"waitFor": "window.__moyState().then(s => s.cart === 'Stall' && s.live "
                             "&& s.live.opens >= 1)", "timeout": 60000},
                 {"js": st % "BEFORE"},
                 {"wait": 3000 + HOLD_MS + 4000},
                 {"js": st % "AFTER"}]
        query = "?dev=1&desktop=1&cart=Stall" + W._qr_fragment(host)
        out, js = web_e2e.run(tmp_path, "live_stall", query, steps, base,
                              tmp_path / "chrome", boot_ms=30000)
        before, after = W._tagged(js, "BEFORE"), W._tagged(js, "AFTER")
        why = "\n%s\n%s" % (js, W._sides(host, tmp_path, out))
        assert before and after, why
        assert after["drops"] == before["drops"] and after["opens"] == before["opens"], why
        live = [ln for ln in host.log().splitlines() if ln.startswith("LIVE ")]
        last = dict(kv.split("=") for kv in live[-1].split()[1:])
        page, idle, send, cut, err = last["ends"].split(",")
        # one socket, which only the browser's own end at the run's close ended
        assert last["sessions"] == "1" and (idle, send, cut, err) == ("0",) * 4, \
            "the board ended a session (%s)%s" % (last["ends"], why)
    finally:
        server.terminate()
        host.end()
        air.close()
        shutil.rmtree(root, ignore_errors=True)


def test_the_terminal_of_a_page_a_zero_serves_rides_the_live_socket(
        live_exe, tmp_path, monkeypatch):
    """A board with the live socket serves its page's shell on it
    (native/moy_tty/moy_tty_live.c): the Terminal's keys and the shell's
    bytes cross the one socket the page holds, its exit says the status,
    and after the board restarts under it the socket comes back and Enter
    opens a new face on it, what is typed while it connects its first line."""
    import test_live_link as L
    import test_web_term_e2e as W
    air = L.Air()
    monkeypatch.setenv("MOY_AIR", str(air.port))
    monkeypatch.setenv("MOY_AIR_MAC", "020000000001")
    root = W.tempfile.mkdtemp(prefix="moyl")
    host = W._board(live_exe, W.pathlib.Path(root))
    server, base = W._serve(tmp_path, host.port)
    restarted = []

    def reset():
        """The board restarts once the page's second face is up."""
        end = time.monotonic() + 180
        while time.monotonic() < end:
            try:
                st = host.stats()
            except (IndexError, ValueError, OSError):
                st = {}
            if st.get("sessions") == "2" and st.get("live") == "1":
                time.sleep(1.0)
                host.restart()
                restarted.append(time.monotonic())
                return
            time.sleep(0.1)

    t = threading.Thread(target=reset, daemon=True)
    t.start()
    live = ("window.__moyState().then(s => '%s ' + JSON.stringify({opens: s.live && s.live.opens, "
            "drops: s.live && s.live.drops}))")
    at_once = ("(%s.forEach(key => ['keydown', 'keyup'].forEach(t => "
               "cv.dispatchEvent(new KeyboardEvent(t, {key: key, bubbles: true})))), 1)"
               % json.dumps(["Enter", *"echo back-$((6*7))", "Enter"]))
    try:
        steps = ([W._until(W._SHELL), W._lines("OPEN"), {"js": live % "LIVE1"}]
                 + W._typed("echo zero-$((6*7))") + [{"key": "Enter"}, W._says("zero-42"),
                                                     W._lines("ECHO")]
                 + W._typed("exit 5") + [{"key": "Enter"}, W._says("[the shell exited 5]"),
                                         W._lines("EXIT"), {"key": "Enter"},
                                         W._until(W._SHELL),
                                         W._until("ln => ln.includes('was lost')", 90000), W._lines("LOST"),
                                         {"waitFor": "window.__moyState().then(s => "
                                          "s.live && s.live.opens >= 2)", "timeout": 90000},
                                         {"js": at_once}, W._says("back-42"),
                                         W._lines("BACK"), {"js": live % "LIVE2"}])
        out, js = W._play(tmp_path, "term_live", base, steps, after=W._qr_fragment(host))
        t.join(5)
        why = "\n%s\n%s" % (js, W._sides(host, tmp_path, out))
        assert "zero-42" in "\n".join(W._tagged(js, "ECHO")), why
        assert "[the shell exited 5]" in "\n".join(W._tagged(js, "EXIT")), why
        assert W._tagged(js, "LIVE1")["opens"] == 1, why
        assert restarted, "the board never restarted" + why
        assert "back-42" in "\n".join(W._tagged(js, "BACK")), why
        assert W._tagged(js, "LIVE2")["opens"] >= 2, why
    finally:
        server.terminate()
        host.end()
        air.close()
        shutil.rmtree(root, ignore_errors=True)


def test_a_store_change_the_page_did_not_make_reaches_it_at_once(
        live_exe, tmp_path, monkeypatch):
    """The board says on the live socket that its store changed under the
    page (native/moy_net/moy_live.c, THE HINTS: an SSH session's command
    here), and the page pulls it at once: the new cart is on its shelf. The
    page signs in and asks on the socket alone (THE SIGN-IN, THE REQUESTS):
    its boot's pulls, and the pull the hint asks for."""
    import test_live_hints as H
    import test_live_link as L
    import test_web_term_e2e as W
    air = L.Air()
    monkeypatch.setenv("MOY_AIR", str(air.port))
    monkeypatch.setenv("MOY_AIR_MAC", "020000000001")
    root = W.tempfile.mkdtemp(prefix="moyl")
    host = W._board(live_exe, W.pathlib.Path(root))
    server, base = W._serve(tmp_path, host.port)
    cue = web_e2e.Host(cors=True)
    synced = []

    def other():
        """A shell writes a new cart once the page has said BEFORE."""
        H.shell_writes(host, "pushed.moy/main.lua", "function _draw() cls(3) end")
        synced.append(time.monotonic())

    t = _on_cue(cue, other)
    st = ("window.__moyState().then(s => '%s ' + JSON.stringify({hints: s.hints, "
          "opens: s.live && s.live.opens, reqs: s.live && s.live.reqs}))")
    try:
        steps = [{"waitFor": "window.__moyState().then(s => s.live && s.live.opens >= 1)",
                  "timeout": 60000},
                 {"js": st % "BEFORE"}, _cue(cue),
                 {"waitFor": "window.__moyState().then(s => s.hints && s.hints.pulls >= 1)",
                  "timeout": 60000},
                 {"js": st % "AFTER"},
                 {"js": "(pzAsk(), 1)"},
                 {"waitFor": "Promise.resolve((window.__moyCarts || []).some("
                             "n => n.startsWith('pushed')))", "timeout": 10000},
                 {"js": "'CARTS ' + JSON.stringify(window.__moyCarts)"}]
        query = "?dev=1&desktop=1" + W._qr_fragment(host)
        out, js = web_e2e.run(tmp_path, "live_store", query, steps, base,
                              tmp_path / "chrome", boot_ms=30000)
        t.join(5)
        why = "\n%s\n%s" % (js, W._sides(host, tmp_path, out))
        before, after = W._tagged(js, "BEFORE"), W._tagged(js, "AFTER")
        assert synced, "the shell never wrote" + why
        assert before["hints"]["pulls"] == 0, why
        assert after["hints"]["s"] >= 1 and after["hints"]["pulls"] >= 1, why
        assert before["reqs"] >= 3 and after["reqs"] > before["reqs"], why
        assert any(n.startswith("pushed") for n in W._tagged(js, "CARTS")), why
    finally:
        cue.stop()
        server.terminate()
        host.end()
        air.close()
        shutil.rmtree(root, ignore_errors=True)


PAGE_MAC, DECK_MAC = bytes.fromhex("020000000001"), bytes.fromhex("020000000003")
# Two walks of a free console's probe list (moy_match.h, THE CHANNEL: a channel
# a PROBE_EVERY beacon ticks, twelve channels): the first can pass the page's
# channel before its radio is up.
PROBE_WALK_MS = 2 * 3 * 12 * 400


class PartyConsole:
    """A console on the air playing Moy Party Pack's protocol on port 42
    (tests/fixtures/partypack.moy): `host`, it beacons MPH and keeps what it
    hears; a guest, it says MPJ every 1.2 s, as the cart does. Its station
    is free (on no AP), as a T-Deck off Wi-Fi is."""

    def __init__(self, air, host):
        import test_espnow_link as E
        from runtime.run import players as P
        radio, wlan = E._FakeRadio(air, DECK_MAC), E._FakeWlan(DECK_MAC)
        radio.wlan = wlan
        self.wlan = wlan
        self.link = P.EspNowLink(board="tdeck", name="Deck", radio=radio, wlan=wlan,
                                 launch=lambda ws, title, path: True)
        self.host = host
        self.heard = []
        self.alive = True
        self.t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        lk = self.link
        assert lk.open_port(42) == 0
        said = 0.0
        while self.alive:
            lk.poll()
            now = time.monotonic()
            if now - said >= (0.3 if self.host else 1.2):
                said = now
                lk.port_send(42, b"MPH\x00\x00DECK" if self.host else b"MPJ\x03DECK")
            while True:
                r = lk.port_take(42)
                if r is None or isinstance(r, int):
                    break
                self.heard.append((bytes(r[0]), bytes(r[1])))
            time.sleep(0.016)

    def from_page(self, tag):
        return [b for mac, b in self.heard if mac == PAGE_MAC and b[:3] == tag]

    def end(self):
        self.alive = False
        self.t.join(2)


@pytest.mark.parametrize("page_hosts", [False, True], ids=["deck_hosts", "page_hosts"])
@pytest.mark.parametrize("ch", [1, 6], ids=["ch1", "ch6"])
def test_party_pack_on_a_page_a_zero_serves_meets_a_console(page_hosts, ch, live_exe, tmp_path,
                                                            monkeypatch):
    """Moy Party Pack on the page and on a console: the page's host lists
    the console's MPJ and answers it, and the console's host hears the
    page's MPJ. `ch`: the board's station's channel, which the console off
    Wi-Fi must find."""
    import test_live_link as L
    import test_moy_tty as T
    import test_web_term_e2e as W
    air = L.Air()
    air.ch = ch
    monkeypatch.setenv("MOY_AIR", str(air.port))
    monkeypatch.setenv("MOY_AIR_MAC", PAGE_MAC.hex())
    monkeypatch.setenv("MOY_AIR_CH", str(ch))
    root = W.tempfile.mkdtemp(prefix="moyp")
    host = T.Host(live_exe, W.pathlib.Path(root))
    store = host.tree / "sd" / "moybyte" / "carts"
    for src in sorted((ROOT / "system_carts").glob("*.moy")):
        shutil.copytree(src, store / src.name)
    shutil.copytree(ROOT / "tests" / "fixtures" / "partypack.moy", store / "partypack.moy")
    server, base = W._serve(tmp_path, host.port)
    console = PartyConsole(air, host=not page_hosts)
    console.t.start()
    cart = "Moy Party Pack"
    st = ("window.__moyState().then(s => '%s ' + JSON.stringify({cart: s.cart, "
          "notice: s.notice, error: s.cart_error, stats: s.link_stats}))")
    try:
        role = [] if page_hosts else [{"key": "ArrowDown"}, {"wait": 300}]
        # The consent card ("Talk to nearby consoles") answered Open, as a
        # person does the first time (Open is right of No), then the role.
        steps = [{"waitFor": "window.__moyState().then(s => !!(s.card && "
                             "/nearby/.test(s.card.lines.join(' '))))", "timeout": 30000},
                 {"wait": 500}, {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"},
                 {"wait": 300}, {"key": "Enter"},
                 {"waitFor": "window.__moyState().then(s => s.cart === %r && !s.card)" % cart,
                  "timeout": 30000},
                 {"wait": 1500}] + role + [{"key": "z"}, {"wait": PROBE_WALK_MS},
                                           {"js": st % "PARTY"}]
        query = "?dev=1&desktop=1&cart=" + cart.replace(" ", "%20") + W._qr_fragment(host)
        out, js = web_e2e.run(tmp_path, "party", query, steps, base, tmp_path / "chrome",
                              boot_ms=30000)
        party = W._tagged(js, "PARTY")
        assert party and party["cart"] == cart and not party.get("error"), js
        why = "\n%s\n-- console heard %s on ch %d, peers %s\n%s" % (
            js, console.heard[:12], console.wlan.ch, console.link.peers,
            W._sides(host, tmp_path, out))
        print("party %s ch%d: console heard %d frames, %s" % (
            "page hosts" if page_hosts else "deck hosts", ch, len(console.heard),
            sorted(set(b[:3] for _m, b in console.heard))))
        if page_hosts:
            mpc = [b for b in console.from_page(b"MPC") if b[3:9] == DECK_MAC]
            assert console.from_page(b"MPH"), "the console heard the page's host" + why
            assert mpc, "the page's host listed the console and answered it" + why
        else:
            assert console.from_page(b"MPJ"), "the console's host heard the page join" + why
    finally:
        console.end()
        server.terminate()
        host.end()
        air.close()
        shutil.rmtree(root, ignore_errors=True)
