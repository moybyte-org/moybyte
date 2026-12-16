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
  shows on its screen.

  MOY PARTY PACK. The Zero's page and the console run Moy Party Pack (a
  Lua cart talking on the radio link's port 42, not a match): one hosts, the
  other joins as a guest, and the host sees its guest join -- the console's
  host hears the page's MPJ, or the page's host answers the console's with
  its MPC -- once the console off Wi-Fi has found the channel the Zero's
  station pins the page to.

  MOY MESH OVER LORA. The Zero's service on the board takes the console's
  Moy Mesh setup, and a direct message goes each way between the two
  radios, the Zero's typed into its window on the page, each acknowledged
  by the other node.
"""

import ast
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
                            _bench_over, _browse, _dm, _folder_of, _needs_password,
                            _svc_look, _tagged, _until, card_up, mirror, sign_in, zero)
from on_glass import ROOT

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
    pushed, kept = [], {}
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
    shelf = dict(_partner_shelf("[(c.get('title'), c.get('version')) for c in ws.carts.all]"))
    for title in MATCH_CARTS:
        assert shelf.get(title, mine[title]) == mine[title], (
            "the %s holds %s at version %s, this tree %s" % (
                glass.PEER, title, shelf.get(title), mine[title]))
        if title not in shelf:
            _partner("push", str(_folder_of(title)))
            pushed.append(_folder_of(title).name)
    try:
        yield
    finally:
        _partner("desk")
        for folder in pushed:
            _partner("remove", folder)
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
GAME_VIEW = ("(lambda w: ws.wm._player_view(w) if w is not None else ws.wm.play_viewport())"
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
    pushed = PARTY_TITLE not in shelf
    if pushed:
        _partner("push", str(PARTY))
    try:
        yield
    finally:
        _partner("desk")
        if pushed:
            _partner("remove", PARTY.name)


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
    pushed = "Moy Mesh" not in shelf
    if pushed:
        _partner("push", str(MESH_CART))
    try:
        _talk_over_lora(zero, tmp_path)
    finally:
        _partner("desk")
        if pushed:
            _partner("remove", MESH_CART.name)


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
