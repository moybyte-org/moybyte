"""system/settings stays under one declared ceiling however long a console
lives: a board reads the file whole (its boot's load), and a file that only
grows ends as a run the Python heap cannot find (a Moy Mesh frame's
MemoryError on a T-Deck whose file had reached 30 KB).

Every row that grows with use is driven far past its own bound here, the
way a console's life drives it: carts installed and removed, a cable push
of each release's browser console add-on (whose tidy removes the one before
with no removal), runs of more carts than the play records keep, and Moy
Mesh hearing more nodes than it keeps and more messages than its log keeps,
each node with the longest names and a key, each message as long as a LoRa
packet carries. The file must end under SETTINGS_CEILING."""

import pytest

from runtime import moy_evq
from runtime import scheduler as S

from test_moymesh_app import (THEM, _close_mesh, _data, _frames, _hear, _me, _open_mesh,
                              _packet, _prefs, _sent, _user, _x25519_public)

# The most system/settings may hold, in bytes, after any amount of use: the
# rows that grow with use at their bounds, and the rest of a console's.
SETTINGS_CEILING = 48 * 1024

ROUNDS = 500            # carts installed and removed, add-ons, runs
NODES = 100             # nodes Moy Mesh hears: past its NODES_MAX (40)
MESSAGES = 60           # direct messages it takes: past its KEEP (30)
# The longest each is kept, in a 2-byte character: three bytes of JSON a
# byte (\u0436), the most a character Moy Mesh keeps can take.
LONG = "\u0436" * 19 + "N"    # mesh.options' longest long name it reads, 39 bytes
SHORT = "\u0436\u0436"
TEXT = "\u0436" * 100          # its TEXT_MAX, 200 bytes


def _file_size(ws):
    return len(ws.system.file().encode())


def _churn_carts(ws):
    consent = ws.consent
    for i in range(ROUNDS):
        aid = "local.cart_%03d" % i
        consent.record(aid, ["graphics", "input", "prefs"])
        consent.forget(aid)                         # its removal (pkg.removed)
        consent.made("web_console_%012x" % i)       # a release's add-on, pushed
    carts = ws.carts
    for i in range(ROUNDS):
        carts._note_play("/sd/moybyte/carts/a_cart_with_a_long_folder_name_%03d.moy" % i)


def _mesh(ws, pl, drv, svc):
    me = _me(pl)

    def logged(packet, text):
        _hear(drv, packet)
        for _ in range(50):
            log = _prefs(pl, "log") or ()
            if log and log[-1]["text"] == text:
                return
            if moy_evq.held(svc.pid):
                moy_evq.resume(svc.pid)
            _frames(drv)
        raise AssertionError("the service never logged a message")

    def introduce(i, pid):
        num = THEM + i
        user = _user(num, LONG, SHORT, _x25519_public(bytes([i + 1]) * 32))
        _hear(drv, _packet(_data(4, user), num, pid))
        _sent(drv)

    for i in range(NODES):
        introduce(i, 1000 + i)
    for i in range(MESSAGES):
        num = THEM + i % NODES
        text = TEXT[:-2] + "%03d" % i
        logged(_packet(_data(1, text.encode()), num, 5000 + i, to=me), text)
    # a NodeInfo heard while the radio sent is not heard: each node kept is
    # introduced again until every one carries its names and key
    for again in range(4):
        bare = [k for k, n in _prefs(pl, "nodes").items() if n.get("long") != LONG]
        for k in bare:
            introduce(int(k[1:], 16) - THEM, 9000 + 100 * again + int(k[1:], 16) - THEM)
    nodes = _prefs(pl, "nodes")
    assert len(nodes) >= 40 and len(_prefs(pl, "log")) >= 30   # driven to their bounds
    assert all(n.get("long") == LONG and n.get("key") for n in nodes.values())

def test_the_settings_file_stays_under_its_ceiling(tmp_path):
    ws, pl, drv, svc = _open_mesh(tmp_path)
    try:
        _mesh(ws, pl, drv, svc)
        _churn_carts(ws)
        ws.system.flush()
        size = _file_size(ws)
        assert size <= SETTINGS_CEILING, (size, sorted(
            ((len(ws.system.text(k)), k) for k in ws.system.keys()), reverse=True)[:6])
    finally:
        _close_mesh(S.SCHED.find("moymesh") or svc, ws)
