"""THE TWO WRITERS in a real browser against the board's own C
(runtime/system/open_guard.py, native/moy_net/moy_webhost.c): a page a
console serves, paired by the QR's token, opens a cart in its Editor and
the board's table holds it within the page's OPEN_MS (worker.js, holdsSay);
a cart the board's Editor holds, the page's Editor refuses, "Open on the
console"; an edit is unsaved until the board has it. The board is the web terminal's host harness (tests/test_moy_tty.py),
whose `hold` and `opens` are the board's Editor and its table.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_two_writers_e2e.py
"""

import json
import os
import pathlib
import shutil
import signal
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
FROZEN_S = 16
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


def test_a_page_s_edit_is_unsaved_until_the_board_has_it(tty_exe, tmp_path, short):
    """The tab's guard (page_tail.js's UNSAVED) stays up from an edit until
    the board has the file: the board stands still while the page types and
    its Editor writes to the page's own store, and the guard goes only after
    the board runs again and took the push."""
    import test_web_term_e2e as T
    host = T._board(tty_exe, short)
    server, base = T._serve(tmp_path, host.port)
    main = host.tree / "sd" / "moybyte" / "carts" / HELD / "main.py"
    before = main.read_text()
    ran, done = {}, threading.Event()

    def freeze():
        # the page's hold is on the board's table: its Editor is up
        while not done.is_set():
            at = len(host.log())
            host.say("opens")
            if host.wait_line("OPENS", at).split()[1:]:
                break
            time.sleep(0.25)
        os.kill(host.proc.pid, signal.SIGSTOP)
        done.wait(FROZEN_S)
        ran["board"] = main.read_text()
        ran["at"] = time.time() * 1000
        os.kill(host.proc.pid, signal.SIGCONT)

    look = "'%s ' + JSON.stringify({unsaved: UNSAVED, at: Date.now()})"
    t = threading.Thread(target=freeze, daemon=True)
    try:
        t.start()
        out, js = web_e2e.run(
            tmp_path, "unsaved", "?dev=1&desktop=1" + T._qr_fragment(host),
            [{"waitFor": LIVE, "timeout": 60000},
             {"js": "window.__moyEdited = null, WORKER.postMessage({t: 'edit', cart: %s, "
                    "tab: 'code'}), 1" % json.dumps(HELD)},
             {"waitFor": "window.__moyEdited != null", "timeout": 30000},
             {"wait": 6500},                     # OPEN_MS: the hold is said, the board still
             {"js": look % "OPENED"},
             {"js": "document.getElementById('cv').focus(), 1"},
             {"key": "#"}, {"wait": 5000},       # the idle save is long over
             {"js": look % "TYPED"},
             {"waitFor": "UNSAVED === false", "timeout": 60000},
             {"js": look % "LANDED"}],
            base, tmp_path / "chrome", boot_ms=60000)
        t.join(FROZEN_S + 5)
        after = main.read_text()
    finally:
        done.set()
        t.join(5)
        server.terminate()
        host.end()
    assert T._tagged(js, "OPENED")["unsaved"] is False, "nothing is edited yet"
    typed, landed = T._tagged(js, "TYPED"), T._tagged(js, "LANDED")
    assert typed["at"] < ran["at"], "the board ran again too soon to tell"
    assert ran["board"] == before, "the board stood still"
    assert typed["unsaved"] is True, "the page calls it saved before the board has it"
    assert landed["at"] > ran["at"]
    assert after != before and len(after) == len(before) + 1 and "#" in after, out[-2000:]


def test_a_page_that_slept_through_a_deletion_leaves_the_new_game_of_that_name_alone(tty_exe, tmp_path, short):
    """The board deletes the cart the page's Editor has open, and another
    takes its folder, all while nothing passes between the two
    (native/moy_store/moy_gone.h): what the page still had to send is refused,
    it is said, and the page has the new cart."""
    import test_web_term_e2e as T
    from runtime import moy_carts
    host = T._board(tty_exe, short)
    server, base = T._serve(tmp_path, host.port)
    folder = host.tree / "sd" / "moybyte" / "carts" / HELD
    ran, done = {}, threading.Event()
    new = "def update():\n    pass\n\n\ndef draw():\n    cls(3)\n"

    def swap():
        while not done.is_set():
            at = len(host.log())
            host.say("opens")
            if host.wait_line("OPENS", at).split()[1:]:
                break
            time.sleep(0.25)
        os.kill(host.proc.pid, signal.SIGSTOP)
        done.wait(FROZEN_S)
        ran["list"] = (folder.parent.parent / "deleted.json").exists()
        moy_carts.delete({"path": str(folder)})
        folder.mkdir()
        (folder / "main.py").write_text(new)
        (folder / "manifest.json").write_text(json.dumps(
            {"title": "Second Game", "id": HELD[:-4], "main": "main.py", "runtime": "python"}))
        os.kill(host.proc.pid, signal.SIGCONT)

    look = "window.__moyState().then(s => '%s ' + JSON.stringify({screen: s.screen, notice: s.notice_up}))"
    t = threading.Thread(target=swap, daemon=True)
    try:
        t.start()
        out, js = web_e2e.run(
            tmp_path, "slept", "?dev=1&desktop=1" + T._qr_fragment(host),
            [{"waitFor": LIVE, "timeout": 60000},
             {"js": "window.__moySaid = [], WORKER.addEventListener('message', (e) => { "
                    "if (e.data && e.data.t === 'imported') window.__moySaid.push(e.data.s); }), 1"},
             {"js": "window.__moyEdited = null, WORKER.postMessage({t: 'edit', cart: %s, "
                    "tab: 'code'}), 1" % json.dumps(HELD)},
             {"waitFor": "window.__moyEdited != null", "timeout": 30000},
             {"wait": 6500},
             {"js": "document.getElementById('cv').focus(), 1"},
             {"key": "#"}, {"wait": 5000},
             {"waitFor": "window.__moySaid.length > 0", "timeout": 60000},
             {"js": "'SAID ' + JSON.stringify(window.__moySaid)"},
             {"wait": 6000}, {"js": look % "GONE"}, {"shot": "gone"}]
            + _edit(HELD, "NEW"),
            base, tmp_path / "chrome", boot_ms=60000)
        t.join(FROZEN_S + 5)
        after = {p.name: p.read_text() for p in folder.iterdir() if p.is_file()}
    finally:
        done.set()
        t.join(5)
        server.terminate()
        host.end()
    assert ran["list"], "the page's pull made the board's list"
    assert after["main.py"] == new and "Second Game" in after["manifest.json"], out[-2000:]
    said = T._tagged(js, "SAID")
    assert len(said) == 1 and "the console deleted that game" in said[0], said
    print("GONE", T._tagged(js, "GONE"))
    assert T._tagged(js, "NEW")["edited"].startswith("editing Second Game"), (js, out[-2000:])
