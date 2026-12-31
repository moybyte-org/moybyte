# Map (grep -n a name to jump there):
#   session                           one console board, held open for a suite
#   reboot                            the session's board booted again, its driver kept
#   ready                             the console at its desk for a check, brought back once
#   at_the_start                      what a session holds before its first test
#   take_store                        the store as a session opens, given back as it closes
#   take_consent                      the consent records, given back and checked as it closes
#   take_files                        the user files, none of which a suite leaves behind
#   store_room                        give the store back mid-suite on a small one
#   -- the sprite lane                the corpora the host tests share: sprites, fonts
#   perf_diag                         PERF DIAG on for a block, put back after
#   a_vm_free_frame_makes_no_crossing  the zero-crossing check carts and compiled runs share
#   Background                        a background app's crossings told from the run's
#   -- the WebAssembly engine         wasm_modules, wasm_push, wasm_run
#   -- the Player path                wasm_carts_push, wasm_app_push, jet_push
#   published                         a published cart (Doom, Moy Mesh) pushed for a check, taken off after
#   -- the runaway watch              stuck_carts_push, tree_form_push, lanes_carts_push
"""The on-glass suite's harness (tests/glass): the console session and the
store it gives back, and what more than one area's checks use -- the
fixtures' pushes, the corpora the host tests share, the waits.

None of it is a test, and no check's body is here: a check is written once,
in the area module that runs it (tests/glass/test_<area>.py). What stays is
what a check reaches but does not own.
"""

import contextlib
import hashlib
import json
import os
import sys
import time
import warnings
from pathlib import Path

import pytest

import glass_over

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))          # p4_autotest.P4Board



@contextlib.contextmanager
def session(port, board_dir):
    """One board, held open for a whole suite.

    RESET OR ATTACH IS THE BOARD'S OWN DECLARATION, not a choice made here.
    `attach_only` in its `[serial]` block says the USB serial sits ON the SoC,
    so a reset pulse re-enumerates the device under this open handle and every
    read afterwards returns nothing, forever -- indistinguishable from a dead
    board. Such a board is attached to a desktop that is ALREADY running and
    left where it was found; `P4Board.reset()` refuses one outright. The same
    block supplies the line state at open, which is the other half of that
    hardware fact: an open with both lines LOW chip-resets a SoC-USB board.
    """
    from p4_autotest import P4Board
    b = P4Board(port, board_dir=board_dir)
    b.lost, b.adrift = False, None      # `ready`: gone for good; left somewhere by a start
    try:
        if b.attach_only:
            # A first drain absorbs whatever diag lines are mid-flight before
            # the first command's reply is awaited.
            b.drain(0.8)
            if b.cmd("state", wait_for="STATE ", timeout=10.0) is None:
                raise RuntimeError(
                    "%s did not answer `state` on %s -- is the desktop "
                    "running? (this suite attaches, it does not reset)"
                    % (b.expect_board or Path(board_dir).name, port))
            # Identity, not just liveness: both S3s share usb id 303a:1001 and
            # answer `state` just as happily, so an answer alone proves only
            # that SOME console is listening. A `PORT=auto` resolves it; an
            # explicit port aimed at the wrong board raises here.
            b.verify_board()
        else:
            b.reset()                  # verifies identity once the desk is up
        at_the_start(b)
        if give_screen_back(b):
            reboot(b, board_dir)
        signing_ready(b, board_dir)
        import push_cart
        b.store_id = push_cart.store_id(b)
        os.environ[push_cart.SUITE] = os.urandom(4).hex()   # its pushes', and those of the tools it runs
        before = b.store_before = take_store(b)
        consent, files = take_consent(b), take_files(b)
        try:
            yield b
        finally:
            turned = left = ()
            if not b.lost:              # else the next session gives its store back
                give_store_back(b, before, b.store_id)
                turned = give_consent_back(b, consent)
                left = files_left(b, files)
        assert not left, (
            "the suite left files of its own on the store: %s (the last test it ran: %s)"
            % (", ".join(left), os.environ.get("PYTEST_CURRENT_TEST", "none").split(" ")[0]))
        assert not turned, (
            "the suite turned App permissions switches of %r and left them "
            "(given back)" % (turned,))
    finally:
        os.environ.pop("MOYBYTE_SUITE", None)
        b.close()


def reboot(board, board_dir, by=None, says="KERNEL test ", secs=60.0, window=False):
    """The session's board booted again, as `tools/board.py BOARD reboot`
    boots it, on the session's own driver: a resettable board through its
    reset line; an attach-only one with its port closed, through esptool
    (which a SoC-USB board survives, the port node renumbering), the desk
    waited for, the port opened again and the desk's first frame waited
    for. Then what `at_the_start` holds, and that the console is on the
    session's store: a card that missed the start leaves it on its internal
    one, which no check after it means. `by` is an expression on the console
    that restarts it in place of the reset, one of `moy_kernel.test`'s, or another whose restart is told by a line
    that begins `says`, the desk back within `secs`; the start's lines are
    looked for from there on, so none of a fast start's is read past. `window`:
    the desk may come back with one open, which tells how a game ended."""
    board.adrift = "a start of the session's own did not end at the desk"
    if by is not None:
        n0 = len(board.lines)
        board._write_line("py " + by)
        said, n0 = _line_since(board, n0, says, 20.0)
        assert said is not None, "`%s` restarted nothing" % by
    if not board.attach_only:
        if by is None:
            board.reset()
        else:
            assert _said_since(board, n0, "desktop running", secs), "no desk after `%s`" % by
            _first_frame(board)
    else:
        import board as tool              # tools/board.py
        name = board.expect_board or Path(board_dir).name
        dirs = {name: str(board_dir)}
        port = tool.stable(board.ser.port)
        board.close()
        if by is None:
            tool.esptool_reset(name, dirs, port)
        tool.wait_for_desk(name, dirs, port, quiet=True, reset=True)
        board.reopen(tool.stable(port) if os.path.exists(port)
                     else tool.stable(tool.resolve(name, dirs)[0]))
        _first_frame(board)
    at_the_start(board, window)
    if hasattr(board, "store_id"):
        import push_cart
        now = push_cart.store_id(board)
        assert now == board.store_id, (
            "the console started on another store (%r, the session's is %r): did the card "
            "miss the start?" % (now, board.store_id))
    board.adrift = None


def _first_frame(board):
    """The desk answers before its first frame, which the console draws once
    the boot animation hands the glass back."""
    end = time.monotonic() + 30.0
    while time.monotonic() < end and not board.pyval(
            "ws.frame_state.frames_drawn", timeout=5.0):
        board.drain(0.5)


BENCH_IMAGE = "getattr(__import__('_ota_build'), 'BENCH', False)"
# A Lua cart's (path, version) by its title, and the bytes and signature of the
# chunk in its folder (None: none there).
LUA_SEED = "[(c['path'], c.get('version') or 0) for c in ws.carts.all if c['title'] == %r]"
LUA_CHUNK = ("ws.with_sd(lambda: (lambda o, d, n: (o.stat(d + '/' + n)[6], (lambda f: "
             "(f.seek(-64, 2), f.read(), f.close())[1])(open(d + '/' + n, 'rb'))) "
             "if n in o.listdir(d) else None)(__import__('os'), %r, %r))")


def signing_ready(b, board_dir):
    """What this run signs with, against the board: with the bench keys named,
    its image must trust them (built with them named too); and each Lua cart
    of the image's seed on its store holds its chunk under a key this run's
    image trusts, pushed where it does not. A seed at a version the store has
    is never written again, so a store first seeded by an image with other
    keys, or none, runs that cart from RAM until its next version."""
    import tempfile
    import push_cart as pc
    from tools import bench_keys, board_config, lua_sign
    import gen_device_carts as gen
    if os.environ.get(bench_keys.ENV) and not b.pyval(BENCH_IMAGE, timeout=10, strict=True):
        raise RuntimeError("$%s is named and this board's image was built without it: "
                           "build and flash it with the keys named" % bench_keys.ENV)
    key = lua_sign.signing_key()
    if key is None or not board_config.code_area(board_dir):
        return
    trusted = {lua_sign.PUBLIC_KEY, lua_sign.public_hex(key)}
    src = ROOT / "system_carts"
    for folder, man in gen.read_manifests(str(src)):
        base = src / (folder + ".moy")
        if man.get("runtime") != "lua" or not gen.in_image(man):
            continue
        at = b.pyval(LUA_SEED % man["title"], timeout=20, strict=True)
        if not at or int(at[0][1]) != int(man.get("version", 0)):
            continue
        for name, want in sorted(lua_sign.signed_chunks(str(base), key).items()):
            had = b.pyval(LUA_CHUNK % (at[0][0], name), timeout=20, strict=True)
            if had and had[0] == len(want) and lua_sign.holds(
                    want[:-lua_sign.SIG_BYTES], had[1], trusted):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                local = os.path.join(tmp, name)
                with open(local, "wb") as f:
                    f.write(want)
                pc.push_file_raw(b, local, at[0][0] + "/" + name,
                                 pc.raw_link(b, board_config.load(board_dir)["serial"]))
            b.pyval(RESCAN, timeout=60)
            print("SIGNED: %s's %s was %s, and is this run's now"
                  % (man["title"], name, "under another key" if had else "missing"))


AT_DESK = ("stack", "desk", "order", "front")


def away(st, window=False, closed=False):
    """What the snapshot `st` (`state`) shows in front of the desk a console
    boots to, {} where that desk stands alone (`window`: or with one open;
    `closed`: or the launcher without it, as a game that was left leaves it)."""
    if ((closed or st.get("desk") is not False) and not st.get("front")
            and (window or not (st.get("order") or left_over((), st.get("stack"))))):
        return {}
    return {k: st.get(k) for k in AT_DESK if k in st}


def _by_hand(board, keys=None):
    """The console taken to its desk as `tools/board.py BOARD desk` takes it:
    its state then."""
    import argparse
    import board as tool
    tool.cmd_desk(board, argparse.Namespace(board=board.expect_board))
    return board.state(keys=keys, timeout=20)


def ready(board, restart, keys=AT_DESK):
    """The console at the desk it boots to, for the check about to run: the
    fields `keys` of its state there. One found anywhere else, or that does not
    answer, or that a start left somewhere, is brought back once: to its desk,
    and where that is not enough by a start (`restart`). Where that fails too
    the run ends here (glass_over): no check after it says anything of itself."""
    st, found = None, board.adrift
    try:
        st = board.state(keys=keys, timeout=20)
        found = found or away(st, closed=True)
        if not found:
            return st
        if not board.adrift:
            st = _by_hand(board, keys)
            if not away(st):
                glass_over.brought(found)
                return st
    except Exception as exc:  # noqa: BLE001 -- a start is the way back from any of them
        found = found or _said(exc)
    try:
        restart()
        st = board.state(keys=keys, timeout=20)
        left = away(st)
    except Exception as exc:  # noqa: BLE001 -- said in the run's one failure
        left = _said(exc)
    if left:
        try:
            gone = board.cmd("state desk", wait_for="STATE ", timeout=5.0) is None
        except Exception:  # noqa: BLE001 -- its port is gone
            gone = True
        if gone:
            board.lost = True
            board.close()
        glass_over.end("the console was not at its desk (%s), and a start did not bring it back (%s): "
                       "the run ends here" % (found, left))
    glass_over.brought(found)
    return st


def _said(exc):
    return "%s: %s" % (type(exc).__name__, (str(exc).splitlines() or [""])[0])


def at_the_start(board, window=False):
    """What a session holds before its first test: the `py` probe reaches
    the live console (its frame counter has moved, the loop objects are in
    its scope), and the console is at its desk with nothing in front, brought
    there where it started with an app (`window`: or with one window open)."""
    line = board.cmd("py ws.frame_state.frames_drawn", wait_for="PY ")
    assert line is not None and line.startswith("PY "), line
    assert int(line.split("PY ", 1)[1]) > 0, line
    line = board.cmd("py boot.done", wait_for="PY ")
    assert line == "PY True", line
    found = away(board.state(), window)
    if found:
        left = away(_by_hand(board))
        assert not left, "not at the desk as it boots, and not brought there: %r (found %r)" % (left, found)
        glass_over.brought(found)
    # The dev channel's `web` keeps the browser console's switch on until its
    # test turns it off; a session killed in between leaves a console that
    # serves, and holds the radio, from every later boot, and the radio's
    # checks (the station after `pkg`, WiFi off at rest) fail for it.
    if board.pyval("getattr(ws, 'web', None) is not None and ws.system.get('web') is True"):
        board.pyval("ws.web.turn(False) or 1", timeout=20, strict=True)
        print("on_glass: the browser console was left switched on; turned off")


# A suite pushes fixtures (the compiled wasm carts, the stuck pair, the jet,
# the conformance carts ...) and most of them never take their own cart back
# off. The session gives the store back: every folder a suite push made and
# marked (push_cart.make_folder) goes when it closes, removed the way the
# console removes a cart (`push_cart.remove_folders`: pkg.removed, the record,
# the folder, the files it wrote, its consent and keys). A session that never
# closed (killed, a board that stopped answering) leaves its marks, and the
# next one removes those folders when it opens, and a cart of a name only a
# suite gives (glass_leftovers.BENCH); but none that a person may have worked
# on since, which stays, is named, and takes no push (push_cart.KeptFolder).
# Every name taken off, by a check or by the session, is said at the run's end
# (glass_over.stored). A push only marks a folder it made, so
# one that was there -- the owner's own carts, an installed Doom a test pushes
# over -- survives a pass, and so does one a script of somebody's own made
# (push_cart.HAND). A folder with no mark is never taken off, listed at
# the start or not (push_cart.py, WHAT A TOOL MAY TAKE OFF A STORE): the
# session names what appeared, and a check that makes a cart on the console
# marks it itself (`mark_pushed`).

def mark_pushed(board, dest):
    """Mark the folder `dest` (a path on the board), which this check made on
    the console, so the session removes it if the check does not."""
    import push_cart as pc
    assert pc.install(board, pc.HELPERS + pc.STORE), "could not install the store helpers"
    dest = dest.rstrip("/")
    board.pyval("ws._g['_mark'](%r, %r, %r)" % (dest, pc.MARK, pc.said(dest.rsplit("/", 1)[-1])),
                timeout=30, strict=True)


def _taken(when, stay=None):
    """What push_cart took off the store since this last asked, and the
    folders `stay` ({name: why}) it left, said for the run's log."""
    import push_cart as pc
    off = list(dict.fromkeys(pc.TAKEN))
    pc.TAKEN.clear()
    if off:
        glass_over.stored("%s, taken off: %s" % (when, ", ".join(off)))
    if stay:
        glass_over.stored("%s, left for somebody to look at: %s"
                          % (when, ", ".join("%s (%s)" % fw for fw in sorted(stay.items()))))


def take_store(board):
    """The carts folder's folders now (a list), after removing those an
    earlier session left that nobody worked on since: the marked, and the
    bench's own names. None when the board did not list it. Never raises."""
    import glass_leftovers as gl
    import push_cart as pc
    pc.TAKEN.clear()
    try:
        now = pc.store_folders(board, (pc.MARK,))
        if now is None:
            return None
        off = [f for f, why in now if why == ""]
        stay = {f: why for f, why in now if why}
        root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/") + "/"
        bench = [f for f, why in now if why is None and f in gl.BENCH]
        for f in bench:
            if "journal" in board.pyval("ws._g['_ls'](%r)" % (root + f), timeout=20, strict=True):
                stay[f] = "edited"
        bench = [f for f in bench if f not in stay]
        left = pc.remove_folders(board, off) + pc.remove_folders(board, bench, named=True)
        if left:
            warnings.warn("an earlier session's pushes are still on the store: %r"
                          % (left,))
        had = [f for f, _why in now if f not in off + bench]
        _taken("at the opening", stay)
        known = sorted(set(had) & gl.fixtures() - set(stay))
        if known:
            glass_over.stored("at the opening, " + gl.say((), known))
        return had
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not read the store: %r" % (exc,))
        return None


def give_store_back(board, before, store=None, when="at the close"):
    """Remove every folder this session made and marked, and name each other
    one that `before` lacks, where the console is still on `store`. Never
    raises (it runs while a failing suite unwinds): what it could not remove
    is a warning."""
    import push_cart as pc
    try:
        _taken("by the checks")
        now = pc.store_folders(board, (pc.MARK,))
        if now is None:
            raise RuntimeError("the board did not list its store")
        left = pc.remove_folders(board, [f for f, why in now if why == ""])
        _taken(when, {f: why for f, why in now if why and f not in (before or ())})
        if left is None:
            raise RuntimeError("the board did not list its store")
        if left:
            warnings.warn("the suite left folders on the store: %r" % (left,))
        if pc.store_id(board) != store:
            warnings.warn("the console ends on another store than the session began on")
        elif before is not None:
            new = [f for f, why in now if why is None and f not in before]
            if new:
                warnings.warn("on the store since the session began, and not a push's, so they "
                              "stay (tools/board.py BOARD remove): %r" % (new,))
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not give the store back: %r" % (exc,))


# The way up the console stood before a check turned it, kept on the board while
# the check runs: one killed there leaves it for the next session.
SCREEN = "suite_screen"


def keep_screen(board, name):
    """`name` kept as the way up to give back, written at once; None: given back."""
    board.pyval("(ws.system.%s, ws.with_sd(ws.system.flush)) and 1"
                % ("delete(%r)" % SCREEN if name is None else "set(%r, %r)" % (SCREEN, name)),
                timeout=20, strict=True)


def give_screen_back(board):
    """The way up a killed check left turned, set again for the next start: whether
    the console has to start for it."""
    was = board.pyval("ws.system.get(%r)" % SCREEN, strict=True)
    if was is None:
        return False
    turned = board.pyval("ws.toggles.screen()[1]", strict=True) != was
    if turned:
        board.pyval("ws.toggles.set_screen(%r) or 1" % was, strict=True)
        print("on_glass: an earlier session left the screen turned; %s again" % was)
    keep_screen(board, None)
    return turned


# What a person makes -- drawings, notes, songs, stories -- a check may make too,
# and takes away itself: nothing marks a file as a suite's, so the session
# removes none. It fails naming what is there that was not.

FILE_KINDS = ("drawings", "docs", "music", "stories")


def take_files(board, page=16):
    """The user files' names by kind as the session opens, None when the
    board did not answer. Never raises. A reply's line is short: `page` names
    each."""
    try:
        out = {}
        for k in FILE_KINDS:
            n = board.pyval("setattr(ws, '_fl', ws.carts_store.list_files(%r, ws.carts_root) "
                            "or []) or len(ws._fl)" % k, timeout=30, strict=True)
            out[k] = [f for i in range(0, n, page) for f in
                      board.pyval("ws._fl[%d:%d]" % (i, i + page), strict=True)]
        board.pyval("setattr(ws, '_fl', None)", strict=True)
        return out
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not list the user files: %r" % (exc,))
        return None


def files_left(board, before):
    """The user files, `kind/name`, that `before` lacks. Never raises."""
    now = take_files(board) if before is not None else None
    return ["%s/%s" % (k, n) for k in sorted(now or {}) for n in now[k]
            if n not in before[k]]


# The consent records go back too (`push_cart.consent_take`): Settings' App
# permissions switches are the owner's, and a check's tap or key on that page
# turns one. A record a push added goes with the push; one that was there and
# moved is put back, and the session then FAILS naming its app, because a
# check that turns a switch owes it back itself.

def take_consent(board):
    """The consent records as the session opens (`push_cart.consent_take`),
    None when the board did not answer. Never raises."""
    import push_cart as pc
    try:
        return pc.consent_take(board)
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not read the consent records: %r" % (exc,))
        return None


def give_consent_back(board, before):
    """Put the consent records back as they were (`push_cart.consent_give_back`)
    and return the app ids whose record the suite moved. Never raises (it
    runs while a failing suite unwinds): what it could not give back is a
    warning, and so is every app it names."""
    import push_cart as pc
    try:
        turned = pc.consent_give_back(board, before) or []
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not give the consent records back: %r" % (exc,))
        return []
    if turned:
        warnings.warn("the suite moved the consent records of %r: given back" % (turned,))
    return turned


def store_room(board, blocks):
    """Give the store back mid-suite when fewer than `blocks` 4 KiB blocks of
    it are free: every folder a push made goes
    (`give_store_back`), so a board whose store is small (the 2.7 MB tail of
    a 16 MB flash, a third of it the seeds') has room for the next fixture.
    A fixture a later check reads is pushed again by that check, which is why
    a suite for such a board scopes them to the test. Returns the free blocks
    after."""
    def free():
        # littlefs can report more used than there is: a negative is none
        return max(0, board.pyval("__import__('os').statvfs('/moy/carts')",
                                  timeout=20, strict=True)[3])
    if free() < blocks:
        store_as_begun(board)
    return free()


def store_as_begun(board):
    """The store without what a push made, scanned again, where the session
    knows what it held at its start."""
    if getattr(board, "store_before", None) is not None:
        give_store_back(board, board.store_before, board.store_id, when="for the room")
        board.pyval(RESCAN, timeout=60)


# The store scanned again for the folders a suite pushed, each cart on the
# shelf then recorded as made on the console (`Consent.made`): a pushed cart
# is one that arrived as files, which the console asks about on its first
# run (runtime/shell/app_perms.py, `asks_first`), and a suite runs it on its
# manifest as written.
RESCAN = ("len(ws.carts.synced() or ()) + len([ws.consent.made("
          "__import__('app_perms').app_id(c)) for c in ws.carts.all])")


# The fields `cart_up` returns (`state`'s keys), what its callers read of a
# run that just started: the run, its frames (the console's and the kernel
# Player's), its verdict, the screen and the stack.
UP_KEYS = ("screen", "frames", "cart", "notice", "cart_error", "front", "play", "run",
           "tick", "uncap", "stack", "desk", "upcalls")


def cart_up(board, title=None, frames=30, most=2.5):
    """`state` once the run `run` started has said how it went: its error or
    its notice, or `frames` frames drawn (its Player's where the kernel runs
    it, else the console's) with `title` (any cart when None) in front; at
    `most` seconds, as it then is. A launch's own first frames are where an
    init's trap or a fit's notice shows, so this is the wait a fixed drain
    once stood in for."""
    import time
    end = time.time() + most
    f0 = None
    while True:
        st = board.state(keys=UP_KEYS)
        if st.get("cart_error") or st.get("notice") or time.time() >= end:
            return st
        if st.get("cart") and (title is None or st["cart"] == title):
            n = (st.get("play") or {}).get("frames")
            if n is None:
                f0 = st.get("frames", 0) if f0 is None else f0
                n = st.get("frames", 0) - f0
            if n >= frames:
                return st
        board.drain(0.1)


# The fields `run_gone` returns (`state`'s keys): the run, the front, where
# the door left the console.
GONE_KEYS = ("screen", "frames", "cart", "front", "stack", "desk", "order")


def can_front(board):
    """Whether this board's compositor gives the kernel a front
    (`ws.front_bind`), asked once a session. Asked BEFORE a launch: a `py`
    in a run's first frames is a console frame of the run, and the front
    takes it a frame late."""
    fronts = getattr(board, "_fronts", None)
    if fronts is None:
        fronts = board._fronts = bool(board.pyval(
            "getattr(ws, 'front_bind', None) is not None", strict=True))
    return fronts


def launched(board, title, fronts, most=2.0):
    """The wait after a launch whose next read decides whether the run took
    the kernel's front: on a board whose compositor gives no front
    (`fronts`, can_front's) the run's own frames (`cart_up`); where one may
    take it, the whole `most` seconds, as a front comes once the glass
    around the game is still, frames after the launch."""
    if fronts:
        board.drain(most)
    else:
        cart_up(board, title, most=most)


def run_gone(board, most=1.5):
    """`state` once the run a door ended has gone (no cart and no run in the
    kernel's front, at `most` seconds as it then is) and the console has
    stopped drawing, within 0.8 s more. A door's close lands over a few
    frames, so this is the wait a fixed drain once stood in for, the
    drain's seconds its ceiling."""
    import time
    end = time.time() + most
    while True:
        st = board.state(keys=GONE_KEYS)
        if (not st.get("cart") and not st.get("front")) or time.time() >= end:
            break
        board.drain(0.1)
    # and the console still, as a launch after it expects (P4Board._settle)
    return _steady(board, GONE_KEYS, 0.8)


def rest_holders(board):
    """The radio's holders on a console at rest: none, but `ssh` while its
    SSH server serves (a password set on the board,
    runtime/system/ssh_service.py), which holds the radio for as long as it
    does. Read from the board, never assumed: a board with no password must
    still hold nothing."""
    serving = board.pyval("__import__('ssh_service')._state['serving']")
    return ["ssh"] if serving is True else []


def radio_rest_end(board):
    """End the rest of the last request's radio (native/moy_kernel/moy_lease.h's
    THE REST, `[net] radio_rest_ms`), so what is still held is a holder's. A
    hold not let go stays."""
    board.pyval("__import__('moy_lease').wifi_rests(0) or 1", timeout=20, strict=True)


def station_up(board):
    """Whether the kernel's WiFi driver has the station started
    (`moy_net.wifi_status()`): the radio itself, which the console's view
    (`state`'s `wifi`) stops seeing once the last hold lets it go. None on an
    image with no kernel driver."""
    got = board.pyval("getattr(__import__('moy_net'), 'wifi_status', lambda: None)()",
                      strict=True)
    return None if got is None else bool(got[1])


JOIN_ASKS = 3


def join_s(board):
    """What this console gives one join, in seconds (device_wifi.JOIN_MS). A
    weak signal can take longer, so a check whose claim is not the join asks
    JOIN_ASKS times, as a person would, and says how long it took."""
    return board.pyval("__import__('device_wifi').JOIN_MS", timeout=20, strict=True) / 1000.0


def station_joined(board):
    """Wait until the station a holder keeps up has its address."""
    t0, most = time.monotonic(), JOIN_ASKS * join_s(board)
    while True:
        st = board.pyval("__import__('moy_net').wifi_status()", timeout=20, strict=True)
        if st[2]:
            break
        assert time.monotonic() - t0 < most, (
            "the network did not take this board within %.0f s (reason %r)" % (most, st[-1]))
        board.drain(0.2)
    print("JOIN %.1f s" % (time.monotonic() - t0))


def pkg_update(board):
    """`pkg update`'s lines, once it went through. A console that knows no
    network skips; one whose join outlasted what a request waits for it is
    asked again (`join_s`)."""
    import pytest
    for k in range(JOIN_ASKS):
        t0 = time.monotonic()
        st, out = _sh(board, "pkg update", timeout=120)
        print("PKG UPDATE %.1f s, ask %d" % (time.monotonic() - t0, k + 1))
        if st == 0 or not any("Wi-Fi isn't connected" in l for l in out):
            break
        if not board.pyval("__import__('console_webhost')._networks(ws)", timeout=20,
                           strict=True):
            pytest.skip("this console knows no network")
    if st != 0 and any("reach" in l or "memory" in l for l in out):
        pytest.skip("no network: %r" % out)
    assert st == 0, out
    return out


def left_over(found, now):
    """What `now` (the radio's holders, the desk's stack) holds that `found`
    did not, past the two places a console rests: which of the desk and its
    launcher is on top, and what a check closed, is no leftover."""
    return [x for x in now or () if x not in (found or ()) and x not in ("launcher", "desk")]


# The board's last crash (moy_crash.last(): kept in NVS over restarts and
# flashes), as what tells one from another.
CRASH = ("(lambda r: r and [r.get(k) for k in ('build', 'boot', 'uptime_ms', 'what', "
         "'task', 'reset', 'pid')])(__import__('moy_crash').last())")


def crash_left(found, now):
    """What to say of `now`, a CRASH read after a check, beside `found`, the
    one before it: None where it is the same one, or a run's own end
    (it has a pid) and not the console's."""
    if not now or now == found or now[6] is not None:
        return None
    build, boot, up, what, task = now[:5]
    return ("the console crashed: %s in %s, %.1f s after boot %s of build %08x; "
            "tools/coredump.py show BOARD reads its dump" % (what, task, up / 1000, boot, build))


def _home_desk(board):
    """Home, and on a windowed tier the desk again: there home is the
    fullscreen Library, and the next test expects the desk it booted to."""
    board.pyexec("ws.home.go_home()", strict=True)
    st = board._settle(lambda s: True, 1.5)
    if st.get("desk") is False:
        board.pyexec("ws.home.open_desk()", strict=True)
        board._settle(lambda s: s.get("desk"), 1.0)


# The painter (docs/theme_and_shell_2026-11.md §3.4): tests/test_ui_painter.py's
# scenes without text, each (surface, metrics, rect) on a 16x12 canvas
# cleared to 9, as one installed package's `desk` surface.
PAINTER_SCENES = (
    ("raised, fill 7", {}, (2, 2, 6, 5)),
    ("sunken, fill 7", {}, (2, 2, 6, 5)),
    ("etched, fill 7", {}, (2, 2, 6, 5)),
    ("bevel2, fill 7", {}, (2, 2, 6, 5)),
    ("raised, fill 7, border 12", {}, (2, 2, 6, 5)),
    ("fill 7, shadow", {}, (2, 2, 6, 5)),
    ("fill 7, border 12", {"radius": 1}, (2, 2, 8, 6)),
    ("fill 7, border 12", {"radius": 2}, (2, 2, 8, 6)),
    ("raised, fill 7, border 12", {"radius": 3}, (2, 2, 8, 8)),
    ("dither 7/0", {}, (2, 2, 4, 4)),
    ("dither 7/0", {}, (3, 2, 9, 4)),
    ("pinstripe 7/0", {}, (2, 1, 11, 7)),
    ("gradient 7/0", {}, (0, 0, 16, 12)),
)


def _painter_src(text, metrics):
    return json.dumps({"format": 2, "name": "painted", "metrics": metrics,
                       "surfaces": {"desk": {"rest": text}}}).encode()


def painter_host_frames():
    """The host's index frame of each PAINTER_SCENES scene."""
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    from runtime import ui_draw
    from runtime.chrome import theme_colors
    from runtime.host_canvas import indices_of, make_system_canvas
    th = theme_colors("night")
    out = []
    try:
        for text, metrics, rect in PAINTER_SCENES:
            assert moy_ui.theme_install(_painter_src(text, metrics))[0] == 0
            ui_draw.use_shape("painted")
            cv = make_system_canvas(16, 12)
            cv.cls(9)
            assert ui_draw.paint(cv, th, rect, "desk")
            out.append(bytes(indices_of(cv)))
    finally:
        ui_draw.use_shape(None)
    return out


# -- the sprite lane (docs/theme_and_shell_2026-11.md §3.6) -------------------------------

SPRITE_FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "fixtures", "themes", "sprig.moy", "parts.moygfx")
# (what, args, font scale) into a 48x40 frame over index 9: `paint` a part in
# a state into a rect, `frame` a window (rect, title_h, active), its title "".
SPRITE_SCENES = (
    ("paint", ("button", "rest", (2, 3, 40, 30)), 1),
    ("paint", ("button", "pressed", (5, 5, 12, 9)), 1),
    ("paint", ("button", "on", (-6, -4, 30, 20)), 2),
    ("paint", ("desk.icon", "rest", (4, 2, 36, 36)), 1),
    ("paint", ("desk.icon", "rest", (1, 1, 46, 38)), 2),
    ("frame", ((2, 2, 42, 30), 14, True), 1),
    ("frame", ((0, 1, 44, 34), 12, False), 1),
)
_SPRITE_THEME = b'{"format":2,"name":"spr","colors":{"dark":{"accent":12,"title":3}}}'


def sprite_host_frames():
    """The host's index frame of each SPRITE_SCENES scene, drawn from the
    fixture sheet under a theme that names no font, surface or depth."""
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    from runtime import ui_draw
    from runtime.chrome import theme_colors
    from runtime.host_canvas import indices_of, make_system_canvas
    with open(SPRITE_FIXTURE, "rb") as f:
        sheet = f.read()
    out = []
    try:
        assert moy_ui.theme_install(_SPRITE_THEME)[0] == 0
        ui_draw.use_shape("spr")
        ui_draw.use_depth("spr", False)
        assert ui_draw.sheet_load(sheet) == 0
        th = theme_colors("spr")
        for what, args, fs in SPRITE_SCENES:
            cv = make_system_canvas(48, 40, font_scale=fs)
            cv.cls(9)
            if what == "paint":
                assert ui_draw.paint(cv, th, args[2], args[0], args[1])
            else:
                ui_draw.frame(cv, th, args[0], args[1], "", args[2], True, fs)
            out.append(bytes(indices_of(cv)))
    finally:
        ui_draw.sheet_clear()
        ui_draw.use_shape(None)
        ui_draw.use_depth(None, False)
        moy_ui.theme_uninstall()
    return out


def sheet_corpus(n, seed=11):
    """The fixture sheet, its cuts and a mutant per draw: a nibble or a
    byte flipped anywhere, a line break dropped or doubled, bytes inserted
    (a space, a CR, a letter past f) or cut; and the caps' edges."""
    import random
    with open(SPRITE_FIXTURE, "rb") as f:
        good = f.read()
    rng = random.Random(seed)
    w = 128
    out = [good, b"", b"\n", good[:w], good[:w + 1], good.upper(), good.replace(b"\n", b"\r\n"),
           b"0" * w + b"\n", b"0" * (w + 1), b"1\n" * 256, b"1\n" * 257,
           b" " * (256 * (w + 2)), b" " * (256 * (w + 2) + 1)]
    alphabet = b"0123456789abcdefABCDEFgz \r\n\t\x00\xff"
    while len(out) < n:
        b = bytearray(good)
        for _m in range(rng.randint(1, 4)):
            op = rng.randrange(5)
            i = rng.randrange(len(b))
            if op == 0:
                b[i] = rng.choice(alphabet)
            elif op == 1:
                b[i] = rng.randrange(256)
            elif op == 2:
                del b[i]
            elif op == 3:
                b[i:i] = bytes([rng.choice(alphabet)])
            else:
                b = b[:i]
        out.append(bytes(b))
    return out


# -- the font lane (docs/theme_and_shell_2026-11.md §3.7) ---------------------------------

FONT_FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "fixtures", "fonts", "sample6x9.fnt")
# Version 2 cuts of tests/fixtures/fonts/inter_subset.ttf at 13 px, 1, 2 and 4
# bpp (tools/make_font.py face; tests/test_make_font.py rebuilds them).
FONT_FIXTURES_V2 = tuple(os.path.join(os.path.dirname(FONT_FIXTURE), "sample_v2_%d.fnt" % b)
                         for b in (1, 2, 4))
FONT_PROBE = "Hi, there! 0123 ~{|} AVTa \u00e9\u2212\u2026"


def font_corpus(n, seed=7):
    """The sample fonts (version 1 and 2), their cuts and a mutant per draw:
    truncations, a byte flipped anywhere (header, tables, glyphs) or in the
    header, the index and the records, bytes inserted or dropped (every
    table then lands off its offset)."""
    import random
    goods = []
    for p in (FONT_FIXTURE,) + FONT_FIXTURES_V2:
        with open(p, "rb") as f:
            goods.append(f.read())
    rng = random.Random(seed)
    out = [goods[0], goods[0][:15], goods[0][:16], goods[0][:-1], b"", b"MFNT",
           goods[0] + b"\0"] + goods[1:] + [g[:-1] for g in goods[1:]]
    while len(out) < n:
        b = bytearray(goods[len(out) % len(goods)])
        for _m in range(rng.randint(1, 3)):
            if len(b) < 16:
                break
            op = rng.randrange(6)
            i = rng.randrange(len(b))
            if op == 0:
                b[i] = rng.randrange(256)
            elif op == 1:
                b[rng.randrange(16)] = rng.randrange(256)
            elif op == 2:
                del b[i]
            elif op == 3:
                b[i:i] = bytes([rng.randrange(256)])
            elif op == 4:
                b[rng.randrange(min(len(b), 16 + 256 + 8 * 32))] = rng.randrange(256)
            else:
                b = b[:i]
        out.append(bytes(b))
    return out


# A fuzzed run of prints and labels in version 2 fonts, `glyph_cases(make, out,
# sources)`: `make(w, h, fs)` a system canvas, `out(i, bytes)` each case's
# buffer, `sources` the font files' bytes. Python both interpreters run alike
# (its generator is its own), so the host and a board draw the same cases.
GLYPH_CASES = r'''
class _GlyphLcg:
    """One generator both interpreters step alike."""

    def __init__(self, seed):
        self.s = seed

    def getrandbits(self, n):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return (self.s >> 8) & ((1 << n) - 1)


_grng = _GlyphLcg(@SEED@)
GLYPH_TEXTS = ("AVTa yo., 0123", "Hi \u00e9\u2212\u2026", "Wi-Fi  Tray", "x")


def glyph_cases(make, out, sources):
    was_ui, was_print = moy_ui.font("ui")[0], moy_ui.print_font()
    fids = [moy_ui.font_load(src)[1] for src in sources]
    for i in range(@N@):
        fs = 1 + _grng.getrandbits(1)
        cv = make(96, 32, fs)
        cv.cls(_grng.getrandbits(6))
        for _k in range(3):
            cv.rect(_grng.getrandbits(6), _grng.getrandbits(5), 30, 12, _grng.getrandbits(6))
        fid = fids[_grng.getrandbits(8) % len(fids)]
        moy_ui.use_font("ui", fid)
        moy_ui.print_font(fid)
        s = GLYPH_TEXTS[_grng.getrandbits(8) % len(GLYPH_TEXTS)]
        cv.camera(_grng.getrandbits(4) - 8, _grng.getrandbits(3) - 4)
        if _grng.getrandbits(1):
            cv.clip(_grng.getrandbits(4), _grng.getrandbits(3), 70, 24)
        cv.print(s, _grng.getrandbits(5) - 8, _grng.getrandbits(4) - 4, _grng.getrandbits(6))
        cv.camera()
        cv.clip()
        bg = _grng.getrandbits(6)
        cv.rect(2, 10, 90, 20, bg)
        shadow = None
        if _grng.getrandbits(1):
            shadow = (_grng.getrandbits(6), 1 + _grng.getrandbits(8) % 255, 1, 1)
        moy_ui.label(cv, (2, 10, 90, 20), s, _grng.getrandbits(6), 0,
                     bg if _grng.getrandbits(1) else None, shadow)
        cv.flush_batch()
        out(i, bytes(cv._buf))
    moy_ui.print_font(was_print)
    moy_ui.use_font("ui", was_ui)
    for f in fids:
        moy_ui.font_free(f)
'''


def font_answer(mod, src):
    """What a moy_ui answers for one font file: the load's code, then for a
    loaded font its metrics and the probe's width at scales 1 and 2, the
    font freed again. The id is left out: a slot's generation is history."""
    rc, fid = mod.font_load(src)
    if rc != 0:
        return (rc, None, None)
    try:
        return (rc, mod.font_info(fid),
                (mod.text_width(FONT_PROBE, 1, fid), mod.text_width(FONT_PROBE, 2, fid)))
    finally:
        mod.font_free(fid)


@contextlib.contextmanager
def known_look(board, theme="moy", variant="dark"):
    """The console in a look the HOST can reproduce, and back the way it was
    found after: a check that holds the board's theme to the host's computes
    the host's side from a seeded theme, and a board's saved `custom` is its
    owner's own (its font family, tints and accent live in the board's
    store), which no fresh host store holds -- the font roles and the pixels
    of a page differ for that reason alone. Nothing is saved: the pin and the
    restore both go through `set_theme(persist=False)`, so the board's saved
    theme and variant are what they were and `custom` comes back from its
    stored file."""
    was = board.pyval("(ws.look.theme_name, ws.look.theme_variant)", strict=True)
    board.pyexec("ws.look.set_theme(%r, persist=False, variant=%r)" % (theme, variant),
                 strict=True)
    try:
        yield
    finally:
        board.pyexec("ws.look.set_theme(%r, persist=False, variant=%r)" % tuple(was),
                     strict=True)


def _sh(board, line, retry=True, timeout=10.0):
    """`sh LINE` over the dev channel: (its status, its output lines)."""
    n0 = len(board.lines)
    end = board.cmd("sh " + line, wait_for="SH end ", timeout=timeout, retry=retry)
    assert end is not None, ("no `SH end` for %r" % line, board.lines[n0:])
    out = []
    for l in board.lines[n0:]:
        if l.startswith("SH end "):
            break
        if l.startswith("SH "):
            out.append(l[3:])
    return int(end.split("SH end ")[1]), out


@contextlib.contextmanager
def perf_diag(board):
    """PERF DIAG on for a measurement that reads PERF lines, and back the way
    it was found after.

    Every periodic line a board writes -- PERF above all -- is PERF DIAG's
    (owner call 2026-09-30): kid mode, the default, prints nothing periodic,
    so whatever reads the line arms the diag itself instead of inheriting it
    from suite order. `diag` also switches the FPS chip, so that is put back
    too; a helper that ended on a bare `diag 0` would disarm the deep meters
    for every suite that armed them: with diag off, wmr/wmw/wms are never
    written, and a test that reads them reads absence."""
    was = bool(board.state().get("diag"))
    chip = bool(board.pyval("bool(ws.show_fps)", timeout=10, strict=True))
    if not was:
        board.cmd("diag 1", wait_for="REMOTE diag on")
    try:
        yield
    finally:
        if not was:
            board.cmd("diag 0", wait_for="REMOTE diag off")
            board.pyexec("ws.show_fps = %r" % chip, strict=True)


def display_underruns_are_zero(board):
    """The scan-out kept up for the whole tour. A DSI/DPI panel streams its
    framebuffer out of PSRAM continuously, so an underrun is the one failure
    that says the memory system lost a race with the glass -- and the compositor
    counts them for free. `None` means the backend cannot report, which is data,
    not a pass."""
    n = board.pyval("comp.underruns()", strict=True)
    assert n == 0, n


def web_console_add_on_fits_the_image(board):
    """The browser console this board serves is the add-on cart that fits its
    image (native/moy_net/moy_page.h), and the webhost's state agrees with
    the store: READY with the fitting folder, ABSENT with none, STALE with
    only others; an online console's page is then its loader.

    EVERY board asks, because the failures are silent: an image built without
    `firmware/web_runner/dist` names no page and boots and runs (two shipped
    on 2026-09-08 that way, when the console was baked in), and a pack whose
    digest is not the one the image names is a page that never serves.
    Self-consistent on purpose (what the image names, not this checkout's
    `dist/`): a board may legitimately run an older build. A board serves only
    through its socket, so the response's headers are the C router's, held by
    tests/test_moy_webhost.py.
    """
    stamp = board.pyval("__import__('moy_web').stamp()")
    want = board.pyval("__import__('moy_web').page_want()")
    assert stamp and stamp != "0 0 none" and want and len(want) == 64, (
        "this image names NO browser console (stamp %r) -- it was built with "
        "no firmware/web_runner/dist" % (stamp,))
    assert int(stamp.split()[1]) > 400000, "a bundle this small is not the wasm console"
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    folders = board.pyval(
        "[n for n in __import__('os').listdir(%r) if n.startswith('web_console_')]"
        % root, timeout=20)
    board.cmd("py ws.addon.point(True)", wait_for="PY")
    state = board.pyval("__import__('moy_net').page_state()")
    note = board.pyval("__import__('moy_webhost').WebHost(%r).source_note()" % root)
    fits = "web_console_%s.moy" % want[:12]
    online = board.pyval("__import__('moy_net').page_online()")
    if not folders:
        assert state == 1 and ("loader" if online else "Get Carts") in note, (state, note)
        return
    if fits not in folders:
        assert state == 2 and ("loader" if online else "page updated") in note, (
            state, folders, note)
        return
    assert state == 3, (state, folders)
    head = board.pyval(
        "__import__('binascii').hexlify(open(%r,'rb').read(48)).decode()"
        % ("%s/%s/moybyte_web.pack" % (root, fits)), timeout=20)
    assert bytes.fromhex(head[:16]) == b"MOYWEB01", head
    assert head[32:96] == want, "the add-on's pack is not the page this image names"
    assert stamp.split()[2] in note, (note, stamp)


def _clear_to_console(board, clear):
    """Up to `clear` ws.spine.exit()s to shut what the tour left open, until
    one shuts nothing (the state it moves reads as before), then -- on the
    windowed tier, the only one that clears -- the desk's PLAY: a launcher
    run goes fullscreen from console mode's home and exits back to it
    (docs/theme_and_shell_2026-11.md §8.1), whatever windows are left parked."""
    for _ in range(clear):
        was = board.state(keys=CLEAR_KEYS)
        board.cmd("py ws.spine.exit()", wait_for="PY")
        now = _steady(board, CLEAR_KEYS + ("frames",), 0.5)
        if all(now.get(k) == was.get(k) for k in CLEAR_KEYS):
            break                       # nothing left for an exit to shut
    if clear:
        board.cmd("py ws.home.open_library()", wait_for="PY")
        _steady(board, CLEAR_KEYS + ("frames",), 0.5)


# What an exit or the Library's open moves (`state`'s keys): the back-stack,
# the windows, the desk, the run, the screen.
CLEAR_KEYS = ("stack", "order", "desk", "cart", "front", "screen")


def _steady(board, keys, most):
    """`state`'s `keys` once two reads a beat apart agree, within `most`
    seconds (then as it is): a close lands over a few frames, and with
    `frames` among the keys the reads agree once the console stops drawing."""
    import time
    end = time.time() + most
    st = board.state(keys=keys)
    while True:
        board.drain(0.15)
        again = board.state(keys=keys)
        if again == st or time.time() >= end:
            return again
        st = again


def _door():
    """How a tier leaves a run (cart_runs_and_exits): the fullscreen tier by
    the kid-facing `cart_quit` flag; the desk by `ws.spine.exit()`, after
    shutting what windows the suite left open and entering console mode."""
    import glass
    if glass.has("windowed"):
        return {"door": "shell", "clear": 3}
    return {"door": "quit", "clear": 0}


def _in_the_room(check):
    """`check(board, spec, title, ...)`: push the fixture first where no image
    carries it (`push_fixture`)."""
    import functools

    @functools.wraps(check)
    def run(board, spec, title, *args, **kw):
        push_fixture(board, title)
        return check(board, spec, title, *args, **kw)
    return run


class Background:
    """The background apps on a console as a check begins, and how often each
    has wanted the VM since (moy_evq.asked). An app on a task of its own
    crosses into Python at its own times, whatever plays in front (Moy Mesh
    writes what it hears), so a run's SERVICE crossings are held to no more
    than theirs: one of the console's own, or of the run's, is one too many.
    Its reads are `py` lines, a console crossing, so none is made while a run
    stands in the kernel's front."""

    _READ = ("[(p.pid, p.name, __import__('moy_evq').asked(p.pid)) for p in"
             " __import__('scheduler').SCHED.procs.values()"
             " if p.kind == 'service' and p.state == 'background']")

    def __init__(self, board):
        self.board = board
        self.n0 = {pid: n for pid, _name, n in board.pyval(self._READ, strict=True)}

    def wanted(self):
        """{app: its wants since the start}, the quiet ones left out."""
        return {name: n - self.n0[pid] for pid, name, n in self.board.pyval(self._READ, strict=True)
                if pid in self.n0 and n != self.n0[pid]}

    def made(self, crossings, title):
        """`crossings`, a run's SERVICE crossings, are all background apps'."""
        if crossings:
            wanted = self.wanted()
            assert crossings <= sum(wanted.values()), \
                "%s: %d SERVICE crossings, and the background apps wanted the VM %r" % (
                    title, crossings, wanted)


def less_service(ups):
    """A run's upcalls by class without SERVICE, which Background.made judges."""
    return list(ups[:3]) + [0] + list(ups[4:])


@_in_the_room
def a_vm_free_frame_makes_no_crossing(board, spec, title, door="quit", clear=0,
                                      runtime="lua"):
    """The cart path's first checkpoint (docs/history/kernel_cartpath_2026-10.md §6):
    a seed game the kernel's rule runs with no VM reads that verdict from
    `state`, its frames run in the kernel's Player, and they make no APP,
    SERVICE or REFUSED upcall (DRIVER is a harness's, zero on a board) with
    the VM still up and the console's frame upcall still driving the Player:
    neither in a frame nor in the run's own books since its launch. `runtime`
    is the cart's: "lua" for the seeds, "wasm" for a compiled cart, whose
    frames run on its engine's thread and whose file requests are C on the
    VM's task (moycore's files): no SERVICE or REFUSED crossing from before
    the launch, its load included, to the end of the check; and for both, no
    APP crossing either, since the Player launches the run before its
    runtime loads. A run in the kernel's front keeps its books unchanged
    from its first state there, where the console's crossings before it
    are the touch pad's paint. `state` reads the last finished frame, so
    each read is a different frame of the run. `door` and `clear` are
    cart_runs_and_exits's. A SERVICE crossing a background app of the
    console's made is no crossing of the run's (Background)."""
    import time
    _clear_to_console(board, clear)
    others = Background(board)
    service = 0
    # APP, SERVICE and REFUSED from before the launch: a cart's load -- a
    # Lua cart's _init reading its scene, a compiled cart's reading its own
    # files -- is in them too, and in the run's own books.
    def crossings():
        t = board.state(keys=("upcall_totals",))["upcall_totals"]
        return [t[1]] + t[3:]
    before = crossings()
    launch = [0]
    fronts = can_front(board)
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    launched(board, title, fronts)
    try:
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        # `fit`: the verdict's fit check with the VM up, a compiled cart's on
        # a board with the stop (it fits here), None everywhere else.
        run = dict(st["run"])
        fit = run.pop("fit", None)
        assert run == {"runtime": runtime, "vm_free": True, "why": "free",
                       "stop": KEEPS, "vm_down": False}, st["run"]
        assert fit is None or (len(fit) == 5 and fit[0] <= fit[2]
                               and fit[1] <= fit[3]), st["run"]
        for _ in range(5):
            time.sleep(0.2)
            ups = board.state(keys=("upcalls",))["upcalls"]
            assert less_service(ups)[1:] == [0, 0, 0, 0, 0], \
                "a frame of %s crossed into Python: %r" % (title, ups)
        if st.get("front"):
            # The kernel's front: from its first state on, a crossing of any
            # class, the console's frame included, is a failure
            # (a_front_run_makes_no_crossing pins it to the exit). On a
            # console played by touch the console draws the run's first
            # frames, painting the touch pad and the bands into every buffer
            # before the front keeps that glass (runtime/shell/touch_pad.py):
            # CONSOLE crossings before the front, where the pad stands, and
            # none of another class.
            launch = list(st["play"]["upcalls"])
            assert less_service(launch)[1:] == [0, 0, 0, 0, 0], \
                "%s crossed into Python before the front: %r" % (title, launch)
            st = board.state()
            service = st["play"]["upcalls"][3]
            assert less_service(st["play"]["upcalls"]) == less_service(launch), st["play"]
        else:
            # The run's frame is the kernel's Player's (native/moy_play), and
            # its books from launch to now hold no crossing but the console's.
            play = board.state()["play"]
            assert play is not None, "%s ticks through Python, not moy_play" % title
            assert play["frames"] > 0 and less_service(play["upcalls"])[1:] == [0] * 5, play
            after = crossings()
            service, after[1] = after[1] - before[1], before[1]
            assert after == before, \
                "%s's launch or load crossed into Python: APP, SERVICE, REFUSED %r -> %r" % (
                    title, before, after)
    finally:
        if board.state(keys=("front",)).get("front"):
            board.cmd("end", wait_for="REMOTE end")
        elif door == "quit":
            board.cmd("py ws.input.cart_quit = True", wait_for="PY")
        else:
            board.cmd("py ws.spine.exit()", wait_for="PY")
        run_gone(board)
    others.made(service, title)
    if launch[0]:
        # the console's frames before the front: the touch pad's, where it stood
        assert board.pyval("ws.tpad.on and ws.tpad.fits", strict=True), \
            "%s crossed into Python before the front with no pad: %r" % (title, launch)



def a_held_stick_keeps_the_front(board, spec, title, clear=0):
    """A finger holding the touch pad's stick beside a run in the kernel's
    front keeps the front: its frame takes the pad's fingers and draws the
    knob (native/moy_input/moy_tpad.h), so the run never comes back to the
    console's frame while the stick is held, and no crossing of any class
    is made from the front's first state to the release. The swipe starts in
    the run's first console frames (a gesture is a console word, played in
    C once started), so the front takes the hold with the run. `clear` is
    cart_runs_and_exits's."""
    import time
    import pytest
    _clear_to_console(board, clear)
    # a run lays the pad out; its place is read while the run stands beside
    # it (a `py` in front is a console crossing, in a run nobody measures):
    # the run's end gives the pad back (TouchPad.release)
    board.cmd("run %s" % spec, wait_for="REMOTE run")
    board.drain(2.0)
    others, service = Background(board), 0
    pad = board.pyval("(ws.tpad.cx, ws.tpad.cy, ws.tpad.ring, ws.tpad.fronts())", strict=True)
    if board.state(keys=("front",)).get("front"):
        board.cmd("end", wait_for="REMOTE end")
    board.drain(1.5)
    if not pad[3]:
        pytest.skip("no touch pad beside a full-screen game here")
    cx, cy, ring = pad[0], pad[1], pad[2]
    board.cmd("run %s" % spec, wait_for="REMOTE run")
    n0 = len(board.lines)
    board.swipe_async(cx, cy, cx + ring, cy - ring // 2, frames=400)
    try:
        time.sleep(1.5)
        st = board.state()
        assert st.get("front"), "%s left the front with the stick held: %r" % (title, st)
        books = list(st["play"]["upcalls"])
        f0 = st["play"]["frames"]
        for _ in range(4):
            time.sleep(0.5)
            st = board.state(keys=("front", "play", "cart", "cart_error"))
            assert st.get("front") and less_service(st["play"]["upcalls"]) == less_service(books), st
            service = st["play"]["upcalls"][3]
        assert st["play"]["frames"] > f0 and st.get("cart_error") is None, st
    finally:
        # the finger lifts before the run ends: a swipe still playing holds
        # the stick's directions on the pad's source into the next run
        if not any("swipe done" in ln for ln in board.lines[n0:]):
            board.wait_line("swipe done", timeout=20.0)
        if board.state(keys=("front",)).get("front"):
            board.cmd("end", wait_for="REMOTE end")
        run_gone(board)
    others.made(service, title)
    held = board.pyval("ws.input.held_names()", strict=True)
    assert not held, "the stick's release left %r held" % (held,)


class _Keeps(str):
    """The stop verdict of a run that keeps the VM on a console: it fits with
    the VM up (the S3s' `need` policy), the board has no stop (a P4's lever
    is ABSENT), or the board's kernel present cannot show its canvas (a
    320x240 cart on the Guition S3's 480x320 panel)."""

    def __eq__(self, other):
        return other in self.split("|")

    __hash__ = str.__hash__


KEEPS = _Keeps("fits|lever|front")


def _desk_back(board, timeout=120.0):
    """Wait until the console answers `state` at its launcher again."""
    import time
    end = time.time() + timeout
    while True:
        try:
            st = board.state()
            if st.get("stack") == ["launcher"]:
                return st
        except RuntimeError:
            pass
        assert time.time() < end, "the console never came back"


def _stopped_panel(board, timeout=120.0):
    """`state` once the console that came back after a run the VM was stopped
    for answers with that cart's panel up: its error or its notice."""
    import time
    end = time.time() + timeout
    while True:
        try:
            st = board.state()
            if st.get("cart_error") or st.get("notice"):
                return st
        except RuntimeError:
            pass
        assert time.time() < end, "the console never showed the stopped run's panel"
        board.drain(0.2)


def _line_since(board, n0, needle, timeout):
    """The first line from line `n0` of the board's transcript on that holds
    `needle`, waiting up to `timeout` s for one, and the index after it:
    (line, next) to pass as the next call's `n0`, or (None, n0).

    A wait for a SEQUENCE of lines walks the transcript by this index, never
    by `board.wait_line`: that one reads only the lines still to come, and a
    serial read appends every line it holds at once, so the second of two
    lines that came in one read (`KSTOP i/n before` and `after`, a run's echo
    and its stop) is already behind the next wait. A wait that ends with none
    prints the reset it waited through, and the crash record that followed."""
    import time
    from p4_autotest import reset_in
    end = time.time() + timeout
    i = n0
    while True:
        while i < len(board.lines):
            i += 1
            if needle in board.lines[i - 1]:
                return board.lines[i - 1], i
        if time.time() >= end:
            seen = board.lines[n0:]
            if reset_in(seen):
                print("no %r: %s" % (needle, reset_in(seen)),
                      *[ln for ln in seen if ln.startswith("KERNEL crash")], sep="\n")
            return None, n0
        board.drain(0.05)


def _said_since(board, n0, needle, timeout):
    """Whether a line the board said since line `n0` of its transcript holds
    `needle`, waiting up to `timeout` s for one."""
    return _line_since(board, n0, needle, timeout)[0] is not None


# -- the WebAssembly engine (docs/history/wasm_tier_plan_2026-09.md, phase 1) --------
#
# native/moy_wasm on glass: the spike's 6502 core built by tools/wasm_module.py
# for this board's chip with the pinned compilers, pushed into the board's
# cart store, and run on the engine's own thread -- plus the plan's four
# guards. The numbers pinned below were measured on 2026-09-25 (#158 carries
# them); a guard that trips is a regression in internal SRAM, which on the S3
# boards is the resource the whole tier is gated on.

WASM_DIR = "wasm_hello"
# step(20000) on a fresh instance: the 6502 core's cycle count, identical on
# every runtime the spike measured.
WASM_STEP_20000 = 59973
# What one run may take from internal SRAM beyond the idle desk's, with the
# board's own run stack: the thread's control block and bookkeeping (~0.8-1 KB
# measured with a PSRAM stack; an internal stack adds its whole size).
WASM_RUN_SRAM_MAX = 2048


def _wasm_chip(board_dir):
    from tools import board_config
    return board_config.load(board_dir)["board"]["chip"]


_WASM_BUILT = {}


NO_KEY = ("needs a module signed with a key its image trusts, and neither "
          "$MOYBYTE_BENCH_KEYS nor $MOYBYTE_OTA_SIGNING_KEY names one "
          "(.claude/rules/testing.md)")


def key_named():
    """Whether this run named the OTA signing key."""
    from tools import wasm_module as wm
    return wm.signing_key() is not None


def wasm_signing_key():
    """The OTA signing key this run named, or a skip: for a check that is
    about a signature, or about what only a signed module gets (its place in
    the code area, and the speed a floor was pinned at). Every other check
    builds with `wasm_build` and runs without one."""
    from tools import wasm_module as wm
    key = wm.signing_key()
    if key is None:
        pytest.skip(NO_KEY)
    return key


def asks_full_access(folder):
    """The cart folder's manifest asks for "full_access", the consent a
    console runs an unsigned module under."""
    path = os.path.join(folder, "manifest.json")
    with open(path) as f:
        man = json.load(f)
    perms = man.setdefault("moybyte", {}).setdefault("permissions", [])
    if "full_access" not in perms:
        perms.append("full_access")
    with open(path, "w") as f:
        json.dump(man, f)


def wasm_build(src, out, chips=()):
    """A compiled cart built for a check that is about neither its signature
    nor its place: signed where this run named the key, else unsigned, the
    copy at `out` asking for the consent that admits it."""
    from tools import wasm_cart
    signed = key_named()
    wasm_cart.build(str(src), str(out), chips=chips, signed=signed)
    if chips and not signed:
        asks_full_access(str(out))


def native_opt(board, folder):
    """Settings' switch for the native module of the dual cart pushed as
    `folder`, on: what an unsigned one runs under where the console does not
    confine it. The session gives the consent records back as it closes."""
    assert board.pyval("len([ws.consent.opt(__import__('app_perms').app_id(c), 'full_access', True)"
                       " for c in ws.carts.all if (c.get('path') or '').rstrip('/')"
                       ".endswith('/' + %r)])" % folder, timeout=20, strict=True) == 1


def wasm_tamper(path):
    """Flip one byte of the module's provenance key, which its signature
    covers, and leave the signature as it was."""
    with open(path, "rb") as f:
        data = bytearray(f.read())
    at = data.index(b"moybyte-aot 1\n") + len("moybyte-aot 1\nwasm ")
    data[at] ^= 0x01
    with open(path, "wb") as f:
        f.write(bytes(data))


def wasm_modules(chip):
    """{name: local .aot} for `chip`, built once per session, through
    `moy_wasm.start()` -- the raw engine measurement API, which still refuses
    by the key exactly as it always has (the Player-level interpreter
    fallback is a layer above it, in device/moycore_glue.py, that this
    function's caller does not go through): the hello module, the
    misaligned-access guard, the float-to-int conversion guard, and six a board
    must refuse -- no key, another
    compiled-code format version, other flags (the key saying so), another
    chip, no signature, and a signed module with one byte of its key changed
    -- plus an unsigned module keyed for another format, which the board
    refuses by its key once the consent lets it past the signature. A run
    that named no key has them unsigned, for `wasm_run`'s allow_unsigned, and
    none of the two only a signature makes (otherchip, tampered)."""
    if chip not in _WASM_BUILT:
        import tempfile
        from tools import wasm_module as wm
        key = wm.signing_key()
        out = tempfile.mkdtemp(prefix="moy_wasm_%s_" % chip)
        wasm = wm.hello_wasm()
        other = "esp32p4" if chip == "esp32s3" else "esp32s3"
        mods = {}
        for name, c, kw in (("hello", chip, {}),
                            ("nokey", chip, {"key": False}),
                            ("badformat", chip, {"format": "0"}),
                            ("badflags", chip, {"override": {"opt": "2"}}),
                            ("otherchip", other, {}),
                            ("unsigned", chip, {"signed": False}),
                            ("unsigned_badformat", chip,
                             {"signed": False, "format": "0"}),
                            ("tampered", chip, {})):
            if key is None and name in ("otherchip", "tampered"):
                continue
            mods[name] = os.path.join(out, name + ".aot")
            wm.build(wasm, c, mods[name], sign_with=key,
                     **dict({"signed": key is not None}, **kw))
        mods["misaligned"] = os.path.join(out, "misaligned.aot")
        wm.build(wm.misaligned_wasm(), chip, mods["misaligned"], sign_with=key,
                 signed=key is not None)
        mods["conversions"] = os.path.join(out, "conversions.aot")
        wm.build(wm.conversions_wasm(), chip, mods["conversions"], sign_with=key,
                 signed=key is not None)
        if key is not None:
            wasm_tamper(mods["tampered"])
        _WASM_BUILT[chip] = mods, hashlib.sha256(wasm).hexdigest()
    return _WASM_BUILT[chip]


def wasm_push(board, board_dir):
    """Push this chip's modules to <ws.carts_root>/wasm_hello/ over the one
    upload transport (`recv`). A folder without the .moy suffix, so the
    launcher never lists it as a cart. Returns {name: path on the board}."""
    import push_cart as pc
    from tools import board_config
    mods, _sha = wasm_modules(_wasm_chip(board_dir))
    ser = board_config.load(board_dir)["serial"]
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    dest = root.rstrip("/") + "/" + WASM_DIR
    link = pc.raw_link(board, ser)
    pc.make_folder(board, dest)
    for name, local in sorted(mods.items()):
        pc.push_file_raw(board, local, "%s/%s.aot" % (dest, name), link)
    pc.seal(board, dest, {})
    return {name: "%s/%s.aot" % (dest, name) for name in mods}


def wasm_run(board, path, export, args=(), timeout=180.0, during=None, **kw):
    """One run through moy_wasm.start() -> result(). `during(board)` is called
    while the run's thread is live, before waiting for it. A run this leaves
    for any reason (a start reply that does not read `PY None`, a `during`
    or a poll that raised) is stopped and collected before the failure goes
    on: a live run refuses the next test's start, and every one after it. The
    module may be unsigned where this run named no key (`wasm_modules`),
    unless `allow_unsigned` says."""
    kw.setdefault("allow_unsigned", not key_named())
    extra = "".join(", %s=%r" % kv for kv in sorted(kw.items()))
    collected = False
    try:
        line = board.cmd("py __import__('moy_wasm').start(%r, %r, %r%s)"
                         % (path, export, tuple(args), extra),
                         wait_for="PY", timeout=30)
        assert line and line.strip() == "PY None", line
        if during is not None:
            during(board)
        import time
        end = time.time() + timeout
        while not board.pyval("__import__('moy_wasm').done()", strict=True):
            assert time.time() < end, "the run did not end in %gs" % timeout
            board.drain(0.2)
        collected = True
        return board.pyval("__import__('moy_wasm').result()", timeout=60,
                           strict=True)
    finally:
        if not collected:
            wasm_run_collect(board)


def wasm_run_collect(board):
    """Stop the engine's run, if one is live, and collect it (result() joins
    its thread; with no run started it answers None)."""
    board.pyval("__import__('moy_wasm').terminate()", timeout=30)
    board.pyval("__import__('moy_wasm').result() and None", timeout=60)


def _internal_heap(board):
    regs = board.pyval("__import__('esp32').idf_heap_info(0x804)", strict=True)
    return sum(r[1] for r in regs), max(r[2] for r in regs)


def gap_sizes(lines):
    """The bytes of each free block of PSRAM `heapwalk gaps` lists (those of
    64 KB or more), exact: heap_caps_get_largest_free_block rounds down to a
    size class, up to half a megabyte of a 16 MB block."""
    return [int(ln.rsplit(" ", 1)[1]) for ln in lines
            if ln.startswith("HEAPWALK gaps gap free ")]


def psram_whole(board):
    """(free, largest) bytes of PSRAM, the largest free block to the byte."""
    n = len(board.lines)
    board.cmd("heapwalk gaps", wait_for="REMOTE heapwalk gaps", timeout=60.0)
    free = board.pyval("sum(r[1] for r in __import__('esp32').idf_heap_info(0x400))",
                       strict=True)
    return free, max(gap_sizes(board.lines[n:]))


def snd_plays(board, s):
    """Sound stream `s` of 512 frames fed until it took more than it holds:
    the feeder drains it. A write that finds it full answers 0, which the
    third of three back to back can while the speaker changes its ring."""
    took, end = 0, time.monotonic() + 3.0
    while took <= 1024 and time.monotonic() < end:
        took += board.pyval("__import__('moy_audio').snd(%d, bytes(512))" % s, timeout=20,
                            strict=True)
    assert took > 1024, "the stream took %d frames in 3 s" % took


def _ble(board):
    return "(getattr(ws, 'ble_keyboard', None) or ws.keyboard)"


# -- the Player path (docs/history/wasm_tier_plan_2026-09.md, phase 3) -----------------
#
# A compiled cart run from the launcher: tests/fixtures/wasm/ built for this
# board's chip by tools/wasm_cart.py (WAT assembled, the module compiled with
# the pinned compiler, the key this build wants), pushed into the store as a
# .moy folder over `recv`, rescanned, and run with `run` like any cart. The fps
# floors are the suites' own, per board, measured with WiFi off -- the state a
# cart plays in.

WASM_CARTS = {"hello": "Hello Wasm", "blit": "Blit Wasm", "par": "Par Wasm"}


def _push_folder(board, board_dir, local, dest):
    """Every file under `local` to `dest` on the board, over `recv`, through
    `push_cart.push_files` -- so `dest` keeps only the compiled modules
    `local` carries."""
    import push_cart as pc
    from tools import board_config
    ser = board_config.load(board_dir)["serial"]
    names = pc.cart_files(local)
    link = pc.raw_link(board, ser)
    files = {n: os.path.join(local, n) for n in names}
    pc.make_folder(board, dest)
    pc.push_files(board, files, names, dest, link)
    pc.seal(board, dest, files)


def push_tiny_dash(board, board_dir, work, folder):
    """tiny_dash (tests/fixtures/tiny_dash.p8) imported under `work` and pushed
    as the cart folder `folder`, a 128x128 canvas and a VM-free run; its
    title."""
    import json
    import import_p8
    import p8_fixture
    out = os.path.join(work, folder)
    import_p8.import_p8(p8_fixture.TINY_DASH_P8, out)
    with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
        title = json.load(f)["title"]
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/" + folder)
    return title


# A trail of TRAIL_N dots over a ground painted once, in the languages a game
# comes in, and one that paints its ground every frame.
TRAIL_N = 40
TRAIL_PY = ("n = 0\ndef _init():\n    cls(1)\ndef _draw():\n    global n\n%s    if n < 40:\n"
            "        n += 1\n        rect(n * 7, 120, 4, 4, 8)\n")
TRAIL_LUA = ("local n = 0\nfunction _init()\n  cls(1)\nend\nfunction _draw()\n  if n < 40 then\n"
             "    n = n + 1\n    rect(n * 7, 120, 4, 4, 8)\n  end\nend\n")
# The dots in each buffer the game's picture stands in: the panel's own where
# the game draws on it, a copy on its way landed first, else the game's canvas.
TRAIL_READ = """def _f():
    cv = ws.run.canvas
    own = cv is ws.sys_canvas
    if own:
        ws.comp.sync()
    out = []
    for b in (ws.comp._fbs if own else [cv._buf]):
        at = lambda x: b[(121 * 320 + x) * 2] | b[(121 * 320 + x) * 2 + 1] << 8
        ground = at(5)
        out.append(sum(at(n * 7 + 1) != ground and at(n * 7 + 5) == ground
                       for n in range(1, %d)))
    ws._trail = out
_f()""" % (TRAIL_N + 1)


def _trail_blocks():            # its dots go on past the glass's edge
    from runtime.editors import blocks as B
    b = B.make_block
    n = b("var", {"var": "n"})
    q = B.empty_program()
    q["vars"] = ["n"]
    q["scripts"] = [
        b("on_start", {}, [b("cls", {"color": "dark_blue"}), b("set_var", {"var": "n", "value": 0})]),
        b("on_draw", {}, [b("change_var", {"var": "n", "value": 7}),
                          b("rect", {"x": n, "y": 120, "w": 4, "h": 4, "color": "red"})])]
    return B.compile_blocks(q)


def a_picture_painted_once_stays(board, board_dir, tmp_path, lang):
    """A game that paints its ground once and then only adds to it keeps
    every dot, on the glass and under its next frame (moy_present.h, THE RUN'S
    GROUND)."""
    import push_cart
    from runtime import host_app
    folder = "trail_%s.moy" % lang
    src = {"python": TRAIL_PY % "", "lua": TRAIL_LUA}.get(lang) or _trail_blocks()
    _trail_push(board, board_dir, tmp_path, host_app, folder, "Trail " + lang, src, lang == "lua")
    try:
        _trail_run(board, "trail " + lang)
        board.pyexec(TRAIL_READ, strict=True)
        got = board.pyval("ws._trail", strict=True)
        board.pyexec("del ws._trail")
        assert not board.state().get("cart_error")
        print("\nTRAIL %-7s dots %s of %d" % (lang, got, TRAIL_N))
        assert got == [TRAIL_N] * len(got), got
    finally:
        board.leave_cart()
        push_cart.drop_folders(board, [folder])


def a_painted_ground_costs_no_copy(board, board_dir, tmp_path, seconds=3.0):
    """A game that paints its ground every frame, with cls or with a rect over
    all of it, copies nothing once its first frames are past."""
    import push_cart
    from runtime import host_app
    if not board.pyval("getattr(ws.comp, 'keeps_ground', False) and ws.run.canvas is ws.sys_canvas"):
        pytest.skip("its games have a canvas of their own")
    for name, src in (("cls", TRAIL_PY % "    cls(1)\n"),
                      ("rect", TRAIL_LUA.replace("_draw()\n", "_draw()\n  rect(0, 0, W, H, 1)\n"))):
        folder = "trail_%s.moy" % name
        _trail_push(board, board_dir, tmp_path, host_app, folder, "Trail " + name, src, name == "rect")
        try:
            _trail_run(board, "trail " + name)
            count = "(ws.comp.ground_copies, __import__('moy_loop').drawn())"
            c0, n0 = board.pyval(count, strict=True)
            board.drain(seconds)
            c1, n1 = board.pyval(count, strict=True)
            print("\nTRAIL %-7s %d copies in %d frames" % (name, c1 - c0, n1 - n0))
            assert n1 - n0 > 20 * seconds and c1 == c0
        finally:
            board.leave_cart()
            push_cart.drop_folders(board, [folder])


# A small game on a declared colour, whose page holds it when `want` is set.
LENT_PY = """
s = ui.state(held=0)
n = 0
want = False
def _init():
    background(col("dark_blue"))
def pause():
    with ui.page(""):
        with ui.popover("pause", w=100):
            ui.label("HELD")
def _update(dt):
    global n, want
    n += 1
    if want:
        want = False
        ui.push(pause)
def _draw():
    rect(n * 3 % 150, n % 100, 9, 9, 8 + n % 7)
    print(str(n), 4, 4, 7)
"""
# (the canvas lent, bytes the fold's bands differ in from the plain composite
# of the same canvas drawn `shift` pixels off), between two frames.
LENT_PROOF = """
def _lent(shift):
    comp, sc, gc = ws.comp, ws.sys_canvas, ws.run.canvas
    ox, oy, scale = ws.wm.viewport()
    sc.blit_game(gc, ox, oy, scale)
    lent = gc.lent is not None
    fb = comp._fbs[comp._back]
    sc._gfx.fill(fb, sc.w * sc.h, sc.bezel_wire())
    sc._gfx.blit565_scale(fb, sc.w, sc.h, ox + shift, oy, gc._buf, gc.w, gc.h, scale)
    return lent, comp._lcd.fold_test(comp._back)
"""


def a_lent_canvas_is_the_plain_composite(board, board_dir, tmp_path, seconds=3.0):
    """A small game on a declared colour lends its canvas to the fold
    (moy_fold.h, A LENT CANVAS): the bands are the composite the other tiers
    draw, in either buffer, and no frame is copied. A page that holds the game
    ends the lending and keeps the picture; the game goes on lending after."""
    import push_cart
    from runtime import host_app
    folder = "lent.moy"
    _trail_push(board, board_dir, tmp_path, host_app, folder, "Lent Canvas", LENT_PY, False,
                canvas=(160, 120), extensions=["moybyte.uitree"])
    proof = lambda shift=0: board.pyval("ws._g['_lent'](%d)" % shift, timeout=60, strict=True)
    count = "(sum(ws.comp.snap_stats()[:2]), ws.comp.fold_count)"
    holds = "ws.run.player.game_ui is not None and ws.run.player.game_ui.holds()"
    try:
        _trail_run(board, "lent canvas")
        assert not board.state().get("cart_error")
        assert board.pyexec(LENT_PROOF, strict=True)
        got = []
        for _ in range(12):
            got.append(proof())
            board.drain(0.23)
        off = proof(1)
        c0, f0 = board.pyval(count, strict=True)
        board.drain(seconds)
        c1, f1 = board.pyval(count, strict=True)
        print("\nLENT %d copies in %d folds, proofs %s, one pixel off %s" % (c1 - c0, f1 - f0, got, off))
        assert got == [(True, 0)] * len(got) and off[1] > 0
        assert f1 - f0 > 15 * seconds and c1 == c0
        board.pyexec("ws.ns['want'] = True", strict=True)
        board.drain(1.0)
        assert board.pyval(holds, strict=True)
        held = [proof(), proof()]
        n = board.pyval("ws.ns['n']", strict=True)
        board.drain(1.0)
        held.append(proof())
        assert held == [(False, 0)] * 3, held
        assert board.pyval("ws.ns['n']", strict=True) == n
        for on in (True, False):
            board.pyval("ws.input.set_held('b', %s)" % on, strict=True)
            board.drain(0.4)
        board.drain(0.6)
        assert not board.pyval(holds, strict=True)
        assert proof() == (True, 0)
        assert not board.state().get("cart_error")
    finally:
        board.leave_cart()
        board.pyexec("ws._g.pop('_lent', None)")
        push_cart.drop_folders(board, [folder])


def _trail_push(board, board_dir, tmp_path, host_app, folder, title, src, lua, **kw):
    if lua:
        kw.update(runtime="lua", main="main.lua")
    cart = host_app.moy_carts.create(title, str(tmp_path), src=src, type="game", **kw)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, cart["path"], root + "/" + folder)
    board.pyval(RESCAN, timeout=60)


def _trail_run(board, title):
    line = board.cmd("run %s" % title, wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    board.drain(6.0)                    # the dots, and past a first play's banner


# A device's holder, where it is a service (Moy Mesh has the LoRa radio while
# it runs), stopped and started again as it was, its choice to start with the
# console left alone.
SERVICES_ASIDE = """def _f(mods):
    import console_services as c, scheduler as s
    who = [__import__(m).owner() for m in mods]
    ws._aside = []
    for n, cart in c._app_carts(ws):
        p = s.SCHED.find(n)
        if p is not None and p.pid in who:
            ws._aside.append((n, cart))
            ws.procs.stop_service(p.pid)
_f(%r)"""
SERVICES_BACK = """def _f():
    import scheduler as s
    for n, cart in ws._aside:
        if s.SCHED.find(n) is None:
            s.start_cart(ws, cart)
    del ws._aside
_f()"""


def services_aside(board, *mods):
    """Every service that holds the device of one of `mods` (moy_lora,
    moy_mic, moy_usb) stopped, and its device seen free. What starts them
    again, or None where no service held one."""
    board.pyexec(SERVICES_ASIDE % (list(mods),), strict=True)
    names = board.pyval("[n for n, _c in ws._aside]", strict=True)
    if not names:
        board.pyexec("del ws._aside", strict=True)
        return None

    def back():
        board.pyexec(SERVICES_BACK, strict=True)
        board.drain(3.0)
        gone = board.pyval("[n for n in %r if __import__('scheduler').SCHED.find(n) is None]"
                           % (names,), strict=True)
        assert not gone, "not running again after the check: %s" % ", ".join(gone)
    held, end = True, time.monotonic() + 8.0
    while held and time.monotonic() < end:
        board.drain(0.5)
        held = board.pyval("[m for m in %r if __import__(m).owner()]" % (list(mods),), strict=True)
    if held:
        back()
        raise AssertionError("still held with %s stopped: %s" % (", ".join(names), ", ".join(held)))
    print("services aside for the check: %s" % ", ".join(names))
    return back


def push_fixture(board, title):
    """The seed cart `title` on the board's store for a check, where no image
    carries it (tools/gen_device_carts.in_image: a test fixture, or an
    official cart no store is seeded with): pushed from system_carts/ under
    its seed folder (`_push_folder`, which marks a folder it makes, so the session's `give_store_back` removes it) and rescanned. A
    cart every image carries is the image's own, and nothing is pushed."""
    from tools import gen_device_carts as gen
    mans = dict(gen.read_manifests(str(ROOT / "system_carts")))
    folder = gen.title_to_folder(str(ROOT / "system_carts")).get(title)
    if folder is None or gen.in_image(mans[folder]):
        return
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_folder(board, board.board_dir, str(ROOT / "system_carts" / (folder + ".moy")),
                 root.rstrip("/") + "/" + folder + ".moy")
    board.pyval(RESCAN, timeout=60)


def wasm_carts_push(board, board_dir):
    """Build the compiled fixture carts for this board's chip, push each into
    the store as `<name>.moy`, and rescan so the launcher lists them. Returns
    {name: title}."""
    import tempfile
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    tmp = tempfile.mkdtemp(prefix="moy_wasm_carts_")
    for name in WASM_CARTS:
        out = os.path.join(tmp, name + ".moy")
        wasm_build(ROOT / "tests" / "fixtures" / "wasm" / (name + ".moy"),
                   out, chips=(chip,))
        _push_folder(board, board_dir, out,
                     root.rstrip("/") + "/wasm_" + name + ".moy")
    board.pyval(RESCAN, timeout=60)
    titles = board.pyval("[c['title'] for c in ws.carts.all]", timeout=20,
                         strict=True)
    for title in WASM_CARTS.values():
        assert title in titles, "%s is not on the shelf after the push" % title
    return dict(WASM_CARTS)


APP_ROLES = ("app_roles", "App Roles Wasm")
APP_SHORT = ("app_short", "App Short Wasm")
APP_SHELL = ("app_shell", "App Shell Wasm")
APP_TREE = ("app_tree", "App Tree Wasm")


def wasm_app_push(board, board_dir):
    """The compiled app fixtures (docs/history/kernel_appabi_2026-10.md section 4),
    built for this board's chip and pushed as wasm_<name>.moy: App Roles Wasm,
    the same module with no permission (App Short Wasm), and App Shell Wasm,
    which imports a shell-served row, and App Tree Wasm, whose UI tree page
    the engine draws in the toolkit's widgets. Returns the carts root."""
    import tempfile
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_wasm_app_")
    fixtures = ROOT / "tests" / "fixtures" / "wasm"
    for name, src in (("app_roles", "app_roles"), ("app_short", "app_roles"),
                      ("app_shell", "app_shell"), ("app_tree", "app_tree")):
        out = os.path.join(tmp, name + ".moy")
        wasm_build(fixtures / (src + ".moy"), out, chips=(chip,))
        if name == "app_short":
            p = os.path.join(out, "manifest.json")
            with open(p) as f:
                man = json.load(f)
            man["title"] = APP_SHORT[1]
            man["moybyte"]["permissions"] = [p for p in man["moybyte"]["permissions"]
                                             if p == "full_access"]
            with open(p, "w") as f:
                json.dump(man, f)
        _push_folder(board, board_dir, out, root + "/wasm_" + name + ".moy")
    board.pyval(RESCAN, timeout=60)
    # Pushed code is fixed code: the strikes an earlier run of these left
    # (the crash guard, #160) are forgiven, as a commit forgives them.
    for title in (APP_ROLES[1], APP_SHORT[1], APP_SHELL[1], APP_TREE[1]):
        board.pyval("ws.app_guard.forgive(ws.spine.app_cart_id(next(c for c in "
                    "ws.carts.all if c['title'] == %r))) or 1" % title, strict=True)
    return root


def remove_carts(board, titles):
    """Remove the carts titled `titles` that a push made from the board's
    store as the console removes a cart (`push_cart.remove_folders`)."""
    import push_cart as pc
    folders = board.pyval("[str(c['path']).rstrip('/').rsplit('/', 1)[-1] "
                          "for c in ws.carts.all if c['title'] in %r]"
                          % (list(titles),), timeout=20, strict=True)
    left = pc.remove_folders(board, folders)
    assert left == [], "still on the board after the delete: %r" % (left,)


WASM_APPS = (APP_ROLES[1], APP_SHORT[1], APP_SHELL[1], APP_TREE[1])


# App Tree Wasm's pmem slots (tests/fixtures/wasm/app_tree.moy/src/main.c).
_UI_FRAMES, _UI_FAIL = 0, 8

# The crc32 of the run canvas's rows 40 to 159, 320 wide, as RGB565 words high
# byte first: the page the engine drew, read where the run draws
# (device/device_canvas.py, the one canvas class, the host's and a board's).
# A canvas holds its words in its panel's order (`device_canvas.WIRE_SWAPPED`:
# high byte first on the S3s and the host, low byte first on a P4's DPI), so
# a row of a P4's is swapped before it is summed. The run's own `pix` answers
# a palette index, which no theme colour is.
_RUN_CRC = ("(lambda cv, sw: (lambda b, w, c: [c.append(__import__('binascii').crc32("
            "(lambda r: r if sw else bytes(r[i ^ 1] for i in range(640)))"
            "(bytes(b[2 * (y * w):2 * (y * w + 320)])), c[-1])) for y in range(40, 160)] and c[-1])"
            "(memoryview(cv._buf), cv.w, [0]))"
            "(ws.run.canvas, __import__('device_canvas').WIRE_SWAPPED)")


def app_tree_host_page(look, tier):
    """The fixture's pmem and its page's crc (_RUN_CRC) after its first frames
    on the host's WAMR in the board's look (theme, variant), its input in use
    (moy_ui.input(): the hints draw that input's keys) and its tier (the
    system canvas's w and h, whether the desk is the windowed WM's): the
    page the board's must equal."""
    import tempfile
    from runtime import host_app, moy_wasm
    from tools import wasm_cart
    from ws_helpers import make_drv, open_cart, quiesce
    if not moy_wasm.available():
        pytest.skip("no host wasm binding to hold the board's page to")
    root = os.path.join(tempfile.mkdtemp(prefix="moy_app_tree_"), "carts")
    host_app.moy_carts.ensure_dirs(root)
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "app_tree.moy"),
                    os.path.join(root, "app_tree.moy"))
    ws = host_app.build_workstation(root, sys_size=(tier[0], tier[1]), windowed=tier[2],
                                    font_scale=tier[3], panel_diagonal_in=tier[4])
    ws.pointer.visible = False
    ws.look.set_theme(look[0], persist=False, variant=look[1])
    from runtime import ui_draw
    ws.use_inputs((("local", ui_draw.INPUTS[look[2]]),))
    open_cart(ws, APP_TREE[1])
    drv = make_drv(ws)              # each frame's input edges begin and end, as on a board
    ws.pointer.place(319, 239)      # the host's mouse rests on no stop: no hover
    for _ in range(9):
        quiesce(ws)
        ws.mark_dirty()
        drv.frame(1.0 / 30.0)
    pm = list(ws.run.player.lua.pmem_cells())
    crc = eval(_RUN_CRC, {"ws": ws})
    ws.spine.exit()
    ui_draw.input_kind("keys")      # the host's own again
    return pm, crc


# The compiled tier's showcase, Jet Teapot (ports/jet/README.md): built for
# this board's chip by tools/jet_cart.py, its module signed, pushed as
# jet_teapot.moy. It declares 60, so its floor is measured UNCAPPED -- every
# loop frame draws -- which is the rate Jet reaches on the board rather than a
# divisor of 60, with WiFi off and `diag 1` as the other floors are.

JET_TITLE = "Jet Teapot"


def jet_push(board, board_dir, **config):
    """Build the showcase cart for this board's chip, with `config` over its
    config.json, push it into the store as jet_teapot.moy (files whose hash
    already matches are skipped, so a mode change sends config.json alone)
    and rescan. Returns its title."""
    import tempfile
    from tools import jet_cart
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    cart = jet_cart.build(tempfile.mkdtemp(prefix="moy_jet_"), chips=(chip,),
                          config=config or None, signed=key_named())
    if not key_named():
        asks_full_access(cart)
    _push_folder(board, board_dir, cart, root.rstrip("/") + "/jet_teapot.moy")
    board.pyval(RESCAN, timeout=60)
    titles = board.pyval("[c['title'] for c in ws.carts.all]", timeout=20,
                         strict=True)
    assert JET_TITLE in titles, "%s is not on the shelf after the push" % JET_TITLE
    return JET_TITLE


# The published carts a check runs (Doom, Moy Mesh): the ones moybyte-org/carts
# publishes, the releases Get Carts installs, each pinned to a version so a
# newer one moves no board's numbers, and an external file (Doom's WAD) from
# the copy the index gives away beside itself, else from its archive -- every
# file checked by sha256. Fetched once into PUBLISHED_CACHE, which every
# worktree shares; a check pushes one for itself (`published`) and takes it
# off again, so no check depends on what a board's store happens to hold.
PUBLISHED_CACHE = Path.home() / ".cache" / "moybyte" / "carts"
PUBLISHED = {
    "doom": {
        "title": "Doom",
        "zip": ("https://os.moybyte.com/releases/carts/doom-v8/doom.moy.zip",
                "9ea669dd6934498c49e14e59e4586dddbf2e9b4816e660975ae5084226057750"),
        "external": {
            "doom1.wad": (
                "1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771",
                "https://os.moybyte.com/carts/files/doom/doom1.wad",
                ("https://deb.debian.org/debian/pool/non-free/d/doom-wad-shareware/"
                 "doom-wad-shareware_1.9.fixed.orig.tar.gz",
                 "e02c8b5e01be7373d4c53f82556118e2aaaf8f83fa2af5eee1efadf9c55c4eb1",
                 "doom-wad-shareware-1.9.fixed/doom1.wad")),
        },
    },
    "moymesh": {
        "title": "Moy Mesh",
        "zip": ("https://os.moybyte.com/releases/carts/moymesh-v7/moymesh.moy.zip",
                "8ed9815bc6f1c1359bd17d35313448154287c1cdc53831c87ce1261c5f9193f8"),
    },
}
DOOM = PUBLISHED["doom"]["title"]


def _fetch(url, sha256):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "moybyte-glass"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    assert got == sha256, "%s hashes to %s; the pin is %s" % (url, got, sha256)
    return data


def _external(name, sha, mirror, archive):
    try:
        return _fetch(mirror, sha)
    except (OSError, AssertionError) as exc:
        warnings.warn("%s's mirror: %r; from its archive" % (name, exc))
    import io
    import tarfile
    url, archive_sha, member = archive
    with tarfile.open(fileobj=io.BytesIO(_fetch(url, archive_sha)), mode="r:gz") as t:
        data = t.extractfile(member).read()
    assert hashlib.sha256(data).hexdigest() == sha, "the archive's %s is not the pin" % name
    return data


def published_cart(cid):
    """The published cart `cid`'s folder on this machine, fetched the first
    time a check asks, under a lock two sessions share."""
    import fcntl
    import io
    import shutil
    import tempfile
    import zipfile
    pin = PUBLISHED[cid]
    url, sha = pin["zip"]
    home = PUBLISHED_CACHE / url.rsplit("/", 2)[-2]          # <id>-v<N>
    folder = url.rsplit("/", 1)[-1][:-len(".zip")]          # <id>.moy
    cart = home / folder
    home.mkdir(parents=True, exist_ok=True)
    with open(str(home / ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (home / (folder + ".done")).exists():
            return str(cart)
        tmp = tempfile.mkdtemp(dir=str(home))
        try:
            os.mkdir(os.path.join(tmp, folder))
            with zipfile.ZipFile(io.BytesIO(_fetch(url, sha))) as z:
                for m in z.infolist():
                    parts = m.filename.split("/")
                    assert (len(parts) == 2 and parts[0] == folder
                            and parts[1] not in ("", ".", "..")), m.filename
                    with open(os.path.join(tmp, m.filename), "wb") as f:
                        f.write(z.read(m))
            for name, ext in pin.get("external", {}).items():
                with open(os.path.join(tmp, folder, name), "wb") as f:
                    f.write(_external(name, *ext))
            if cart.exists():
                shutil.rmtree(str(cart))
            os.replace(os.path.join(tmp, folder), str(cart))
            (home / (folder + ".done")).touch()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return str(cart)


def _store_has(board, root, name):
    return bool(board.pyval("%r in __import__('os').listdir(%r)" % (name, root.rstrip("/")),
                            timeout=30, strict=True))


@contextlib.contextmanager
def published(board, board_dir, *cids):
    """The published carts `cids` on the board's store for a block (a
    compiled one through `doom_push`'s module rule), and after it, each the
    store did not hold taken off as the console removes a cart. A store
    that held one keeps it as the push left it. Yields their titles."""
    import push_cart as pc
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    made = []
    try:
        for cid in cids:
            local = published_cart(cid)
            name = os.path.basename(local)
            if not _store_has(board, root, name):
                made.append(name)
            if cid == "doom":
                doom_push(board, board_dir)
            else:
                _push_folder(board, board_dir, local, root.rstrip("/") + "/" + name)
                board.pyval(RESCAN, timeout=60)
        titles = board.pyval("[c['title'] for c in ws.carts.all]", timeout=20, strict=True)
        for cid in cids:
            assert PUBLISHED[cid]["title"] in titles, \
                "%s is not on the shelf after the push" % PUBLISHED[cid]["title"]
        yield [PUBLISHED[cid]["title"] for cid in cids]
    finally:
        if made:
            left = pc.remove_folders(board, made)
            board.pyval(RESCAN, timeout=60)
            assert not left, "still on the store after the delete: %r" % (left,)


def doom_push(board, board_dir):
    """The published Doom (`published_cart`) into the store as doom.moy with one
    module: this chip's, as this tree's tools build it for the cart's
    main.wasm (`wasm_module.key_built`: this format, and `xip 1`, which runs
    in place) -- the release's where it is that, else one compiled and signed
    here -- then the install's module step (`code_area.install_module`, as
    `pkg.landed` takes it), so the first launch on every path runs it from
    the code area where the board keeps one, never from PSRAM. What else
    doom.moy held is gone after the push (`push_cart.push_files`), and a
    doom.moy the store did not hold is taken off with the session's store
    (`published` takes it off at once). Skips where the board's cart store
    cannot hold the cart. Returns the local cart folder."""
    import shutil
    import tempfile
    from tools import wasm_cart, wasm_module
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_doom_")
    local = os.path.join(tmp, "doom.moy")
    shutil.copytree(published_cart("doom"), local)
    keep = wasm_cart.aot_name("main.wasm", chip)
    for name in os.listdir(local):
        if name.endswith(".aot") and name != keep:
            os.remove(os.path.join(local, name))
    with open(os.path.join(local, "main.wasm"), "rb") as f:
        wasm = f.read()
    module = os.path.join(local, keep)
    current = False
    if os.path.isfile(module):
        with open(module, "rb") as f:
            current = wasm_module.key_built(f.read(), wasm, chip)
    if not current:
        wasm_module.build(wasm, chip, module, sign_with=wasm_signing_key())
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    dest = root.rstrip("/") + "/doom.moy"
    # A store without the room is the board's storage, not the cart's fault:
    # the plan leaves an SD card for the P4 boards to the owner.
    have = board.pyval("(lambda o, d: {n: o.stat(d + '/' + n)[6] for n in o.listdir(d)})"
                       "(__import__('os'), %r) if %r.rstrip('/').split('/')[-1] in "
                       "__import__('os').listdir(%r) else {}" % (dest, dest, root),
                       timeout=30) or {}
    need = sum(os.path.getsize(os.path.join(local, n)) - (have.get(n) or 0)
               for n in os.listdir(local))
    st = board.pyval("__import__('os').statvfs(%r)" % root, timeout=30, strict=True)
    free = st[0] * st[3]
    if need > free:
        pytest.skip("the cart store at %s has %d bytes free and the Doom cart "
                    "needs %d more: the store cannot hold it" % (root, free, need))
    _push_folder(board, board_dir, local, dest)
    board.pyval(RESCAN, timeout=90)
    titles = board.pyval("[c['title'] for c in ws.carts.all]", timeout=20, strict=True)
    assert DOOM in titles, "%s is not on the shelf after the push" % DOOM
    # In place where the store keeps a code area (one made before the area
    # keeps none), else from its file: never relocated into PSRAM.
    shape, want = board.pyval(
        "(lambda w, a, cs: (a.install_module(cs[0]) if cs else None, w.SHAPE_IN_PLACE "
        "if a._code is not None and a._code.area() is not None else w.SHAPE_XIP))"
        "(__import__('moy_wasm'), __import__('code_area'), "
        "[c for c in ws.carts.all if (c.get('path') or '').rstrip('/') == %r])" % dest,
        timeout=120, strict=True)
    assert shape == want, "Doom's module installs in shape %r, not %r" % (shape, want)
    return local


def _runs_clean(board, title, check=None):
    """`title` runs from the launcher with no error and no notice."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        if check is not None:
            check(board)
    finally:
        board.leave_cart()


# -- the runaway watch (native/moy_play/moy_play.h, #212's rider) ----------------
#
# A cart whose frame never comes back is ended by the kernel's watch on
# another task, with the stuck words on its panel, and the board runs on.
# The fixtures' third frame loops forever: the Lua one on its line, the
# compiled one round an import call, which is where a terminated instance
# stops. The watch's budget is shortened for the check and put back after.

STUCK_BUDGET_MS = 1500
STUCK = {"lua": ("Stuck Lua", "stuck_lua.moy"), "wasm": ("Stuck Wasm", "wasm/stuck.moy")}


def stuck_carts_push(board, board_dir):
    """Both stuck fixtures into the store (the compiled one built for this
    board's chip), rescanned."""
    import tempfile
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_stuck_")
    out = os.path.join(tmp, "stuck.moy")
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "stuck.moy", out, chips=(chip,))
    _push_folder(board, board_dir, out, root + "/wasm_stuck.moy")
    _push_folder(board, board_dir, str(ROOT / "tests" / "fixtures" / "stuck_lua.moy"),
                 root + "/stuck_lua.moy")
    board.pyval(RESCAN, timeout=60)


def tree_form_push(board, board_dir):
    """Tree Form into the store, rescanned."""
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, str(ROOT / "tests" / "fixtures" / "uitree_lua" / "form.moy"),
                 root + "/tree_form.moy")
    board.pyval(RESCAN, timeout=60)


# The cart-error fixtures (tests/fixtures/cart_errors/): each Python cart
# stops in its first frames, and the error it stops with, and the line the
# Editor jumps to, are what the host gives for the same source.
CART_ERRORS = (
    ("unbound.moy", "Err Unbound", "add `global ballx` at the top of `step`", 7),
    ("no_dt.moy", "Err No Dt", "_update(dt)", 6),
)


def sram_grow_push(board, board_dir):
    """SRAM Grow into the store, and SRAM Grow Net beside it (the same cart
    with the multiplayer permission and its config's `net` set), rescanned."""
    import shutil
    import tempfile
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    src = str(ROOT / "tests" / "fixtures" / "sram_grow_lua.moy")
    _push_folder(board, board_dir, src, root + "/sram_grow.moy")
    tmp = tempfile.mkdtemp(prefix="moy_sram_")
    net = os.path.join(tmp, "sram_grow_net.moy")
    shutil.copytree(src, net)
    man = os.path.join(net, "manifest.json")
    with open(man) as f:
        m = json.load(f)
    m["title"] = "SRAM Grow Net"
    m["moybyte"]["permissions"].append("multiplayer")
    m["moybyte"]["config"]["net"] = 1
    with open(man, "w") as f:
        json.dump(m, f)
    _push_folder(board, board_dir, net, root + "/sram_grow_net.moy")
    shutil.rmtree(tmp, ignore_errors=True)
    board.pyval(RESCAN, timeout=60)

def cart_errors_push(board, board_dir):
    """The cart-error fixtures into the store, rescanned."""
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    for folder, _title, _words, _line in CART_ERRORS:
        _push_folder(board, board_dir, str(ROOT / "tests" / "fixtures" / "cart_errors" / folder),
                     root + "/err_" + folder)
    board.pyval(RESCAN, timeout=60)


def a_cart_error_names_its_line(board, title, words, line):
    """`title` stops with an error carrying `words` on the line the Editor
    marks, and the console that ran it is the one still answering: an
    exception in a cart ends the cart, never the board."""
    reply = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert reply is not None and "no cart match" not in reply, reply
    try:
        st = cart_up(board)
        assert st.get("cart") == title, st
        assert words in (st.get("cart_error") or ""), st.get("cart_error")
        assert board.pyval("ws.run.player.crash_line", strict=True) == line
        board.drain(1.0)
        assert board.state(keys=("cart_error",)).get("cart_error") == st["cart_error"], "the console went"
    finally:
        board.leave_cart()


def lanes_carts_push(board, board_dir):
    """The four lanes carts into the store, rescanned."""
    import shutil
    import tempfile
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_lanes_")
    for name in ("lanes", "lanes_runaway"):
        out = os.path.join(tmp, name + ".moy")
        wasm_build(ROOT / "tests" / "fixtures" / "wasm" / (name + ".moy"), out,
                   chips=(chip,))
        _push_folder(board, board_dir, out, root + "/wasm_%s.moy" % name)
        interp = os.path.join(tmp, name + "_interp.moy")
        shutil.copytree(out, interp, ignore=shutil.ignore_patterns("*.aot"))
        man = os.path.join(interp, "manifest.json")
        m = json.load(open(man))
        m["title"] = m["title"].replace("Wasm", "Interp")
        json.dump(m, open(man, "w"))
        _push_folder(board, board_dir, interp, root + "/wasm_%s_interp.moy" % name)
    board.pyval(RESCAN, timeout=60)
