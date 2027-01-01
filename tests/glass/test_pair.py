# Map (grep -n a name to jump there):
#   _console                        the console peer's dev channel, by tools/board.py
#   _partner_tap_game               a tap through the peer's game view
#   test_the_page_plays_a_match_against_a_console  a match, the page against a console
#   test_party_pack_on_the_page_and_on_a_console_meet  Moy Party Pack across page and console
#   test_a_file_beams_from_the_console_to_the_page_and_back  a file beamed each way
#   test_a_cart_beams_from_the_page_to_the_console  a cart beamed to the console's shelf
#   test_a_cart_beams_between_two_zeros_pages  a cart each way between two Zeros' pages
#   test_moy_mesh_on_the_page_and_on_a_tdeck_talk_over_lora  Moy Mesh over LoRa
"""The pair stage: a Zero and a console, both in the pass, after both
boards' own suites (tools/board_pass.py). The Zero is the suite's board
(MOYBYTE_GLASS_BOARD), the console its peer (MOYBYTE_GLASS_PEER,
MOYBYTE_GLASS_PEER_PORT), driven through tools/board.py.

  A MATCH. The console hosts a Lua cart's and a Python cart's lobby with the
  world check armed (`link check on`, `link host`), the page the Zero serves
  opens the same cart with it armed too (`?linkcheck=1`) and joins it as a
  person does (#350's lobby): past the title to its Multiplayer row, then the
  console's game on the Multiplayer screen. The console starts once its guest
  is ready; the match plays MATCH_HOLD_S more, both report checkpoints and
  no desync, the page's live socket never drops and no notice of the link
  shows on its screen. Each side's lobby rows show the other's signal: the
  page's the one its Zero's radio measured the console at, the console's
  the Zero's own. Then the page goes (navigated away): its Zero says its
  goodbye for it, and the console's match ends at once.

  MOY PARTY PACK. The Zero's page and the console run Moy Party Pack (a
  Lua cart talking on the radio link's port 42, not a match): one hosts, the
  other joins as a guest, and the host sees its guest join -- the console's
  host hears the page's MPJ, or the page's host answers the console's with
  its MPC -- once the console off Wi-Fi has found the channel the Zero's
  station pins the page to.

  TWO ZEROS. Where the peer is a Zero too, its page and the board's beam a
  cart to each other, each over its own Zero's radio.

  MOY MESH OVER LORA. The Zero's service on the board takes the console's
  Moy Mesh setup, and a direct message goes each way between the two
  radios, the Zero's typed into its window on the page, each acknowledged
  by the other node.
"""

import ast
import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

import glass
from glass import check, needs, peer_needs
from glass.test_web import (CARTS, MATCH_CARTS, MATCH_HOLD_S, MESH_CART, MESH_ID, MESH_SVC, Z,
                            _bench_over, _browse, _dm, _folder_of, _needs_password, _service_switch,
                            _mirrored, _pack, _svc_look, _tagged, _until, card_up, held, mirror,
                            sign_in, zero)
from on_glass import ROOT
import push_cart

# Moy Mesh's setup, the prefs both nodes must share to hear each other
# (mesh.lua's setup: the region, the modem preset, the slot, the hop limit and
# the channels), read off the T-Deck and given to the Zero's service.
MESH_SETUP = ("region", "preset", "slot", "hops", "channels")


MESH_ROWS = ("(lambda s: dict((k, s.prefs.rows('moymesh').get(k, None)) for k in %r) "
             "if s else None)(__import__('zero_host').SERVICES[0])")


TDECK_MESH = "ws.run.player.app_ctx.prefs.get(%r)"


def _tdeck_mesh(key):
    return _partner_py(TDECK_MESH % key)


def _tdeck_lua(src):
    err = _partner_py("ws.run.player.lua.exec(%r, 'test')" % src)
    assert err is None, "the T-Deck's window: %s" % err


def _mesh_on_zero(zero, prefs):
    """Moy Mesh into the Zero's store, asking for `autostart`, its prefs
    `prefs` (a key whose value is None taken off, so it holds no row the
    peer lacks) and no consent record, so the page's first run of it asks
    its first-run question (the Zero keeps the record a page answers); the
    board reset, until its service holds the radio."""
    with zero.repl(clean=False) as r:
        dst = CARTS + "/moymesh.moy"
        _bench_over(zero, r, dst)
        r.mkdirs(dst)
        for f in sorted(os.listdir(MESH_CART)):
            data = (MESH_CART / f).read_bytes()
            if f == "manifest.json":
                m = json.loads(data)
                if "autostart" not in m["moybyte"]["permissions"]:
                    m["moybyte"]["permissions"].append("autostart")
                data = json.dumps(m).encode()
            r.write(dst + "/" + f, data)
        r.run("import json, moy_docs as D\ns = D.load_system(%r)\n"
              "c = s.get('consent')\nif isinstance(c, dict):\n    c.pop(%r, None)\n"
              "D.save_system(s, %r)\nm = {}\nfor ns, t in D.load_prefs(%r):\n"
              "    if ns == %r:\n        m = D.parse_settings(t)\n"
              "for k, v in json.loads(%r).items():\n"
              "    if v is None:\n        m.pop(k, None)\n    else:\n        m[k] = v\n"
              "D.save_prefs_file(%r, D.settings_text(m), %r)"
              % (CARTS, MESH_ID, CARTS, CARTS, MESH_ID, json.dumps(prefs), MESH_ID, CARTS))
        _service_switch(r, MESH_ID, True)
    _until("the Zero's service holds the radio", lambda: _svc_look(zero)[3], 60, every=5)


def _console(board, port, *args, timeout=180):
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "board.py"), board]
                         + list(args) + ["--port", port],
                         capture_output=True, text=True, timeout=timeout, cwd=str(ROOT))
    assert run.returncode == 0, "board.py %s %s: %s" % (board,
        " ".join(args), (run.stdout + run.stderr)[-1500:])
    return run.stdout


def _console_py(board, port, expr, timeout=60):
    out = _console(board, port, "py", expr, "--timeout", str(timeout), timeout=timeout + 60)
    return ast.literal_eval(out.strip().splitlines()[-1].split(" -> ", 1)[1])


def _partner(*args, timeout=180):
    return _console(glass.PEER, glass.PEER_PORT, *args, timeout=timeout)


def _partner_py(expr, timeout=60):
    return _console_py(glass.PEER, glass.PEER_PORT, expr, timeout)


def _partner_shelf(expr):
    """`expr` over the peer's shelf as its store holds it, read again first
    (`CartManager.synced`): an entry whose folder a removal took is no cart a
    `run` opens, and a folder the shelf never read is one a push still owes."""
    _partner_py("len(ws.carts.synced() or ())")
    return _partner_py(expr)


@contextlib.contextmanager
def _on_partner(carts):
    """The host's cart folders `carts` on the peer for the block, then the
    peer at its desk and each taken off, whatever failed before that. One the
    peer had no folder of is marked (push_cart.MARK), and only a marked one is
    taken off, here or by the peer's next session after a killed suite."""
    pushed, failed = [], []
    try:
        for cart in carts:
            had = _partner_py("%r in __import__('os').listdir(str(ws.carts_root))" % cart.name)
            _partner("push", str(cart))
            if had is not False:
                continue
            pushed.append(cart.name)
            files = {n: str(cart / n) for n in push_cart.cart_files(str(cart))}
            _partner_py("ws._g['_mark'](str(ws.carts_root).rstrip('/') + %r, %r, %r)"
                        % ("/" + cart.name, push_cart.MARK,
                           dict(push_cart.said(cart.name), holds=push_cart.holds(files))))
        yield
    finally:
        for args in [("desk",)] + [("remove", "--pushed", f) for f in pushed]:
            try:
                _partner(*args)
            except (AssertionError, subprocess.TimeoutExpired) as exc:
                failed.append(str(exc))
        assert not failed, "the %s was not given back: %s" % (glass.PEER, failed)


def _version(manifest):
    """The `version` of a manifest's bytes, None where there are none."""
    try:
        return json.loads(manifest).get("version") if manifest else None
    except ValueError:
        return None


@pytest.fixture(scope="module")
def match_carts(zero):
    """The match's carts on both sides as this tree has them: each pushed
    where it is not there or is another version, and taken back after. A
    store keeps a test fixture it was seeded before the fixtures left the
    images (Brick Siege Lua), and such a copy predates the title menu the
    page goes past; the Zero's own copy is written back at the end (a new
    folder goes by the module's give-back)."""
    _needs_password(zero)
    kept = {}
    try:
        with zero.repl() as r:
            for title in MATCH_CARTS:
                src = _folder_of(title)
                dst = CARTS + "/" + src.name
                if dst in zero.before_tree:
                    if _version(r.read(dst + "/manifest.json")) == _version(
                            (src / "manifest.json").read_bytes()):
                        continue
                    kept[dst] = {p: r.read(p) for p, size in r.tree(dst).items() if size >= 0}
                    r.remove(dst)
                r.put_folder(str(src), dst)
        mine = dict((title, _version((_folder_of(title) / "manifest.json").read_bytes()))
                    for title in MATCH_CARTS)
        shelf = dict(_partner_shelf(
            "[(c.get('title'), c.get('version')) for c in ws.carts.all]"))
        for title in MATCH_CARTS:
            assert shelf.get(title, mine[title]) == mine[title], (
                "the %s holds %s at version %s, this tree %s" % (
                    glass.PEER, title, shelf.get(title), mine[title]))
        with _on_partner([_folder_of(t) for t in MATCH_CARTS if t not in shelf]):
            yield
    finally:
        if kept:
            with zero.repl() as r:
                for dst, files in kept.items():
                    r.remove(dst)
                    for p, data in sorted(files.items()):
                        r.mkdirs(p.rsplit("/", 1)[0])
                        r.write(p, data)


# The page's way into a console's lobby from a cart's title menu: the title,
# its Multiplayer row (the second; moybyte.lobby()), then, once the host's
# game is listed under Host a game, that row. Enter is the run button and the
# arrows the d-pad on every surface (runtime/run/host_api.py's DESK_KEYS).
TO_LOBBY = [{"key": "Enter"}, {"wait": 800}, {"key": "ArrowDown"}, {"wait": 500},
            {"key": "Enter"}, {"wait": 1500}]
# A host's lobby on the page's link, listed for HOST_SETTLED_MS on end: a
# peer whose state is 3, hosting. A free host probing the page's channel is
# listed for its one tick and goes home unless it heard the page there
# (moy_match.h, THE CHANNEL); a host still listed past the peers' 2 s life
# has stayed, and its row is there when Join is pressed.
HOST_SETTLED_MS = 3000
HOST_LISTED = ("window.__moyState().then(function (s) { var l = s.link_stats; "
               "var on = !!(l && l.peers && l.peers.some(function (p) { "
               "return p[3] == 3; })); var t = performance.now(); "
               "if (!on) { window.__hostSince = 0; return false; } "
               "if (!window.__hostSince) { window.__hostSince = t; } "
               "return t - window.__hostSince >= %d; })" % HOST_SETTLED_MS)
# How long the console waits for its guest, and how often it looks.
JOIN_S, LOOK_S = 150, 2.0


def _start_when_ready(out, stop):
    """The console's half of the lobby, beside the page's browser: it looks
    at its lobby until the page has joined and is ready, then starts the
    match (`link start`). `out` gets the lobby it last saw and what the
    start said."""
    end = time.monotonic() + JOIN_S
    out["looks"] = looks = []
    while not stop.is_set() and time.monotonic() < end:
        st = _partner_py("(lambda s: (s['channel'], s['rx'], s['peers'], s['lobby']))"
                         "(ws.link.stats())")
        lob = out["lobby"] = st[3]
        looks.append(st[:3])
        if lob and lob.get("has_guest") and lob.get("guest_ready"):
            out["start"] = _partner("tail", "3", "--send", "link start",
                                    "--grep", "LINK|REMOTE")
            return
        stop.wait(LOOK_S)


@needs("headless")
@peer_needs("console", "lua")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("cart", MATCH_CARTS)
def test_the_page_plays_a_match_against_a_console(zero, mirror, match_carts, cart, tmp_path):
    """The console hosts the cart's lobby with the world check armed; the
    page the board serves opens the same cart with it armed too and joins
    that lobby through the cart's Multiplayer row; the console starts, the
    match plays its frames for MATCH_HOLD_S more, and neither side finds its
    checkpoints apart. The page's live socket stays up all the while, and
    the page shows no notice of its link."""
    _needs_password(zero)
    _partner("tail", "1", "--send", "link check on", "--grep", "LINK|REMOTE")
    _partner("tail", "2", "--send", "link host " + cart, "--grep", "LINK|REMOTE")
    host = _partner_py("ws.link.stats()['lobby']")
    assert host and host["role"] == "host", "the %s hosts %s: %s" % (glass.PEER, cart, host)
    seen, stop = {}, threading.Event()
    starter = threading.Thread(target=_start_when_ready, args=(seen, stop), daemon=True)
    try:
        state = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify("
                 "{link: s.link, cart: s.cart, stats: s.link_stats, notice: s.notice_up, "
                 "live: s.live && {opens: s.live.opens, drops: s.live.drops, "
                 "rtt: s.live.rtt}}); })")
        steps = sign_in(zero) + [
            {"waitFor": "window.__moyState().then(function (s) { return !!s.cart; })",
             "timeout": 120000},
            {"wait": 2000},
        ] + TO_LOBBY + [
            {"waitFor": HOST_LISTED, "timeout": 90000},
            {"key": "ArrowDown"}, {"wait": 300}, {"key": "Enter"},
            {"js": state % "JOINED"},
            {"waitFor": "window.__moyState().then(function (s) { return !!(s.link && "
                        "s.link[2] && s.link[3] > 600); })", "timeout": 180000},
            {"js": state % "FORMED"},
            {"wait": MATCH_HOLD_S * 1000},
            {"js": state % "PLAYED"},
        ]
        query = "?dev=1&desktop=1&linkcheck=1&cart=" + cart.replace(" ", "%20")
        starter.start()
        out = _browse(zero, zero.url, steps, tmp_path / "match", query=query, check=False)
        stop.set()
        starter.join(timeout=JOIN_S + 120)
        (tmp_path / "match.log").write_text(out)
        with zero.quiet() as r:
            # The relay's frames: sent for the page, heard for it, refused.
            air = r.eval("__import__('moy_net').live_stats()[4:7]")
        joined, formed, page = (_tagged(out, t) for t in ("JOINED", "FORMED", "PLAYED"))
        deck = _partner_py("ws.link.stats()")
        # THE GOODBYE: the page goes, and its Zero says so for it.
        # live_stats(): how each socket ended (MOY_LIVE_END_*), then the goodbyes said
        with zero.quiet() as r:
            before = r.eval("__import__('moy_net').live_stats()[18:24]")
        zero.browser().leave()
        left = time.monotonic()
        _until("the %s's match ended once the page went" % glass.PEER,
               lambda: _partner_py("ws.link.stats()['match'] is None"), 20, every=0.5)
        gone_s = time.monotonic() - left
        with zero.quiet() as r:
            after = r.eval("__import__('moy_net').live_stats()[18:24]")
        *ends, said = (n - m for n, m in zip(after, before))
    finally:
        stop.set()
        _partner("tail", "1", "--send", "link leave", "--grep", "LINK|REMOTE")
        _partner("leave")
    pm, dm = (page or {}).get("stats", {}).get("match"), deck.get("match")
    print("%s %s against %s: page %s | %s %s" % (zero.name, cart, glass.PEER, pm,
                                                 glass.PEER, dm))
    assert "start" in seen, ("the page joined the %s's lobby: %s; its channel, rx and "
                             "peers %s; the page's %s; the board's frames out, in and "
                             "refused %s (%s)" % (
        glass.PEER, seen.get("lobby"), seen.get("looks"), joined and joined.get("stats"),
        air, tmp_path / "match.log"))
    assert page and page["link"][2] and pm, "the match formed on the page:\n" + out[-2000:]
    assert dm, "the match formed on the %s: %s" % (glass.PEER, deck)
    live, rtt = page["live"], page["live"]["rtt"]
    if rtt:
        med, p90 = Z.rtt(rtt)
        zero.take("zero live rtt median in a match", med, rtt)
        print("the live socket in the match: opens %d, drops %d, echo median %.1f ms, "
              "p90 %.1f ms" % (live["opens"], live["drops"], med, p90))
    assert page["stats"]["world_check"] and deck["world_check"], "both armed the world check"
    assert pm["checks"] >= 10 and dm["checks"] >= 10, (pm, dm)
    assert pm["desync"] is None and dm["desync"] is None, (pm, dm)
    assert live["drops"] == formed["live"]["drops"], "the live socket dropped in the match"
    assert not page["notice"], "a notice over the match: %s" % (page["notice"],)
    # The relay's signal: each side's row of the other carries one, a real
    # dBm reading, never a stand-in.
    theirs = [r for r in page["stats"]["peers"] if r[1] != "web"]
    ours = [r for r in deck["peers"] if r[1] == "web"]
    for rows, whose in ((theirs, "the page's row of the console"),
                        (ours, "the console's row of the page")):
        assert rows and all(isinstance(r[4], int) and -100 <= r[4] <= -10 for r in rows), \
            "%s shows a signal: %s" % (whose, rows)
    print("signal: the page hears the %s at %s dBm, the %s the Zero at %s dBm; its match "
          "ended %.1f s after the page went" % (glass.PEER, [r[4] for r in theirs], glass.PEER,
                                                [r[4] for r in ours], gone_s))
    assert said == 1, ("the Zero said the page's goodbye %d times; its socket ended by the page, "
                       "silence, a send, a cut, an error: %s" % (said, ends))


PARTY = ROOT / "tests" / "fixtures" / "partypack.moy"
PARTY_TITLE = "Moy Party Pack"
# The console's port 42 as its cart reads it: each record kept on `ws._party`
# as (sender's MAC, the body's first 9 bytes), hex (the MP tag, and an MPC's
# target), the reads going on as they did.
PARTY_TAP = (
    "ws._party = []\n"
    "def _tap(port, cap=240, _take=ws.link.port_take):\n"
    "    r = _take(port, cap)\n"
    "    if r is not None and not isinstance(r, int) and port == 42:\n"
    "        ws._party.append((bytes(r[0]).hex(), bytes(r[1][:9]).hex()))\n"
    "    return r\n"
    "setattr(ws.link, 'port_take', _tap)")
PARTY_UNTAP = "delattr(ws.link, 'port_take') if 'port_take' in ws.link.__dict__ else None"
PARTY_HEARD = "[tuple(x) for x in getattr(ws, '_party', ())]"
# The page's consent card answered Open where it asks (a page that answered
# before, its consent kept, asks nothing): Open is right of No, as a person
# moves to it.
PARTY_CARD = (
    "window.__moyState().then(function (s) { if (!s.card) return 'asked nothing'; "
    "function k(key) { cv.dispatchEvent(new KeyboardEvent('keydown', {key: key, code: key})); "
    "cv.dispatchEvent(new KeyboardEvent('keyup', {key: key, code: key})); } "
    "cv.focus(); k('ArrowRight'); return new Promise(function (ok) { "
    "setTimeout(function () { k('Enter'); ok('opened'); }, 400); }); })")
# The role screen's two cards in the cart's 320x240 canvas: HOST A PARTY,
# JOIN AS GUEST.
PARTY_HOST_AT, PARTY_JOIN_AT = (160, 147), (160, 195)
# Where the console shows the game, (ox, oy, scale) on its glass: the desk's
# game window, else console mode's fullscreen rect.
GAME_VIEW = ("(lambda w: ws.wm._player_view(w) if w is not None else ws.wm.viewport())"
             "(getattr(ws.wm, 'windows', {}).get('desktop'))")


def _partner_tap_game(x, y):
    """A tap at the cart's canvas point (x, y), wherever the peer's glass
    shows the game: the P4's desk window is scaled and offset."""
    ox, oy, scale = _partner_py(GAME_VIEW)
    _partner("tap", str(ox + x * scale + scale // 2), str(oy + y * scale + scale // 2))
# How long the page plays its part: the console's probe visits a channel once
# in its list's walk (MOY_MATCH_PROBE_EVERY beacon ticks a channel, twelve
# channels: about 15 s), and may need a second walk.
PARTY_HOLD_S = 45


@pytest.fixture(scope="module")
def party_cart(zero):
    """Moy Party Pack on both sides, this tree's fixture where a side has
    none: the console's copy taken back after, the Zero's by the module's
    give-back."""
    _needs_password(zero)
    dst = CARTS + "/" + PARTY.name
    if dst not in zero.before_tree:
        with zero.repl() as r:
            r.put_folder(str(PARTY), dst)
    shelf = _partner_shelf("[c.get('title') for c in ws.carts.all]")
    with _on_partner([PARTY] if PARTY_TITLE not in shelf else []):
        yield


@needs("headless")
@peer_needs("console", "lua")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("page_hosts", [False, True], ids=["console_hosts", "page_hosts"])
def test_party_pack_on_the_page_and_on_a_console_meet(zero, mirror, party_cart, page_hosts,
                                                       tmp_path):
    """Moy Party Pack on the console and on the page the Zero serves, one
    hosting and the other joining as a guest: the host sees the guest join.
    Seen from the console both ways: its host hears the page's MPJ, or its
    guest gets the page's host's MPC naming it, which the page's host sends
    only to a player it listed. The console is off Wi-Fi or on its own
    network, and finds the channel the Zero's station pins the page to."""
    _needs_password(zero)
    page_mac = bytes(zero.peek("__import__('network').WLAN(0).config('mac')")).hex()
    _partner("desk")
    _partner("run", PARTY_TITLE)
    _partner("py", "--exec", PARTY_TAP)
    heard, seen = [], {}
    try:
        _partner_tap_game(*(PARTY_JOIN_AT if page_hosts else PARTY_HOST_AT))
        deck_mac = _partner_py("ws.link.stats()['mac']")
        role = [{"key": "z"}] if page_hosts else [{"key": "ArrowDown"}, {"wait": 300},
                                                  {"key": "z"}]
        state = ("window.__moyState().then(function (s) { return 'PARTY ' + JSON.stringify("
                 "{cart: s.cart, card: s.card, notice: s.notice_up, live: s.live && "
                 "{opens: s.live.opens, drops: s.live.drops}}); })")
        steps = sign_in(zero) + [
            {"waitFor": "window.__moyState().then(function (s) { return !!s.card || "
                        "s.cart == %r; })" % PARTY_TITLE, "timeout": 120000},
            {"wait": 1000}, {"js": PARTY_CARD},
            {"waitFor": "window.__moyState().then(function (s) { return s.cart == %r "
                        "&& !s.card; })" % PARTY_TITLE, "timeout": 60000},
            {"wait": 2000}, {"js": "cv.focus(), 'focused'"},
        ] + role + [{"wait": 8000}, {"shot": "party"}, {"wait": PARTY_HOLD_S * 1000},
                    {"js": state}]

        def page():
            seen["out"] = _browse(zero, zero.url, steps, tmp_path / "party",
                                  query="?dev=1&desktop=1&cart=" + PARTY_TITLE.replace(
                                      " ", "%20"), check=False)
        t = threading.Thread(target=page, daemon=True)
        t.start()

        def met():
            heard[:] = _partner_py(PARTY_HEARD)
            mine = [b for mac, b in heard if mac == page_mac]
            if page_hosts:
                return [b for b in mine if b[:6] == "4d5043" and b[6:18] == deck_mac]
            return [b for b in mine if b[:6] == "4d504a"]
        try:
            got = _until("the %s's host saw its guest join" % (
                "page" if page_hosts else glass.PEER), met, 120 + PARTY_HOLD_S, every=4)
        finally:
            t.join(timeout=PARTY_HOLD_S + 240)
            (tmp_path / "party.log").write_text(seen.get("out", ""))
            with zero.quiet() as r:
                # The relay's frames: sent for the page, heard for it, refused.
                seen["air"] = r.eval("__import__('moy_net').live_stats()[4:7]")
    finally:
        print("party (%s): the %s heard %s; the page %s; the board's frames out, in and "
              "refused %s" % ("page hosts" if page_hosts else "console hosts", glass.PEER,
                              sorted(set((m, b[:6]) for m, b in heard)),
                              _tagged(seen.get("out", ""), "PARTY"), seen.get("air")))
        _partner("py", "--exec", PARTY_UNTAP)
        _partner("desk")
    print("party: the host saw its guest join: %s" % got[:2])


# BEAMING A FILE (docs/netplay_v1.md §7) between the console and the page:
# the page's desk at the browser's 1024x600, its system menu's Receive
# nearby, and Files' rows and the verbs of a row's foot, FILES_VERB_STEP
# apart and ending at FILES_VERB_X. Files' tile is read from the page's
# desk (`__moyState().tiles`): which apps the column holds before it is the
# Zero's store's.
BEAM_NAME = "beam_glass.txt"
BEAM_MAKE = (
    "import os\n_d = ws.carts_root[:ws.carts_root.rfind('/')] + '/files'\n"
    "try:\n    os.mkdir(_d)\nexcept OSError:\n    pass\n"
    "_b = bytearray(4096)\nfor _i in range(4096):\n    _b[_i] = (_i * 131 + 7) & 255\n"
    "_f = open(_d + '/%s', 'wb')\nfor _i in range(12):\n    _f.write(_b)\n_f.close()\n"
    "ws._beam_glass = _d" % BEAM_NAME)
BEAM_SUM = ("(lambda h: [h(open(ws._beam_glass + p, 'rb').read()) for p in ('/%s', "
            "'/Downloads/%s')])(lambda b: __import__('hashlib').sha256(b).digest().hex())"
            % (BEAM_NAME, BEAM_NAME))
BEAM_GONE = ("import os\nfor _p in ('/%s', '/Downloads/%s'):\n    try:\n"
             "        os.remove(ws._beam_glass + _p)\n    except OSError:\n        pass"
             % (BEAM_NAME, BEAM_NAME))
PAGE_MENU, PAGE_RECEIVE = (22, 20), (100, 134)
DESK_TILES = ("window.__moyState().then(function (s) { return 'DESK ' + "
              "JSON.stringify(s.tiles); })")
FILES_PROJECTS, FILES_DOWNLOADS, FILES_FIRST = (420, 125), (420, 245), (680, 125)
FILES_VERB_X, FILES_VERB_Y, FILES_VERB_STEP = 843, 522, 44
BEAM_NOTICE = ("window.__moyState().then(function (s) { var n = s.notice_up; "
               "return !!(n && /^%s/.test(n[0])); })")
BEAM_STATE = ("window.__moyState().then(function (s) { return 'BEAM ' + JSON.stringify("
              "{beam: s.link_stats && s.link_stats.beam, notice: s.notice_up, link: s.link_stats && "
              "[s.link_stats.channel, s.link_stats.tx, s.link_stats.rx, s.link_stats.peers]}); })")


AIR = "__import__('moy_net').live_stats()[4:7]"


def _verb_at(foot, verb):
    """Where Files draws `verb` in a row's foot, whose verbs left to right
    are `foot` (files_app.VERBS' order, Enter's verb last and rightmost)."""
    return [FILES_VERB_X - FILES_VERB_STEP * (len(foot) - 1 - foot.index(verb)), FILES_VERB_Y]


def _said(seen, start):
    """The notice a page's BEAM state carried starts with `start`."""
    return bool(seen and seen.get("notice") and seen["notice"][0].startswith(start))


# What the peer's radio does while it receives: the channel it is on (minus
# one its Wi-Fi holds it to), what it follows, the beam (role, state, why,
# bytes), the frames it heard and the consoles it hears.
_PEER_SEES = ("(lambda l, s: (l.beamer().asked, s['channel'], s['channel_note'], "
              "(lambda b: b and (b[0], b[1], b[2], b[6]))(l._m and l._m.beam_info()), "
              "s['rx'], [(p[0], p[4]) for p in s['peers']]))(ws.link, ws.link.stats())")


# A beacon the peer's link takes for one heard: a console pinned to channel
# BESIDE by another network, which a free console follows. A low one, since
# of two channels the lower is followed.
BESIDE = 4
_PEER_HEARS = ("(lambda l, p: l._m.dispatch(b'\\x02besid', bytes((p.PROTO, p.T_BEACON, 0)) + "
               "b'Beside|glass||60|-%d', l._ticks_ms()) or 1)(ws.link, __import__('players'))"
               % BESIDE)


class _PartnerReceives:
    """The peer in its receive state, its person answering yes to the beam's
    question, until `end`, which waits for the answering thread to let go of
    the port. `beside`: another console pinned to another channel is heard
    all the while (BESIDE). `saw` is what its radio did, for a beam that
    fails."""

    def __init__(self, beside=False):
        self.stop, self.t0 = threading.Event(), time.monotonic()
        self.saw, self.beside = [], beside
        assert _partner_py("ws.link.beam_receive(ws)"), "the %s's receive state" % glass.PEER
        self.t = threading.Thread(target=self._answers, daemon=True)
        self.t.start()

    def _answers(self):
        said = False
        while not self.stop.is_set():
            t = time.monotonic()
            if self.beside and not said:
                _partner_py(_PEER_HEARS)
            seen = _partner_py(_PEER_SEES)
            self.saw.append((round(t - self.t0, 1), round(time.monotonic() - t, 1)) + seen)
            if seen[0] and not said:
                _partner_py("ws.confirm.answer()")
                said = True
            time.sleep(0.5)

    def end(self):
        if self.stop.is_set():
            return
        self.stop.set()
        self.t.join(timeout=90)
        print("the %s saw (s, the look's s, asked, channel, its note, beam, frames, peers):"
              % glass.PEER)
        last = None
        for look in self.saw:
            if look[2:6] != last:
                print("  %s" % (look,))
            last = look[2:6]


def _page_sends(zero, steps, load=True):
    """`steps` in Files, opened by its tile on the page's desk, that end on
    the verb SEND, on a page loaded for them or (`load` False) the one
    already up; the page's notice once the beam ends."""
    look = [{"js": DESK_TILES}]
    if load:
        out = _browse(zero, zero.url, sign_in(zero) + [{"wait": 4000}] + look, None,
                      query="?dev=1", check=False)
    else:
        out = zero.browser().run(look, check=False)
    tiles = _tagged(out, "DESK") or []
    files = [t[1:] for t in tiles if t[0] == "Files"]
    assert files, "the page's desk has no Files tile: %s" % (tiles,)
    steps = [{"tap": files[0]}, {"wait": 1500}] + steps + [
        {"wait": 1500}, {"js": BEAM_STATE},
        {"waitFor": BEAM_NOTICE % "(Sent|Send stopped|Can)", "timeout": 120000},
        {"js": BEAM_STATE}]
    with zero.quiet() as r:
        before = r.eval(AIR)
    got = zero.browser().run(steps, check=False)
    with zero.quiet() as r:
        print("the Zero's relay, frames out, in, refused: %s, then %s" % (before, r.eval(AIR)))
    return _tagged(got, "BEAM"), out + got


@needs("headless")
@peer_needs("console")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_file_beams_from_the_console_to_the_page_and_back(zero, mirror, tmp_path):
    """The console sends a file to the page in its receive state (the page
    pinned to its Zero's channel, which the console's offer must find), the
    page's person takes it into Downloads, and the page sends it back from
    there: the copy that returns is the file's bytes."""
    _needs_password(zero)
    _partner("desk")
    _partner("py", "--exec", BEAM_MAKE)
    stop = None
    try:
        steps = sign_in(zero) + [
            {"wait": 4000}, {"tap": list(PAGE_MENU)}, {"wait": 800},
            {"tap": list(PAGE_RECEIVE)}, {"wait": 1500},
        ]
        _browse(zero, zero.url, steps, tmp_path / "listen", query="?dev=1", check=False)
        assert _partner_py("ws.link.beam_send_file(ws, ws._beam_glass + '/%s')" % BEAM_NAME)
        out = zero.browser().run(card_up("/Receive %s/" % BEAM_NAME.replace(".", "\\."),
                                         90000) + [
            {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, {"wait": 300},
            {"key": "Enter"},
            {"waitFor": BEAM_NOTICE % "(Got|Receive stopped|Can)", "timeout": 120000},
            {"js": BEAM_STATE}], out=tmp_path / "got", check=False)
        got = _tagged(out, "BEAM")
        assert _said(got, "Got"), "the page took it: %s" % (got,)
        stop = _PartnerReceives()
        # On the page that took it (the browser's store is that page's): a
        # tap selects Downloads and a second opens it.
        sent, out = _page_sends(zero, [
            {"tap": list(FILES_DOWNLOADS)},
            {"wait": 500}, {"tap": list(FILES_DOWNLOADS)}, {"wait": 800},
            {"tap": list(FILES_FIRST)}, {"wait": 800},
            {"tap": _verb_at(("WITH", "MOVE", "SEND", "DEL", "OPEN"), "SEND")}], load=False)
        stop.end()
        (tmp_path / "beam.log").write_text(out)
        assert _said(sent, "Sent"), "the page sent it: %s" % (sent,)
        _until("the %s kept what came back" % glass.PEER, lambda: _partner_py(
            "ws.link.beam_role() is None and __import__('os').stat(ws._beam_glass + "
            "'/Downloads/%s')[6]" % BEAM_NAME), 30)
        mine, back = _partner_py(BEAM_SUM)
        assert mine == back, "the file came back as it went"
    finally:
        if stop is not None:
            stop.end()
        _partner("py", "ws.link.beam_stop(ws)")
        _partner("py", "--exec", BEAM_GONE)
        _partner("desk")


# The titles of the notices the peer says, kept from here to `_HEARD_END`: a
# notice closes by itself, before a slow machine has asked for it.
_HEARD = """exec(%r, {'ws': ws})""" % """def _f(n, was):
    ws._heard = []
    def notice(title, *a, **k):
        ws._heard.append(str(title))
        return was(title, *a, **k)
    n.notice = notice
_f(ws.notices, ws.notices.notice)"""
_HEARD_END = """exec('del ws.notices.notice\\ndel ws._heard', {'ws': ws})"""


@needs("headless")
@peer_needs("console")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_cart_beams_from_the_page_to_the_console(zero, mirror, tmp_path):
    """The page sends the first cart of its Projects to the console in its
    receive state, which finds the page's channel though it follows a
    console pinned to another (BESIDE), asks its person, checks the streamed
    hash and lands the cart on its shelf beside its own."""
    _needs_password(zero)
    _partner("desk")
    import push_cart
    store = _partner_py(push_cart.STORE_ID)
    before = set(_partner_shelf("[c.get('path') for c in ws.carts.all]"))
    landed = []
    _partner_py(_HEARD)
    stop = _PartnerReceives(beside=True)
    try:
        sent, out = _page_sends(zero, [
            {"tap": list(FILES_PROJECTS)},
            {"wait": 800}, {"tap": list(FILES_FIRST)}, {"wait": 800},
            {"tap": _verb_at(("SEND", "PLAY", "OPEN"), "SEND")}])
        stop.end()
        (tmp_path / "beam.log").write_text(out)
        assert _said(sent, "Sent"), "the page sent it: %s" % (sent,)
        landed = _until("the cart on the %s's shelf" % glass.PEER, lambda: [
            p for p in _partner_shelf("[c.get('path') for c in ws.carts.all]")
            if p not in before], 30)
        _until("the %s says it got the cart" % glass.PEER, lambda: _partner_py(
            "[t for t in ws._heard if t.startswith('Got ')]"), 10)
    finally:
        stop.end()
        _partner_py(_HEARD_END)
        _partner("py", "ws.link.beam_stop(ws)")
        # the one cart seen landing, on the store the shelf was read from: a
        # card that comes back brings its owner's carts, as new to `before`
        if len(landed) == 1 and _partner_py(push_cart.STORE_ID) == store:
            _partner("remove", landed[0].rsplit("/", 1)[-1])
        _partner("desk")
    assert len(landed) == 1


BEAM_CART = "aaa_beam.moy"           # the first of a page's Projects


def _beam_cart(zero, tmp_path):
    """BEAM_CART on the Zero's shelf, 48 KB that do not compress."""
    d = tmp_path / zero.name / BEAM_CART
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "version": 1, "title": "AAA Beam", "id": "test.aaa_beam",
        "runtime": "python", "main": "main.py"}))
    (d / "main.py").write_text("def _draw():\n    cls(1)\n#%s\n" % os.urandom(24576).hex())
    with zero.repl() as r:
        r.put_folder(str(d), CARTS + "/" + BEAM_CART)


def _arrived(z, within=0):
    """The copy of BEAM_CART on Zero `z`'s own shelf, whole, within that many seconds: a page that
    got one writes it to its board after. It is `local.*`, as a person's cart is, so this names it
    the suite's to take off (`made`). -> whether there was one."""
    end = time.monotonic() + within
    while True:
        with z.quiet() as r:
            for p, size in r.tree(CARTS).items():
                folder, _, name = p.rpartition("/")
                if (name == "main.py" and size > 49152 and folder.startswith(CARTS + "/local.")
                        and folder not in z.before_tree
                        and json.loads(r.read(folder + "/manifest.json") or b"{}").get("title") == "AAA Beam"):
                    z.made.add(folder)
                    return True
        if time.monotonic() >= end:
            return False
        time.sleep(3)


def _beams_to(a, b, tmp_path):
    """`a`'s page sends its first project, which `b`'s page takes: the notice
    each ends on and the seconds it took."""
    steps = sign_in(b) + [{"wait": 4000}, {"tap": list(PAGE_MENU)}, {"wait": 800},
                          {"tap": list(PAGE_RECEIVE)}, {"wait": 1500}]
    _browse(b, b.url, steps, tmp_path / ("listen_" + b.name), query="?dev=1", check=False)
    out = []
    takes = threading.Thread(target=lambda: out.append(b.browser().run(
        card_up("/Receive .+/", 120000) + [
            {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, {"wait": 300},
            {"key": "Enter"},
            {"waitFor": BEAM_NOTICE % "(Got|Receive stopped|Can)", "timeout": 120000},
            {"js": BEAM_STATE}], out=tmp_path / ("got_" + b.name), check=False)))
    takes.start()
    t = time.monotonic()
    try:
        sent, _out = _page_sends(a, [
            {"tap": list(FILES_PROJECTS)},
            {"wait": 800}, {"tap": list(FILES_FIRST)}, {"wait": 800},
            {"tap": _verb_at(("SEND", "PLAY", "OPEN"), "SEND")}])
    finally:
        takes.join(timeout=300)
    got = _tagged(out[0], "BEAM") if out else None
    print("BEAM %s to %s: %s, %s, %.0f s with the page's load" % (
        a.name, b.name, sent and sent["notice"], got and got["notice"], time.monotonic() - t))
    return sent, got


@needs("headless")
@peer_needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_cart_beams_between_two_zeros_pages(zero, mirror, tmp_path):
    """A cart goes from the board's page to its peer's and one back, each
    page pinned to its own Zero's channel: the sender says it was sent, the
    receiver that it is on its shelf."""
    _needs_password(zero)
    with held(glass.PEER, glass.PEER_PORT, glass.PEER_DIR, tmp_path / "peer") as peer, \
            (_mirrored(peer.url, _pack(peer)[0]) if peer.online else contextlib.nullcontext()):
        _needs_password(peer)
        try:
            for z in (zero, peer):
                _beam_cart(z, tmp_path)
            for a, b in ((zero, peer), (peer, zero)):
                sent, got = _beams_to(a, b, tmp_path)
                assert _said(sent, "Sent AAA Beam") and _said(got, "Got AAA Beam"), (
                    "%s to %s: sent %s, got %s" % (a.name, b.name, sent, got))
                assert _arrived(b, 60), "%s's page got the cart, its board did not" % b.name
        finally:
            for z in (zero, peer):
                _arrived(z)


# Last: it leaves Moy Mesh's service holding the Zero's radio (asked to
# `autostart`) until the module's give-back, which no match is played beside.
@needs("headless", "lora")
@peer_needs("console", "lora")
@check("lora")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_moy_mesh_on_the_page_and_on_a_tdeck_talk_over_lora(zero, mirror, tmp_path):
    """The XIAO's Moy Mesh (its service on the board, its window in the page)
    and the T-Deck's are two nodes of one mesh, over the two boards' LoRa
    radios: the Zero's service takes the T-Deck's setup, the T-Deck asks for
    its key, and a direct message goes each way under the nodes' keys, each
    delivered (acknowledged by the other node). The T-Deck's message is sent
    by its window's own call to its service; the Zero's is typed into the
    page's window, in the direct thread the T-Deck's message opened. Direct
    messages, so nothing is shown on the channel to the mesh's other nodes."""
    _needs_password(zero)
    shelf = _partner_shelf("[c.get('title') for c in ws.carts.all]")
    with _on_partner([MESH_CART] if "Moy Mesh" not in shelf else []):
        _talk_over_lora(zero, tmp_path)


def _talk_over_lora(zero, tmp_path):
    _partner("run", "Moy Mesh")
    setup = {k: _tdeck_mesh(k) for k in MESH_SETUP}
    tdeck = _tdeck_mesh("node")
    assert tdeck, "the T-Deck's service names its node"
    tag = os.urandom(2).hex()
    to_zero, to_tdeck = "tdeck-to-zero-" + tag, "zero-to-tdeck-" + tag
    # The T-Deck's setup rows as its store holds them, a row it lacks taken
    # off the Zero too: both nodes then check the same rows into one setup,
    # whatever an earlier run left in the Zero's store (a T-Deck whose Moy
    # Mesh was removed, which takes its prefs, holds none).
    _mesh_on_zero(zero, setup)
    got = zero.peek(MESH_ROWS % ((MESH_SETUP + ("node",)),))
    me = got.pop("node")
    assert all(got[k] == setup[k] for k in MESH_SETUP), (got, setup)
    print("moymesh: the T-Deck is %s, the Zero %s, on %s" % (tdeck, me, setup))

    # the T-Deck asks the Zero for its key, which sends the Zero its own
    _tdeck_lua("moybyte.send(ME, 'act', 'ask', %r)" % me)

    def zero_heard():
        n = (_tdeck_mesh("nodes") or {}).get(me) or {}
        return n if (n.get("key") and n.get("heard") or 0) >= (n.get("asked") or 0) else None
    _until("the T-Deck holds the Zero's key, heard since it asked", zero_heard, 60)
    # The T-Deck's Moy Mesh keeps its nodes across runs: a Zero whose store
    # was made new since announces a key its record does not hold (key_new),
    # and a direct message to it fails ("key changed") until the window's
    # accept, which a person gives on the note it shows.
    if zero_heard().get("key_new"):
        _tdeck_lua("moybyte.send(ME, 'act', 'accept', %r)" % me)
        _until("the T-Deck took the Zero's new key",
               lambda: not ((_tdeck_mesh("nodes") or {}).get(me) or {}).get("key_new"), 20)
    _until("the Zero holds the T-Deck's key",
           lambda: ((zero.peek(MESH_ROWS % (("nodes",),))["nodes"] or {}).get(tdeck) or {})
           .get("key"), 60, every=5)

    # T-Deck -> Zero: a direct message, delivered
    _tdeck_lua("moybyte.send(ME, 'send', %r, %r)" % (to_zero, me))
    sent = _until("the Zero acknowledged the T-Deck's message",
                  lambda: (lambda m: m if m and m.get("state") in ("delivered", "failed") else None)(
                      _dm(_tdeck_mesh("log"), to_zero, me)), 90)
    assert sent["state"] == "delivered", sent
    heard = _dm(zero.peek(MESH_ROWS % (("log",),))["log"], to_zero, tdeck)
    assert heard and heard["from"] == tdeck, "the Zero's service kept it: %s" % heard
    print("moymesh: the T-Deck sent %s; the Zero heard %s" % (sent, heard))

    # Zero -> T-Deck: typed into the page's window, in the thread that opened.
    # The window opens on its first-run question and then its home, which
    # must list that thread before a key walks to it: a walk that missed it
    # would type into a channel, on the air to every node that hears it.
    has = ("window.__moyState().then(function (s) { var l = s.svc && s.svc.rows && "
           "s.svc.rows.moymesh_log; return !!(l && l.some(function (m) { return m.text == %s"
           " && m.state == 'delivered'; })); })" % json.dumps(to_tdeck))
    thread = ("window.__moyState().then(function (s) { var l = s.svc && s.svc.rows && "
              "s.svc.rows.moymesh_log; return %%s!!(l && l.some(function (m) { "
              "return m.dm == %s; })); })" % json.dumps(tdeck))
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.svc && "
                    "s.svc.board.indexOf('moymesh') >= 0); })", "timeout": 120000},
        {"js": "WORKER.postMessage({t: 'open', cart: 'moymesh.moy'}), 1"},
    ] + card_up("/LoRa/") + [
        {"js": "window.__moyState().then(function (s) { return 'CARD ' + JSON.stringify("
               "!!(s.card && /LoRa/.test(s.card.lines.join(' ')))); })"},
        {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, {"wait": 300},
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return s.cart == 'Moy Mesh'; })",
         "timeout": 60000},
        {"waitFor": thread % "", "timeout": 60000},
        {"js": thread % "'THREAD ' + "},
        {"wait": 3000}, {"shot": "home"}]
    out = _browse(zero, zero.url, steps, tmp_path / "lora", query="?dev=1&desktop=1")
    assert _tagged(out, "CARD"), "the page's first run of Moy Mesh asked nothing: %s" % out[-1500:]
    assert _tagged(out, "THREAD"), \
        "the page's Moy Mesh lists no direct thread with the T-Deck (%s)" % tdeck
    # home: a row per channel the setup carries (the T-Deck's, which may be
    # more than one), then the direct thread the T-Deck's message opened
    steps = [{"key": "ArrowDown"}, {"wait": 500}] * len(setup["channels"] or [0]) + [
        {"key": "Enter"}, {"wait": 1500}, {"key": "Enter"}, {"wait": 500}]
    steps += [{"key": c} for c in to_tdeck]
    steps += [{"key": "Enter"}, {"waitFor": has, "timeout": 90000}, {"shot": "mesh"},
              {"js": MESH_SVC}]
    out = zero.browser().run(steps, out=tmp_path / "lora")
    page = _tagged(out, "MESH")
    assert page and page["devs"]["opens"] == 0, page
    mine = _dm(page["svc"]["rows"].get("moymesh_log"), to_tdeck, tdeck)
    assert mine and mine["state"] == "delivered", mine
    got = _until("the T-Deck kept the Zero's message",
                 lambda: _dm(_tdeck_mesh("log"), to_tdeck, me), 30)
    assert got["from"] == me, got
    print("moymesh: the Zero's page sent %s; the T-Deck heard %s" % (mine, got))
