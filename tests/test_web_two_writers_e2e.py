"""THE TWO WRITERS in a real browser against the board's own C
(runtime/system/open_guard.py, native/moy_net/moy_webhost.c): a page a
console serves, paired by the QR's token, opens a cart in its Editor and
the board's table holds it within the page's OPEN_MS (worker.js, holdsSay);
a cart the board's Editor holds, the page's Editor refuses, "Open on the
console". The board is the web terminal's host harness (tests/test_moy_tty.py),
whose `hold` and `opens` are the board's Editor and its table.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_two_writers_e2e.py
"""

import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import time

import pytest

import web_e2e

sys.path.insert(0, os.path.dirname(__file__))

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

HELD = "moybyte.star_catcher.moy"
BOARDS = "moybyte.coin_quest.moy"
LIVE = ("(function () { var s = document.getElementById('s'); "
        "return !!(s && s.textContent == 'live'); })()")


@pytest.fixture(scope="module")
def tty_exe(tmp_path_factory):
    web_e2e.require("term", "signin")
    import test_moy_tty
    return test_moy_tty._build(tmp_path_factory.mktemp("tty"))


@pytest.fixture
def short():
    d = tempfile.mkdtemp(prefix="moyo")
    yield pathlib.Path(d)
    shutil.rmtree(d, ignore_errors=True)


def _edit(cart, tag):
    return [{"js": "window.__moyEdited = null, WORKER.postMessage({t: 'edit', cart: %s}), 1"
                   % json.dumps(cart)},
            {"waitFor": "window.__moyEdited != null", "timeout": 30000},
            {"wait": 1500},
            {"js": "window.__moyState().then(s => '%s ' + JSON.stringify("
                   "{edited: window.__moyEdited, screen: s.screen, notice: s.notice_up}))"
                   % tag}]


def test_the_page_s_editor_holds_its_cart_on_the_board_and_reads_the_board_s(
        tty_exe, tmp_path, short):
    import test_web_term_e2e as T
    host = T._board(tty_exe, short)
    server, base = T._serve(tmp_path, host.port)
    at = len(host.log())
    host.say("hold carts/" + BOARDS)            # the board's Editor holds one cart
    assert host.wait_line("HOLD", at) == "HOLD 1 carts/" + BOARDS
    seen, done = {}, threading.Event()

    def watch():
        # the page's hold as the board's table has it, asked every half
        # second while the page runs; then the board's Editor asks for it
        while not done.is_set():
            at = len(host.log())
            host.say("opens")
            got = host.wait_line("OPENS", at).split()[1:]
            if got:
                seen["opens"] = got
                at = len(host.log())
                host.say("hold carts/" + HELD)
                seen["hold"] = host.wait_line("HOLD", at)
                return
            time.sleep(0.5)

    t = threading.Thread(target=watch, daemon=True)
    try:
        t.start()
        # the page's Editor takes one cart; the cart the board holds, it
        # refuses, read-only: OPEN_MS (5 s) and then some lets its POST /open
        # land each way first
        out, js = web_e2e.run(
            tmp_path, "two_writers", "?dev=1&desktop=1" + T._qr_fragment(host),
            [{"waitFor": LIVE, "timeout": 60000}, {"wait": 6000}] + _edit(HELD, "PAGE")
            + [{"wait": 7000}] + _edit(BOARDS, "BOARD"),
            base, tmp_path / "chrome", boot_ms=60000)
        t.join(15)
    finally:
        done.set()
        server.terminate()
        host.end()
    page = T._tagged(js, "PAGE")
    assert page["edited"].startswith("editing Star Catcher"), page
    assert seen.get("opens") == ["carts/" + HELD], (seen, out[-3000:])
    assert seen.get("hold") == "HOLD 0 carts/" + HELD, seen
    board = T._tagged(js, "BOARD")
    assert board["edited"] == "Open on the console", board
    assert board["notice"] and board["notice"][0] == "Open on the console", board
