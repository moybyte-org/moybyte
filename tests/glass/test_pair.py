"""The pair stage: a Zero and a console, both in the pass, after both
boards' own suites (tools/board_pass.py). The Zero is the suite's board
(MOYBYTE_GLASS_BOARD), the console its peer (MOYBYTE_GLASS_PEER,
MOYBYTE_GLASS_PEER_PORT), driven through tools/board.py.

  A MATCH. The console runs a Lua cart's and a Python cart's match with the
  world check armed (`link check on`), the page the Zero serves opens the
  same cart with it armed too (`?linkcheck=1`); the match forms, plays
  MATCH_HOLD_S more, both report checkpoints and no desync, the page's live
  socket never drops and no notice of the link shows on its screen.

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

import pytest

import glass
from glass import check, needs, peer_needs
from glass.test_web import (CARTS, MATCH_CARTS, MATCH_HOLD_S, MESH_CART, MESH_SVC, Z,
                            _browse, _dm, _folder_of, _needs_password, _svc_look, _tagged,
                            _until, mirror, sign_in, zero)
from on_glass import ROOT

# Moy Mesh's setup, the prefs both nodes must share to hear each other
# (mesh.lua's setup: the region, the modem preset, the slot, the hop limit and
# the channels), read off the T-Deck and given to the Zero's service.
MESH_SETUP = ("region", "preset", "slot", "hops", "channels")


MESH_ROWS = ("(lambda s: dict((k, s.rows.get('moymesh_' + k, None)) for k in %r) "
             "if s else None)(__import__('zero_host').SERVICES[0])")


TDECK_MESH = "ws.run.player.ns['prefs'].get(%r)"


def _tdeck_mesh(key):
    return _partner_py(TDECK_MESH % key)


def _tdeck_lua(src):
    err = _partner_py("ws.run.player.lua.exec(%r, 'test')" % src)
    assert err is None, "the T-Deck's window: %s" % err


def _mesh_on_zero(zero, prefs):
    """Moy Mesh into the Zero's store, asking for `autostart`, its prefs
    `prefs`; the board reset, until its service holds the radio."""
    with zero.repl(clean=False) as r:
        dst = CARTS + "/moymesh.moy"
        r.mkdirs(dst)
        for f in sorted(os.listdir(MESH_CART)):
            data = (MESH_CART / f).read_bytes()
            if f == "manifest.json":
                m = json.loads(data)
                if "autostart" not in m["moybyte"]["permissions"]:
                    m["moybyte"]["permissions"].append("autostart")
                data = json.dumps(m).encode()
            r.write(dst + "/" + f, data)
        rows = {"moymesh_" + k: v for k, v in prefs.items()}
        r.run("import json, moy_docs as D\ns = D.load_system(%r)\ns.update(json.loads(%r))\n"
              "D.save_system(s, %r)" % (CARTS, json.dumps(rows), CARTS))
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


@pytest.fixture(scope="module")
def match_carts(zero):
    """The match's carts on both sides, each pushed where it is not there,
    and taken back after (the Zero's by the module's give-back)."""
    _needs_password(zero)
    pushed = []
    with zero.repl() as r:
        for title in MATCH_CARTS:
            src = _folder_of(title)
            if CARTS + "/" + src.name not in zero.before_tree:
                r.put_folder(str(src), CARTS + "/" + src.name)
    shelf = _partner_py("[c.get('title') for c in ws.carts.all]")
    for title in MATCH_CARTS:
        if title not in shelf:
            _partner("push", str(_folder_of(title)))
            pushed.append(_folder_of(title).name)
    try:
        yield
    finally:
        _partner("desk")
        for folder in pushed:
            _partner("remove", folder)


@needs("headless")
@peer_needs("console", "lua")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("cart", MATCH_CARTS)
def test_the_page_plays_a_match_against_a_console(zero, mirror, match_carts, cart, tmp_path):
    """The console runs the cart with the world check armed; the page the
    board serves opens the same cart with it armed too; the match forms,
    plays its frames for MATCH_HOLD_S more, and neither side finds its
    checkpoints apart. The page's live socket stays up all the while, and
    the page shows no notice of its link."""
    _needs_password(zero)
    _partner("run", cart)
    try:
        _partner("tail", "1", "--send", "link check on", "--grep", "REMOTE")
        state = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify("
                 "{link: s.link, cart: s.cart, stats: s.link_stats, notice: s.notice_up, "
                 "live: s.live && {opens: s.live.opens, drops: s.live.drops, "
                 "rtt: s.live.rtt}}); })")
        steps = sign_in(zero) + [
            {"waitFor": "window.__moyState().then(function (s) { return !!(s.link && "
                        "s.link[2] && s.link[3] > 600); })", "timeout": 120000},
            {"js": state % "FORMED"},
            {"wait": MATCH_HOLD_S * 1000},
            {"js": state % "PLAYED"},
        ]
        query = "?dev=1&desktop=1&linkcheck=1&cart=" + cart.replace(" ", "%20")
        out = _browse(zero, zero.url, steps, tmp_path / "match", query=query)
        formed, page = _tagged(out, "FORMED"), _tagged(out, "PLAYED")
        deck = _partner_py("ws.link.stats()")
    finally:
        _partner("leave")
    pm, dm = (page or {}).get("stats", {}).get("match"), deck.get("match")
    print("%s %s against %s: page %s | %s %s" % (zero.name, cart, glass.PEER, pm,
                                                 glass.PEER, dm))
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
    shelf = _partner_py("[c.get('title') for c in ws.carts.all]")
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
    _mesh_on_zero(zero, {k: v for k, v in setup.items() if v is not None})
    got = zero.peek(MESH_ROWS % ((MESH_SETUP + ("node",)),))
    me = got.pop("node")
    assert all(got[k] == setup[k] for k in MESH_SETUP if setup[k] is not None), (got, setup)
    print("moymesh: the T-Deck is %s, the Zero %s, on %s" % (tdeck, me, setup))

    # the T-Deck asks the Zero for its key, which sends the Zero its own
    _tdeck_lua("moybyte.send(ME, 'act', 'ask', %r)" % me)
    _until("the T-Deck holds the Zero's key",
           lambda: ((_tdeck_mesh("nodes") or {}).get(me) or {}).get("key"), 60)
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

    # Zero -> T-Deck: typed into the page's window, in the thread that opened
    has = ("window.__moyState().then(function (s) { var l = s.svc && s.svc.rows && "
           "s.svc.rows.moymesh_log; return !!(l && l.some(function (m) { return m.text == %s"
           " && m.state == 'delivered'; })); })" % json.dumps(to_tdeck))
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.svc && "
                    "s.svc.board.indexOf('moymesh') >= 0); })", "timeout": 120000},
        {"js": "WORKER.postMessage({t: 'open', cart: 'moymesh.moy'}), 1"},
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.card && "
                    "/LoRa/.test(s.card.lines.join(' '))); })", "timeout": 60000},
        {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, {"wait": 300},
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return s.cart == 'Moy Mesh'; })",
         "timeout": 60000},
        # home: the channel, then the direct thread the T-Deck's message opened
        {"wait": 3000}, {"key": "ArrowDown"}, {"wait": 500}, {"key": "Enter"},
        {"wait": 1500}, {"key": "Enter"}, {"wait": 500}]
    steps += [{"key": c} for c in to_tdeck]
    steps += [{"key": "Enter"}, {"waitFor": has, "timeout": 90000}, {"shot": "mesh"},
              {"js": MESH_SVC}]
    out = _browse(zero, zero.url, steps, tmp_path / "lora", query="?dev=1&desktop=1")
    page = _tagged(out, "MESH")
    assert page and page["devs"]["opens"] == 0, page
    mine = _dm(page["svc"]["rows"].get("moymesh_log"), to_tdeck, tdeck)
    assert mine and mine["state"] == "delivered", mine
    got = _until("the T-Deck kept the Zero's message",
                 lambda: _dm(_tdeck_mesh("log"), to_tdeck, me), 30)
    assert got["from"] == me, got
    print("moymesh: the Zero's page sent %s; the T-Deck heard %s" % (mine, got))
