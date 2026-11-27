# Map (grep -n a name to jump there):
#   gate                              (port, skip marker) for a suite
#   session                           one board, held open for a suite
#   -- the checks every fullscreen-tier board shares  fullscreen_tier_state, wifi_*, cart_runs_and_exits
#   -- the windowed tier's three PERF columns  wm_meters_answer_for_the_frame_they_measured
#   -- the WebAssembly engine         wasm_modules, wasm_push
#   -- the Player path                wasm_carts_push, wasm_cart_fps
#   -- WASI commands in the shell     wasi_commands_run
#   -- native (ELF) commands          elf_commands_run
#   -- an unsigned module's admission  wasm_unsigned_cart_follows_its_consent
#   -- a cart too big for the board   wasm_fit, wasm_too_big_cart_opens_the_notice
#   -- Doom, built by the recipe      doom_push, doom_frames_match_the_host
"""The three on-glass suites' shared body (#206 item 3).

`tests/test_{p4,tdeck,guition}_on_glass.py` each drive a REAL board over
serial, and 82 of the two S3 suites' lines were the same lines: the attach
fixture, the skip-if-no-port gate, and the state / `py` / diag / mem / cart
checks that ask nothing board-specific. The P4's third copy had already
drifted -- the same predicates, worse failure text.

None of it is a test. The suites keep their own `def test_*`, so the collected
ids stay per board and a failure names the board it happened on; these are the
bodies those tests call.

What is deliberately NOT here is every genuine difference, which stays in the
suite that owns it: the P4's windowed-desk tour, its OTA-verifier trio and its
own cart exit path (`ws.spine.exit()`, so the T-Deck keeps the kid-facing `quit()`
flag pinned), the Guition's landscape canvas and sync-RPC tests, each board's
swipe coordinates, and the tail of the idle-blank check -- the P4 pins `power
0`, the S3s pin the restore.
"""

import contextlib
import hashlib
import json
import os
import re
import sys
import time
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))          # p4_autotest.P4Board

from radio_room import radio_room  # noqa: E402 -- tools/ is on sys.path above


def gate(env_var, board):
    """`(port, skip-marker)` for a suite gated on a board being plugged in."""
    port = os.environ.get(env_var)
    return port, pytest.mark.skipif(
        not port, reason="%s not set (needs %s on serial)" % (env_var, board))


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
        before = take_store(b)
        b.store_before = before
        try:
            yield b
        finally:
            give_store_back(b, before)
    finally:
        b.close()


# A suite pushes fixtures (the compiled wasm carts, the stuck pair, the jet,
# the conformance carts ...) and most of them never take their own cart back
# off. The session gives the store back: every folder of the carts folder
# that was not there when it opened goes when it closes, and so does every
# folder a suite push made and marked (`mark_pushed`, the file PUSHED in it),
# each removed the way the console removes a cart
# (`push_cart.remove_folders`: pkg.removed, the record, the folder, the files
# it wrote, its consent and keys). A session that never closed (killed, a
# board that stopped answering) leaves its marks, and the next one removes
# those folders when it opens, before it records the store. A push only marks
# a folder it made, so a folder that was there -- the owner's own carts, an
# installed Doom a test pushes over -- survives a pass.

PUSHED = ".on_glass"


def mark_pushed(board, dest):
    """Mark the folder `dest` (a path on the board), which a suite's push
    made, so a later session removes it if this one never gives it back."""
    import push_cart as pc
    assert board.pyexec(pc.HELPERS + pc.STORE), "could not install the store helpers"
    board.pyval("ws._g['_mark'](%r)" % (dest.rstrip("/") + "/" + PUSHED), timeout=30,
                strict=True)


def take_store(board):
    """The carts folder's unmarked folders now (a list), after removing the
    marked ones an earlier session left; None when the board did not list it
    -- then the session has nothing to give back. Never raises."""
    import push_cart as pc
    try:
        now = pc.store_folders(board, PUSHED)
        if now is None:
            return None
        left = pc.remove_folders(board, [f for f, m in now if m])
        if left:
            warnings.warn("an earlier session's pushes are still on the store: %r"
                          % (left,))
        return [f for f, m in now if not m]
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not read the store: %r" % (exc,))
        return None


def give_store_back(board, before):
    """Remove every folder not in `before` and every marked one. Never raises
    (it runs while a failing suite unwinds): what it could not remove is a
    warning."""
    import push_cart as pc
    if before is None:
        return
    try:
        now = pc.store_folders(board, PUSHED)
        if now is None:
            raise RuntimeError("the board did not list its store")
        had = set(before)
        left = pc.remove_folders(board, [f for f, m in now if m or f not in had])
        if left is None:
            raise RuntimeError("the board did not list its store")
        if left:
            warnings.warn("the suite left folders on the store: %r" % (left,))
    except Exception as exc:  # noqa: BLE001
        warnings.warn("could not give the store back: %r" % (exc,))


def store_room(board, blocks):
    """Give the store back mid-suite when fewer than `blocks` 4 KiB blocks of
    it are free: every folder the suite has pushed since it opened goes
    (`give_store_back`), so a board whose store is small (the 2.7 MB tail of
    a 16 MB flash, a third of it the seeds') has room for the next fixture.
    A fixture a later check reads is pushed again by that check, which is why
    a suite for such a board scopes them to the test. Returns the free blocks
    after."""
    def free():
        # littlefs can report more used than there is: a negative is none
        return max(0, board.pyval("__import__('os').statvfs('/moy/carts')",
                                  timeout=20, strict=True)[3])
    if free() < blocks and getattr(board, "store_before", None) is not None:
        give_store_back(board, board.store_before)
        board.pyval(RESCAN, timeout=60)
    return free()


# The store scanned again for the folders a suite pushed, each cart on the
# shelf then recorded as made on the console (`Consent.made`): a pushed cart
# is one that arrived as files, which the console asks about on its first
# run (runtime/shell/app_perms.py, `asks_first`), and a suite runs it on its
# manifest as written.
RESCAN = ("len(ws.carts.synced() or ()) + len([ws.consent.made("
          "__import__('app_perms').app_id(c)) for c in ws.carts.all])")


# -- the checks every fullscreen-tier board shares ---------------------------


def fullscreen_tier_state(board):
    st = board.state()
    assert isinstance(st.get("frames"), int) and st["frames"] > 0
    # The process back-stack IS this tier's window model, and `ws.screen` is a
    # read-only projection of its top -- assert the documented invariant.
    assert st.get("stack"), st
    assert st["stack"][-1] == st["screen"]
    # psave: [asleep, timeout_secs] -- the idle blank is live and awake.
    asleep, secs = st["psave"]
    assert asleep is False
    assert secs > 0


def wifi_status_is_readable(board):
    st = board.state()
    assert "wifi_err" not in st, st.get("wifi_err")
    assert st.get("wifi") is None or isinstance(st["wifi"], list)


def the_kernel_verifies_a_signed_manifest(board):
    """The updater's verifier, the image's own build of native/moy_net/
    moy_ota.c: a manifest signed with the test key is accepted, one whose
    signed field was changed is refused, and an unsigned one is refused where
    a signature is required. The version is a beta's build epoch, the width a
    board's printf once lost (2026-10-07): the canonical text is built by hand."""
    import json as _json
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "tests"))
    from test_ota_signing import TEST_KEYS, sign_with_test_key

    m = {"board": "x", "channel": "unstable", "version": 1785665581,
         "size": 4292512, "url": "https://example/app.bin",
         "sha256": "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"}
    m["sig"] = sign_with_test_key(m)

    def judge(man):
        return board.pyval("__import__('moy_net').ota_judge(%r, None, True, %r)"
                           % (_json.dumps(man), TEST_KEYS), strict=True)

    assert judge(m) is None
    assert judge(dict(m, version=1785665582)) == "bad signature"
    assert judge(dict(m, sig="ff" * 256)) == "bad signature"
    assert judge({k: v for k, v in m.items() if k != "sig"}) == "unsigned update"


def the_internal_volume_is_the_kernels(board):
    """The internal flash is the kernel's littlefs instance
    (native/moy_store/moy_kvfs.c), mounted at "/" by the VM's start as a KVfs
    -- not a VfsLfs2 the port's _boot.py made -- and the store's C resolves it
    there: a file the C writes reads back through Python."""
    mounts = board.pyval("[(type(m[0]).__name__, m[1]) "
                         "for m in __import__('vfs').mount()]", strict=True)
    assert ("KVfs", "/") in [tuple(m) for m in mounts], mounts
    mounted, err, blocks, bsize = board.pyval("__import__('moy_store').kvol()",
                                              strict=True)
    assert mounted and err == 0 and bsize == 4096 and blocks > 0
    assert board.pyval("(__import__('moy_store').write('/.kvol_probe', 'k'), "
                       "open('/.kvol_probe').read(), "
                       "__import__('os').remove('/.kvol_probe'))[1]",
                       strict=True) == "k"


def rest_holders(board):
    """The radio's holders on a console at rest: none, but `ssh` while its
    SSH server serves (a password set on the board,
    runtime/system/ssh_service.py), which holds the radio for as long as it
    does. Read from the board, never assumed: a board with no password must
    still hold nothing."""
    serving = board.pyval("__import__('ssh_service')._state['serving']")
    return ["ssh"] if serving is True else []


def station_up(board):
    """Whether the kernel's WiFi driver has the station started
    (`moy_net.wifi_status()`): the radio itself, which the console's view
    (`state`'s `wifi`) stops seeing once the last hold lets it go. None on an
    image with no kernel driver."""
    got = board.pyval("getattr(__import__('moy_net'), 'wifi_status', lambda: None)()",
                      strict=True)
    return None if got is None else bool(got[1])


def wifi_is_off_at_rest(board):
    """The radio is a LEASE (2026-09-07): a console that is not serving the
    web, updating, in the WIFI panel, running a network cart or in a match
    holds nothing and reports no link -- but for the SSH server's `ssh` while
    a password is set (`rest_holders`), whose station is up. `wifi_held` is
    the lease's holders; a firmware from before the lease has no such key,
    and says so here."""
    st = board.state()
    rest = rest_holders(board)
    assert "wifi_held" in st, "no wifi_held in state: firmware predates the lease"
    assert st["wifi_held"] == rest, "something holds the radio at rest: %r" % (
        st["wifi_held"],)
    if not rest:
        assert st.get("wifi") is None or st["wifi"][0] is False, st.get("wifi")
        assert station_up(board) is not True, "the station is up with nothing holding it"


def the_bar_wifi_widget_opens_the_wifi_panel(board):
    """A tap on the bar's wifi widget opens Settings' WIFI panel -- the one
    wifi implementation -- as a popover hung from the widget (on a handheld
    through the control center the status cluster opens), in console mode
    and desktop mode alike (docs/theme_and_shell_2026-11.md §8.6, look step 33),
    holding the radio; closing the popover lets the radio go."""
    _home_desk(board)
    rest = rest_holders(board)
    cells = board.pyval("[(b[1], [(c[0], c[1]) for c in b[3]]) for b in ws.layout.bars]",
                        strict=True)
    xy = None
    for rect, cs in cells:
        for name, (x, y, w, h) in cs:
            if name == "wifi" and xy is None:
                xy = (rect[0] + x + w // 2, rect[1] + y + h // 2)
    assert xy is not None, "no wifi widget on the bar: %r" % (cells,)
    board.tap(*xy, settle=0.6)
    board.drain(1.5)
    try:
        got = board.pyval("(ws.sysmenu.open, ws.sysmenu.widget)", strict=True)
        if tuple(got) == (True, "battery"):
            # a handheld's status cluster opens the control center, whose
            # Wi-Fi row opens the panel (docs/theme_and_shell_2026-11.md §1.5)
            assert board.pyval("type(ws.sysmenu.comp).__name__", strict=True) == \
                "ControlCenter"
            board.pyexec("ws.close_popover()\nws.toggle_popover('wifi')", strict=True)
            board.drain(1.5)
            got = board.pyval("(ws.sysmenu.open, ws.sysmenu.widget)", strict=True)
        assert tuple(got) == (True, "wifi"), got
        assert "settings" in (board.state().get("wifi_held") or []), \
            "the panel does not hold the radio"
    finally:
        board.pyexec("ws.sysmenu.close()\nws.popover_touch()", strict=True)
        board.drain(1.0)
    assert board.state().get("wifi_held") == rest, "the radio outlived the panel"
    if not rest:
        assert station_up(board) is not True, "the station outlived the panel"
    _home_desk(board)


def every_app_claims_one_cart(board):
    """Every registered system app claims exactly one cart. Naming the wrong
    ones is the point: the failure this catches is seed/title drift in ONE
    app, and a dump of the whole claims table buries it."""
    claims = board.state().get("app_claims") or {}
    assert claims, "no system apps registered?"
    wrong = {k: v for k, v in claims.items() if v != 1}
    assert not wrong, "app cart claims off (seed/title drift?): %r" % wrong


def paint_saves_a_stroke_on_leaving(board, budget_ms=3000):
    """One stroke on a blank page, then home: Paint saves it, in time, and the
    console that drew it is the one still running. A blank page is the
    picture encoder's worst case -- every window position matches to the end
    -- and a matcher that walked its whole window per position held the VM
    past the task watchdog there and restarted the console. Every save the
    drawing takes (the leave's, or the idle autosave's if it came first) is
    timed on the board, and the file must read back as the page."""
    _home_desk(board)
    assert board.pyval("ws.spine.open_app(ws.app('artwork'))", strict=True)
    board.drain(2.5)
    try:
        board.pyexec(
            "import time\n"
            "a = ws.app('artwork')\n"
            "a._fresh_doc(a.doc.W, a.doc.H)\n"
            "ws._paint_probe = 1\n"
            "ws._paint_saves = []\n"
            "def _paint_timed(*args, _save=a._art.save):\n"
            "    t = time.ticks_ms()\n"
            "    ok = _save(*args)\n"
            "    ws._paint_saves.append((ok, time.ticks_diff(time.ticks_ms(), t)))\n"
            "    return ok\n"
            "a._art.save = _paint_timed\n"
            "def _paint_leave():\n"
            "    ws._paint_pix = bytes(ws.app('artwork').doc.pix)\n"
            "    ws.home.go_home()\n"
            "    return 1\n"
            "def _paint_glass(px, py):\n"
            "    w = getattr(ws.wm, 'windows', {}).get('artwork')\n"
            "    if w is None or w.ctx is None:\n"
            "        return a._to_glass((px, py))\n"
            "    was = a.layout\n"
            "    a.layout = w.ctx.artwork_layout\n"
            "    try:\n"
            "        gx, gy = a._to_glass((px, py))\n"
            "    finally:\n"
            "        a.layout = was\n"
            "    cx, cy, _cw, _ch = w.content_rect()\n"
            "    return (cx + gx, cy + gy)\n"
            "ws.mark_dirty()", strict=True)
        board.drain(1.0)
        assert board.pyval("bytes(ws.app('artwork').doc.pix) == bytes((ws.app('artwork').doc.pix[0],))"
                           " * len(ws.app('artwork').doc.pix)", strict=True), "the page is not blank"
        # Where the drawing stands on the glass: a window's layout is
        # installed only around its dispatch, so a probe between frames reads
        # the root's and must put the window's in for the question.
        (x0, y0), (x1, y1) = board.pyval(
            "(lambda a, g: (g(a.doc.W // 3, a.doc.H // 2), g(2 * a.doc.W // 3, a.doc.H // 2)))"
            "(ws.app('artwork'), ws._g['_paint_glass'])", strict=True)
        board.swipe(x0, y0, x1, y1, frames=20)
        board.pyval("ws._g['_paint_leave']()", timeout=60)
        board.drain(1.0)
        assert board.pyval("getattr(ws, '_paint_probe', 0)") == 1, (
            "the console restarted while Paint saved")
        saves = board.pyval("ws._paint_saves", strict=True)
        assert saves and all(ok for ok, _ms in saves), "Paint did not save: %r" % (saves,)
        worst = max(ms for _ok, ms in saves)
        assert worst < budget_ms, "a save held the console %d ms" % worst
        kind, name = board.pyval("(ws.app('artwork')._art.doc_kind(), "
                                 "ws.app('artwork')._art.doc_name())", strict=True)
        assert name, "the stroke was not saved under a name"
        assert board.pyval("ws._paint_pix != bytes((ws._paint_pix[0],)) * len(ws._paint_pix)",
                           strict=True), "the swipe drew nothing"
        same = board.pyval(
            "(lambda f: (lambda d: d is not None and bytes(d[2]) == ws._paint_pix)"
            "(f.decode_image(f.load(%r, %r)[0])))(ws.app('artwork')._art._files)" % (kind, name),
            strict=True)
        assert same, "the saved drawing does not read back as the page"
        board.pyval("ws.app('artwork')._art._files.delete(%r, %r) and None" % (kind, name),
                    strict=True)
        return worst
    finally:
        board.pyval("[delattr(o, k) for o, k in ((ws.app('artwork')._art, 'save'), "
                    "(ws, '_paint_pix'), (ws, '_paint_probe'), (ws, '_paint_saves')) "
                    "if k in o.__dict__] and None")
        _home_desk(board)


def _home_desk(board):
    """Home, and on a windowed tier the desk again: there home is the
    fullscreen Library, and the next test expects the desk it booted to."""
    board.pyexec("ws.home.go_home()", strict=True)
    board.drain(1.5)
    if board.state().get("desk") is False:
        board.pyexec("ws.home.open_desk()", strict=True)
        board.drain(1.0)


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
    import json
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


_PAINTER_HELPER = """
import ui_draw, chrome, moy_ui, device_canvas, binascii
def _paint_scene(src, rect):
    cv = (ws.sys_canvas or ws.run.canvas).new_layer(16, 12)
    try:
        assert moy_ui.theme_install(src)[0] == 0
        ui_draw.use_shape('painted')
        cv.cls(9)
        assert ui_draw.paint(cv, chrome.theme_colors('night'), rect, 'desk')
        px = device_canvas.to_indices(cv._buf, cv._wire)
        return binascii.hexlify(bytes(px)).decode()
    finally:
        cv.release()
        ui_draw.use_shape(ws.look.theme_name)
"""


def painter_matches_host(board):
    """Every painter scene, painted by this board's moy_ui into a scratch
    layer and read back as palette indices, is the host's frame byte for
    byte: the painter, its corner masks and the pattern lane are one C body
    on every tier. The live theme's shape is put back after each scene."""
    want = painter_host_frames()
    board.pyexec(_PAINTER_HELPER, strict=True)
    for (text, metrics, rect), frame in zip(PAINTER_SCENES, want):
        got = board.pyval("ws._g['_paint_scene'](%r, %r)" % (_painter_src(text, metrics), rect),
                          strict=True)
        assert bytes.fromhex(got) == frame, (text, metrics, rect)
    import moy_ui
    name = board.pyval("ws.look.theme_name", strict=True)
    assert board.pyval("__import__('moy_ui').theme_shape(%r)[2]" % name,
                       strict=True) == moy_ui.theme_shape(name)[2]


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


_SPRITE_HELPER = """
import ui_draw, chrome, moy_ui, device_canvas, binascii
def _scale(cv, fs):
    cv.font_scale = fs
    cv._gate_state[device_canvas._ST_FONT_SCALE] = fs
def _sprite_scene(src, what, args, fs):
    sheet = _SPRITE_SHEET
    cv = (ws.sys_canvas or ws.run.canvas).new_layer(48, 40)
    was = getattr(cv, 'font_scale', 1)
    try:
        assert moy_ui.theme_install(src)[0] == 0
        ui_draw.use_shape('spr')
        ui_draw.use_depth('spr', False)
        assert ui_draw.sheet_load(sheet) == 0
        _scale(cv, fs)
        th = chrome.theme_colors('spr')
        cv.cls(9)
        if what == 'paint':
            assert ui_draw.paint(cv, th, args[2], args[0], args[1])
        else:
            ui_draw.frame(cv, th, args[0], args[1], '', args[2], True, fs)
        px = device_canvas.to_indices(cv._buf, cv._wire)
        return binascii.hexlify(bytes(px)).decode()
    finally:
        _scale(cv, was)
        cv.release()
        chrome.forget_themes()
        ws.look._sheet_key = None
        ws.look.set_theme(ws.look.theme_name, persist=False)
"""


def sprites_match_host(board):
    """Every sprite scene, drawn by this board's moy_ui from the fixture
    sheet into a scratch layer and read back as palette indices, is the
    host's frame byte for byte: the sheet reader, the slot table and the
    blit are one C body on every tier. Each scene draws in the fixture
    theme's shape and depth (none), whatever the live theme's are; the live
    theme, its shape, depth and sheet are put back after each scene."""
    want = sprite_host_frames()
    with open(SPRITE_FIXTURE, "rb") as f:
        sheet = f.read()
    board.pyexec("_SPRITE_SHEET = %r\n" % sheet + _SPRITE_HELPER, strict=True)
    for (what, args, fs), frame in zip(SPRITE_SCENES, want):
        got = board.pyval("ws._g['_sprite_scene'](%r, %r, %r, %r)"
                          % (_SPRITE_THEME, what, args, fs), strict=True)
        assert bytes.fromhex(got) == frame, (what, args, fs)


# The picker kernel's cases, run as this text on the host and on a board: a
# sheet from an LCG both tiers compute, then per case the same ground, state
# and call drawn through sspr into one layer and blit_indices_scale into
# another. A case answers whether the two layers are byte-equal on that tier,
# and the crc32 of the scaled one's palette indices, which the host's must
# equal.
_PICKER_CASES = """
import binascii, device_canvas
class _PkSheet:
    pass
def _pk_sheet():
    s = _PkSheet()
    s.w, s.h = 128, 256
    pix = bytearray(128 * 256)
    v = 7
    for i in range(len(pix)):
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        r = v >> 16
        pix[i] = 0 if r % 10 < 3 else r % 64
    s.pix = pix
    return s
def _pk_state(cv, st):
    cv.pal()
    cv.palt()
    cv.clip()
    cv.camera()
    for y in range(0, 72, 5):
        for x in range(0, 96, 7):
            cv.rect(x, y, 7, 5, (x // 7 + y // 5) % 64)
    if st == 1:
        cv.clip(9, 7, 70, 51)
        cv.camera(-5, 3)
    elif st == 2:
        for i in range(0, 64, 3):
            cv.pal(i, (i * 5 + 1) % 64)
        cv.palt(17, True)
def _pk_cases(make, scales=(1, 2, 3, 5)):
    sheet = _pk_sheet()
    out = []
    for scale in scales:
        for st in (0, 1, 2):
            for ck in (-1, 0):
                for sx, sy, sw, sh, dx, dy in ((0, 0, 8, 8, 3, 2),
                                               (5, 40, 21, 13, -7, 9),
                                               (100, 230, 28, 26, 60, 40)):
                    a = make(96, 72)
                    b = make(96, 72)
                    try:
                        _pk_state(a, st)
                        _pk_state(b, st)
                        a.sspr(sheet, sx, sy, sw, sh, dx, dy, sw * scale, sh * scale, ck)
                        b.blit_indices_scale(sheet, sx, sy, sw, sh, dx, dy, scale, ck)
                        same = bytes(a._buf) == bytes(b._buf)
                        px = device_canvas.to_indices(b._buf, b._wire)
                        out.append((same, binascii.crc32(bytes(px)) & 0xFFFFFFFF))
                    finally:
                        for c in (a, b):
                            if hasattr(c, 'release'):
                                c.release()
    return out
"""


def picker_kernel_matches_sspr(board):
    """The picker kernel (moy_gfx.blit_indices_scale, this board's C) draws
    sspr's pixels on glass at every scale, state and colorkey of the cases,
    and its frames are the host's: the scaled lane is one body on every tier
    (docs/history/scroll_and_text_2026-10.md §13)."""
    from runtime import host_canvas
    host_canvas.install()
    env = {}
    exec(_PICKER_CASES, env)                       # noqa: S102 -- fixed text
    want = env["_pk_cases"](host_canvas.make_system_canvas)
    assert all(same for same, _ in want)
    board.pyexec(_PICKER_CASES, strict=True)
    got = []
    for scale in (1, 2, 3, 5):      # one scale a command: all 72 trip an S3's task watchdog late in a suite
        got += board.pyval("ws._g['_pk_cases'](lambda w, h: "
                           "(ws.sys_canvas or ws.run.canvas).new_layer(w, h), (%d,))" % scale,
                           timeout=60.0, strict=True)
    assert [same for same, _ in got] == [True] * len(want)
    assert [crc for _, crc in got] == [crc for _, crc in want]


# shift_last and copy_last_into on the live root (docs/history/scroll_and_text_2026-10.md
# §3.2, §13): a pattern frame presented, then the verb into the next one,
# held to a reference the snippet builds from row slices. Everything runs
# inside one `py` exchange, between two of the console's frames; the desk is
# repainted after.
_SHIFT_CASES = r"""
def _sl_rows(W, k):
    base = bytearray(4 * W)
    for i in range(2 * W):
        v = (i * 2654435761 + k * 40503) & 0xFFFF
        base[2 * i] = v & 255
        base[2 * i + 1] = v >> 8
    return memoryview(base)

def _sl_paint(buf, W, H, k):
    rows = _sl_rows(W, k)
    n = 2 * W
    for y in range(H):
        o = ((y * 7 + k * 5) % W) * 2
        buf[y * n:(y + 1) * n] = rows[o:o + n]

def _sl_block(W, H, x, y, w, h, dx, dy):
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    tx0, tx1 = x0 + max(dx, 0), x1 + min(dx, 0)
    ty0, ty1 = y0 + max(dy, 0), y1 + min(dy, 0)
    if tx0 >= tx1 or ty0 >= ty1:
        return None
    return (tx0, ty0, tx0 - dx, ty0 - dy, tx1 - tx0, ty1 - ty0)

def _sl_present(comp):
    comp.flush()
    pp = getattr(comp, 'present_pending', None)
    if pp is not None:
        pp()

def _sl_engine():
    try:
        import moy_ppa
        return moy_ppa
    except ImportError:
        return None

def _sl_check(back, W, H, kd, prev, b, extra=None):
    # Each row of `back` against the pattern painted into it, with the block
    # taken from `prev` (the last frame's buffer, unwritten since): no
    # picture-sized copy, which the S3s' heaps cannot spare.
    rows = _sl_rows(W, kd)
    n = 2 * W
    for y in range(H):
        o = ((y * 7 + kd * 5) % W) * 2
        want = bytearray(rows[o:o + n])
        if b is not None and b[1] <= y < b[1] + b[5]:
            s0 = ((y - b[1] + b[3]) * W + b[2]) * 2
            want[b[0] * 2:(b[0] + b[4]) * 2] = bytes(prev[s0:s0 + 2 * b[4]])
        if extra is not None and y == 0:
            want[0:2] = bytes(prev[0:2])
        if bytes(back[y * n:(y + 1) * n]) != want:
            return False
    return True

def _sl_cases(cases, k=0):
    cv = ws.sys_canvas or ws.run.canvas
    comp = cv._comp
    W, H = comp.size()
    ppa = _sl_engine()
    rot = getattr(comp, 'rotated', False)
    stats = ppa is not None and hasattr(ppa, 'fbcpy_stats')
    out = []
    for (x, y, w, h, dx, dy) in cases:
        k += 1
        prev = comp.framebuffer()
        _sl_paint(prev, W, H, k)
        _sl_present(comp)
        refused = None
        if rot:
            refused = comp.shift_last(x, y, w, h, dx, dy) is False
            ppa.sync()
        back = comp.framebuffer()
        _sl_paint(back, W, H, k + 500)      # the destination's lines dirty in the cache
        n0 = ppa.fbcpy_stats()[0] if stats else None
        ok = cv.shift_last(x, y, w, h, dx, dy)
        flying = ppa.fbcpy_busy() if stats else None
        if k % 2:
            cv.shift_fence()
        else:
            comp.copy_last(0, 0, 1, 1)      # a verb that reads the buffer fences it
        b = _sl_block(W, H, x, y, w, h, dx, dy)
        same = _sl_check(back, W, H, k + 500, prev, b, k % 2 == 0 or None)
        dma = ppa.fbcpy_stats()[0] - n0 if stats else None
        out.append((bool(ok), same, refused, flying, dma))
    return out

def _sl_into():
    cv = ws.sys_canvas or ws.run.canvas
    comp = cv._comp
    W, H = comp.size()
    ppa = _sl_engine()
    rot = getattr(comp, 'rotated', False)
    out = []
    prev = comp.framebuffer()
    _sl_paint(prev, W, H, 77)
    _sl_present(comp)
    if rot:
        ppa.sync()
    for lw in (96, 97):                     # whole cache-line rows, and not
        lay = cv.new_layer(lw, 61)
        try:
            for (x, y, lx, ly) in ((10, 20, 0, 0), (W - 50, H - 30, 3, 4), (-8, -5, 0, 0)):
                lay._buf[:] = bytes(len(lay._buf))
                ok = cv.copy_last_into(lay, x, y, lw, 61, lx, ly)
                want = bytearray(len(lay._buf))
                c0, c1 = max(lx, lx - x), min(lw, lx + W - x)
                for r in range(ly, 61):
                    sy = y + r - ly
                    if 0 <= sy < H and c1 > c0:
                        a = (r * lw + c0) * 2
                        s0 = (sy * W + x + c0 - lx) * 2
                        want[a:a + 2 * (c1 - c0)] = bytes(prev[s0:s0 + 2 * (c1 - c0)])
                out.append((bool(ok), bytes(lay._buf) == want, None, None, None))
        finally:
            lay.release()
    comp.flush()                            # the rotated one's noted damage goes
    return out
"""


def shift_last_matches_the_reference(board, p4=False, rotated=False):
    """shift_last on the root, every sign and an edge clip, against the
    reference; copy_last_into into a layer, clipped. On a P4 each shift is
    the 2D-DMA's, queued (flying after the call) and fenced by shift_fence or
    by the next verb that reads the buffer, read back through destination
    lines the CPU had cached; on the rotated compositor a shift answers False
    while the frame's rotate flies. On an S3 the copy runs while the feeder
    ships its source."""
    w, h = board.pyval("(ws.sys_canvas or ws.run.canvas)._comp.size()", strict=True)
    rw, rh = min(400, w - 80), min(220, h - 60)
    cases = [(40, 30, rw, rh, 0, 8), (40, 30, rw, rh, 0, -8), (40, 30, rw, rh, 0, 1),
             (40, 30, rw, rh, 0, -1), (40, 30, rw, rh, 6, 0), (40, 30, rw, rh, -6, 0),
             (40, 30, rw, rh, 5, -37), (40, 30, rw, rh, 0, rh - 1), (40, 30, rw, rh, 0, 0),
             (-12, -9, rw, rh, 0, 13), (w - rw + 30, h - rh + 20, rw, rh, -3, -11),
             (0, 0, w, h, 0, 24)]
    board.pyexec(_SHIFT_CASES, strict=True)
    got = []
    try:
        for i, case in enumerate(cases):     # one a command: the loop runs between
            got += board.pyval("ws._g['_sl_cases'](%r, %d)" % ([case], i), timeout=60.0,
                               strict=True)
        got += board.pyval("ws._g['_sl_into']()", timeout=60.0, strict=True)
    finally:
        board.pyexec("ws.mark_dirty()", strict=True)
        _home_desk(board)
    shifts, into = got[:len(cases)], got[len(cases):]
    assert [ok for ok, *_ in shifts] == [True] * len(cases), shifts
    assert [same for _, same, *_ in shifts] == [True] * len(cases), shifts
    assert into and all(ok and same for ok, same, *_ in into), into
    if p4:
        assert all(fly and dma == 1 for *_, fly, dma in shifts[:9]), shifts
    if rotated:
        assert all(refused for _, _, refused, *_ in shifts), shifts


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


_FONT_HELPER = """
import moy_ui, binascii
def _font_probe(hx, off):
    b = bytearray(off) + binascii.unhexlify(hx)
    rc, fid = moy_ui.font_load(memoryview(b)[off:])
    if rc != 0:
        return (rc, None, None)
    try:
        return (rc, moy_ui.font_info(fid), (moy_ui.text_width(%r, 1, fid),
                                            moy_ui.text_width(%r, 2, fid)))
    finally:
        moy_ui.font_free(fid)
""" % (FONT_PROBE, FONT_PROBE)


def fonts_match_host(board, n=48):
    """A fuzzed font corpus loaded by this board's moy_ui answers as the
    host's does: every malformed, truncated or misaligned file refused with
    the host's code and no fault, every good one measured alike. Each file
    is handed over at an odd offset as well, so the reader meets a source
    that is not word-aligned (an S3 faults on an unaligned 16- or 32-bit
    load; the host and wasm do not)."""
    import binascii
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    board.pyexec(_FONT_HELPER, strict=True)
    for src in font_corpus(n):
        want = font_answer(moy_ui, src)
        hx = binascii.hexlify(src).decode()
        for off in (0, 1):
            got = board.pyval("ws._g['_font_probe'](%r, %d)" % (hx, off), strict=True)
            assert got == want, (off, len(src), got, want)
    assert board.pyval("__import__('moy_ui').font_info(0)", strict=True) == moy_ui.font_info(0)


# -- the glyph lane (docs/history/look_2026-10.md step 4) ---------------------------------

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


def glyph_lane_matches_host(board, tier, n=24):
    """The board's glyph lane draws the host's bytes: GLYPH_CASES over three
    faces of the tier's set, each case's buffer by CRC, the host's words
    byte-swapped where the board's wire order is canonical (the P4's DPI)."""
    import json
    import zlib
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    from runtime import appearance
    from runtime.host_canvas import make_system_canvas
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "native", "moy_ui", "fonts", "set.json")) as f:
        names = [n + ".fnt" for n in json.load(f)["tiers"][tier][:3]]
    cases = GLYPH_CASES.replace("@SEED@", "11").replace("@N@", str(n))
    swapped = board.pyval("__import__('device_canvas').WIRE_SWAPPED", strict=True)
    board.pyexec(cases + """
import device_canvas as _dc, appearance as _ap, binascii as _ba


class _GlyphComp:
    def __init__(self, w, h):
        self._w, self._h = w, h
        self._buf = bytearray(w * h * 2)

    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._buf

    def gfx(self):
        import moy_gfx
        return moy_gfx


def _glyph_run():
    got = []
    glyph_cases(lambda w, h, fs: _dc.SystemCanvas(_GlyphComp(w, h), font_scale=fs),
        lambda i, b: got.append(_ba.crc32(b)), [_ap.font_file(n) for n in %r])
    return got
""" % (names,), strict=True)
    got = board.pyval("ws._g['_glyph_run']()", strict=True, timeout=120)
    want = []

    def crc(i, b):
        if not swapped:
            w = bytearray(b)
            w[0::2], w[1::2] = b[1::2], b[0::2]
            b = bytes(w)
        want.append(zlib.crc32(b))

    g = {"moy_ui": moy_ui}
    exec(cases, g)
    g["glyph_cases"](lambda w, h, fs: make_system_canvas(w, h, font_scale=fs), crc,
             [appearance.font_file(n) for n in names])
    assert list(got) == want


# -- the theme layout (docs/theme_and_shell_2026-11.md §8.3) ---------------------------

def layout_corpus(n, seed=5):
    """Theme packages around `layout`: §5's fuzz cases (a string for bars,
    five bars, two on one edge, a size of 0 and of 10000, an unknown widget,
    a 200-character text, no `menu`, `zone` in a vertical bar only), a full
    two-bar layout, and byte mutants of them."""
    import json
    import random
    req = ["menu", "zone", "close"]
    cases = ["top",
             [{"edge": e, "left": req} for e in ("top", "bottom", "left", "right", "top")],
             [{"edge": "top", "left": req}, {"edge": "top", "right": ["clock"]}],
             [{"edge": "bottom", "size": 0, "left": req}],
             [{"edge": "right", "size": 10000, "left": ["clock"] + req}],
             [{"edge": "top", "left": req + ["teapot", "text"], "text": ["x" * 200]}],
             [{"edge": "top", "left": ["zone", "close"]}],
             [{"edge": "top", "left": ["menu", "close"]}, {"edge": "left", "left": ["zone"]}],
             [{"edge": "top", "size": 20, "left": ["title", "text"], "right": req,
               "text": ["moy"]},
              {"edge": "bottom", "size": 22,
               "left": ["menu", "separator", "chips", "zone", "spacer", "text"],
               "right": ["close", "wifi", "battery", "clock"], "text": ["a!"]}]]
    good = [json.dumps({"format": 2, "name": "fz", "inherits": "berry",
                        "layout": {"bars": c}}).encode() for c in cases]
    rng = random.Random(seed)
    out = list(good)
    while len(out) < n:
        b = bytearray(rng.choice(good))
        for _m in range(rng.randint(1, 3)):
            if not b:
                break                  # truncated to nothing: nothing to mutate
            i = rng.randrange(len(b))
            op = rng.randrange(3)
            if op == 0:
                b[i] = rng.choice(b'{}[]":,0123456789-x ')
            elif op == 1:
                del b[i]
            else:
                b = b[:i]
        out.append(bytes(b))
    return out


_LAYOUT_HELPER = """
import moy_ui, binascii
def _layout_probe(hx):
    rc, notes = moy_ui.theme_install(binascii.unhexlify(hx))
    return (rc, notes, moy_ui.theme_layout(moy_ui.theme_installed()) if rc == 0 else None)
"""


def layouts_match_host(board, n=40):
    """A fuzzed corpus of theme layouts installed by this board's moy_ui
    answers as the host's does: the same refusal or the same notes, and the
    same bars after the loader's caps, clamps and required-set rule."""
    import binascii
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    board.pyexec(_LAYOUT_HELPER, strict=True)
    for src in layout_corpus(n):
        rc, notes = moy_ui.theme_install(src)
        want = (rc, notes, moy_ui.theme_layout(moy_ui.theme_installed()) if rc == 0 else None)
        got = board.pyval("ws._g['_layout_probe'](%r)" % binascii.hexlify(src).decode(),
                          strict=True)
        assert got == want, (src, got, want)
    for name in moy_ui.themes():
        assert board.pyval("__import__('moy_ui').theme_layout(%r)" % name,
                           strict=True) == moy_ui.theme_layout(name), name


_CUSTOM_HELPER = """
import moy_ui
def _custom_digest(src, accents, tints):
    try:
        from binascii import crc32
        h, kind = 0, 'crc'
    except ImportError:
        import hashlib
        h, kind = hashlib.sha256(), 'sha'
    n = 0
    for a in accents:
        for t in tints:
            rc, b = moy_ui.theme_custom(src, a, t)
            chunk = bytes([rc]) + (b or b'')
            n += len(chunk)
            if kind == 'crc':
                h = crc32(chunk, h)
            else:
                h.update(chunk)
    return (kind, n, h & 0xffffffff if kind == 'crc' else __import__('binascii').hexlify(h.digest()).decode())
"""


def theme_custom_matches_host(board):
    """Every seed x accent (presets too) x tint (docs/theme_and_shell_2026-11.md §3.10): this
    board's moy_ui writes `custom`'s theme.json byte for byte as the host's
    does, each seed's answers digested on the board."""
    import binascii
    import hashlib
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    for verb in ("theme_accents", "theme_presets", "theme_tints"):
        assert board.pyval("__import__('moy_ui').%s()" % verb, strict=True) == \
            getattr(moy_ui, verb)(), verb
    board.pyexec(_CUSTOM_HELPER, strict=True)
    accents = [None] + [a for _n, a, _d in moy_ui.theme_accents() + moy_ui.theme_presets()]
    tints = [None] + [n for n, _r in moy_ui.theme_tints()]
    for name in moy_ui.themes():
        kind, n, got = board.pyval("ws._g['_custom_digest'](%r, %r, %r)" % (name, accents, tints),
                                   strict=True, timeout=120)
        chunks = [bytes([rc]) + (b or b"") for rc, b in
                  (moy_ui.theme_custom(name, a, t) for a in accents for t in tints)]
        if kind == "crc":
            want = 0
            for ch in chunks:
                want = binascii.crc32(ch, want)
        else:
            want = hashlib.sha256(b"".join(chunks)).hexdigest()
        assert (n, got) == (sum(map(len, chunks)), want), name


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


def the_theme_font_is_installed(board):
    """The live theme's faces (docs/theme_and_shell_2026-11.md §3.7) are what this
    board's shell draws in: each role holds the face `appearance.role_fonts`
    names on the host for the same theme, variant and metric class, loaded
    once, and the print font is `ui`'s. Read under `known_look`: a saved
    `custom` names faces of its own. The bytes and metrics of each face
    are `the_font_set_is_the_tiers`'."""
    import runtime  # noqa: F401  (registers the host's moy_ui)
    from runtime import appearance
    roles = ("ui", "title", "mono")
    with known_look(board):
        name, variant, desk, ids, pf, loaded = board.pyval(
            "(lambda a, u: (ws.look.theme_name, ws.look.theme_variant,"
            " ws.metric_class == __import__('layout_base').DESK,"
            " [u.font(r)[0] for r in %r], u.print_font(),"
            " sorted((v, k[0], k[1]) for k, v in a._FONTS.items())))"
            "(__import__('appearance'), __import__('moy_ui'))" % (roles,), strict=True)
    want = appearance.role_fonts(name, variant, desk)
    on = {fid: (pkg, f) for fid, pkg, f in loaded}
    assert len(on) == len(loaded), loaded
    got = {r: on.get(fid) for r, fid in zip(roles, ids) if fid}
    assert got == {r: want[r] for r in roles if r in want}, (name, variant, desk)
    assert ids[0] != 0 and pf == ids[0], (ids, pf)


def the_font_set_is_the_tiers(board, board_dir):
    """The image carries its font set (docs/history/look_2026-10.md step 3):
    the faces set.json names for each tier the board's board.toml takes
    (`tools/make_font.py`'s `board_fonts`), each byte for byte the host's, with
    its family's licence, and each one loads and measures as on the host."""
    import binascii
    import json
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    from runtime import appearance
    from tools import make_font
    tiers = make_font.board_fonts(str(ROOT / "firmware" / board_dir))
    tiers = (tiers,) if isinstance(tiers, str) else tiers
    with open(ROOT / "native" / "moy_ui" / "fonts" / "set.json") as f:
        meta = json.load(f)["tiers"]
    want = sorted({n for t in tiers for n in meta[t]})
    got = board.pyval("list(__import__('fontset').names())", strict=True)
    assert list(got) == want
    for n in want:
        host = appearance.font_file(n + ".fnt")
        crc = board.pyval("__import__('binascii').crc32(__import__('appearance').font_file(%r))"
                          % (n + ".fnt"), strict=True)
        assert crc == binascii.crc32(host), n
    lic = board.pyval("len(__import__('appearance').font_file(%r))" % (want[0] + ".txt"),
                      strict=True)
    assert lic == len(appearance.font_file(want[0] + ".txt"))
    probe = FONT_PROBE
    got = board.pyval(
        "[(lambda r: (r[0], __import__('moy_ui').font_info(r[1]), __import__('moy_ui')"
        ".text_width(%r, 1, r[1]), __import__('moy_ui').font_free(r[1])))"
        "(__import__('moy_ui').font_load(__import__('appearance').font_file(n + '.fnt')))"
        " for n in %r]" % (probe, want[:3]), strict=True, timeout=60)
    for n, (rc, info, w, _freed) in zip(want, got):
        rc2, fid = moy_ui.font_load(appearance.font_file(n + ".fnt"))
        try:
            assert (rc, tuple(info), w) == (rc2, moy_ui.font_info(fid),
                                            moy_ui.text_width(probe, 1, fid)), n
        finally:
            moy_ui.font_free(fid)


def py_probe_reaches_the_console(board):
    line = board.cmd("py ws.frame_state.frames_drawn", wait_for="PY ")
    assert line is not None and line.startswith("PY "), line
    assert int(line.split("PY ", 1)[1]) > 0
    # The loop objects are in the py scope (comp/boot/pump).
    line = board.cmd("py boot.done", wait_for="PY ")
    assert line == "PY True", line


def the_log_word_reads_the_ring(board):
    """The OS log (native/moy_kernel/moy_log.h) over the dev channel: a record
    the console writes is a `LOG` line of the kernel's `log` word, under the
    shell at its level, and the word ends with `LOG end`."""
    line = board.cmd('py __import__("moy_log").write(5, 1, "on-glass probe")',
                     wait_for="PY ")
    assert line is not None and line.startswith("PY "), line
    n0 = len(board.lines)
    end = board.cmd("log notice shell", wait_for="LOG end")
    assert end is not None and end.startswith("LOG end n="), end
    got = [l for l in board.lines[n0:] if l.startswith("LOG ") and "on-glass probe" in l]
    assert got and " notice shell/1 on-glass probe" in got[-1], board.lines[n0:]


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


def the_shell_answers_over_serial(board):
    """The C shell's serial face (native/moy_sh/moy_sh_board.h): the dev
    channel's `sh` word runs a line in the kernel's session and answers it
    `SH <line>` a line, then `SH end <status>`; the session keeps its state
    from one line to the next, and the console's processes, its role
    commands and the python REPL cross the ROLE door
    (runtime/shell/sh_door.py, runtime/shell/sh_roles.py)."""
    assert _sh(board, "echo on-glass $((6 * 7))") == (0, ["on-glass 42"])
    assert _sh(board, "X=kept; cd /proc")[0] == 0
    assert _sh(board, "echo $X; pwd") == (0, ["kept", "/proc"])
    st, ps = _sh(board, "ps")
    assert st == 0 and ps[0].split() == ["PID", "PPID", "KIND", "STATE", "NAME"], ps
    rows = {r.split()[0]: r.split() for r in ps[1:]}
    assert rows["0"][2:] == ["kernel", "running", "kernel"], ps
    assert rows["1"][2:4] == ["shell", "running"], ps
    st, status = _sh(board, "cat /proc/1/status")
    assert st == 0 and status[:2] == ["Name:\tshell", "Pid:\t1"], status
    assert _sh(board, "python -c 'print(6 * 7)'") == (0, ["42"])
    assert _sh(board, "printf 'x = 6\\nx * 7\\n' | python") == (0, ["42"])
    st, out = _sh(board, "perm list")
    assert st == 0 and all(len(r.split()) == 3 for r in out), out
    st, out = _sh(board, "service status")
    assert st == 0 and any(r.split()[2:] == ["moybyte.achievements"] for r in out), out
    st, out = _sh(board, "notify send -u low on-glass")
    assert st == 0 and out[0].isdigit(), out
    assert _sh(board, "notify clear %s" % out[0]) == (0, [])
    assert _sh(board, "ls /bin")[0] == 0
    st, out = _sh(board, "free")
    assert st == 0 and [r.split()[0] for r in out[1:]] == ["internal", "psram", "python"], out
    assert _sh(board, "cd /")[0] == 0


def pkg_installs_a_cart_from_the_carts_repo(board, ident="teapot"):
    """docs/os_2026-11.md P3.2's check: `pkg install` over the serial face
    fetches moybyte-org/carts' index (its source the default, no
    system/sources), installs `ident` through the one installer, and the
    shelf has it; `pkg remove` takes it off again. A board with no network
    skips."""
    st, out = _sh(board, "pkg sources")
    assert st == 0 and out, out
    _sh(board, "pkg remove %s" % ident, timeout=60)
    st, out = _sh(board, "pkg update", timeout=120)
    if st != 0 and any("WiFi" in l or "reach" in l or "memory" in l for l in out):
        pytest.skip("no network: %r" % out)
    assert st == 0 and "carts" in out[-1], out
    st, out = _sh(board, "pkg list", timeout=60)
    assert st == 0 and any(l.split()[0] == ident for l in out), out
    st, out = _sh(board, "pkg install -y %s" % ident, timeout=600)
    assert st == 0 and ("%s " % ident) in out[-1] and "installed" in out[-1], out
    print("pkg install:", out[-1])
    folders = board.pyval("[str(c.get('path', '')).rsplit('/', 1)[-1] for c in ws.carts.all]",
                          strict=True)
    assert ident + ".moy" in folders, folders
    st, out = _sh(board, "pkg list", timeout=60)
    assert any(l.split()[:3][::2] == [ident, "installed"] for l in out), out
    assert _sh(board, "pkg remove %s" % ident, timeout=60) == (0, [ident + " removed"])
    if not rest_holders(board):
        assert station_up(board) is not True, "the station outlived pkg's holds"


def the_clock_syncs_when_the_network_comes_up(board, tz="JST-9", east=9 * 3600):
    """docs/os_2026-11/hardware.md section 1's network time: `pkg update`
    raises the WiFi for its fetch, NTP answers while it is up (or answered
    earlier this power-on), and the bar shows local time in a non-UTC zone;
    the radio goes down after. The zone the board had is put back. A board
    with no network skips."""
    import calendar
    was = board.pyval("ws.system.get('tz')", strict=True)
    try:
        board.pyval("ws.toggles.set_time_zone(%r) or 1" % tz, strict=True)
        st, out = _sh(board, "pkg update", timeout=120)
        if st != 0 and any("WiFi" in l or "reach" in l or "memory" in l for l in out):
            pytest.skip("no network: %r" % out)
        assert st == 0, out
        assert board.pyval("__import__('moy_net').clock_state()", strict=True) == 1
        assert board.pyval("__import__('moybyte').clock_synced()", strict=True) is True
        lt, bar, after = board.pyval(
            "(tuple(__import__('wallclock').localtime()[:6]), ws.bar_layer.clock_text(),"
            " tuple(__import__('wallclock').localtime()[:6]))", strict=True)
        board_t = calendar.timegm(tuple(lt) + (0, 0, 0)) - east
        assert abs(board_t - time.time()) < 120, (lt, time.gmtime())
        # the bar may still show the minute that just ended
        assert bar in {"%02d:%02d" % tuple(t[3:5]) for t in (lt, after)} | \
            {"%02d:%02d" % divmod((lt[3] * 60 + lt[4] - 1) % 1440, 60)}, (bar, lt, after)
        assert board.pyval("sorted(ws.leases.holders())", strict=True) == \
            rest_holders(board), "the radio stayed held"
    finally:
        board.pyval("ws.toggles.set_time_zone(%r) or 1" % (was,), strict=True)
        if was is None:
            board.pyval("ws.system.delete('tz') or 1", strict=True)


def an_alarm_wakes_the_screen_and_at_logs(board):
    """docs/os_2026-11/between_apps.md section 3 on glass: `at` runs its line
    as a process (`at`) whose output is in the OS log, and an alarm that
    wakes (`moybyte.at`'s, made here as the registry's) lights the screen from the idle ladder's sleep, the BLANK
    rung `power off` takes, with nothing said on the line meanwhile (any
    serial word is input and would wake it): the log then says the alarm
    woke it, after the job ran. Both alarms are on the wall clock as it
    reads, synced or not."""
    st, out = _sh(board, "at now + 4 seconds echo on-glass-at")
    assert st == 0 and out and out[0].startswith("job "), out
    line = board.cmd('py __import__("moybyte").WAKES.alarm(__import__("wallclock").now() + 6, '
                     'lambda: None) and 1', wait_for="PY ")
    assert line is not None and line.startswith("PY "), line
    seq = board.pyval('__import__("moy_log").next()', strict=True)
    board.cmd("power off", wait_for="REMOTE power")
    board.drain(9.0)                       # say nothing: the alarms are the stimulus
    try:
        n0 = len(board.lines)
        end = board.cmd("log info +%d" % seq, wait_for="LOG end")
        assert end is not None, board.lines[n0:]
        got = [l for l in board.lines[n0:] if l.startswith("LOG ")]
        ran = [i for i, l in enumerate(got) if " at/" in l and "on-glass-at" in l]
        woke = [i for i, l in enumerate(got) if "an alarm woke the screen" in l]
        assert len(ran) == 2 and any(" at/" in l and "exit 0" in l for l in got), got
        assert woke and woke[0] > ran[-1], got
        assert board.state()["psave"][0] is False
    finally:
        board.cmd("power on", wait_for="REMOTE power")


def the_shell_answers_with_the_vm_down(board, title="Doom"):
    """docs/os_2026-11.md P3.1's check: with the VM stopped for a compiled
    run, `ps`, `log` and `kill` answer over the serial face from the kernel
    -- the console stopped, the run in front its own row -- the console's
    commands say "needs the console", and `kill` of the run ends it and the
    VM comes back."""
    titles = board.pyval("[c['title'] for c in ws.carts.all]", strict=True)
    if title not in titles:
        pytest.skip("%s is not in this board's store" % title)
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    try:
        at = len(board.lines)
        board.ser.write(("run %s\r\n" % title.lower()).encode())
        board.ser.flush()
        line, at = _line_since(board, at, "STOP 1/1 down", 60)
        assert line is not None, "the VM never stopped"
        assert _said_since(board, at, "STOP running", 60), "the run never started"
        st, ps = _sh(board, "ps")
        rows = [r.split() for r in ps[1:]]
        assert st == 0 and ["1", "0", "shell", "stopped", "console"] in rows, ps
        run = [r for r in rows if r[2] == "app" and r[3] == "running"]
        assert len(run) == 1, ps
        pid = run[0][0]
        st, log = _sh(board, "log %s" % run[0][4])
        assert st == 0, log
        st, out = _sh(board, "perm list")
        assert st == 1 and out == ["perm: needs the console"], out
        at = len(board.lines)
        assert _sh(board, "kill %s" % pid, retry=False)[0] == 0
        assert _said_since(board, at, "STOP 1/1 ended", 30), "kill did not end the run"
        _desk_back(board)
        st, ps = _sh(board, "ps")
        assert ["1", "0", "shell", "running", "shell"] in [r.split()[:5] for r in ps[1:]], ps
    finally:
        board.cmd("vmstop need", wait_for="REMOTE vmstop")


def the_event_rings_keep_their_records(board):
    """The input table's event rings (native/moy_input/moy_event.h) in the
    real C on glass: the touch source's ring is POLL and in PSRAM (no internal
    cost), a reader that keeps up with a writer passing the ring's depth many
    times over loses nothing, a burst past the depth drops the oldest and the
    reader reads the gap as one LOST record, and reading allocates nothing.
    The records are posted on the `local` source, whose latch they leave
    alone."""
    board.pyexec("import array, gc, moy_input as I\n"
                 "t = ws.input\n"
                 "s = t.source('local')\n"
                 "dbase = s.ring()[2]\n"
                 "ws._er = t.reader(1 << I.EV_EDGE)\n"
                 "ws._eb = array.array('i', [0] * (I.EV_FIELDS * 64))\n"
                 "kept = 0\n"
                 "for f in range(40):\n"
                 "    for i in range(24):\n"
                 "        s.post(I.EV_EDGE, i, 0, f)\n"
                 "    kept += t.events(ws._eb, ws._er)\n"
                 "d0 = s.ring()[2] - dbase\n"
                 "for i in range(100):\n"
                 "    s.post(I.EV_EDGE, i, 0, 1)\n"
                 "n = t.events(ws._eb, ws._er)\n"
                 "first = (ws._eb[I.EV_KIND], ws._eb[I.EV_B], ws._eb[I.EV_FIELDS + I.EV_A])\n"
                 "gc.collect()\n"
                 "m0 = gc.mem_alloc()\n"
                 "for i in range(100):\n"
                 "    t.events(ws._eb, ws._er)\n"
                 "m1 = gc.mem_alloc()\n"
                 "t.reader_free(ws._er)\n"
                 "ws._eq = (kept, d0, n, first, m1 - m0, s.ring()[2] - dbase - d0, s.ring(), "
                 "t.source('touch').ring()[3:5], I.EV_LOST)",
                 strict=True)
    kept, d0, n, first, alloc, drops, ring, touch, lost = board.pyval("ws._eq", strict=True)
    depth, _count, _drops, prov, internal, _src = ring
    assert kept == 40 * 24 and d0 == 0, (kept, d0)
    assert n == depth + 1 and first == (lost, 100 - depth, 100 - depth), (n, first, depth)
    assert drops == 100 - depth, (drops, ring)
    assert (prov, internal) == (2, False), ring
    assert touch == (2, False), touch
    assert alloc == 0, alloc


def the_scheduler_stops_a_runaway_service(board):
    """The cooperative scheduler (runtime/system/scheduler.py) over the real
    guard (native/moy_kernel/modmoy_guard.c) on glass: a service whose
    callback never returns is aborted by the guard's timer each time it runs,
    each abort a strike, and the third suspends it while the desk keeps
    drawing; its stop that never returns is killed. The limits are shortened
    for the test and put back."""
    import time
    board.pyexec("import scheduler as S, sched_proc as P, sched_python as Y, moy_guard\n"
                 "ws._sq = (Y.MOY_BG_ABORT_US, P.MOY_SERVICE_STOP_MS)\n"
                 "Y.MOY_BG_ABORT_US = 50000\n"
                 "P.MOY_SERVICE_STOP_MS = 100\n"
                 "SRC = 'import moybyte\\n"
                 "def spin():\\n    while True:\\n        pass\\n"
                 "def moy_start():\\n    moybyte.every(200, spin)\\n"
                 "def moy_stop():\\n    spin()\\n'\n"
                 "ws._sa = moy_guard.stats()[1]\n"
                 "ws._sp = S.SCHED.start({'id': 't.runaway', 'title': 'runaway', "
                 "'src': SRC, 'permissions': []})\n"
                 "ws._sf = ws.frame_state.frames_drawn",
                 strict=True)
    try:
        time.sleep(2.5)
        board.pyexec("import scheduler as S, moy_guard\n"
                     "p = S.SCHED.procs[ws._sp]\n"
                     "ws._sq2 = (p.strikes, p.state, moy_guard.can_abort())\n"
                     "S.SCHED.stop(ws._sp)\n"
                     "ws._sq2 = ws._sq2 + (moy_guard.stats()[1] - ws._sa, p.code, "
                     "S.SCHED.wakes.count(ws._sp))",
                     strict=True)
        strikes, state, can, aborts, code, left = board.pyval("ws._sq2", strict=True)
        assert can is True
        assert (strikes, state) == (3, "suspended"), (strikes, state, aborts)
        assert aborts == 4, aborts             # three in its wakes, one in its stop
        assert (code, left) == (137, 0), (code, left)
        line = board.cmd("state", wait_for="STATE ")
        assert line is not None, "the desk did not answer after the aborts"
    finally:
        board.pyexec("import scheduler as S, sched_proc as P, sched_python as Y\n"
                     "Y.MOY_BG_ABORT_US, P.MOY_SERVICE_STOP_MS = ws._sq\n"
                     "S.SCHED.reset()",
                     strict=True)


def a_lua_service_runs_on_a_task_of_its_own(board):
    """A Lua service on glass (native/moycore/moycore_svc.h, WHERE IT RUNS):
    on its own task on every console board (the S3s' stack in PSRAM), its
    timer firing there while the desk draws, and its stop reaped into exit
    0."""
    import time
    board.pyexec("import scheduler as S, moycore\n"
                 "SRC = 'n = 0\\nfunction moy_start() moybyte.every(20, "
                 "function() n = n + 1 end) end\\n'\n"
                 "ws._lt = moycore.svc_tasks()\n"
                 "ws._lp = S.SCHED.start({'id': 't.lua_svc', 'title': 'lua svc', "
                 "'runtime': 'lua', 'src': SRC, 'permissions': []})",
                 strict=True)
    try:
        time.sleep(1.0)
        tasks, pid = board.pyval("(ws._lt, ws._lp)", strict=True)
        assert tasks is True and pid is not None, (tasks, pid)
        state, cpu = board.pyval(           # its figures read as the accounting reads them
            "(lambda S: S.SCHED.figures() or (lambda p: (p.state, p.cost_us))"
            "(S.SCHED.procs[ws._lp]))(__import__('scheduler'))",
            strict=True)
        assert state == "background", state
        assert cpu > 0, cpu                    # its timer ran on its task
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._lp)", strict=True)
        deadline = time.time() + 5
        while time.time() < deadline:
            state, code = board.pyval(
                "(lambda p: (p.state, p.code))(__import__('scheduler').SCHED.procs[ws._lp])",
                strict=True)
            if state == "exited":
                break
            time.sleep(0.2)
        assert (state, code) == ("exited", 0), (state, code)
        assert board.cmd("state", wait_for="STATE ") is not None
    finally:
        board.pyexec("import scheduler as S\n"
                     "p = S.SCHED.procs.get(ws._lp)\n"
                     "if p is not None and p.state != 'exited':\n"
                     "    S.SCHED.stop(ws._lp)",
                     strict=True)


def a_lua_service_s_timers_run_through_a_vm_stop(board, seconds=3.0):
    """One timer scheduler on glass (native/moy_kernel/moy_evq.h, TIMERS): a
    Lua service's `every` is the kernel's timer, run by the service's own
    task, so through a VM stop and start (`kstop 1 stop`, as
    `vm_stops_leave_psram_flat` makes them) it goes on firing with no VM to
    serve it. Each tick logs its count under the service's pid (the OS log is
    the kernel's): one state counts on, never restarted, and no gap in the
    ticks is near the stop's length."""
    import time
    board.pyexec("import scheduler as S, moy_log\n"
                 "SRC = 'n = 0\\nmoybyte.every(100, function() n = n + 1; "
                 "moybyte.log(moybyte.INFO, \"kept \" .. n); "
                 "if n >= 300 then moybyte.exit(0) end end)\\n'\n"
                 "ws._kq = moy_log.next()\n"
                 "ws._kp = S.SCHED.start({'id': 't.keep', 'title': 'keep', "
                 "'runtime': 'lua', 'src': SRC, 'permissions': []})\n"
                 "ws._kh = S.SCHED.procs[ws._kp].native",
                 strict=True)
    seq, pid, h = board.pyval("(ws._kq, ws._kp, ws._kh)", strict=True)
    assert pid is not None and h, (pid, h)
    time.sleep(1.0)
    at = len(board.lines)
    board.cmd("kstop 1 stop", wait_for="REMOTE kstop")
    line, at = _line_since(board, at, "KSTOP ", 60)
    while line is not None and " down " not in line:
        line, at = _line_since(board, at, "KSTOP ", 60)
    assert line is not None, "the VM never stopped"
    time.sleep(seconds)
    _desk_back(board)
    ticks = board.pyval(
        "[(r[1], r[4]) for r in __import__('moy_log').read(%d, 1000) "
        "if r[3] == %d and r[4].startswith('kept ')]" % (seq, pid), strict=True)
    board.pyexec("import scheduler as S\n"
                 "S.SCHED.adopt(%d, 't.keep', native=%d)\n"
                 "S.SCHED.stop(%d)" % (pid, h, pid), strict=True)
    ns = [int(t.split()[1]) for _, t in ticks]
    assert len(ns) > 10 * (seconds + 1), ns
    assert ns == list(range(ns[0], ns[0] + len(ns))), ns      # one state, counting on
    gap = max(b[0] - a[0] for a, b in zip(ticks, ticks[1:])) / 1e6
    print("\nKEPT TIMERS %d ticks through the stop, the longest gap %.2fs" % (len(ns), gap))
    assert gap < 1.0, "the timer stopped for %.1fs" % gap


def a_lua_app_s_every_runs_beside_a_python_app_s(board, title="Brick Siege Lua",
                                                 seconds=2.0):
    """One timer scheduler on glass (native/moy_kernel/moy_evq.h, TIMERS): a
    Lua run's `moybyte.every` (native/moycore/moycore_moybyte.h, served as
    each of the run's frames starts, wherever the frame runs) and a Python
    process's `every` are both rows of the kernel's table, and both go off
    while the run plays. Brick Siege Lua is a test fixture, pushed for the
    check (`push_fixture`)."""
    push_fixture(board, title)
    with radio_room(title):
        _lua_every_beside_python(board, title, seconds)


def _lua_every_beside_python(board, title, seconds):
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.0)
        board.pyexec("import scheduler as S, moy_evq\n"
                     "SRC = 'import moybyte\\nn = [0]\\ndef tick():\\n    n[0] += 1\\n"
                     "moybyte.every(30, tick)\\n'\n"
                     "ws._ep = S.SCHED.start({'id': 't.py_every', 'title': 'py every', "
                     "'src': SRC, 'permissions': []})\n"
                     "ws._en = S.SCHED.procs[ws._ep].ns\n"
                     "ws._ee = ws.run.player.lua.exec('N = 0\\nmoybyte.every(30, "
                     "function() N = N + 1 end)', 'probe')\n"
                     "ws._et = (moy_evq.timers(ws.run.player.pid), moy_evq.timers(ws._ep))",
                     strict=True)
        err, timers = board.pyval("(ws._ee, ws._et)", strict=True)
        assert err is None and timers == (1, 1), (err, timers)
        board.drain(seconds)
        n_lua, n_py = board.pyval("(ws.run.player.lua.get_global('N'), ws._en['n'][0])",
                                  strict=True)
    finally:
        board.pyexec("import scheduler as S\n"
                     "p = S.SCHED.procs.get(getattr(ws, '_ep', 0))\n"
                     "if p is not None and p.state != 'exited':\n"
                     "    S.SCHED.stop(ws._ep)")
        board.leave_cart()
        board.drain(1.0)
    print("\nONE SCHEDULER %s: Lua every %d, Python every %d in %.0fs"
          % (title, n_lua, n_py, seconds))
    assert n_lua >= 10 * seconds and n_py >= 10 * seconds, (n_lua, n_py)


def an_asyncio_service_runs_beside_the_desk(board):
    """The shell's asyncio loop (runtime/system/aio.py) on glass: a service
    whose main is `asyncio.run(main())` steps on the scheduler, each step its
    callback, while the desk keeps answering; its stop cancels the task,
    which cleans up."""
    import time
    board.pyexec("import scheduler as S, aio\n"
                 "SRC = 'import asyncio\\nn = [0]\\nclean = []\\n"
                 "async def main():\\n    try:\\n        while True:\\n"
                 "            n[0] += 1\\n            await asyncio.sleep_ms(50)\\n"
                 "    finally:\\n        clean.append(1)\\nasyncio.run(main())\\n'\n"
                 "ws._ap = S.SCHED.start({'id': 't.aio', 'title': 'aio', "
                 "'src': SRC, 'permissions': []})\n"
                 "ws._an = S.SCHED.procs[ws._ap].ns",
                 strict=True)
    try:
        time.sleep(1.0)
        line = board.cmd("state", wait_for="STATE ")
        time.sleep(1.0)
        board.pyexec("import scheduler as S, aio\n"
                     "p = S.SCHED.procs[ws._ap]\n"
                     "ws._aq = (p.state, ws._an['n'][0], p.calls, aio.count(ws._ap))\n"
                     "S.SCHED.stop(ws._ap)",
                     strict=True)
        time.sleep(0.5)
        board.pyexec("import aio\n"
                     "ws._aq2 = (ws._an['clean'], aio.count(ws._ap), aio.LOOP.w is None)",
                     strict=True)
        state, n, calls, tasks = board.pyval("ws._aq", strict=True)
        clean, left, wake = board.pyval("ws._aq2", strict=True)
        assert (state, tasks) == ("background", 1), (state, tasks)
        assert n >= 20 and calls > n, (n, calls)         # about 40 in 2 s
        assert line is not None, "the desk did not answer beside the service"
        assert (clean, left, wake) == ([1], 0, True), (clean, left, wake)
    finally:
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._ap)", strict=True)


def an_on_crash_service_restarts_after_a_forced_crash(board):
    """Init restart policies (runtime/system/scheduler.py) on glass: an
    `on-crash` service whose wake raises is started again after its back-off
    as a new process. The policy is held in a store of the test's, so the
    board's settings are not written."""
    import time
    board.pyexec("import scheduler as S\n"
                 "class _St:\n"
                 "    def __init__(self): self.rows = {}\n"
                 "    def get(self, k, d=None): return self.rows.get(k, d)\n"
                 "    def set(self, k, v): self.rows[k] = v\n"
                 "ws._rs = S.SCHED.store\n"
                 "S.SCHED.store = _St()\n"
                 "S.SCHED.set_policy('t.oncrash', S.ON_CRASH)\n"
                 "SRC = 'import moybyte, scheduler\\ndef tick():\\n"
                 "    if getattr(scheduler, \"CRASH_NOW\", 0):\\n"
                 "        scheduler.CRASH_NOW = 0\\n"
                 "        raise ValueError(\"forced\")\\n"
                 "moybyte.every(50, tick)\\n'\n"
                 "ws._rp = S.SCHED.start({'id': 't.oncrash', 'title': 'oncrash', "
                 "'src': SRC, 'permissions': []})\n"
                 "S.CRASH_NOW = 1",
                 strict=True)
    try:
        time.sleep(0.5)
        board.pyexec("import scheduler as S\n"
                     "ws._r1 = (S.SCHED.procs[ws._rp].code, 't.oncrash' in S.SCHED.pending)",
                     strict=True)
        time.sleep(1.5)                                 # the first back-off, 1 s
        board.pyexec("import scheduler as S\n"
                     "p = S.SCHED.find('t.oncrash')\n"
                     "ws._r2 = (p.pid != ws._rp, p.state) if p else None",
                     strict=True)
        first = board.pyval("ws._r1", strict=True)
        again = board.pyval("ws._r2", strict=True)
        assert first == (1, True), first
        assert again == (True, "background"), again
        line = board.cmd("state", wait_for="STATE ")
        assert line is not None, "the desk did not answer after the restart"
    finally:
        board.pyexec("import scheduler as S\n"
                     "S.SCHED.forgive('t.oncrash')\n"
                     "p = S.SCHED.find('t.oncrash')\n"
                     "if p:\n    S.SCHED.stop(p.pid)\n"
                     "S.SCHED.store = ws._rs", strict=True)


def lease_pin(board_dir):
    """A pin of the board's `lease` row (board.toml [hardware]): free, so a
    test may drive it. Never GPIO54, which MicroPython's port treats as input
    only (a leased `Pin` there refuses OUT, `pin can only be input`)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import board_config
    rows = board_config.hardware(str(ROOT / "firmware" / board_dir))[2]
    return max(p for r in rows if r["class"] == "lease" for p in r["pins"] if p < 54)


LOST_TAP = """\
import array, gc, time, moy_input as I
t = I.kernel()
def burst(depth, n, period):
    e = I.edge(PIN, depth, True)
    r = t.reader(1 << I.EV_EDGE)
    b = array.array('i', [0] * (I.EV_FIELDS * (n + 8)))
    junk = [bytearray(48) for _ in range(3000)]
    e.drive(n, period)
    c0 = time.ticks_us()
    junk = None
    gc.collect()
    gc_us = time.ticks_diff(time.ticks_us(), c0)
    a0 = gc.mem_alloc()
    while e.driving():
        pass
    a1 = gc.mem_alloc()
    k = t.events(b, r)
    recs = [tuple(b[i * I.EV_FIELDS:(i + 1) * I.EV_FIELDS]) for i in range(k)]
    ring = e.ring()
    name = t.src_name(ring[5])
    e.close()
    t.reader_free(r)
    edges = [x for x in recs if x[I.EV_KIND] == I.EV_EDGE]
    lost = sum(x[I.EV_B] for x in recs if x[I.EV_KIND] == I.EV_LOST)
    gaps = [time.ticks_diff(y[I.EV_T], x[I.EV_T]) for x, y in zip(edges, edges[1:])]
    lv = [x[I.EV_B] for x in edges]
    return (len(edges), lost, ring[2], ring[3], ring[4], name, t.src_name(ring[5]), gc_us,
            min(gaps) if gaps else 0, max(gaps) if gaps else 0,
            all(lv[i] != lv[i + 1] for i in range(len(lv) - 1)),
            all(x[I.EV_A] == PIN for x in edges), a1 - a0)
"""


def a_gpio_lease_loses_no_tap(board, board_dir):
    """The lost-tap test (docs/os_2026-11.md phase 2 step 2) on the stand-in
    GPIO source a lease will adopt (native/moy_input/moy_edge.h), in the real
    C: a free pin of the board's lease row looped back on itself, its level
    changed 400 times at 2 kHz by an esp_timer while the console's frame
    collects its heap. A ring that covers the burst reads every edge, levels
    alternating, each stamped ISR when the pin moved -- stamps a period
    apart, through the collection -- with nothing lost; a ring of 32 drops
    the oldest and reads the gap as LOST, the source counting each drop once.
    Waiting out the drive allocates nothing, and a closed source is gone."""
    pin = lease_pin(board_dir)
    board.pyexec(LOST_TAP.replace("PIN", str(pin))
                 + "ws._lt = (burst(512, 400, 500), burst(32, 400, 500))",
                 timeout=60.0, strict=True)
    whole, shallow = board.pyval("ws._lt", strict=True)
    n, lost, drops, prov, internal, name, after, gc_us, lo, hi, alt, pins, alloc = whole
    assert (n, lost, drops) == (400, 0, 0), whole
    assert (prov, internal, name, after) == (0, True, "gpio%d" % pin, None), whole
    assert alt and pins, whole
    # Stamped when the pin moved, through the collection: no gap past 1500 us.
    # The drive is an esp_timer task, so a late tick is followed by a
    # catch-up tick; the shortest gap measures that task, not the ISR.
    assert 0 < lo and hi <= 1500, whole
    assert alloc == 0, whole
    n, lost, drops = shallow[:3]
    assert (n, lost, drops) == (32, 368, 368), shallow


def lease_driver_pins(board_dir):
    """(sck, mosi, miso, dc, res, cs) for the leased-driver check: the board's
    `spi2` row's three pins, and three more of its `gpio` lease row for the
    display's lines -- 45, 46 and 2 where the row has them (the Waveshare's
    and the Guition's), the row's first three left over otherwise."""
    sys.path.insert(0, str(ROOT / "tools"))
    import board_config
    rows = board_config.hardware(str(ROOT / "firmware" / board_dir))[2]
    spi = next(r for r in rows if r["name"] == "spi2" and r["class"] == "lease")["pins"]
    sck, mosi, miso = spi                  # the row's order: sck, mosi, miso
    free = sorted(p for r in rows if r["name"] == "gpio" and r["class"] == "lease"
                  for p in r["pins"] if p not in (sck, mosi, miso))
    dc, res, cs = (45, 46, 2) if {45, 46, 2} <= set(free) else free[:3]
    return sck, mosi, miso, dc, res, cs


SSD1306 = ("lib", "micropython-lib", "micropython", "drivers", "display", "ssd1306", "ssd1306.py")

LEASED_DRIVER = """\
import moy_lease as N, moy_log, moybyte, leases
mod = {'__name__': 'ssd1306'}
exec(DRIVER, mod)
pid = moy_log.spawn('t.oled')
was = moy_log.current()
grants = leases.LEASES.grants
leases.LEASES.grants = None         # a process the console runs no row for
moy_log.current(pid)
try:
    spi = moybyte.lease('spi2', baudrate=1000000)
    dc, res, cs = moybyte.lease('gpioDC'), moybyte.lease('gpioRES'), moybyte.lease('gpioCS')
    oled = mod['SSD1306_SPI'](128, 64, spi, dc, res, cs)
    oled.fill(0)
    oled.text('moybyte', 0, 0, 1)
    oled.show()
    rows = leases.LEASES.rows()
    held = ([N.pin_state(p) & N.PIN_PERIPH for p in (SCK, MOSI)], cs.value(), N.held(N.VM),
            [r[3] for r in rows if r[0] in ('spi2', 'gpioDC')])
finally:
    moy_log.current(was)
    leases.LEASES.grants = grants
moybyte.end(pid)
safe = [N.pin_state(p) for p in (SCK, MOSI, MISO, DC, RES, CS)]
try:
    oled.show()
    kept = 'showed'
except OSError as e:
    kept = e.errno
ws._ld = (held, safe, kept, len([h for h in N.leases() if N.get(h)[0] == pid]))
"""

LEASE_CRASH = """\
import moy_lease as N, scheduler as S, app_perms
SRC = ('import moybyte, leases\\n'
       'p = moybyte.lease(\\'gpioPIN\\', mode=leases.Pin.OUT, value=1)\\n'
       'def boom():\\n    p.on()\\n    raise ValueError(\\'crash\\')\\n'
       'moybyte.every(50, boom)\\n')
ws._lp = S.SCHED.start({'id': 't.lease', 'title': 'lease', 'type': 'service', 'src': SRC,
                        'runtime': 'python', 'permissions': ['lease:gpio'], 'required': []},
                       None, app_perms.services(ws))
ws._lc = (N.pin_state(PIN), N.sim_get(PIN),
          len([h for h in N.leases() if N.get(h)[0] == ws._lp]))
"""


def a_lease_runs_a_driver_and_a_crash_leaves_it_safe(board, board_dir):
    """Leases on glass (docs/os_2026-11/hardware.md section 1, the lease table
    in the real C): micropython-lib's SSD1306 driver, unchanged, on a leased
    SPI2 and three leased pins (no panel attached: SPI has no ack), its
    process ending with its SPI's pins driven by the peripheral and its pins
    then read back safe from the GPIO matrix, and the driver kept past its
    process raising EBADF; then a service holding a pin it drove high crashes
    in its wake, and the sweep leaves that pin an input with no pull. Each
    count is of the process's own leases: the console's may hold others (the
    radio's row while the SSH server serves)."""
    import time
    mp = ROOT / "firmware" / board_dir / ".build" / "micropython"
    src = (mp.joinpath(*SSD1306)).read_text()
    pins = lease_driver_pins(board_dir)
    code = LEASED_DRIVER
    for name, pin in zip(("SCK", "MOSI", "MISO", "DC", "RES", "CS"), pins):
        code = code.replace(name, str(pin))
    board.pyexec("DRIVER = %r\n" % src + code, timeout=60.0, strict=True)
    held, safe, kept, left = board.pyval("ws._ld", strict=True)
    periph, cs, n_held, holders = held
    assert periph == [16, 16] and cs == 1 and n_held == 4, held
    assert holders == ["t.oled", "t.oled"], holders
    assert safe == [1] * 6, safe                    # PIN_SAFE: an input, nothing else
    assert kept == 9 and left == 0, (kept, left)
    pin = lease_pin(board_dir)
    try:
        board.pyexec(LEASE_CRASH.replace("PIN", str(pin)), strict=True)
        state, level, n = board.pyval("ws._lc", strict=True)
        assert state & 2 and level == 1 and n == 1, (state, level, n)
        time.sleep(1.0)
        board.pyexec("import moy_lease as N, scheduler as S\n"
                     "ws._lc = (S.SCHED.procs[ws._lp].code, N.pin_state(%d),\n"
                     "          len([h for h in N.leases() if N.get(h)[0] == ws._lp]))" % pin,
                     strict=True)
        code, state, n = board.pyval("ws._lc", strict=True)
        assert (code, state, n) == (1, 1, 0), (code, state, n)
    finally:
        board.pyexec("import scheduler as S\nS.SCHED.reset()", strict=True)


def a_quiet_console_collects_its_garbage(board):
    """The quiet collect (native/moy_kernel/moy_loop_board.c): a heap left
    more than 3/4 allocated is collected in a frame that drew nothing, a
    second after the last line and the last drawn frame, with nothing of the
    console's asking for it. The fill is measured against the heap it ends
    in: a fragmented heap grows an area under it, and a fill sized from the
    heap before then leaves it half allocated, which is no premise at all.
    The fill is 512-byte objects (a 496-byte buffer and its header), sizes
    the allocator's run hints serve: a bigger one walks the table from the
    first long free run, every allocation over the ones before it, and after
    the suite's 19 MB heap 1000-byte pieces held the frame past the task
    watchdog."""
    import time
    board.pyexec("import gc\n"
                 "gc.collect()\n"
                 "ws._qg = []\n"
                 "for _ in range(8):\n"
                 "    n = (gc.areas()[1] * 7 // 8 - gc.mem_alloc()) // 512\n"
                 "    if n <= 0:\n"
                 "        break\n"
                 "    ws._qg.extend(bytearray(496) for _ in range(n))\n"
                 "ws._qr = (gc.areas()[1], gc.mem_alloc())\n"
                 "ws._qg = None", strict=True)
    held, used = board.pyval("ws._qr", strict=True)
    assert used * 4 > held * 3, "the fill left the heap %d of %d bytes" % (used, held)
    c0 = board.pyval("__import__('gc').pauses()[0]", strict=True)
    time.sleep(3.0)
    c1 = board.pyval("__import__('gc').pauses()[0]", strict=True)
    assert c1 > c0, "no collection in a quiet pause over a heap %d of %d bytes" % (used, held)


def a_quiet_console_leaves_a_live_heap_alone(board):
    """The quiet collect's retry (native/moy_kernel/moy_loop_board.c): a
    collect that leaves the heap over its mark found it live, and the pauses
    after it take none until the heap has allocated more -- a fresh S3
    boot's one-area heap is 4/5 shelf, and without the retry every line and
    keypress was followed by a whole-heap collect that freed nothing. The
    fill is kept live, in the 512-byte objects the garbage test uses."""
    import time
    board.pyexec("import gc\n"
                 "gc.collect()\n"
                 "ws._qg = []\n"
                 "for _ in range(8):\n"
                 "    n = (gc.areas()[1] * 7 // 8 - gc.mem_alloc()) // 512\n"
                 "    if n <= 0:\n"
                 "        break\n"
                 "    ws._qg.extend(bytearray(496) for _ in range(n))\n"
                 "ws._qr = (gc.areas()[1], gc.mem_alloc())", strict=True)
    try:
        held, used = board.pyval("ws._qr", strict=True)
        assert used * 4 > held * 3, "the fill left the heap %d of %d bytes" % (used, held)
        time.sleep(3.0)
        c1 = board.pyval("__import__('gc').pauses()[0]", strict=True)
        time.sleep(3.0)
        c2 = board.pyval("__import__('gc').pauses()[0]", strict=True)
        assert c2 == c1, ("%d collections in a pause over a live heap %d of %d bytes"
                          % (c2 - c1, used, held))
    finally:
        board.pyexec("ws._qg = None\n__import__('gc').collect()", strict=True)


def a_leaked_session_leaves_the_panel_flushing(board):
    """The bus rule of the app ABI's sessions (native/moy_app/README.md): on the T-Deck the card shares the panel's SPI host, and the
    gate that drains the flush is held only around one store op, never by a
    session. A files session begun and never ended, with a store op inside it,
    must leave the panel presenting every repaint, and the next frame ends it."""
    import time
    files = "ws.app('files').ctx.files"
    assert board.pyval(files + ".begin()", strict=True) == (True, None)
    n, err = board.pyval(files + ".count('drawings')", strict=True)
    assert err is None and isinstance(n, int), (n, err)
    d0 = board.pyval("ws.frame_state.frames_drawn", strict=True)
    for _ in range(4):
        board.pyval("ws.mark_dirty()", strict=True)
        time.sleep(0.25)
    d1 = board.pyval("ws.frame_state.frames_drawn", strict=True)
    assert d1 >= d0 + 3, "the panel stopped presenting: %d -> %d" % (d0, d1)
    assert board.pyval("ws.store.open", strict=True) == 0, "a frame left the session open"


def stale_handle_is_refused_loudly(board):
    """Sprint 2's gate (#224): the spine refuses a dead handle out loud, on this
    board, and the board runs the native spine. `kstale` hands it a released, a
    forged, a wrong-kind and a zero handle; the same refusal is then asked for
    through a plain `py` call on the live app registry, whose answer is the
    StaleHandle itself."""
    line = board.cmd("kstale", wait_for="REMOTE kstale", timeout=15.0)
    assert line is not None and "REMOTE kstale ok" in line, line
    assert "impl=native" in line, "the console is not on the native spine: " + line
    for name in ("released", "forged", "kind", "zero"):
        assert "%s=stale app handle " % name in line, line
    live = board.pyval("ws.apps.handles()[0]", strict=True)
    forged = live ^ (1 << 12)                    # the generation moved on
    assert board.pyval("ws.apps.title(%d)" % forged) is None
    assert "StaleHandle" in board.last_error, board.last_error
    assert "stale app handle %d" % forged in board.last_error, board.last_error
    assert board.pyval("ws.apps.title(%d)" % live, strict=True)


@contextlib.contextmanager
def perf_diag(board):
    """PERF DIAG on for a measurement that reads PERF lines, and back the way
    it was found after.

    Every periodic line a board writes -- PERF above all -- is PERF DIAG's
    (owner call 2026-09-30): kid mode, the default, prints nothing periodic,
    so whatever reads the line arms the diag itself instead of inheriting it
    from suite order. `diag` also switches the FPS chip, so that is put back
    too; a helper that ended on a bare `diag 0` would disarm the deep meters
    for every suite that armed them (diag_toggle_roundtrips has the story)."""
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


def diag_toggle_roundtrips(board):
    """The toggle answers both ways -- and is left where it was found.

    It used to end on `diag 0`, which DISARMS the deep meters for every test
    after it in the tour. Two suites' fixtures send `diag 1` because they
    "assert PERF lines flow", and those are exactly the meters gated on
    `perf_capture`: with diag off, wmr/wmw/wms are never written at all, so a
    later test asserting them reads absence and cannot tell "nothing ran" from
    "nothing works". Restoring is what keeps a shared body from deciding the
    state of the suites that call it."""
    was = board.state()["diag"]
    board.cmd("diag 1", wait_for="REMOTE diag on")
    assert board.state()["diag"] is True
    board.cmd("diag 0", wait_for="REMOTE diag off")
    assert board.state()["diag"] is False
    if was:
        board.cmd("diag 1", wait_for="REMOTE diag on")
        assert board.state()["diag"] is True


def home_shelf_fling(board, x0, x1, y):
    """A horizontal fling over the home shelf: the gesture machinery (press
    edge, held interpolation, real release) through the same pointer the glass
    feeds -- and the console is still on home afterwards, so the suite's
    leave-it-where-you-found-it contract holds.

    The coordinates come from the caller because they are the one thing here
    that is not shared: this tier's glass is a different size per board."""
    frames0 = board.state()["frames"]
    board.swipe(x0, y, x1, y, frames=20)
    st = board.state()
    assert st["stack"][-1] == "launcher", st["stack"]
    assert st["frames"] > frames0, "the gesture drew no frames"
    # Swipe back so the shelf rests near where it started.
    board.swipe(x1, y, x0, y, frames=20)
    board.drain(0.8)                       # let the fling settle


def home_long_press_opens_card_verbs(board):
    """A long press on the home's centre card, through the real pointer
    feed, opens the card's verbs (design review R3-01): under touch alone
    it is the route to Change and Duplicate. The release launches nothing, and
    the menu is closed again after."""
    r = board.pyval("ws.launcher.tile_rect(ws.launcher.sel)")
    x, y = r[0] + r[2] // 2, r[1] + r[3] // 2
    board.swipe(x, y, x, y, frames=40)
    board.drain(0.5)
    try:
        st = board.state()
        assert st["stack"][-1] == "launcher", st["stack"]
        assert board.pyval("ws.sysmenu.open and ws.sysmenu.widget") == "card"
        rows = board.pyval("[r[4] for r in ws.sysmenu.items if r[0] == 'item']")
        assert "Change" in rows and "Duplicate" in rows, rows
    finally:
        board.pyexec("ws.sysmenu.close(); ws.popover_touch()", strict=True)


def draw_gates_are_installed(board, windowed=False):
    """(#155) rect/rectb/print/pix must be the NATIVE moy_gfx callables on the
    root system canvas -- and, on the windowed tier, on every window content
    buffer too. Measured on P4 glass 2026-07-26: the Python wrapper cost
    50.2us against 5.2us for the fill_rect kernel it ends in, so an un-gated
    canvas silently pays ~10x per chrome call.

    Every board installs the gates through the ONE `DeviceCanvas` body, which
    is exactly why every board asks: the failure they catch is a staged
    constant or a kernel signature drifting under a board nobody re-measured.
    """
    assert board.pyval("str(type(ws.sys_canvas.rect))") == "<class 'draw_gate'>"
    assert board.pyval("ws.sys_canvas._gate_ctx is not None") is True
    if windowed:
        ungated = board.pyval(
            "[k for k, w in ws.wm.windows.items() if w.buf._gate_ctx is None]")
        assert ungated == [], ungated


def draw_gates_take_the_traffic(board, windowed=False):
    """The gates must actually be drawing -- a fallback that quietly swallowed
    every call would look installed and measure fast.

    Asked on SETTINGS, not on the home screen, and that is a tier difference
    worth naming: a fullscreen board at rest re-presents its captured launcher
    frame as ONE blit (launcher_layer's retained stamp, #66), so a home repaint
    there legitimately moves no gated verb at all. The first draft asked on the
    home screen, which is a desk board's shape, and read (0, 0) on the Guition
    S3 -- a green light on the P4s for a check that could not fail on the S3s.
    Settings draws real chrome on every tier. On the windowed tier its page
    draws into its window's buffer, whose gates are its own, while a theme
    with depth draws the window's frame in C: the root alone may read no
    fill there, so the count is the root's and every window buffer's.
    Restored before the assert, so a failure does not leave the next test on
    the wrong screen."""
    bufs = "[ws.sys_canvas]" + (
        " + [w.buf for w in ws.wm.windows.values()]" if windowed else "")
    # Counted from before the open: a page's first frame draws whole, while a
    # repaint of an unchanged verbs page is a rows frame that may draw nothing.
    board.pyexec("for _c in [ws.sys_canvas]: _c.gate_counts_reset()")
    board.open("settings")
    board.drain(1.5)
    fills, texts = board.pyval(
        "[sum(c.gate_counts()[i] for c in %s) for i in (0, 1)]" % bufs)
    board.cmd("py ws.spine.exit()", wait_for="PY")
    board.drain(0.5)
    assert fills > 0 and texts > 0, (fills, texts)


def display_underruns_are_zero(board):
    """The scan-out kept up for the whole tour. A DSI/DPI panel streams its
    framebuffer out of PSRAM continuously, so an underrun is the one failure
    that says the memory system lost a race with the glass -- and the compositor
    counts them for free. `None` means the backend cannot report, which is data,
    not a pass."""
    n = board.pyval("comp.underruns()", strict=True)
    assert n == 0, n


def internal_flash_commits_under_a_cart(board, title="Star Catcher", n=10):
    """Ten commits to the kernel's internal volume under a running cart
    (docs/history/kernel_survival_2026-10.md section 6.9): a flash write turns the
    cache off on both cores, so the panel feeder pauses for it (moy_kvfs.c
    waits the frame in flight out first) -- on a banded panel the feeder's
    timeouts and errors stay where they were; on a DSI panel the scan-out
    never underruns. Returns the longest commit, ms."""
    import time
    st0 = board.state()
    pump0 = st0.get("pump")
    board.cmd("run %s" % title, wait_for="REMOTE run")
    board.drain(3.0)
    longest = 0
    try:
        for i in range(n):
            t = board.pyval(
                "(lambda t0: (open('/kv_commit.bin','wb').write(bytes(4096)), "
                "__import__('time').ticks_diff(__import__('time').ticks_ms(), t0))[1])"
                "(__import__('time').ticks_ms())", strict=True)
            longest = max(longest, t)
            board.drain(0.2)
        assert board.state()["cart"] is not None, "the cart did not survive the commits"
        pump1 = board.state().get("pump")
        if pump0 is not None:
            # (pump, idle, idle_n, feed, bands, blocked, timeouts, errs, stopfails)
            assert pump1[6] == pump0[6] and pump1[7] == pump0[7], (pump0, pump1)
        else:
            display_underruns_are_zero(board)
    finally:
        board.pyval("__import__('os').remove('/kv_commit.bin')")
        board.leave_cart()
        time.sleep(0.5)
    return longest


def cart_store_follows_the_card(board):
    """One store per boot, and it is the card's when the card mounted: a board
    that says `mounted` keeps its carts and the system documents beside them on
    the card, and one that does not (no card, or a filesystem its build cannot
    read) runs on its internal flash -- never a mix, never the read-only floor.
    The update directory is the device's own and stays internal either way.
    Which of the two this run is depends on what is in the slot, so the test
    pins the pairing, and the board's `card_store.STATUS` names the verdict."""
    status = board.pyval("__import__('card_store').STATUS")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    if status == "mounted":
        assert root == "/sd/moybyte/carts", (status, root)
    else:
        assert root == "/moy/carts", (status, root)
    assert board.pyval("ws.updater.update_dir") == "/moy/update"
    assert board.pyval("len(ws.carts.all)") > 0, "the store shows no carts"


_SD_SQUEEZE = r"""
def _sd_squeeze():
    import esp32, moy_alloc, moy_sd, os
    caps = 0x808          # MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL
    def largest():
        return max(r[2] for r in esp32.idf_heap_info(caps))
    path = '/sd/moybyte/.sd_squeeze'
    data = bytes(range(256)) * 12
    ref = bytearray(16 * 512)
    buf = bytearray(16 * 512)
    moy_sd.read(64, ref, 16)
    held = []
    out = {'read': None, 'write': None}
    try:
        for _ in range(256):
            big = largest()
            if big < 512:
                break
            try:
                held.append(moy_alloc.alloc(max(big - 128, 64), caps))
            except MemoryError:
                try:                # a block the request's header overflows
                    held.append(moy_alloc.alloc(big // 2, caps))
                except MemoryError:
                    break
        out['left'] = largest()
        try:
            moy_sd.read(64, buf, 16)
            out['read'] = 'same' if buf == ref else 'differs'
        except OSError as e:
            out['read'] = str(e)
        try:
            with open(path, 'wb') as f:
                f.write(data)
            out['write'] = 'ok'
        except OSError as e:
            out['write'] = str(e)
    finally:
        for v in held:
            moy_alloc.free(v)
    try:
        with open(path, 'rb') as f:
            out['back'] = f.read() == data
        os.remove(path)
    except OSError as e:
        out['back'] = str(e)
    return out
ws._g['_sd_squeeze'] = _sd_squeeze
"""


def sd_card_io_takes_no_internal_dma(board):
    """An SPI card's transfers take no internal DMA memory: with every block of
    it taken (the largest left under one sector), a 16-sector multi-block read
    returns the card's bytes and a store file is written and reads back. With
    WiFi and BLE up an S3 has a few KB of internal DMA memory left, and a
    per-call buffer taken there failed a cart's module read with EIO under a
    radio's burst. The squeeze is moy_alloc's, freed before this returns."""
    if not board.pyval("__import__('moy_sd').sector_count()", strict=True):
        pytest.skip("no card in the slot")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    if not root.startswith("/sd"):
        pytest.skip("the card's volume did not mount (the store is %s)" % root)
    board.pyexec(_SD_SQUEEZE, strict=True)
    got = board.pyval("(getattr(ws, 'with_sd', None) or (lambda fn: fn()))"
                      "(ws._g['_sd_squeeze'])", timeout=30, strict=True)
    assert got["left"] < 512, ("the squeeze left a sector's worth: no power", got)
    assert got["read"] == "same", got
    assert got["write"] == "ok" and got["back"] is True, got
    return got


def web_console_add_on_fits_the_image(board):
    """The browser console this board serves is the add-on cart that fits its
    image (native/moy_net/moy_page.h), and the webhost's state agrees with
    the store: READY with the fitting folder, ABSENT with none, STALE with
    only others.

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
    if not folders:
        assert state == 1 and "Get Carts" in note, (state, note)
        return
    if fits not in folders:
        assert state == 2 and "page updated" in note, (state, folders, note)
        return
    assert state == 3, (state, folders)
    head = board.pyval(
        "__import__('binascii').hexlify(open(%r,'rb').read(48)).decode()"
        % ("%s/%s/moybyte_web.pack" % (root, fits)), timeout=20)
    assert bytes.fromhex(head[:16]) == b"MOYWEB01", head
    assert head[32:96] == want, "the add-on's pack is not the page this image names"
    assert stamp.split()[2] in note, (note, stamp)


def _clear_to_console(board, clear):
    """`clear` ws.spine.exit()s to shut what the tour left open, then -- on the
    windowed tier, the only one that clears -- the desk's PLAY: a launcher
    run goes fullscreen from console mode's home and exits back to it
    (docs/theme_and_shell_2026-11.md §8.1), whatever windows are left parked."""
    for _ in range(clear):
        board.cmd("py ws.spine.exit()", wait_for="PY")
        board.drain(0.5)
    if clear:
        board.cmd("py ws.home.open_library()", wait_for="PY")
        board.drain(0.5)


def cart_runs_and_exits(board, spec, title=None, door="quit", clear=0):
    """THE test the 2026-08-17 _GATE_SEQ regression bought: a staged-constant
    deletion broke make_spr_gate -- and therefore EVERY cart start -- while
    both boards' suites stayed green, because nothing on glass ever RAN a
    cart. Launch through the real launcher path, assert the cart is ticking,
    then leave by this tier's door.

    `door` is a real difference between the tiers, not a preference. "quit"
    is the kid-facing `cart_quit` flag the Player honors (the same flag the
    cart API's quit() verb sets), and on a fullscreen tier it pops all the way
    to the launcher, which is what those boards pin. "shell" is `ws.spine.exit()`,
    the desk's own close: on the windowed tier a run started from a
    projects/Settings arrangement does not pop through the flag, so those boards
    pin the launch and the close instead. `clear` ws.spine.exit()s that many times
    first, to shut whatever windows the tour above left open, and then enters
    console mode (`_clear_to_console`), so the run is the fullscreen one a
    kid starts from the home.
    """
    _clear_to_console(board, clear)
    # SERVICE and REFUSED from before the launch: a cart's load -- a compiled
    # cart's _init reading its own files -- is in them too.
    before = board.state()["upcall_totals"][3:]
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    board.drain(2.5 if clear else 2.0)
    st = board.state()
    assert st.get("cart"), "the cart never started: %r" % st
    if title is not None:
        assert st["cart"] == title, st["cart"]
    assert not st.get("cart_error"), st["cart_error"]
    f0 = st["frames"]
    board.drain(1.0)
    assert board.state()["frames"] > f0, "the cart is not ticking"
    if st.get("front"):
        # The kernel drives the run (moy_play's front): the console's frame is
        # not running to read a flag, and the kernel's `end` is the door.
        board.cmd("end", wait_for="REMOTE end")
    elif door == "quit":
        board.cmd("py ws.input.cart_quit = True", wait_for="PY")
    else:
        board.cmd("py ws.spine.exit()", wait_for="PY")
    board.drain(1.5)
    st = board.state()
    assert not st.get("cart"), "%s did not end the run: %r" % (door, st)
    if door == "quit":
        assert st["stack"][-1] == "launcher", st["stack"]


# The VM-free seed games the zero-crossing check runs -- every seed the
# census gives that verdict: Bullet Storm asks for a colour by name and
# composites a layer every frame (col, draw_layer), Sakura Lua composites the
# static layer whose restore rides the DMA engine, Brick Siege Lua arms the
# radio link (multiplayer), Bench Lua draws every verb family. No image
# carries Bullet Storm (an official cart no store is seeded with), Brick Siege
# Lua or Bench Lua (test fixtures), which `_in_the_room` pushes for the check.
VM_FREE_SEEDS = (("bullet", "Bullet Storm"), ("sakura lua", "Sakura Lua"),
                 ("brick siege lua", "Brick Siege Lua"), ("bench lua", "Bench Lua"))


def _in_the_room(check):
    """`check(board, spec, title, ...)` run inside `radio_room(title)`, the
    cart pushed first where no image carries it (`push_fixture`)."""
    import functools

    @functools.wraps(check)
    def run(board, spec, title, *args, **kw):
        push_fixture(board, title)
        with radio_room(title):
            return check(board, spec, title, *args, **kw)
    return run


@_in_the_room
def a_front_run_makes_no_crossing(board, spec, title, clear=0, front=True):
    """The cart path's second checkpoint (docs/history/kernel_cartpath_2026-10.md §6):
    a VM-free seed game is the kernel loop's foreground -- its input, ticks,
    chrome and present in C -- so from its launch to its exit the run's own
    books hold NO upcall of any class (CONSOLE, APP, DRIVER, SERVICE,
    REFUSED), with the VM up. `state` and `end` are the kernel's words while
    it runs, so reading it and leaving it cross nothing either; the books
    frozen at the end are read back once the console has the frame again.
    `clear` is cart_runs_and_exits's. `front` False: a board whose
    compositor gives the kernel no front, where the console's frame drives
    the same Player -- its CONSOLE crossing a frame is the only one, and the
    run is left by the shell."""
    import time
    _clear_to_console(board, clear)
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    board.drain(2.0)
    ended = False
    try:
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert bool(st.get("front")) is front, "%s: front %r, expected %r: %r" % (
            title, st.get("front"), front,
            {k: st.get(k) for k in ("screen", "cart", "run", "play")})
        # VM-free, and it keeps the VM: under the `need` policy a Lua cart has
        # no footprint whose fit could fail, and a P4 has no stop at all
        # (docs/history/kernel_cartpath_2026-10.md section 5).
        run = dict(st["run"])
        assert run.pop("fit", None) is None, st["run"]
        assert run == {"runtime": "lua", "vm_free": True, "why": "free",
                       "stop": KEEPS if front else NO_FRONT, "vm_down": False}, st["run"]
        f0, t0 = st["play"]["frames"], st["play"]["ticks"]
        for _ in range(5):
            time.sleep(0.2)
            st = board.state()
            frame_up = st["upcalls"] if front else [0] + list(st["upcalls"][1:])
            assert frame_up == [0, 0, 0, 0, 0, 0], \
                "a frame of %s crossed into Python: %r" % (title, st["upcalls"])
            run_up = st["play"]["upcalls"] if front else [0] + list(st["play"]["upcalls"][1:])
            assert run_up == [0, 0, 0, 0, 0, 0], st["play"]
        assert st["play"]["frames"] > f0, "%s is not drawing" % title
        assert st["play"]["ticks"] > t0, "%s draws but never ticks" % title
        if front:
            board.cmd("end", wait_for="REMOTE end")
        else:
            board.leave_cart()
        ended = True
        board.drain(1.5)
        info = board.pyval("__import__('moy_play').info()")
        assert info[6] is True, "the run did not end: %r" % (info,)
        books = list(info[5]) if front else [0] + list(info[5][1:])
        assert books == [0, 0, 0, 0, 0, 0], \
            "%s crossed into Python from launch to exit: %r" % (title, info[5])
        st = board.state()
        assert not st.get("cart") and not st.get("front"), st.get("screen")
    finally:
        if not ended:
            board.cmd("end", wait_for="REMOTE")
            board.drain(1.5)


def a_ctrl_c_ends_a_front_run(board, spec="bullet", title="Bullet Storm", clear=0,
                              front=True):
    """A Ctrl-C reaches the VM past a run in the kernel's front
    (docs/history/kernel_cartpath_2026-10.md §9 decision 4): the run ends with why
    SERIAL and the console's next upcall raises the interrupt, so the REPL
    comes up as it does with no run in front -- which is what `board.py
    reboot --soft` and every interrupting tool rely on. The soft reset after it
    closes the run the console never closed, so the next VM runs the cart
    again. `front` False: a board with no kernel front, where the console's
    frame is the one the Ctrl-C interrupts; the same REPL, and the cart runs
    again after the soft reset. No image carries Bullet Storm, so it is
    pushed for the check (`push_fixture`)."""
    import time
    push_fixture(board, title)
    _clear_to_console(board, clear)
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    board.drain(2.0)
    st = board.state()
    assert bool(st.get("front")) is front and st.get("cart") == title, st.get("screen")
    board.ser.write(b"\r\x03")
    # (The prompt itself ends no line: the loop's own last words are the tell.)
    assert board.wait_line("interrupted -> REPL", timeout=5.0) is not None, \
        "a Ctrl-C did not reach the REPL past %s in the kernel's front" % title
    board.drain(0.5)
    board.ser.write(b"import moy_play; print('END', 'WHY', moy_play.info()[10])\r\n")
    why = board.wait_line("END WHY ", timeout=5.0)
    board.ser.write(b"\x04")
    end = time.time() + 120.0
    while True:                            # the soft reset's VM up to its desk
        try:
            if board.state()["stack"]:
                break
        except RuntimeError:
            pass
        assert time.time() < end, "the console never came back after the Ctrl-C"
    if front:
        assert why is not None and why.split("END WHY ", 1)[1].strip() == "5", \
            "the run did not end with why SERIAL: %r" % (why,)
    # The soft reset closed the run the console never closed: the next VM's
    # first Lua run opens (it was refused as "a run is already open").
    _clear_to_console(board, clear)
    board.cmd("run %s" % spec, wait_for="REMOTE run")
    board.drain(2.0)
    st = board.state()
    try:
        assert bool(st.get("front")) is front and not st.get("cart_error"), \
            "%s did not run again after the soft reset: %r" % (title, st.get("cart_error"))
    finally:
        board.cmd("end" if st.get("front") else "py ws.spine.exit()", wait_for="REMOTE")
        board.drain(1.5)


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
    runtime loads. `state` reads the last finished frame, so
    each read is a different frame of the run. `door` and `clear` are
    cart_runs_and_exits's."""
    import time
    _clear_to_console(board, clear)
    # APP, SERVICE and REFUSED from before the launch: a cart's load -- a
    # Lua cart's _init reading its scene, a compiled cart's reading its own
    # files -- is in them too, and in the run's own books.
    def crossings():
        t = board.state()["upcall_totals"]
        return [t[1]] + t[3:]
    before = crossings()
    line = board.cmd("run %s" % spec, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    board.drain(2.0)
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
            ups = board.state()["upcalls"]
            assert ups[1:] == [0, 0, 0, 0, 0], \
                "a frame of %s crossed into Python: %r" % (title, ups)
        if st.get("front"):
            # The kernel's front: a crossing of any class, the console's frame
            # included, is a failure (a_front_run_makes_no_crossing pins it).
            st = board.state()
            assert st["play"]["upcalls"] == [0, 0, 0, 0, 0, 0], st["play"]
            return
        # The run's frame is the kernel's Player's (native/moy_play), and its
        # books from launch to now hold no crossing but the console's own.
        play = board.state()["play"]
        assert play is not None, "%s ticks through Python, not moy_play" % title
        assert play["frames"] > 0 and play["upcalls"][1:] == [0, 0, 0, 0, 0], play
        after = crossings()
        assert after == before, \
            "%s's launch or load crossed into Python: APP, SERVICE, REFUSED %r -> %r" % (
                title, before, after)
    finally:
        if board.state().get("front"):
            board.cmd("end", wait_for="REMOTE end")
        elif door == "quit":
            board.cmd("py ws.input.cart_quit = True", wait_for="PY")
        else:
            board.cmd("py ws.spine.exit()", wait_for="PY")
        board.drain(1.5)


def idle_blank_and_wake(board):
    """The idle blank (shared IdleBlank + shared power verb): blank on silence,
    wake on the next serial command, `power off` outranking its own arrival.

    Retuned to a few seconds here, restored by the caller -- the shipped
    default is 5 minutes. Silence is the actual stimulus, so the wait must send
    nothing."""
    board.cmd("power 3", wait_for="REMOTE power")
    board.drain(0.3)
    board.drain(6.0)                       # say nothing; let the timer expire
    assert board.state()["psave"][0] is True, "the panel never blanked"
    # ...and that state query was serial traffic, which counts as activity, so
    # the panel is already awake again by the following frame.
    board.drain(0.5)
    assert board.state()["psave"][0] is False, "input did not wake the panel"

    # `power off` blanks immediately. It arrives ON the serial channel, which is
    # itself activity -- the explicit blank has to outrank that or it wakes in
    # the same iteration (it did, before _ps_force).
    board.cmd("power off", wait_for="REMOTE power")
    board.drain(1.0)
    assert board.state()["psave"][0] is True, "`power off` did not blank"


def idle_saver_and_wake(board):
    """The ladder's SAVER rung (the kernel's, native/moy_kernel/moy_idle.c):
    after its seconds of silence the console shows the saver -- a cover cycle
    fullscreen, the desk's wallpaper on a desk -- and the input that wakes it
    is swallowed and moves the kernel epoch, so the console repaints every
    buffer the saver held (`frame_state.frames_drawn` advances by at least the backend's
    RETAINED_FRAMES) and comes back on the stack it left."""
    stack = board.state()["stack"]
    board.cmd("power blank 0", wait_for="REMOTE power")
    board.cmd("power saver 2", wait_for="REMOTE power")
    board.drain(4.0)                       # say nothing: silence is the stimulus
    st = board.state()                     # read before this line's wake
    try:
        assert st["idle"]["state"] == 2, st["idle"]
        board.drain(1.0)
        after = board.state()
        assert after["idle"]["state"] == 0, after["idle"]
        assert after["stack"] == stack
        retained = board.pyval("getattr(ws.sys_canvas or ws.run.canvas, "
                               "'RETAINED_FRAMES', 1)", strict=True)
        assert board.pyval("ws.saver is None", strict=True) is True
        assert after["frames"] >= st["frames"] + retained, (st["frames"], after["frames"])
    finally:
        board.cmd("power saver 0", wait_for="REMOTE power")
        board.cmd("power blank 300", wait_for="REMOTE power")


def idle_timeout_restored(board):
    """Put the shipped default back, and prove it took."""
    board.cmd("power 300", wait_for="REMOTE power")
    board.drain(0.5)
    assert board.state()["psave"][0] is False
    assert board.state()["psave"][1] == 300


def the_kernel_lit_the_logo(board):
    """First light (native/moy_kernel/moy_boot.h): before any VM, the kernel
    brought the panel up, drew the boot logo and lit the glass, and says when
    (ms after power-on). The picture is held to the Python boot screen's on
    the host (tests/test_moy_kernel.py)."""
    ms = board.pyval("__import__('moy_kernel').lit()", strict=True)
    print("\nfirst light at %s ms" % ms)
    assert isinstance(ms, int) and ms > 0, ms
    return ms


def board_words_are_the_kernels(board):
    """`heapcaps`, `mem` and `hush` are the kernel's words (moy_loop_board.c):
    with every console word but `py` answering `REMOTE console <line>` for the
    call, they still answer themselves."""
    stub = ("chan._run0 = chan.run; chan.run = lambda ws, line: chan._run0(ws, line) "
            "if line.startswith('py ') else print('REMOTE console ' + line)")
    assert board.pyexec(stub, strict=True)
    try:
        hc = board.cmd("heapcaps", wait_for="HEAPCAPS", retry=False)
        assert hc is not None and " gc=" in hc and "gc=-/-/-" not in hc, hc
        mem = board.cmd("mem", wait_for="REMOTE mem", retry=False)
        assert mem is not None and "live=" in mem, mem
        hush = board.cmd("hush", wait_for="REMOTE hush", retry=False)
        assert hush is not None, hush
    finally:
        board.pyexec("chan.run = chan._run0", strict=True)


LOOP_STAGES = ["inputs", "dev", "idle", "pointer", "present", "frame",
               "backlight", "pump_tail", "tail"]


def loop_line_is_the_kernels(board):
    """Under PERF DIAG the kernel says LOOP every PERF period
    (native/moy_kernel/moy_loop.c): the average frame by stage, every stage
    this board runs in C with a number -- never -1, never absent."""
    was = board.state()["diag"]
    board.cmd("diag 1", wait_for="REMOTE diag")
    try:
        line = board.wait_line("LOOP n=", 12.0)
    finally:
        if not was:
            board.cmd("diag 0", wait_for="REMOTE diag")
    assert line is not None, "no LOOP line under PERF DIAG"
    f = dict(t.split("=", 1) for t in line.split("LOOP ", 1)[1].split())
    assert [k for k in f if k in LOOP_STAGES] == LOOP_STAGES, line
    missing = [s for s in LOOP_STAGES if f[s] == "-" or float(f[s]) < 0]
    assert not missing, (missing, line)
    return line


KSTOP_JITTER = 64


class _Keeps(str):
    """The stop verdict of a run that keeps the VM on a console: it fits with
    the VM up (the S3s' `need` policy), the board has no stop (a P4's lever
    is ABSENT), or the board's kernel present cannot show its canvas (a
    320x240 cart on the Guition S3's 480x320 panel)."""

    def __eq__(self, other):
        return other in self.split("|")

    __hash__ = str.__hash__


KEEPS = _Keeps("fits|lever|front")
# A board with no kernel front for the run: no stop lever (the P4s), or a
# present that cannot show the canvas.
NO_FRONT = _Keeps("front|lever")


def _kstop_after(line):
    """`KSTOP i/n after psram=FREE/LARGEST int=... dma=...` -> (i, free, largest)."""
    head, rest = line.split("KSTOP ", 1)[1].split(" ", 1)
    free, largest = rest.split("psram=", 1)[1].split(" ", 1)[0].split("/")
    return int(head.split("/")[0]), int(free), int(largest)


def soft_resets_leave_psram_flat(board, n=20, per_cycle=60.0):
    """`kstop N`: N soft resets of the VM with the kernel's drivers alive
    (native/moy_kernel/moy_kernel.h). With the VM down, PSRAM free
    and its largest block hold flat across the cycles: whatever a VM left
    behind would compound into a boot that runs out (the Guition S3 stranded
    a cover's bytes and its decode scratch, 46,456 B a cycle, until the
    teardown gave moy_alloc's registry back). The baseline is the SECOND
    cycle: the first one's teardown still holds a 153,600 B buffer the
    session before it left (every console, 2026-10-08), which the next VM
    gives back. From there the largest block never shrinks (a later VM may
    still give a block back: the Guition S3's grew 128 KB at cycle 3 and held,
    2026-11-08) and free never falls more than KSTOP_JITTER below it (the
    Guition S3 reads 8 B higher every fourth cycle)."""
    import time
    at = len(board.lines)
    board.cmd("kstop %d" % n, wait_for="REMOTE kstop")
    after = []
    end = time.time() + n * per_cycle
    while len(after) < n and time.time() < end:
        line, at = _line_since(board, at, "KSTOP ", max(0.1, end - time.time()))
        if line is not None and " after " in line:
            after.append(_kstop_after(line))
    assert len(after) == n, "only %d of %d soft resets came back" % (len(after), n)
    free0, largest0 = after[1][1:]
    drift = [a for a in after[1:]
             if a[2] < largest0 or a[1] < free0 - KSTOP_JITTER]
    assert not drift, "PSRAM (free, largest) after cycle 2 %s, then %s" % (
        (free0, largest0), drift)
    end = time.time() + 120.0
    while True:                            # the last VM up to its desk
        try:
            if board.state()["stack"]:
                break
        except RuntimeError:
            pass
        assert time.time() < end, "the console never came back after kstop"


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


def vm_stops_leave_psram_flat(board, n=20, per_cycle=60.0):
    """`kstop N stop`: N real stops and starts of the VM with no cart
    (docs/history/kernel_cartpath_2026-10.md section 5). Each cycle sets a route and a
    lease on the kernel's tables before the stop and reads them back with the
    VM down (`route=kstop lease=kstop` on the KSTOP down line); the heaps read
    then -- the first heap area freed with the VM -- hold flat from the second
    cycle, the largest block to the byte and free within KSTOP_JITTER. The
    app ABI's grants (`grants=N`, native/moy_app) read the same every cycle:
    each start re-registers the shipped apps onto the rows they had; and the
    clipboard, a kernel row, holds what was put before the first stop."""
    import time
    # The clipboard is the app ABI's kernel row (native/moy_app): text put
    # before the stops reads back after them.
    assert board.pyexec("ws.clipboard.put_text('kept across stops')"), board.last_error
    at = len(board.lines)
    board.cmd("kstop %d stop" % n, wait_for="REMOTE kstop")
    down, grants = [], []
    end = time.time() + n * per_cycle
    while len(down) < n and time.time() < end:
        line, at = _line_since(board, at, "KSTOP ", max(0.1, end - time.time()))
        if line is not None and " down " in line:
            assert "route=kstop lease=kstop" in line, line
            grants.append(line.split("grants=", 1)[1].split()[0])
            down.append(_kstop_after(line.replace(" down ", " after ")))
    assert len(down) == n, "only %d of %d stops came back" % (len(down), n)
    assert grants[0] not in ("-", "0") and len(set(grants)) == 1, (
        "the grant count moved across stops: %s" % grants)
    free0, largest0 = down[min(1, n - 1)][1:]
    drift = [a for a in down[1:]
             if a[2] < largest0 or a[1] < free0 - KSTOP_JITTER]
    assert not drift, "PSRAM (free, largest) down after cycle 2 %s, then %s" % (
        (free0, largest0), drift)
    _desk_back(board)
    assert board.pyval("ws.clipboard.text()") == "kept across stops", board.last_error
    return down


def _stop_psram(line):
    """`STOP 1/1 down psram=FREE/LARGEST ...` -> (free, largest)."""
    free, largest = line.split("psram=", 1)[1].split(" ", 1)[0].split("/")
    return int(free), int(largest)


def doom_runs_with_the_vm_down(board, title="Doom", cycles=1, ctrl_c=False,
                               hold_link=False):
    """The kernel stops the VM for a cart whose fit check fails with the VM up
    (the `need` policy), runs it with no VM -- `state` is the kernel's and says
    so -- and starts the VM again when it ends: the dev channel's `end`, or a
    Ctrl-C. `vmstop force` makes the fit read as failing where the cart fits
    (it fits a fresh T-Deck). The return start reads its kind and every part
    of its time from the kernel's stamps. `hold_link`: the link's radio lease
    is held at the launch, as a match's run holds it, and the return start
    lets it go. Returns each cycle's PSRAM (free, largest) after the stop and
    before the load."""
    import time
    titles = board.pyval("[c['title'] for c in ws.carts.all]", strict=True)
    if title not in titles:
        pytest.skip("%s is not in this board's store" % title)
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    psram = []
    try:
        for _ in range(cycles):
            if hold_link:
                assert board.pyexec("ws.spine.wifi_hold('link')"), board.last_error
            # Written raw and waited for by the stop's own line: the stop can
            # print in the same burst as the run's echo, which `cmd` reads
            # past.
            at = len(board.lines)
            board.ser.write(("run %s\r\n" % title.lower()).encode())
            board.ser.flush()
            line, at = _line_since(board, at, "STOP 1/1 down", 60)
            assert line is not None, "the VM never stopped"
            psram.append(_stop_psram(line))
            assert _said_since(board, at, "STOP running", 60), "the run never started"
            st = board.state()
            assert st.get("front") is True and st.get("vm") is False, st
            assert st["run"]["vm_down"] is True and st["run"]["stop"] == "stops", st
            f0 = st["frames"]
            time.sleep(2.0)
            st = board.state()
            assert st["frames"] > f0 and st["vm"] is False, st
            assert st["play"]["upcalls"] == [0, 0, 0, 0, 0, 0], st
            at = len(board.lines)
            if ctrl_c:
                board.ser.write(b"\x03")
                board.ser.flush()
            else:
                board.cmd("end", wait_for="REMOTE end")
            assert _said_since(board, at, "STOP 1/1 ended", 30), "the run never ended"
            back = _desk_back(board)
            info = board.pyval("__import__('moy_play').info()", strict=True)
            assert info[12] is True and info[10] == (5 if ctrl_c else 2), info
            # The first frame's stamp lands with boot_ok, a frame or two after
            # the console first answers.
            start = back.get("start")
            for _ in range(10):
                if start and start.get("first_frame") is not None:
                    break
                time.sleep(0.5)
                start = board.state().get("start")
            assert start["kind"] == "return", start
            assert all(start[k] is not None and start[k] >= 0 for k in
                       ("total", "vm", "imports", "workstation", "wiring",
                        "first_frame")), start
            # a new VM starts with nothing held; the SSH server, where one
            # serves, takes its lease back once the console's services boot
            assert set(back.get("wifi_held") or ()) <= set(rest_holders(board)), \
                back.get("wifi_held")
    finally:
        board.cmd("vmstop need", wait_for="REMOTE vmstop")
    return psram


def a_run_off_the_shelf_keeps_the_vm_for_its_place(board, title="Doom"):
    """Only the launcher comes back after a stop (native/moy_app/README.md): the same cart `vmstop force` stops the VM for from the shelf,
    started the way Storybook's and Get Carts' PLAY start it (a workspace and
    a run whose caller is a live Python surface), keeps the VM, and the run
    names the reason "place"."""
    import time
    titles = board.pyval("[c['title'] for c in ws.carts.all]", strict=True)
    if title not in titles:
        pytest.skip("%s is not in this board's store" % title)
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    try:
        assert board.pyexec(
            "c = [c for c in ws.carts.all if c['title'] == %r][0]\n"
            "ws.open_workspace(c)\n"
            "ws.spine.play(ws.launcher_layer)" % title), board.last_error
        st = None
        for _ in range(20):
            time.sleep(0.5)
            st = board.state()
            if st.get("run"):
                break
        assert st["run"]["stop"] == "place" and st["run"]["vm_down"] is False, st
        assert st.get("vm") is not False, st
        # A run with the VM up is the console's to end (the kernel's `end`
        # answers only a run in its front with the VM down).
        assert board.pyexec("ws.spine.exit()"), board.last_error
        for _ in range(30):
            time.sleep(0.5)
            st = board.state()
            if st.get("stack") == ["launcher"]:
                break
        assert st.get("stack") == ["launcher"], st
    finally:
        board.cmd("vmstop need", wait_for="REMOTE vmstop")


def a_stuck_run_with_the_vm_down_is_ended(board):
    """The stuck compiled fixture with the VM stopped (`vmstop force`): the
    runaway watch ends its frame on the VM service task's run, the board says
    so, the panel waits, and a Ctrl-C reaches a VM whose Player reads the run
    as stuck with the VM down. Returns the board's stuck line."""
    title = STUCK["wasm"][0]
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    board.pyval("__import__('moy_play').watch(%d)" % STUCK_BUDGET_MS, strict=True)
    n0 = len(board.lines)
    ended = False
    try:
        line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=30)
        assert line is not None and title in line, line
        line, at = _line_since(board, n0, "STOP running", 60)
        assert line is not None, "the run never started"
        said = _line_since(board, at, "PLAY stuck:", STUCK_BUDGET_MS / 1000.0 + 10.0)[0]
        assert said is not None and "stuck: one frame ran over 2 s" in said, said
        # (the stop's line can share the stuck line's burst: read from it)
        assert _said_since(board, n0, "STOP refused or raised", 10), "the stop never said it raised"
        board.ser.write(b"\x03")
        board.ser.flush()
        ended = _said_since(board, n0, "STOP 1/1 ended", 30)
        assert ended, "the run never ended"
        _desk_back(board)
        info = board.pyval("__import__('moy_play').info()", strict=True)
        assert info[12] is True and info[14] is True, info
        print("\nSTUCK down: %s" % said.strip())
        return said
    finally:
        if not ended and not _said_since(board, n0, "STOP 1/1 ended", 0):
            # a failure above left the run stopped with no VM: a Ctrl-C
            # ends it and brings one back, or nothing after answers
            board.ser.write(b"\x03")
            board.ser.flush()
            _said_since(board, n0, "STOP 1/1 ended", 30)
            _desk_back(board)
        board.pyval("__import__('moy_play').watch(0)", strict=True)
        board.cmd("vmstop need", wait_for="REMOTE vmstop")


def _line_since(board, n0, needle, timeout):
    """The first line from line `n0` of the board's transcript on that holds
    `needle`, waiting up to `timeout` s for one, and the index after it:
    (line, next) to pass as the next call's `n0`, or (None, n0).

    A wait for a SEQUENCE of lines walks the transcript by this index, never
    by `board.wait_line`: that one reads only the lines still to come, and a
    serial read appends every line it holds at once, so the second of two
    lines that came in one read (`KSTOP i/n before` and `after`, a run's echo
    and its stop) is already behind the next wait."""
    import time
    end = time.time() + timeout
    i = n0
    while True:
        while i < len(board.lines):
            i += 1
            if needle in board.lines[i - 1]:
                return board.lines[i - 1], i
        if time.time() >= end:
            return None, n0
        board.drain(0.05)


def _said_since(board, n0, needle, timeout):
    """Whether a line the board said since line `n0` of its transcript holds
    `needle`, waiting up to `timeout` s for one."""
    return _line_since(board, n0, needle, timeout)[0] is not None


def mem_reports_the_heap(board):
    line = board.cmd("mem", wait_for="REMOTE mem")
    assert line is not None and "live=" in line and "free=" in line, line


def _psram_heap(board):
    regs = board.pyval("__import__('esp32').idf_heap_info(0x400)", strict=True)
    return sum(r[1] for r in regs), max(r[2] for r in regs)


def _free_heaps(board):
    """(internal SRAM free, PSRAM free) after a collection, so garbage a frame
    grab left on the Python heap is not read as a cost of what is measured."""
    board.pyval("(__import__('gc').collect(), 1)[1]", strict=True)
    return _internal_heap(board)[0], _psram_heap(board)[0]


# The pause menu keeps the paused frame whole in PSRAM (a 320x240 RGB565
# layer, 153,600 bytes) so the scrim can dim it under the card, and its
# washed copy in another; both are minted on an idle frame and kept
# (`PauseMenu.prealloc`). What it may take: a layer an idle frame had not
# minted yet, and the card's own widgets.
PAUSE_PSRAM_MAX = 160 * 1024
# What a resume may leave behind in PSRAM, against the run before the menu,
# and the shadow blend's tables (moy_shape.c `lut_get`: 4,096 B and the
# heap's 4-byte header), minted at a boot's first shadow and kept since
# 94beb3d51 -- the card's own shadow, when the suite starts at this test.
PAUSE_PSRAM_LEAK_MAX = 4096 + 4100


def _band_light(px, w, h, margin, rows):
    """(darkest, brightest) luma of the bottom `rows` rows of a frame in the
    `margin` columns at both ends -- the part a centred card never covers."""
    seen = []
    for y in range(h - rows, h):
        row = y * w
        for x in tuple(range(margin)) + tuple(range(w - margin, w)):
            v = px[row + x]
            seen.append(((v >> 11) & 31) * 240 + ((v >> 5) & 63) * 118
                        + (v & 31) * 88)
    return min(seen) // 100, max(seen) // 100


def pause_menu_dims_and_holds_the_heap(board, spec="star", margin=60, rows=24):
    """A running game's pause menu opens, dims the game and closes back to
    it, on the heap the suite already guards: internal SRAM stays at or above
    moycore's floor and within WASM_RUN_SRAM_MAX of the run before the menu,
    and PSRAM gives back what the card took (its layers are kept from
    before the run, and the desk has warmed its covers before it: a walk
    still owed runs on the first idle frames it meets, the pause's, and
    keeps what it warmed, which is the shelf's and not the card's). Opened
    and closed by the console's one key (`ws.system_key`, the T-Deck's Mic).

    The dim is read off the glass, in the columns beside the card, on the
    game's bottom `rows` rows, which hold one colour on every frame (Star
    Catcher's floor, drawn over its stars and its catch flash): every pixel
    there is darker than the game's while the menu is open, and the game's
    colour again once it closes; the FPS chip, which draws over that
    corner, is off for the run. Returns the heap numbers,
    {"sram": (before, during, after), "psram": (before, during, after)}."""
    from tools import board as board_tool
    end = time.time() + 60
    while board.pyval("ws.covers._seen", strict=True):
        assert time.time() < end, "the desk never finished warming its covers"
        board.drain(0.5)
    fps_was = board.pyval("ws.show_fps", strict=True)
    board.pyexec("ws.show_fps = False", strict=True)
    paused = False
    try:
        line = board.cmd("run %s" % spec, wait_for="REMOTE run")
        assert line is not None and "no cart match" not in line, line
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") and not st.get("cart_error"), st
        title = st["cart"]
        floor = board.pyval("__import__('moycore').sram_report()[2]", strict=True)
        # The first grab of a session grows the Python heap by what its frame
        # copies need, and keeps it grown: take that before the baseline.
        board_tool.grab(board, "screen")
        sram0, psram0 = _free_heaps(board)
        px, w, h = board_tool.grab(board, "screen")
        lit0 = _band_light(px, w, h, margin, rows)
        assert lit0[0] == lit0[1] > 0, "the glass shows no floor of the game: %r" % (lit0,)

        board.pyexec("ws.system_key()", strict=True)
        paused = True
        board.drain(1.0)
        assert board.pyval("ws.pause.open", strict=True) is True
        assert board.pyval("ws.run.player.pace.paused", strict=True) is True
        sram1, psram1 = _free_heaps(board)
        px, w, h = board_tool.grab(board, "screen")
        lit1 = _band_light(px, w, h, margin, rows)

        board.pyexec("ws.system_key()", strict=True)
        paused = False
        board.drain(1.0)
        assert board.pyval("ws.pause.open", strict=True) is False
        assert board.pyval("ws.run.player.pace.paused", strict=True) is False
        st = board.state()
        assert st.get("cart") == title and not st.get("cart_error"), st
        f0 = st["frames"]
        board.drain(1.0)
        assert board.state()["frames"] > f0, "the game is not ticking after resume"
        sram2, psram2 = _free_heaps(board)
        px, w, h = board_tool.grab(board, "screen")
        lit2 = _band_light(px, w, h, margin, rows)
    finally:
        if paused:
            board.pyexec("ws.pause.close()")
        board.leave_cart()
        board.drain(1.0)
        board.pyexec("ws.show_fps = %r" % bool(fps_was))
    print("\nPAUSE internal SRAM free %d -> %d (open) -> %d, floor %d; "
          "PSRAM free %d -> %d (open) -> %d; the floor beside the card "
          "(darkest, brightest) %r -> %r (open) -> %r"
          % (sram0, sram1, sram2, floor, psram0, psram1, psram2,
             lit0, lit1, lit2))
    assert lit1[1] < lit0[0] * 0.85, (lit0, lit1)
    assert lit2 == lit0, (lit0, lit1, lit2)
    assert min(sram0, sram1, sram2) >= floor, (sram0, sram1, sram2, floor)
    assert sram0 - sram1 <= WASM_RUN_SRAM_MAX, (sram0, sram1)
    assert psram0 - psram1 <= PAUSE_PSRAM_MAX, (psram0, psram1)
    assert psram0 - psram2 <= PAUSE_PSRAM_LEAK_MAX, (psram0, psram2)
    return {"sram": (sram0, sram1, sram2), "psram": (psram0, psram1, psram2)}


KERNEL_STAGES = ["inputs", "dev", "idle", "pointer", "present", "frame",
                 "backlight", "pump_tail", "tail", "pace", "account"]


def the_frame_is_the_kernels(board):
    """The frame is native/moy_kernel/moy_loop.c's and Python is what it calls
    up into: a quiet frame makes exactly the three console upcalls
    (handle_input, handle_pointer, frame) and no service upcall. `state` reads
    the last FINISHED frame's count -- the frame before the one whose dev
    stage runs the word -- so the first `state` is only there to make the
    frame before the second one quiet."""
    import time
    board.state()
    time.sleep(0.5)
    st = board.state()
    assert st["upcalls"] == [3, 0, 0, 0, 0, 0], st["upcalls"]
    assert sorted(st["stages"]) == sorted(KERNEL_STAGES), st["stages"]
    assert board.pyval("__import__('moy_loop').frames() > 0", strict=True)


def perf_line_is_the_one_format(board):
    """The PERF line, on real glass, in the one shape every board emits
    (#206 item 2).

    It had three shapes under one name, and the T-Deck's went through the diag
    ring -- whose `Moybyte <uptime> ` stamp made both readers filter it out, so
    the board whose fps most needed measuring was invisible to the tool that
    measures it. Hence: parse with the module that WRITES the line, assert every
    declared field arrived, and assert absence is spelled `-`.

    An idle desk paints nothing, so fps= reads 0/<loop rate>. That is the
    idle-paints-zero invariant, and this line is its witness."""
    from runtime.perf_line import FIELDS, parse_perf
    with perf_diag(board):
        n0 = len(board.lines)
        board.drain(5.0)
        lines = board.perf_lines(n0)
    assert lines, "no PERF lines in 5s under PERF DIAG"
    got = parse_perf(lines[-1])
    missing = [n for n, _s, _u in FIELDS if n not in got]
    assert not missing, "%s: fields missing from %r" % (missing, lines[-1])
    fps = got["fps"]
    # Drawn frames cannot exceed looped ones -- the pair is the whole point of
    # `fps=<drawn>/<looped>`, and an idle desk sits at 0 drawn.
    assert isinstance(fps, tuple) and fps[1] > 0, lines[-1]
    assert 0 <= fps[0] <= fps[1], lines[-1]
    for name, _spec, _unit in FIELDS:
        v = got[name]
        assert v is None or isinstance(v, (float, tuple, str)), (name, v)
    # WHICH columns are `-` is the board's own capability claim, so the suites
    # assert that themselves -- this body is shared by a board that fills them.
    return got


# -- the windowed tier's three PERF columns ----------------------------------

_WM_METERS = ("wmr", "wmw", "wms")


def wm_meters_answer_for_the_frame_they_measured(board, win="settings"):
    """`wmr`/`wmw`/`wms` say what THIS sample measured, and nothing when no
    frame measured them.

    They were READ rather than taken until `c95bf89`, so the layer stopped
    writing the moment a cart opened while the attribute kept its last desktop
    value forever: both P4s reported `wmw=46` under every cart, identical across
    carts whose whole frames differed by 8x, and that constant was taken for a
    fixed window-manager tax every cart paid. Absence is spelled `-` now.

    BOTH HALVES, because either one alone passes for the wrong reason. At REST
    all three must be ABSENT -- a number there is the stale constant back. Under
    a window DRAG all three must carry one -- absence everywhere would equally
    satisfy a column that is simply dead, which is the hole the old assertion
    sat in: it only ever sampled an idle desk, so it could not tell "nothing ran"
    from "nothing works", and it read the honest `-` as a regression.

    A window DRAG rather than a content scroll, because the scroll takes the
    #155 restore skip once the cache is in both ping-pong buffers and so stops
    writing `wmr` BY DESIGN. A moving window uncovers genuinely damaged backdrop
    every frame, which is the comment at the skip.

    Leaves the window where it found it -- these suites are one ordered tour.
    Returns {column: the first number it carried}.
    """
    # These three are gated on `perf_capture`, and the line on PERF DIAG, so
    # with diag off nothing is written and BOTH halves below would read `-` --
    # the rest half passing for the wrong reason and the drag half failing for
    # it. Armed here rather than inherited from suite order, and asserted so a
    # board that cannot arm says so instead of quietly measuring nothing.
    with perf_diag(board):
        assert board.state()["diag"] is True, \
            "the deep meters would not be written"
        return _wm_meters_measured(board, win)


def _wm_meters_measured(board, win):
    """The rest half and the drag half, under a PERF DIAG already armed."""
    from runtime.perf_line import parse_perf

    # `open` TOGGLES, so a window the previous test left up would be closed.
    if not (board.state().get("order") or ()):
        board.open(win)
        board.drain(1.5)

    n0 = len(board.lines)
    board.drain(4.0)
    lines = board.perf_lines(n0)
    assert lines, "no PERF lines in 4s -- is diag on?"
    rest = parse_perf(lines[-1])
    for name in _WM_METERS:
        assert rest[name] is None, (
            "%s= carries %r on an IDLE desk, where the windowed WM drew "
            "nothing: the meter is being read rather than taken (c95bf89)"
            % (name, rest[name]))

    # The board's OWN drag verb, which exists for exactly this: it grabs the
    # TOP window's title strip and oscillates it "so the PERF sampler reports
    # DRAG-time fps". Hand-aiming a swipe at a window by NAME is what a tour
    # cannot do -- the P4 suite leaves one window up and the Guition P4 suite
    # leaves the projects window stacked over it, so the swipe landed on it and
    # settings never moved. Oscillating also returns the window to where it
    # started, so nothing has to be put back.
    n0 = len(board.lines)
    started = board.cmd("drag 160", wait_for="REMOTE drag ", timeout=15.0)
    assert started and "no window open" not in started, \
        "the drag verb declined: %r" % (started,)
    board.drain(6.0)
    seen = {}
    for ln in board.perf_lines(n0):
        got = parse_perf(ln)
        for name in _WM_METERS:
            if got.get(name) is not None:
                seen.setdefault(name, got[name])
    board.wait_line("drag done", 45)
    board.drain(0.5)

    missing = [n for n in _WM_METERS if n not in seen]
    assert not missing, (
        "%s never carried a number across a whole window drag (saw %r) -- "
        "the column is dead, not merely quiet" % (missing, seen))
    return seen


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
# What building the tier in may cost the idle desk's internal SRAM, against a
# module-free image of the same tree on a fresh boot. Measured 2026-09-25 with
# the import table's registration storage allocated per session from PSRAM:
# free fell 1496-1536 bytes on all four boards, the engine's and moycore's
# static data; every per-cart structure, the table's storage included, is
# allocated when a cart opens, from PSRAM. The largest block fell 0 (both
# P4s), 2048 (Guition S3) and 4096 (T-Deck) -- it moves in the heap's own
# steps as the static data shifts the regions, so its bound carries one more.
WASM_IDLE_FREE_COST_MAX = 2048
WASM_IDLE_LARGEST_COST_MAX = 6144
# What one run may take from internal SRAM beyond the idle desk's, with the
# board's own run stack: the thread's control block and bookkeeping (~0.8-1 KB
# measured with a PSRAM stack; an internal stack adds its whole size).
WASM_RUN_SRAM_MAX = 2048


def _wasm_chip(board_dir):
    from tools import board_config
    return board_config.load(board_dir)["board"]["chip"]


_WASM_BUILT = {}


def wasm_signing_key():
    """The OTA signing key a board's image trusts, or a skip: a module signed
    with anything else is refused, so without it there is nothing to load."""
    from tools import wasm_module as wm
    key = wm.signing_key()
    if key is None:
        pytest.skip("no OTA signing key ($MOYBYTE_OTA_SIGNING_KEY or the file "
                    "`make ota-keygen` writes): a board loads only modules "
                    "signed with the key its image trusts")
    return key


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
    refuses by its key once the consent lets it past the signature."""
    if chip not in _WASM_BUILT:
        import tempfile
        from tools import wasm_module as wm
        key = wasm_signing_key()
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
            mods[name] = os.path.join(out, name + ".aot")
            wm.build(wasm, c, mods[name], sign_with=key, **kw)
        mods["misaligned"] = os.path.join(out, "misaligned.aot")
        wm.build(wm.misaligned_wasm(), chip, mods["misaligned"], sign_with=key)
        mods["conversions"] = os.path.join(out, "conversions.aot")
        wm.build(wm.conversions_wasm(), chip, mods["conversions"], sign_with=key)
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
    assert board.pyexec(pc.HELPERS), "could not install the upload helpers"
    fresh = not board.pyval("ws._g['_ls'](%r)" % dest, timeout=30, strict=True)
    board.pyval("ws._g['_mkdirs'](%r)" % [dest])
    for name, local in sorted(mods.items()):
        pc.push_file_raw(board, local, "%s/%s.aot" % (dest, name), link)
    if fresh:
        mark_pushed(board, dest)
    return {name: "%s/%s.aot" % (dest, name) for name in mods}


def wasm_run(board, path, export, args=(), timeout=180.0, during=None, **kw):
    """One run through moy_wasm.start() -> result(). `during(board)` is called
    while the run's thread is live, before waiting for it."""
    extra = "".join(", %s=%r" % kv for kv in sorted(kw.items()))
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
    return board.pyval("__import__('moy_wasm').result()", timeout=60,
                       strict=True)


def _internal_heap(board):
    regs = board.pyval("__import__('esp32').idf_heap_info(0x804)", strict=True)
    return sum(r[1] for r in regs), max(r[2] for r in regs)


def _ble(board):
    return "(getattr(ws, 'ble_keyboard', None) or ws.keyboard)"


def _ble_up_and_working(board, ble, timeout=15.0):
    """The host synced (`available`) and the machine left `off` without an
    error: scanning, idle, a pad connected, or switched off in Settings."""
    end = time.time() + timeout
    while True:
        up = board.pyval("%s.available" % ble, strict=True)
        status = board.pyval("%s.settings_status()" % ble, strict=True)
        if up and status[1] not in ("off", "error") and status[4] is None:
            return status
        assert time.time() < end, "BLE did not come up: %r" % (status,)
        board.drain(0.5)


def ble_stops_and_starts_again(board, cycles=3, dwell=3.0):
    """The BLE host stops and starts again `cycles` times, working after each
    start and still answering after each stop. A start after a stop once
    re-made NimBLE's event pool under events that still held blocks of it, and
    the controller's next HCI event panicked the board (task btController,
    LoadProhibited at 0) within seconds. `stop()` answers whether it took a
    running host down. The board leaves with BLE as it found it."""
    ble = _ble(board)
    was_up = board.pyval("bool(%s.available)" % ble, strict=True)
    try:
        if was_up:
            assert board.pyval("%s.stop()" % ble, timeout=30, strict=True) is True
        assert board.pyval("%s.stop()" % ble, timeout=30, strict=True) is False
        for i in range(cycles):
            assert board.pyval("%s.start()" % ble, timeout=30, strict=True) is True, i
            _ble_up_and_working(board, ble)
            board.drain(dwell)
            assert board.pyval("%s.available" % ble, strict=True) is True, i
            assert board.pyval("%s.stop()" % ble, timeout=30, strict=True) is True, i
            assert board.pyval("%s.settings_status()[1]" % ble, strict=True) == "off", i
    finally:
        if was_up:
            board.pyval("%s.start()" % ble, timeout=30)
    if was_up:
        _ble_up_and_working(board, ble)


def wasm_idle_cost_is_bounded(board, baseline, ble_at_boot):
    """Guard 1: the idle desk's internal SRAM with the engine built in, against
    `baseline` -- (free, largest block) measured on a module-free image of the
    same tree on a fresh boot, within WASM_IDLE_FREE_COST_MAX and
    WASM_IDLE_LARGEST_COST_MAX.

    A fresh boot is the only fair comparison, because two radios keep what
    they took: WiFi's station interface, once a boot made it, keeps its
    internal RAM to the next boot though the driver under it stops
    (`station_made`; through a P4's companion radio the driver stays up too),
    and BLE once started stays up. A desk that has had either this boot
    (beyond what the board starts by itself) is refused with the reason,
    never compared. So is a desk a cart has run on this boot (the kernel
    Player's last run, `moy_play.info()`, or the sound's output started or
    tried, `moy_audio.out()`): what a run starts keeps its internal RAM
    after it."""
    assert board.pyval("__import__('moy_wasm').FORK", strict=True)
    # a board built without sound (the Guition S3) has no moy_audio: its sound
    # never started, which is absence, not an error
    board.pyexec("try:\n    ws._g['_snd'] = __import__('moy_audio').out()[0] in (1, 2)\n"
                 "except ImportError:\n    ws._g['_snd'] = False", strict=True)
    if board.pyval("__import__('moy_play').info() is not None "
                   "or ws._g['_snd']", strict=True):
        pytest.skip("a cart has run this boot and what it started keeps its "
                    "internal RAM; reboot the board and run the suite first")
    if board.pyval("bool(getattr(ws.wifi, 'station_made', False) "
                   "or getattr(ws.wifi, 'driver_up', False))", strict=True):
        pytest.skip("WiFi came up this boot and its station keeps its internal "
                    "RAM; reboot the board and run the suite first")
    if not ble_at_boot and board.pyval(
            "bool(getattr(%s, 'available', False))" % _ble(board), strict=True):
        pytest.skip("BLE was started this boot; reboot the board first")
    free, largest = _internal_heap(board)
    print("\nWASM idle internal: free=%d largest=%d (module-free image: %d / %d)"
          % (free, largest, baseline[0], baseline[1]))
    assert free >= baseline[0] - WASM_IDLE_FREE_COST_MAX, (free, baseline)
    assert largest >= baseline[1] - WASM_IDLE_LARGEST_COST_MAX, (largest, baseline)
    return free, largest


def wasm_hello_runs_and_foreign_modules_are_refused(board, board_dir, paths):
    """The engine end to end: this build's key is the tool's, the hello module
    loads from the cart store and returns the core's cycle count on the run
    thread, and every module the key or the signature does not vouch for is
    refused before anything in it runs -- another chip's by its signature,
    which names the chip it was signed for."""
    from tools import wasm_module as wm
    chip = _wasm_chip(board_dir)
    assert board.pyval("__import__('moy_wasm').KEY", strict=True) == wm.key_tail(chip)
    r = wasm_run(board, paths["hello"], "step", (20000,))
    assert r["ok"], r["error"]
    assert r["value"] == WASM_STEP_20000, r
    assert r["loops"] == 1 and r["mismatches"] == 0, r
    assert r["wasm"] == wasm_modules(chip)[1], r["wasm"]
    assert 0 < r["stack_used"] < r["stack"], r
    print("\nWASM hello step(20000): load %d us, instantiate %d us, call %d us, "
          "stack %d of %d (%s), pool peak %d"
          % (r["load_us"], r["inst_us"], r["call_us"], r["stack_used"], r["stack"],
             "PSRAM" if r["stack_psram"] else "internal", r["pool_peak"]))
    for name, why in (("nokey", "refused: no moybyte.key"),
                      ("badformat", "refused: key mismatch 'format 0"),
                      ("badflags", "refused: key mismatch 'opt 2'"),
                      ("otherchip", "refused: bad signature"),
                      ("unsigned", "refused: unsigned module"),
                      ("tampered", "refused: bad signature")):
        r = wasm_run(board, paths[name], "step", (20000,))
        assert not r["ok"] and r["loops"] == 0, (name, r)
        assert r["error"].startswith(why), (name, r["error"])


def wasm_consent_lets_only_a_missing_signature_through(board, paths):
    """The engine with the cart's consent given (`allow_unsigned`, what
    app_perms.admits_unsigned hands a load of a cart granted "full_access"): a
    module with no signature loads and runs, its provenance key still
    checked -- an unsigned module keyed for another runtime is refused by
    the key -- and a module whose signature is present but does not verify
    is refused exactly as without it. The consent lets a missing signature
    through, nothing else."""
    r = wasm_run(board, paths["unsigned"], "step", (20000,), allow_unsigned=True)
    assert r["ok"], r["error"]
    assert r["value"] == WASM_STEP_20000, r
    for name, why in (("unsigned_badformat", "refused: key mismatch 'format 0"),
                      ("tampered", "refused: bad signature"),
                      ("otherchip", "refused: bad signature")):
        r = wasm_run(board, paths[name], "step", (20000,), allow_unsigned=True)
        assert not r["ok"] and r["loops"] == 0, (name, r)
        assert r["error"].startswith(why), (name, r["error"])


def wasm_misaligned_access_is_exact(board, paths):
    """The compilers emit an access whose alignment they cannot see at its own
    width, because the boards' cores take a misaligned load or store in
    hardware (native/moy_wasm/README.md, "Misaligned access"). The guard
    module sweeps misaligned loads and stores of every width across 72 KB of
    linear memory and counts the ones that read or wrote the wrong bytes."""
    r = wasm_run(board, paths["misaligned"], "check")
    assert r["ok"], r["error"]
    print("\nWASM misaligned sweep: %d wrong, call %d us" % (r["value"], r["call_us"]))
    assert r["value"] == 0, r


def wasm_saturating_conversions_are_exact(board, paths):
    """The compiler's float-to-int conversions give wasm's answer at every
    limit on this board's core -- on the ESP32-S3 the saturating ones to 32
    bits are TRUNC.S and a NaN check, which leans on what the core does past
    the int32 range, and every one to 64 bits calls a helper this firmware's
    runtime must resolve, or the module does not load (#229;
    native/moy_wasm/README.md, "Float-to-int conversions"). The guard module
    converts NaNs, the infinities and both ends of the range and counts the
    results that differ."""
    r = wasm_run(board, paths["conversions"], "check")
    assert r["ok"], r["error"]
    print("\nWASM float-to-int conversions: %d wrong" % r["value"])
    assert r["value"] == 0, r


# The internal-SRAM stack variant is attempted only when the heap's largest
# free block holds this many stacks: the variant takes a whole stack from the
# region WiFi, BLE and the display's DMA share, and a desk that has had its
# radios up this boot keeps a few KB there (about 7 KB on the T-Deck, measured
# 2026-09-25) -- not enough to try it without starving the board.
WASM_INTERNAL_STACK_ROOM = 2


def wasm_run_stack_placements(board, paths):
    """The run stack in PSRAM (the boards' setting, `moy_wasm.STACK`) and in
    internal SRAM: the same answer, what each costs the internal heap for the
    run, and how fast. The internal variant runs only when the internal heap
    has room for it (WASM_INTERNAL_STACK_ROOM stacks in one block); otherwise
    it is recorded as skipped with the free figures that decided it, the same
    on a fresh board and a warm one. Returns {psram: result or None}."""
    out = {}
    stack = board.pyval("__import__('moy_wasm').STACK[0]", strict=True)
    for psram in (True, False):
        if not psram:
            free, largest = board.pyval("__import__('moy_wasm').mem()[:2]",
                                        strict=True)
            if largest < WASM_INTERNAL_STACK_ROOM * stack:
                print("\nWASM stack internal: skipped -- internal free %d, "
                      "largest block %d, wants %d" % (
                          free, largest, WASM_INTERNAL_STACK_ROOM * stack))
                out[psram] = None
                continue
        r = wasm_run(board, paths["hello"], "step", (400000,), psram_stack=psram)
        assert r["ok"], r["error"]
        out[psram] = r
        print("\nWASM stack %s: step(400000) %d us, stack used %d, run cost "
              "internal %d" % ("PSRAM" if psram else "internal", r["call_us"],
                               r["stack_used"], r["sram_before"] - r["sram_min"]))
    if out[False] is not None:
        assert out[True]["value"] == out[False]["value"]
    return out


def wasm_runaway_runs_to_its_end(board, paths, n=400000000):
    """What terminate() can do (README.md, "Stopping a run"): it raises the
    exception in the instance, and AOT code reads it only when an import
    returns. The hello module's `spin` calls none, so it runs to its natural
    end and THEN reports the termination. This pins that answer; a fork that
    adds loop-edge checks changes it, and this is the test to update then."""
    ref = wasm_run(board, paths["hello"], "spin", (n,))
    assert ref["ok"], ref["error"]

    def _stop(b):
        b.drain(ref["call_us"] / 5e6)
        assert b.pyval("__import__('moy_wasm').terminate()", strict=True) is True

    r = wasm_run(board, paths["hello"], "spin", (n,), during=_stop)
    assert not r["ok"] and "terminated by user" in r["error"], r
    assert r["terminated"] is True
    # The stop lands a fifth of the way in, so a run cut there reads ~0.2 of
    # the reference and one that ran to its end ~1.0. The reference is ONE
    # run, and a busy desk slows one by a tenth and more (the Guition P4:
    # 841 ms against its usual 745, the terminated run 753), so the bound sits
    # between the two answers rather than at the reference's own noise.
    assert r["run_us"] >= 0.6 * ref["run_us"], (r["run_us"], ref["run_us"])
    return ref["call_us"], r["run_us"]


def wasm_lua_after_wasm_keeps_its_sram(board, paths):
    """Guard 3: a Lua cart run after a wasm run keeps the internal SRAM it had
    before one -- moycore's report says the same about PSRAM fallback as a
    control run just before the wasm run. A COMPARISON, never an absolute: a
    console whose radios have been up this boot already sits below the Lua
    floor (#158), so the control falls back by itself there and the question
    is only whether the wasm run changed the answer. Same on a fresh board and
    a warm one."""
    def lua_run():
        board.cmd("run sakura lua", wait_for="REMOTE run")
        board.drain(2.5)
        assert board.state().get("cart"), "the Lua cart did not start"
        board.leave_cart()
        board.drain(1.0)
        return board.state()["sram"]

    control = lua_run()
    r = wasm_run(board, paths["hello"], "step", (20000,), loops=5)
    assert r["ok"], r["error"]
    after = lua_run()
    print("\nWASM Lua sram before the wasm run %r, after %r" % (control, after))
    assert after["psram_fallback"] == control["psram_fallback"], (control, after)
    return control, after


def wasm_load_unload_under_flush_and_wifi(board, paths, loops=200):
    """Guard 4: load / key check / instantiate / call / unload, `loops` times
    over, while a cart animates every frame and the WiFi radio is up -- the
    cache sync at each load runs with the other core busy. Every pass must
    return the same cycle count (a stale instruction cache would not)."""
    board.cmd("py ws.spine.wifi_hold('dev')", wait_for="PY", timeout=20)
    try:
        board.cmd("run star", wait_for="REMOTE run")
        board.drain(2.5)
        assert board.state().get("cart"), "the animating cart did not start"
        seen = {}

        def _frames(b):
            seen["f0"] = b.state()["frames"]

        r = wasm_run(board, paths["hello"], "step", (20000,), loops=loops,
                     during=_frames)
        drew = board.state()["frames"] - seen["f0"]
        board.leave_cart()
        print("\nWASM %d load/unload passes under a live cart + WiFi: %d us, "
              "load %d..%d us, %d frames drawn meanwhile"
              % (r["loops"], r["run_us"], r["load_us"], r["load_us_max"], drew))
        assert r["ok"], r["error"]
        assert r["loops"] == loops and r["mismatches"] == 0, r
        assert r["value"] == WASM_STEP_20000, r
        assert drew > 0, "no frame drew while the loop ran"
        return r, drew
    finally:
        board.cmd("py ws.spine.wifi_release('dev')", wait_for="PY", timeout=20)


def wasm_low_water_with_radios_up(board, paths):
    """Guard 2: with WiFi and BLE up, a run takes at most WASM_RUN_SRAM_MAX of
    internal SRAM beyond what the idle desk already had (the heap's
    local-minimum monitor, started before the run's thread exists) -- a
    COMPARISON against the desk it ran on, never an absolute floor.

    Returned beside it: the low-water mark against moycore's internal-SRAM
    floor. On the S3 boards the console with both radios up already sits
    below that floor before any wasm runs (measured on a module-free image,
    #158), and WiFi is not meant to be on while a cart plays -- so the floor
    comparison is a fact about the console, reported, and the run's own cost is
    what this pins. A radio this started is stopped again: the board leaves
    with BLE as it found it."""
    ble_was_up = board.pyval("bool(getattr(%s, 'available', False))" % _ble(board),
                             strict=True)
    board.cmd("py ws.spine.wifi_hold('dev')", wait_for="PY", timeout=20)
    try:
        assert board.pyval("%s.start()" % _ble(board), timeout=30) is True
        board.drain(3.0)
        r = wasm_run(board, paths["hello"], "step", (20000,), loops=20)
        floor = board.pyval("__import__('moycore').sram_report()[2]", strict=True)
    finally:
        board.cmd("py ws.spine.wifi_release('dev')", wait_for="PY", timeout=20)
        if not ble_was_up:
            # The radio holds about 45 KB of internal RAM while it is up, and
            # left up it cost the next TLS download its memory (2026-10-02).
            board.pyval("%s.stop()" % _ble(board), timeout=30)
    if not rest_holders(board):
        assert station_up(board) is not True, "the station outlived the dev hold"
    assert r["ok"], r["error"]
    cost = r["sram_before"] - r["sram_min"]
    print("\nWASM with WiFi+BLE up: internal before %d, low-water %d (run cost "
          "%d), moycore floor %d -> %s the floor"
          % (r["sram_before"], r["sram_min"], cost, floor,
             "at or above" if r["sram_min"] >= floor else "BELOW"))
    assert cost <= WASM_RUN_SRAM_MAX, (cost, r)
    return r["sram_before"], r["sram_min"], floor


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
    assert board.pyexec(pc.HELPERS), "could not install the upload helpers"
    fresh = not board.pyval("ws._g['_ls'](%r)" % dest, timeout=30, strict=True)
    pc.push_files(board, {n: os.path.join(local, n) for n in names}, names,
                  dest, link)
    if fresh:
        mark_pushed(board, dest)


def _push_one_shot(board, board_dir, local, dest):
    """`_push_folder` for a fixture one check uses and no later one reads (a
    variant of the hello cart, the huge, newer and deep carts, the folder
    reader): when the test that pushed the previous ones is not the one
    pushing now, those are taken off the store first, so they never stack. A
    board whose store is the 2.7 MB tail of a 16 MB flash has no room for
    eleven of them beside the showcase."""
    import push_cart as pc
    test = os.environ.get("PYTEST_CURRENT_TEST", "").split(" ")[0]
    owner, dests = getattr(board, "_one_shots", (None, []))
    if owner != test and dests:
        pc.remove_folders(board, [d.rstrip("/").rsplit("/", 1)[-1] for d in dests])
        dests = []
    _push_folder(board, board_dir, local, dest)
    board._one_shots = (test, dests + [dest])


def push_fixture(board, title):
    """The seed cart `title` on the board's store for a check, where no image
    carries it (tools/gen_device_carts.in_image: a test fixture, or an
    official cart no store is seeded with): pushed from system_carts/ under
    its seed folder (`_push_folder`, which marks a folder the store did not
    hold, so the session's `give_store_back` removes it) and rescanned. A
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
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    tmp = tempfile.mkdtemp(prefix="moy_wasm_carts_")
    for name in WASM_CARTS:
        out = os.path.join(tmp, name + ".moy")
        wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / (name + ".moy")),
                        out, chips=(chip,))
        _push_folder(board, board_dir, out,
                     root.rstrip("/") + "/wasm_" + name + ".moy")
    board.pyval(RESCAN, timeout=60)
    titles = board.pyval("[c['title'] for c in ws.carts.all]", timeout=20,
                         strict=True)
    for title in WASM_CARTS.values():
        assert title in titles, "%s is not on the shelf after the push" % title
    return dict(WASM_CARTS)


# -- WASI commands in the shell (native/moy_wasm/moy_wasi.h) ---------------------------


def wasi_commands_run(board, board_dir):
    """WASI commands (native/moy_wasm/moy_wasi.h) through the serial face's
    shell: wasi-sdk's cat and Rust's wasm32-wasip1 hello, each built unchanged
    by its toolchain and carrying this chip's module, signed, and the probe
    with none, on the interpreter. Args, env, a pipe in and out, files in
    the user's folder, the exit code and a trap; a long run the door steps,
    the console's frames going on meanwhile, ended by `sh ^C` with 130; the
    Rust hello last, skipped where this machine has no rustc for
    wasm32-wasip1."""
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_wasi_")
    rust = wasm_cart.rust_wasip1()
    for name, chips in (("wasi_cat", (chip,)), ("wasi_probe", ()), ("wasi_hello", (chip,))):
        if name == "wasi_hello" and not rust:
            continue
        out = os.path.join(tmp, name + ".moy")
        wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / (name + ".moy")), out,
                        chips=chips)
        _push_folder(board, board_dir, out, root + "/" + name + ".moy")
    board.pyval(RESCAN, timeout=60)

    def runs(line, want):
        got = _sh(board, line, timeout=60)
        assert got == want, "%s -> %r" % (line, got)

    runs("cd; mkdir -p Documents; cd Documents; printf 'one\\ntwo\\n' > wasi.txt; wasi.cat/cat wasi.txt", (0, ["one", "two"]))
    runs("wasi.probe/probe args a b | wasi.cat/cat", (0, ["0=probe", "1=args", "2=a", "3=b"]))
    runs("wasi.cat/cat < wasi.txt | wasi.probe/probe stdin", (0, ["8 bytes 2 lines"]))
    runs("export WASI_ON=glass; wasi.probe/probe env WASI_ON", (0, ["glass"]))
    runs("wasi.probe/probe files",
         (0, ["size 14", "entry b.txt", "read two", "read three", "gone yes"]))
    runs("wasi.probe/probe clock", (0, ["since 2000 yes, slept yes"]))
    runs("wasi.probe/probe exit 3", (3, ["leaving with 3"]))
    st, out = _sh(board, "wasi.probe/probe trap", timeout=60)
    assert st == 134 and "unreachable" in " ".join(out), (st, out)
    # a long run is a job the door steps: the frame goes on while it sleeps
    # (its wait on the module's thread) and while it spins (an import a
    # loop), and the channel's Ctrl-C ends it with 130 (a raw 0x03 is the
    # serial ISR's KeyboardInterrupt while the console runs)
    for verb in ("sleep", "spin"):
        n0 = len(board.lines)
        board._write_line("sh wasi.probe/probe " + verb)
        time.sleep(1.5)
        f0 = board.state()["upcall_totals"][0]       # the console's frame upcalls
        time.sleep(1.0)
        assert board.state()["upcall_totals"][0] > f0, "the frame stopped under " + verb
        board._write_line("sh ^C")
        assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
    runs("wasi.probe/probe exit 3", (3, ["leaving with 3"]))    # its record went
    runs("rm wasi.txt", (0, []))
    if not rust:
        pytest.skip("no rustc with the wasm32-wasip1 target for the Rust hello")
    runs("wasi.hello/hello on glass", (0, ["hello from rust, 3 args", "on", "glass"]))

# -- native (ELF) commands in the shell (native/moy_elf/README.md) -------------------


def elf_commands_run(board, board_dir):
    """Native commands (native/moy_elf/README.md) through the serial face's
    shell: the SDK's hello and cat and the probe, built for this board's chip
    by tools/elf_cart.py (signed with the OTA key where this machine has it;
    an unsigned module runs too). Args, a pipe in and out, a file through
    redirections, env, exit codes, threads and a mutex; a module built
    against rows this console lacks refused; `sh ^C` ending a run the door
    steps with 130, the console's frames going on meanwhile; the SDK's C
    library through unmodified programs (head; the libc probe, whose stdout
    is the same program's built against this machine's glibc); netcat both
    ways with a socket on this machine, when the board's network reaches
    it (skipped, last, when it does not); what the loads cost
    (`moy_elf.load()`) printed for the ledger."""
    import json
    import shutil
    import subprocess
    import tempfile
    from tools import elf_cart, wasm_module
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = wasm_module.signing_key() is not None
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    fixtures = ROOT / "tests" / "fixtures" / "elf"
    for name in ("elf_hello", "elf_cat", "elf_probe", "elf_head", "elf_libc", "elf_nc"):
        out = os.path.join(tmp, name + ".moy")
        elf_cart.build(str(fixtures / (name + ".moy")), out, [chip], signed=signed)
        _push_folder(board, board_dir, out, root + "/" + name + ".moy")
    newer = os.path.join(tmp, "src_newer.moy")
    shutil.copytree(str(fixtures / "elf_hello.moy"), newer)
    with open(os.path.join(newer, "src", "main.c"), "w") as f:
        f.write('__asm__(".pushsection .moy.rows,\\"\\",@progbits\\n.4byte 4000\\n'
                '.popsection");\nint main(void) { return 0; }\n')
    with open(os.path.join(newer, "manifest.json")) as f:
        man = json.load(f)
    man["id"], man["title"] = "elf.newer", "Newer Native"
    with open(os.path.join(newer, "manifest.json"), "w") as f:
        json.dump(man, f)
    out = os.path.join(tmp, "elf_newer.moy")
    elf_cart.build(newer, out, [chip], signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_newer.moy")
    board.pyval(RESCAN, timeout=60)

    def runs(line, want):
        got = _sh(board, line, timeout=60)
        assert got == want, "%s -> %r" % (line, got)

    runs("elf.hello/hello on glass", (0, ["hello from a native module on glass"]))
    load = board.pyval("__import__('moy_elf').load()", strict=True)
    runs("cd; mkdir -p Documents; cd Documents; printf 'one\\ntwo\\n' > elf.txt; elf.cat/cat elf.txt", (0, ["one", "two"]))
    runs("printf 'x\\ny\\n' | elf.cat/cat | elf.cat/cat", (0, ["x", "y"]))
    runs("elf.cat/cat < elf.txt > elf2.txt; elf.cat/cat elf2.txt", (0, ["one", "two"]))
    runs("export ELF_ON=glass; elf.probe/probe env ELF_ON", (0, ["glass"]))
    runs("elf.probe/probe exit 3", (3, []))
    runs("elf.probe/probe threads", (0, ["count 4000", "joined 6"]))
    st, out = _sh(board, "elf.newer/newer", timeout=60)
    assert st == 126 and "needs a console update" in " ".join(out), (st, out)
    n0 = len(board.lines)
    board._write_line("sh elf.probe/probe sleep")
    time.sleep(1.5)
    f0 = board.state()["upcall_totals"][0]       # the console's frame upcalls
    time.sleep(1.0)
    assert board.state()["upcall_totals"][0] > f0, "the frame stopped while the command ran"
    # the channel's Ctrl-C for a parked run (a raw 0x03 is the serial ISR's
    # KeyboardInterrupt while the console runs)
    board._write_line("sh ^C")
    assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
    runs("elf.head/head -n 1 elf.txt", (0, ["one"]))
    args = "-a -b x -a op1 op2"
    # The probe's own status first: a probe that dies leaves an empty file,
    # which the cat alone would read as a clean run.
    st, got = _sh(board, "echo 'first line' | elf.libc/libc %s > elf3.txt 2> /dev/null; "
                  "echo $?; elf.cat/cat elf3.txt" % args, timeout=60)
    exe = os.path.join(tmp, "libc_native")
    subprocess.run(["cc", "-O1", "-w", "-o", exe,
                    str(fixtures / "elf_libc.moy" / "src" / "libc.c")], check=True)
    want = subprocess.run([exe] + args.split(), input=b"first line\n", capture_output=True,
                          check=True).stdout.decode().splitlines()
    assert (st, got) == (0, ["0"] + want), (st, got)
    runs("rm elf.txt elf2.txt elf3.txt", (0, []))
    stats = board.pyval("__import__('moy_elf').stats()", strict=True)
    assert stats[3] == 0, stats                  # no thread left running
    mem = board.pyval("__import__('moy_elf').mem()", strict=True)
    print("\nELF %s load: read %d us, check %d us, relocate %d us; internal free "
          "%d before, %d loaded, %d after; stats %r"
          % (chip, load[0], load[1], load[2], load[3], load[4], mem[0], stats))
    _elf_nc_both_ways(board)


def elf_umode_isolates(board, board_dir):
    """A P4 runs a native module in RISC-V U-mode, confined by PMP to its own
    memory (native/moy_elf/moy_umode.h): the FPU's lazy enable reaches it, its
    mappings outnumber the PMP's slots while three of its threads and the
    console's tasks take the core in turn, and every wild access -- a store
    into the console's memory, internal RAM or PSRAM, a jump into kernel
    text, a row handed a kernel pointer, an ecall past the table, a CSR, a
    stack run off its end -- ends the process alone with a fault record
    naming it, the console's frames going on."""
    import tempfile
    from tools import elf_cart, wasm_module
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = wasm_module.signing_key() is not None
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    out = os.path.join(tmp, "elf_wild.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_wild.moy"), out, [chip],
                   signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_wild.moy")
    board.pyval(RESCAN, timeout=60)
    assert board.pyval("__import__('moy_elf').umode() is not None", strict=True)

    def runs(line, want):
        got = _sh(board, line, timeout=120)
        assert got == want, "%s -> %r" % (line, got)

    runs("elf.wild/wild float 1000", (0, ["1000"]))
    runs("elf.wild/wild spin 20000 7", (0, ["ok 7"]))
    runs("elf.wild/wild spins 200000 11", (0, ["ok"]))
    psram = board.pyval("id(ws)", strict=True) & 0xffffffff
    sane = "type(ws).__name__"
    kind = board.pyval(sane, strict=True)
    wild = (("store 0x%x" % psram, 139, 7), ("store 0x4ff40000", 139, 7),
            ("load 0x4ff40000", 139, 5), ("jump 0x4ff00100", 139, 1),
            ("jump 0x40000100", 139, 1), ("row 0x4ff40000", 139, 0x200 | 3),
            ("ecall", 159, 0x100), ("csr", 132, 2), ("stack", 139, 7))
    for args, status, cause in wild:
        f0 = board.state()["upcall_totals"][0]
        st, got = _sh(board, "elf.wild/wild " + args, timeout=60)
        said = " ".join(got)
        assert st == status and "killed" in said and "survived" not in said, (args, st, got)
        last = board.pyval("__import__('moy_elf').faults()[0]", strict=True)
        assert last[2] == cause and "wild" in last[1], (args, last)
        assert board.pyval(sane, strict=True) == kind
        assert board.state()["upcall_totals"][0] > f0, "the frame stopped: " + args
    _elf_attacks(board, root, chip, signed)
    stats = board.pyval("__import__('moy_elf').stats()", strict=True)
    assert stats[3] == 0, stats


def _elf_healthy(board, what, f0=None):
    """After an attack: the heap intact (heap_caps_check_integrity_all), the
    console's task and every native thread with stack to spare, and the
    console's frames still going."""
    ok, vm_free, thr_free = board.pyval("__import__('moy_elf').check()", strict=True)
    assert ok, "the heap is corrupt after " + what
    assert vm_free > 512 and (thr_free is None or thr_free > 256), (what, vm_free, thr_free)
    if f0 is not None:
        assert board.state()["upcall_totals"][0] > f0, "the frame stopped: " + what


def _elf_attacks(board, root, chip, signed):
    """The P4's ELF isolation under attack (native/moy_elf/README.md,
    "Isolation"), each attack followed by _elf_healthy:

    - every pointer argument of every checked row (native/os_calls.json, by
      tools/gen_os_table.py into the fixture's rows.h) handed memory outside
      the process -- NULL, the kernel's, the console's PSRAM, another live
      process's mapping -- or a buffer straddling the end of the process's
      memory: each ends the process alone, SIGSEGV naming the row; every
      nullable one as NULL, and every counted one as a kernel pointer with a
      count of 0, answered;
    - every descriptor, thread, directory, mutex and mapping argument stale,
      foreign, junk or reused after its close: an error, never another's;
    - sp pointed at the kernel's memory, the console's and a sibling
      thread's stack, then a row, an illegal instruction and interrupts;
    - teardown: a process ended (exit, Ctrl-C) with its threads inside rows,
      a thread ending while the process's end runs, slots reused right after
      a reap, a service stopped over and over while its watch job runs.

    The suite runs one outside case and one straddle case per argument and a
    few teardown rounds; MOYBYTE_ELF_SWEEP=all runs every case and
    MOYBYTE_ELF_SOAK=N that many rounds."""
    mod = "%s/elf_wild.moy/main.%s.elf" % (root, chip)
    flags = 0 if signed else 2
    psram = board.pyval("id(ws)", strict=True) & 0xffffffff
    pid = 9461
    seq = board.pyval("__import__('moy_log').next()", strict=True)
    why = board.pyval("__import__('moy_elf').service(%r, %d, 'elf.wild', %d)" % (mod, pid, flags),
                      strict=True)
    assert why is None, why
    hold = None
    t0 = time.monotonic()
    while hold is None and time.monotonic() - t0 < 10:
        for r in board.pyval("[r[4] for r in __import__('moy_log').read(%d, 64) if r[3] == %d]"
                             % (seq, pid), strict=True):
            if r.startswith("hold "):
                hold = [int(v, 16) for v in r.split()[1:4]]
        time.sleep(0.2)
    assert hold is not None, "the holding service never said what it holds"
    f_map, f_thr, f_mtx = hold
    try:
        # the argument sweep
        f0 = board.state()["upcall_totals"][0]
        st, out = _sh(board, "elf.wild/wild cases 0x%x" % f_map, timeout=60)
        cases = [l.split() for l in out if l[:1].isdigit()]
        assert st == 0 and cases, out
        full = os.environ.get("MOYBYTE_ELF_SWEEP") == "all"
        # each argument once outside the process (its kind turning with the
        # row) and once across its memory's end
        pick, seen = [], {}
        for c, row, name, arg, bad in cases:
            n = seen.get((row, arg), 0)
            outside = bad in ("null", "kernel", "psram", "foreign")
            if full or bad == "mapend" or (outside and n == (int(row) + int(arg)) % 3):
                pick.append((c, name))
            seen[(row, arg)] = n + outside
        names = dict(pick)
        t1 = time.monotonic()
        for k in range(0, len(pick), 40):
            ids = " ".join(c for c, _n in pick[k:k + 40])
            st, out = _sh(board, "for c in %s; do elf.wild/wild sweep $c 0x%x 0x%x; "
                          "echo \"case $c $?\"; done" % (ids, psram, f_map), timeout=600)
            said = []
            for l in out:
                if l.startswith("case "):
                    _w, c, code = l.split()
                    text = " ".join(said)
                    assert code == "139" and "passed a row memory outside it (%s)" % names[c] \
                        in text and "survived" not in text, (c, names[c], code, said)
                    said = []
                else:
                    said.append(l)
        sweep_s = time.monotonic() - t1
        _elf_healthy(board, "the argument sweep", f0)
        for mode, want in (("nulls", "nulls "), ("zeros", "zeros ")):
            st, out = _sh(board, "elf.wild/wild " + mode, timeout=120)
            assert st == 0 and any(l.startswith(want) and l.endswith(" ok") for l in out), \
                (mode, st, out)
        _elf_healthy(board, "the NULL and empty arguments")

        # handles
        st, out = _sh(board, "cd; mkdir -p Documents; cd Documents; elf.wild/wild handles "
                      "0x%x 0x%x 0x%x" % (f_thr, f_mtx, f_map), timeout=180)
        assert (st, out[-1:]) == (0, ["handles ok"]), out
        st, out = _sh(board, "elf.wild/wild unmapped", timeout=60)
        assert st == 139 and "read outside its memory" in " ".join(out), (st, out)
        st, out = _sh(board, "elf.wild/wild load 0x%x" % f_map, timeout=60)
        assert st == 139 and "read outside its memory" in " ".join(out), (st, out)
        _elf_healthy(board, "the handle sweep")

        # stack pivots
        for target in (0x4ff40000, psram):
            for act, status, said in (("ecall", 139, "pivot ecall ok"), ("ill", 132, "illegal"),
                                      ("spin", 139, "wrote outside")):
                f0 = board.state()["upcall_totals"][0]
                st, out = _sh(board, "elf.wild/wild pivot 0x%x %s" % (target, act), timeout=60)
                assert st == status and said in " ".join(out), (target, act, st, out)
                _elf_healthy(board, "a pivot (%s) onto 0x%x" % (act, target), f0)
        st, out = _sh(board, "elf.wild/wild pivot 0 sib", timeout=60)
        assert (st, out) == (0, ["spun"]), out

        # teardown
        rounds = int(os.environ.get("MOYBYTE_ELF_SOAK", "4"))
        f0 = board.state()["upcall_totals"][0]
        st, out = _sh(board, "i=0; while [ $i -lt %d ]; do elf.wild/wild churn 40; "
                      "echo \"churn $?\"; i=$((i+1)); done" % (rounds * 5), timeout=60 + 10 * rounds)
        assert st == 0 and [l for l in out if l.startswith("churn")] == ["churn 3"] * rounds * 5, out
        for _ in range(rounds):
            n0 = len(board.lines)
            board._write_line("sh elf.wild/wild churn 0")
            assert board.wait_line("SH churning", 30) is not None, board.lines[n0:]
            time.sleep(0.3)
            board._write_line("sh ^C")
            assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
        _elf_healthy(board, "the churn", f0)
    finally:
        code = board.pyval("__import__('moy_elf').stop(%d)" % pid, strict=True)
    assert code == 0, code
    for i in range(rounds * 2):
        why = board.pyval("__import__('moy_elf').service(%r, %d, 'elf.wild', %d)"
                          % (mod, pid + 1 + i, flags), strict=True)
        assert why is None, why
        time.sleep(0.05 * (i % 4))
        code = board.pyval("__import__('moy_elf').stop(%d)" % (pid + 1 + i), strict=True)
        assert code in (0, 137), code
    _elf_healthy(board, "the services stopped while watched")
    print("\nELF attacks: %d sweep cases in %.1f s, %d teardown rounds"
          % (len(pick), sweep_s, rounds))


def _elf_nc_both_ways(board):
    """The SDK's netcat on the board against a socket on this machine: it
    dials one listening here, then listens for this machine to dial it. The
    board joins its kept network for the socket's "native" hold; a board
    whose network does not reach this machine skips."""
    import socket
    import threading
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))         # no packet: the route's own address
        here = probe.getsockname()[0]
    finally:
        probe.close()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 0))
    srv.listen(1)
    srv.settimeout(60)
    port = srv.getsockname()[1]
    heard = []
    peer = []

    def serve():
        try:
            conn, addr = srv.accept()
        except OSError:
            return
        peer.append(addr[0])
        with conn:
            data = b""
            while True:
                b = conn.recv(256)
                if not b:
                    break
                data += b
            heard.append(data)
            conn.sendall(b"world\n")

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    st, got = _sh(board, "echo hello | elf.nc/nc %s %d" % (here, port), timeout=90)
    srv.close()
    th.join(5)
    if not heard:
        pytest.skip("the board's network does not reach %s (%s: %r)" % (here, st, got))
    assert heard == [b"hello\n"] and (st, got) == (0, ["world"]), (heard, st, got)
    ip = peer[0]                # the radio's hold ended with nc: status() may read None
    lport = 7000 + os.getpid() % 1000
    answered = []

    def dial():
        t0 = time.monotonic()
        while time.monotonic() - t0 < 60:
            try:
                conn = socket.create_connection((ip, lport), timeout=5)
            except OSError:
                time.sleep(0.5)
                continue
            with conn:
                conn.sendall(b"pong\n")
                data = b""
                while True:
                    b = conn.recv(256)
                    if not b:
                        break
                    data += b
                answered.append(data)
            return

    th = threading.Thread(target=dial, daemon=True)
    th.start()
    st, got = _sh(board, "echo ping | elf.nc/nc -l -p %d" % lport, timeout=90)
    th.join(10)
    assert answered == [b"ping\n"] and (st, got) == (0, ["pong"]), (answered, st, got)
    held = board.state().get("wifi_held", [])
    assert not [h for h in held if h.split(":")[0] == "native"], held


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
    import json
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_wasm_app_")
    fixtures = ROOT / "tests" / "fixtures" / "wasm"
    for name, src in (("app_roles", "app_roles"), ("app_short", "app_roles"),
                      ("app_shell", "app_shell"), ("app_tree", "app_tree")):
        out = os.path.join(tmp, name + ".moy")
        wasm_cart.build(str(fixtures / (src + ".moy")), out, chips=(chip,))
        if name == "app_short":
            p = os.path.join(out, "manifest.json")
            with open(p) as f:
                man = json.load(f)
            man["title"] = APP_SHORT[1]
            man["moybyte"]["permissions"] = []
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
    """Remove the carts titled `titles` from the board's store as the console
    removes a cart (`push_cart.remove_folders`): what a test pushed, given
    back."""
    import push_cart as pc
    folders = board.pyval("[str(c['path']).rstrip('/').rsplit('/', 1)[-1] "
                          "for c in ws.carts.all if c['title'] in %r]"
                          % (list(titles),), timeout=20, strict=True)
    pc.remove_folders(board, folders)
    left = board.pyval("[c['title'] for c in ws.carts.all if c['title'] in %r]"
                       % (list(titles),), timeout=20, strict=True)
    assert not left, "still on the board after the delete: %r" % left


WASM_APPS = (APP_ROLES[1], APP_SHORT[1], APP_SHELL[1], APP_TREE[1])


def wasm_app_reaches_its_roles(board, root):
    """App Roles Wasm runs with its prefs and theme imports and no crossing of
    any class but the console's frame, each prefs row answered in C on the
    run's own task, none hopped to the VM's (moy_app.wasm_hops: rows of how
    "here" and hops, counted); the module one permission short is refused
    at load naming prefs_get; App Shell Wasm's verdict keeps the VM, naming its
    shell-served import. Leaves the desk as it found it."""
    hops0 = board.pyval("__import__('moy_app').wasm_hops()", strict=True)
    line = board.cmd("run %s" % APP_ROLES[1].lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") == APP_ROLES[1], st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        # The run's books hold no crossing but the console's own frame.
        play = st.get("play")
        assert play is not None and play["upcalls"][1:] == [0, 0, 0, 0, 0], play
    finally:
        board.leave_cart()
        board.drain(1.0)
    # The run's frames were the kernel's: its end healed the crash guard.
    strikes = board.pyval("ws.app_guard.strikes(ws.spine.app_cart_id(next(c for c in ws.carts.all "
                          "if c['title'] == %r)))" % APP_ROLES[1], strict=True)
    assert strikes == 0, "the run's end left %r strikes" % strikes
    hops1 = board.pyval("__import__('moy_app').wasm_hops()", strict=True)
    n, _us, _work, here = [b - a for a, b in zip(hops0, hops1)]
    assert here >= 2, "prefs.get and prefs.set were not answered here: %r -> %r" % (
        hops0, hops1)
    assert n == 0, "the run hopped to the VM: %r -> %r" % (hops0, hops1)
    print("\nWASM APP: %d rows answered here, %d hops" % (here, n))
    line = board.cmd("run %s" % APP_SHORT[1].lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        err = board.state().get("cart_error") or ""
        assert "moybyte.app.prefs_get" in err, err
    finally:
        board.leave_cart()
        board.drain(1.0)
    census = board.pyval("__import__('moy_play').census(%r)"
                         % (root + "/wasm_app_shell.moy"), strict=True)
    assert list(census) == ["wasm", False, "import moybyte.app.theme_set_variant"], census
    census = board.pyval("__import__('moy_play').census(%r)"
                         % (root + "/wasm_app_roles.moy"), strict=True)
    assert list(census) == ["wasm", True, "free"], census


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

# What a board's tier is to its page: the system canvas's w and h, whether the
# desk is the windowed WM's, the system font scale and the glass's diagonal
# (`panel_diagonal_in`, board.toml's [panel], which sizes the desk's chrome and
# so the work area a windowed app's canvas spans).
_TIER = ("(ws.sys_canvas.w, ws.sys_canvas.h, type(ws.wm).__name__ == 'WindowedWM', "
         "ws.sys_canvas.font_scale, ws.panel_diagonal_in)")


def app_tree_host_page(look, tier):
    """The fixture's pmem and its page's crc (_RUN_CRC) after its first frames
    on the host's WAMR in the board's look (theme, variant), its input in use
    (moy_ui.input(): the hints draw that input's keys) and its tier (the
    system canvas's w and h, whether the desk is the windowed WM's): the
    page the board's must equal."""
    import tempfile
    from runtime import host_app, wasm_host
    from tools import wasm_cart
    from ws_helpers import make_drv, open_cart, quiesce
    if not wasm_host.available():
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
    pm = list(ws.run.player.lua._run.pmem()[1])
    crc = eval(_RUN_CRC, {"ws": ws})
    ws.spine.exit()
    ui_draw.input_kind("keys")      # the host's own again
    return pm, crc


def wasm_app_draws_the_toolkit(board, root):
    """App Tree Wasm's UI tree page is drawn by the engine in the toolkit's
    widgets (sdk/include/moybyte/uitree.h): no row fails, the page's pixels
    are the host's run's, the run crosses into Python for nothing but the
    console's frame and the census keeps it VM-free. Leaves the desk and the
    look as it found them: the page runs under `known_look`, since the host's
    side is a seeded theme's and a saved `custom` is the board's own."""
    with known_look(board):
        _wasm_app_draws_the_toolkit(board, root)


def _wasm_app_draws_the_toolkit(board, root):
    _pm, host = app_tree_host_page(board.pyval(
        "(ws.look.theme_name, ws.look.theme_variant, __import__('moy_ui').input())",
        strict=True), board.pyval(_TIER, strict=True))
    pm_expr = ("(lambda a: (__import__('moycore').pmem_image(a), list(a))[1])"
               "(__import__('array').array('i', bytearray(1024)))")
    line = board.cmd("run %s" % APP_TREE[1].lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") == APP_TREE[1], st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        play = st.get("play")
        assert play is not None and play["upcalls"][1:] == [0, 0, 0, 0, 0], play
        pm = board.pyval(pm_expr, timeout=30, strict=True)
        assert pm[_UI_FAIL] == 0, "a uitree row answered -%d" % pm[_UI_FAIL]
        assert pm[_UI_FRAMES] > 0, pm
        got = board.pyval(_RUN_CRC, timeout=30, strict=True)
        assert got == host, "the page's crc %r, the host's %r" % (got, host)
        assert not board.state().get("cart_error")
    finally:
        board.leave_cart()
        board.drain(1.0)
    census = board.pyval("__import__('moy_play').census(%r)" % (root + "/wasm_app_tree.moy"),
                         strict=True)
    assert list(census) == ["wasm", True, "free"], census


def wasm_cart_fps(board, title, seconds=10.0, check=None):
    """Run `title` from the launcher, check it ticks with no error on the
    wasm runtime, and read its drawn fps off the PERF line over `seconds`
    (the first sample is the start and is dropped), under PERF DIAG.
    `check(board)` runs once the cart is up. Leaves the desk and the diag as
    it found them. Returns (median drawn fps, [every sample's (drawn,
    looped)])."""
    with perf_diag(board):
        return _wasm_cart_fps(board, title, seconds, check)


def _wasm_cart_fps(board, title, seconds, check):
    from runtime.perf_line import parse_perf
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        if check is not None:
            check(board)
        n0 = len(board.lines)
        board.drain(seconds)
        st = board.state()
        assert not st.get("cart_error"), st["cart_error"]
        slug = title.replace(" ", "_")
        got = [parse_perf(ln) for ln in board.perf_lines(n0)]
        samples = [g["fps"] for g in got if g.get("cart") == slug]
    finally:
        board.leave_cart()
        board.drain(1.0)
    assert len(samples) >= 3, "too few PERF samples under %s: %r" % (title, got)
    drawn = sorted(s[0] for s in samples[1:])
    median = drawn[len(drawn) // 2]
    print("\nWASM %s: drawn fps %s (median %s)" % (
        title, [s[0] for s in samples], median))
    return median, samples


def hello_read_its_greeting(board):
    """The hello cart's `read` crossed to the VM and back: its greeting's
    black band spans the text (8 pixels a character) only when the read
    returned the file's bytes; with nothing read it is 8 pixels wide and row 9
    at x=24 is the blit's gradient. The system notice an interpreted run
    shows ("RUNNING SLOWLY"), which the kernel's front draws centred over the
    top of the run's canvas, spans the band, so it is said again for no time
    and the band read from a frame drawn after it is down."""
    if board.pyval("ws.notice_up is not None", strict=True):
        board.pyval("ws.notices.notice(*ws.notice_up, ms=0)", strict=True)
        board.drain(0.5)
    px = board.pyval("(lambda b, i: b[i] | b[i + 1] << 8)"
                     "(ws.run.canvas._buf, 2 * (9 * ws.run.canvas.w + 24))", strict=True)
    black = board.pyval("ws.run.canvas._wire[0]", strict=True)
    assert px == black, "the greeting was not read: pixel %#06x" % px


def wasm_cart_holds_its_floor(board, title, floor, check=None):
    """The compiled cart presents at or above this board's pinned floor."""
    fps, _samples = wasm_cart_fps(board, title, check=check)
    assert fps >= floor, "%s drew %s fps, under the floor %s" % (title, fps, floor)
    return fps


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
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    cart = jet_cart.build(tempfile.mkdtemp(prefix="moy_jet_"), chips=(chip,),
                          config=config or None)
    _push_folder(board, board_dir, cart, root.rstrip("/") + "/jet_teapot.moy")
    board.pyval(RESCAN, timeout=60)
    titles = board.pyval("[c['title'] for c in ws.carts.all]", timeout=20,
                         strict=True)
    assert JET_TITLE in titles, "%s is not on the shelf after the push" % JET_TITLE
    return JET_TITLE


def jet_fps(board, seconds=10.0):
    """The showcase run uncapped from the launcher with `diag 1`: (median
    drawn fps, median render ms -- the cart's _draw, Jet's render and the
    blit565 and HUD over it). Leaves uncap and diag as it found them."""
    from runtime.perf_line import parse_perf
    # `state`'s uncap is the running cart's; the switch the next run takes is
    # `ws.uncap`, which is what `uncap` sets.
    uncap_was = bool(board.pyval("getattr(ws, 'uncap', False)", timeout=10))
    with perf_diag(board):
        board.cmd("uncap 1", wait_for="REMOTE uncap")
        n0 = len(board.lines)
        try:
            fps, _samples = wasm_cart_fps(board, JET_TITLE, seconds)
        finally:
            board.cmd("uncap %d" % uncap_was, wait_for="REMOTE uncap")
    slug = JET_TITLE.replace(" ", "_")
    render = sorted(g["render"] for g in map(parse_perf, board.perf_lines(n0))
                    if g.get("cart") == slug and g.get("render") is not None)
    ms = render[len(render) // 2] if render else None
    print("JET %s: drawn fps %s, render %s ms" % (board.expect_board, fps, ms))
    return fps, ms


def jet_holds_its_floor(board, board_dir, floor, **config):
    """The showcase in the mode `config` names presents at or above this
    board's pinned floor, uncapped. The cart stays installed, with the
    config.json it ships with."""
    jet_push(board, board_dir, **config)
    try:
        fps, _ms = jet_fps(board)
    finally:
        jet_push(board, board_dir)
    assert fps >= floor, "%s (%s) drew %s fps uncapped, under the floor %s" % (
        JET_TITLE, config or "as shipped", fps, floor)
    return fps


def _wasm_fixture_variant(board, board_dir, chip, title, slug, change=None,
                          signed=True, chips=None):
    """The hello cart built for `chip` under another title, its module
    signed unless `signed` is False, `change(folder)` applied, pushed as
    `wasm_<slug>.moy` and rescanned. `chips`, when given, overrides which
    chips get a module at all -- `()` builds a cart with none, main.wasm
    only."""
    import tempfile
    from tools import wasm_cart
    tmp = tempfile.mkdtemp(prefix="moy_wasm_%s_" % slug)
    out = os.path.join(tmp, slug + ".moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "hello.moy"), out,
                    chips=(chip,) if chips is None else chips, signed=signed)
    with open(os.path.join(out, "manifest.json")) as f:
        man = f.read().replace('"Hello Wasm"', '"%s"' % title)
    with open(os.path.join(out, "manifest.json"), "w") as f:
        f.write(man)
    if change is not None:
        change(out)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_" + slug + ".moy")
    board.pyval(RESCAN, timeout=60)


def _wasm_run_error(board, title):
    """Run `title` from the launcher and return the Player's cart_error."""
    board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    try:
        board.drain(2.0)
        return board.state().get("cart_error") or ""
    finally:
        board.leave_cart()
        board.drain(1.0)


def wasm_read_of_a_folder_reads_nothing(board, board_dir):
    """`read` of a name that is a folder in the cart reads as a missing file on
    the board's VFS route (moycore's read, through the store's gate): the
    Read Dir fixture writes the size query and a 16-byte read of its own src/
    folder, and the size query of its manifest, into pmem at _init."""
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_readdir_")
    out = os.path.join(tmp, "readdir.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "readdir.moy"), out,
                    chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_readdir.moy")
    board.pyval(RESCAN, timeout=60)
    size = os.path.getsize(os.path.join(out, "manifest.json"))
    pm = ("(lambda a: (__import__('moycore').pmem_image(a), list(a)[:3])[1])"
          "(__import__('array').array('i', bytearray(1024)))")
    got = []

    def _probe(b):
        got.append(b.pyval(pm, timeout=30, strict=True))
    _runs_clean(board, "Read Dir Wasm", check=_probe)
    assert got == [[0, 0, size]], got
    return got[0]


FILES_TITLE = "Files Wasm"
FILES_FOLDER = "wasm_files.moy"
_PMEM4 = ("(lambda a: (__import__('moycore').pmem_image(a), list(a)[:4])[1])"
          "(__import__('array').array('i', bytearray(1024)))")


def wasm_files_push(board, board_dir, fresh=True):
    """The Files Wasm fixture (tests/fixtures/wasm/wasm_files.moy, a compiled
    cart's writable files, moy-spec SPEC.md 16.12) built for this board's chip
    and pushed into the store; with `fresh`, the files it wrote before go, so
    its next run is a first turn."""
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_files_")
    out = os.path.join(tmp, FILES_FOLDER)
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / FILES_FOLDER), out,
                    chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_folder(board, board_dir, out, root.rstrip("/") + "/" + FILES_FOLDER)
    if fresh:
        board.pyval("ws.with_sd(lambda: __import__('moy_store_base')._rmtree("
                    "__import__('cart_files').folder_of(str(ws.carts_root) + '/' + %r))) or 1"
                    % FILES_FOLDER, timeout=30, strict=True)
    board.pyval(RESCAN, timeout=60)


def wasm_files_turn(board):
    """Run Files Wasm once and answer its report: [turn, failed checks, the
    failed checks' bits, paths listed under "saves/"]."""
    got = []

    def _probe(b):
        got.append(b.pyval(_PMEM4, timeout=30, strict=True))
    _runs_clean(board, FILES_TITLE, check=_probe)
    return got[0]


def wasm_written_files_outlive_the_session(board, board_dir):
    """A compiled cart's written files on the board's store, through moycore
    and runtime/carts/cart_files.py under the store's gate: the first run writes
    (over a shipped default, "Case" beside "case" -- which the T-Deck's FAT
    card must keep apart), the second run, a new session, finds every file
    and erases them. The reboot between the two is the on-glass pass's
    (`tools/board.py <board> reboot`); a suite keeps its one reset."""
    wasm_files_push(board, board_dir)
    first = wasm_files_turn(board)
    second = wasm_files_turn(board)
    assert (first, second) == ([1, 0, 0, 4], [2, 0, 0, 4]), (first, second)


TAMPERED_TITLE = "Tampered Wasm"


def _tampered_cart(board, board_dir, chip):
    def _tamper(folder):
        from tools import wasm_cart
        wasm_tamper(os.path.join(folder, wasm_cart.aot_name("main.wasm", chip)))

    _wasm_fixture_variant(board, board_dir, chip, TAMPERED_TITLE, "tampered",
                          _tamper)


def wasm_tampered_module_is_refused(board, board_dir):
    """A compiled cart whose module was changed after it was signed -- one byte
    of its provenance key -- is refused on the Player's panel before anything
    in it loads, and the desk comes back."""
    wasm_signing_key()
    _tampered_cart(board, board_dir, _wasm_chip(board_dir))
    err = _wasm_run_error(board, TAMPERED_TITLE)
    assert "refused: bad signature" in err, err
    return err


# -- an unsigned module's admission (moy_ota_admit_module) -------------------
#
# A compiled cart whose module carries no signature runs natively only when
# its consent grants "full_access" (app_perms.admits_unsigned; a cart pushed by
# hand has no consent record, so its manifest decides); without it the module
# is refused -- same as no module at all -- and the cart plays on the
# interpreter with the short notice (2026-09-30, "A cart survives its
# firmware").

UNSIGNED_TITLE = "Unsigned Wasm"
UNSIGNED_NATIVE_TITLE = "Unsigned Native Wasm"


def _asks_full_access(folder):
    path = os.path.join(folder, "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man.setdefault("moybyte", {}).setdefault("permissions", []).append("full_access")
    with open(path, "w") as f:
        json.dump(man, f)


def wasm_unsigned_cart_follows_its_consent(board, board_dir):
    """The hello cart with its module built unsigned: a cart that does not
    ask for "full_access" has the module REFUSED, same as an absent one, and plays
    on the interpreter with the short "isn't signed" notice; the same module
    in a cart that asks for "full_access" runs natively and reads its greeting,
    with no notice. A cart whose module was tampered with after signing is
    refused either way -- that is tamper evidence, not staleness."""
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    _wasm_fixture_variant(board, board_dir, chip, UNSIGNED_TITLE, "unsigned",
                          signed=False)
    _wasm_fixture_variant(board, board_dir, chip, UNSIGNED_NATIVE_TITLE,
                          "unsigned_native", change=_asks_full_access, signed=False)
    _tampered_cart(board, board_dir, chip)
    notice = _runs_on_interpreter(board, UNSIGNED_TITLE, cause="unsigned",
                                  check=hello_read_its_greeting)

    def _native_and_greets(b):
        hello_read_its_greeting(b)
        assert b.pyval("bool(ws.run.player.lua.interp)", strict=True) is False
    _runs_clean(board, UNSIGNED_NATIVE_TITLE, check=_native_and_greets)
    err = _wasm_run_error(board, TAMPERED_TITLE)
    assert "refused: bad signature" in err, err
    print("\nWASM unsigned cart: %r notice without \"native\", native with it"
          % (notice,))
    return notice


# -- a cart too big for the board (native/moy_wasm/README.md) --------------
#
# A compiled cart above what a board can fit is allowed, and the board refuses
# it at launch with a plain notice -- never an error panel, never a crash. The
# Player compares the cart's load footprint, by the engine's own sizing
# (`moy_wasm.footprint`), with the engine's PSRAM report before anything loads.

HUGE_TITLE = "Huge Wasm"


def wasm_fit(board, title):
    """((total, block), (free, largest)) the Player's fit check reads for
    the cart `title`: its footprint and this board's free PSRAM."""
    return board.pyval(
        "(lambda c, r: (r.footprint(c), r.memory()))"
        "([c for c in ws.carts.all if c['title'] == %r][0], ws.runtimes['wasm'])"
        % title, timeout=30, strict=True)


def _notice_on_launch(board, title, text=None):
    """Run `title` from the launcher and return the notice it opened -- the
    fit notice, or exactly `text` -- asserting it is a notice and not an
    error, and that nothing loaded."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.0)
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        notice = st.get("notice") or ""
        if text is not None:
            assert notice == text, notice
        else:
            assert notice.startswith(title + " needs ") and " MB " in notice, notice
        assert board.pyval("ws.run.player.lua is None", strict=True) is True
        return notice
    finally:
        board.leave_cart()
        board.drain(1.0)


def _runs_clean(board, title, check=None):
    """`title` runs from the launcher with no error and no notice."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        if check is not None:
            check(board)
    finally:
        board.leave_cart()
        board.drain(1.0)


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
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_stuck_")
    out = os.path.join(tmp, "stuck.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "stuck.moy"), out,
                    chips=(chip,))
    _push_folder(board, board_dir, out, root + "/wasm_stuck.moy")
    _push_folder(board, board_dir, str(ROOT / "tests" / "fixtures" / "stuck_lua.moy"),
                 root + "/stuck_lua.moy")
    board.pyval(RESCAN, timeout=60)


def a_stuck_run_is_ended(board, runtime):
    """`runtime`'s stuck fixture, run from the launcher: within the budget
    and a poll its frame is ended, the run reads as raised with the stuck
    words -- a Lua run's on the line it was on -- and the board answers and
    runs a cart after it. Returns the error text."""
    title = STUCK[runtime][0]
    board.pyval("__import__('moy_play').watch(%d)" % STUCK_BUDGET_MS, strict=True)
    try:
        line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            board.drain(STUCK_BUDGET_MS / 1000.0 + 3.0)
            st = board.state()
            err = st.get("cart_error") or ""
            assert st.get("cart") == title, st.get("cart")
            assert "stuck: one frame ran over 2 s" in err, st
            if runtime == "lua":
                assert "cart:7:" in err or "cart:8:" in err, err
            info = board.pyval("__import__('moy_play').info()", strict=True)
            assert info[14] is True, info
            print("\nSTUCK %s: %r" % (runtime, err))
        finally:
            board.leave_cart()
            board.drain(1.0)
    finally:
        board.pyval("__import__('moy_play').watch(0)", strict=True)
    _runs_clean(board, "Sakura Lua")
    return err


# -- a Lua app on the UI tree (runtime/run/uitree.lua, native/moy_uitree) ------
#
# Tree Form (tests/fixtures/uitree_lua/form.moy): the layer the image freezes
# (uitree_lua.py, tools/uitree_lua_freeze.py) lowers its page of rows, a field
# and an action into the C engine; A on the focused Add one fires the action
# in the engine, and its Lua handler counts the presses in pmem cell 0.

TREE_FORM = "Tree Form"
_TREE_FORM_PMEM = ("(lambda p: (p.lua.flush_pmem(), ws.run.project.pmem.cells[0])[1])"
                   "(ws.run.player)")


def tree_form_push(board, board_dir):
    """Tree Form into the store, rescanned."""
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, str(ROOT / "tests" / "fixtures" / "uitree_lua" / "form.moy"),
                 root + "/tree_form.moy")
    board.pyval(RESCAN, timeout=60)


def a_lua_tree_app_runs_on_the_engine(board, presses=3):
    """Tree Form runs from the launcher with no error, and each A it is given
    fires Add one: pmem cell 0 counts `presses`."""
    def press(b):
        assert b.pyval(_TREE_FORM_PMEM, strict=True) == 0
        for _ in range(presses):
            b.pyval("ws.input.set_held('a', True)", strict=True)
            b.drain(0.4)
            b.pyval("ws.input.set_held('a', False)", strict=True)
            b.drain(0.4)
        assert not b.state().get("cart_error")
        got = b.pyval(_TREE_FORM_PMEM, strict=True)
        assert got == presses, "%d presses of Add one counted %r" % (presses, got)
    _runs_clean(board, TREE_FORM, press)


# -- the timed lanes (native/moy_wasm/moy_wasm_session.h, the P4s) -------------
#
# lanes.moy's moy_audio fills the render-ahead ring and its moy_timer asks for
# every millisecond; lanes_runaway.moy's moy_audio spins after its 200th call,
# which the deadline monitor strikes, muting the ring, while the timer lane
# and the cart run on. Each runs AOT (its module built for this board's chip)
# and interpreted (a copy with none).

LANES = {("aot", False): "Lanes Wasm", ("aot", True): "Lanes Runaway Wasm",
         ("interp", False): "Lanes Interp", ("interp", True): "Lanes Runaway Interp"}


def lanes_carts_push(board, board_dir):
    """The four lanes carts into the store, rescanned."""
    import json
    import shutil
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_lanes_")
    for name in ("lanes", "lanes_runaway"):
        out = os.path.join(tmp, name + ".moy")
        wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / (name + ".moy")), out,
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


def timed_lanes_run(board, tier, runaway):
    """The lanes cart for `tier` ("aot" or "interp"), run for three seconds:
    both lanes ran, the timer near its asked-for rate and the audio lane
    keeping the ring fed -- or, for the runaway, the audio lane struck at its
    deadline with the ring muted while the timer lane and the cart run on.
    Returns moy_wasm.tlanes()."""
    title = LANES[(tier, runaway)]
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(3.0)
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        lanes = board.pyval("__import__('moy_wasm').tlanes()", strict=True)
        ring = board.pyval("__import__('moy_audio').snd_counts()", strict=True)
        print("\nLANES %s%s: %r ring %r" % (tier, " runaway" if runaway else "", lanes, ring))
        audio, timer = lanes
        assert audio[1] and timer[1], lanes
        assert timer[2] > 1000 and not timer[5], timer
        if runaway:
            assert audio[5] and audio[6].startswith("deadline"), audio
            assert audio[2] == 200 and ring[4] is False, (audio, ring)
        else:
            assert audio[3] > 22050 and not audio[5], audio
            assert ring[4] is True and ring[5] == 512, ring
        return lanes
    finally:
        board.leave_cart()
        board.drain(1.0)


INTERP_NOTICE_TITLE = "RUNNING SLOWLY"
# The sub-line by cause (runtime/run/player.py's INTERP_NOTICE_SUB, duplicated
# here because this file drives a real board over serial rather than
# importing the runtime): "missing" covers no module for this console at
# all, one built for another chip, and one left over from an older format --
# every one of those is simply the wrong file name to this console, so the
# Player cannot tell them apart and shows the same "missing" line; a
# module that matched this console's name but carried no signature, its cart
# not granted "full_access", is "unsigned"; one whose load stopped on a helper
# this firmware does not register is "firmware". The words are the shell's
# strings (`slow.<cause>`, native/moy_spine/strings/en.json).
INTERP_NOTICE_SUB = {c: json.loads((ROOT / "native" / "moy_spine" / "strings" / "en.json")
                                   .read_text())["strings"]["slow." + c]
                     for c in ("missing", "unsigned", "firmware")}


def _runs_on_interpreter(board, title, check=None, cause="missing"):
    """`title` runs clean (no blocking notice, no error) AND landed on the
    interpreter tier: `ws.run.player.lua.interp` is true and the short system
    notice (`runtime/shell/console_notices.py`'s `_draw_notice`, the "MOYBYTE
    UPDATED" banner, never the achievement toast) named it with the sub-line
    `cause` says, exactly the same as a cart with no module at all
    (native/moy_wasm/README.md, "A cart survives its firmware",
    2026-09-30). Returns the notice (title, sub)."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        assert board.pyval("bool(ws.run.player.lua.interp)", strict=True) is True
        notice = board.pyval("list(ws.notice_up[:2]) if ws.notice_up else None",
                             strict=True)
        assert notice == [INTERP_NOTICE_TITLE, INTERP_NOTICE_SUB[cause]], notice
        if check is not None:
            check(board)
        return notice
    finally:
        board.leave_cart()
        board.drain(1.0)


def wasm_par_matches_items_in_order(board, lanes=1, seconds=5.0):
    """The Par Wasm fixture from the launcher (tests/fixtures/wasm/par.moy):
    each frame it hands par eight items, runs the same eight in order itself
    and counts the bytes that differ, the items that did not get their own
    stack pointer and the frames after which the caller's did not come back
    -- all 0 over every frame, with this board's `lanes` lanes having run
    items beside the calling core (moy_wasm.lanes(): work handed over, and
    not all of it taken back unstarted). Returns (frames, [lane stats])."""
    pm = ("(lambda a: (__import__('moycore').pmem_image(a), list(a)[:5])[1])"
          "(__import__('array').array('i', bytearray(1024)))")
    got = {}

    def _probe(b):
        b.pyval("__import__('moy_wasm').lanes()", timeout=30, strict=True)
        b.drain(seconds)
        got["pm"] = b.pyval(pm, timeout=30, strict=True)
        got["lanes"] = b.pyval("__import__('moy_wasm').lanes()", timeout=30, strict=True)
    _runs_clean(board, WASM_CARTS["par"], check=_probe)
    diff, frames, bad_sp, bad_caller = got["pm"][:4]
    assert frames >= 10, got
    assert (diff, bad_sp, bad_caller) == (0, 0, 0), got
    stats = got["lanes"]
    assert len(stats) == lanes, stats
    for jobs, taken_back, _wait, run_us in stats:
        assert jobs > taken_back and run_us > 0, stats
    print("\nPAR %s: %d frames, lanes %s" % (board.expect_board, frames, stats))
    return frames, stats


def wasm_too_big_cart_opens_the_notice(board, board_dir):
    """The huge fixture declares 40 MB of linear memory, more than any board
    has: launching it opens the fit notice -- naming the cart, what it needs
    and what this board has free -- where an error panel used to be, and the
    board stays healthy: the hello cart runs after it and reads its greeting,
    the file-read path the loader fix is guarded by. Returns (notice, need,
    have)."""
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_huge_")
    out = os.path.join(tmp, "huge.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "huge.moy"), out,
                    chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_huge.moy")
    board.pyval(RESCAN, timeout=60)
    need, have = wasm_fit(board, HUGE_TITLE)
    assert need[0] > have[0], (need, have)
    notice = _notice_on_launch(board, HUGE_TITLE)
    print("\nWASM fit notice: %r (footprint %r, free %r)" % (notice, need, have))
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return notice, need, have


# -- a cart built for a newer console --------------------------------------------
#
# A compiled cart importing a name this board's import table lacks is refused
# at launch with a plain notice naming it -- never a load error, never a trap
# when the cart first calls it. The Player holds the module's imports to the
# engine's table (`moycore.wasm_table`) before anything loads.

NEWER_TITLE = "Newer Wasm"
NEWER_NOTICE = "It uses later. Update in Settings, then try again."


def wasm_newer_cart_opens_the_notice(board, board_dir):
    """The newer fixture imports `later`, which no console's table has:
    launching it opens the newer-console notice naming it, and the board
    stays healthy: the hello cart runs after it and reads its greeting. It
    carries no module for the chip -- nothing would load it. Returns the
    notice."""
    import tempfile
    from tools import wasm_cart
    tmp = tempfile.mkdtemp(prefix="moy_wasm_newer_")
    out = os.path.join(tmp, "newer.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "newer.moy"), out)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_newer.moy")
    board.pyval(RESCAN, timeout=60)
    missing = board.pyval(
        "ws.runtimes['wasm'].missing([c for c in ws.carts.all if c['title'] == %r][0])"
        % NEWER_TITLE, timeout=30, strict=True)
    assert missing == ["later"], missing
    notice = _notice_on_launch(board, NEWER_TITLE, NEWER_NOTICE)
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return notice


# -- a cart that runs out of native stack ------------------------------------
#
# A compiled cart's native stack is its session thread's own, and the AOT
# code checks it at every entry against the boundary the session handed the
# runtime (native/moy_wasm/README.md). A trap there names the numbers the
# check compared (modmoy_wasm.c's stack_note), so one that should not have
# fired says why.

DEEP_TITLE = "Deep Wasm"
STACK_NOTE = re.compile(r"native stack overflow \[stack 0x[0-9a-f]+\+(\d+) bound \+(\d+) "
                        r"set \+(\d+) free (\d+) frame (\d+) (here|elsewhere)\]")
STACK_GUARD = 2048          # modmoy_wasm.c's MOY_WASM_STACK_GUARD


def wasm_deep_recursion_traps_with_its_numbers(board, board_dir):
    """The deep fixture recurses without end on its second frame: the native
    stack check traps it -- "native stack overflow", never a real overflow --
    and the trap says the env held the boundary it was handed, the guard above
    the session thread's stack, and was entered on that thread. The board
    stays healthy: the hello cart runs after it and reads its greeting.
    Returns the note's numbers."""
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_deep_")
    out = os.path.join(tmp, "deep.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "deep.moy"), out,
                    chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_deep.moy")
    board.pyval(RESCAN, timeout=60)
    err = _wasm_run_error(board, DEEP_TITLE)
    m = STACK_NOTE.search(err)
    assert m, err
    shift, bound, given, free, frame = (int(g) for g in m.groups()[:5])
    assert bound == given == STACK_GUARD, err
    assert m.group(6) == "here", err
    assert shift < STACK_GUARD and frame < STACK_GUARD, err
    print("\nWASM deep recursion: %r" % err)
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return shift, bound, given, free, frame


DEEP_INIT_TITLE = "Deep Init"
DEEP_INIT_FOLDER = "wasm_deep_init.moy"


def _deep_init_push(board, board_dir):
    """Deep Init (tests/fixtures/wasm/deep_init.moy: Deep Wasm's recursion in
    _init) built for this board's chip and pushed; the cart's path on the
    board. Its written "inits" outlives the push (cart_files.py)."""
    import tempfile
    from tools import wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_deep_init_")
    out = os.path.join(tmp, "deep_init.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "deep_init.moy"), out,
                    chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/" + DEEP_INIT_FOLDER)
    board.pyval(RESCAN, timeout=60)
    return root + "/" + DEEP_INIT_FOLDER


def _deep_init_inits(board, path):
    """How many times Deep Init's _init has run: the byte in its written
    "inits" (mod 256), 0 before it was ever written."""
    board.pyexec("def _deep_inits(p):\n"
                 "    try:\n"
                 "        with open(p, 'rb') as f:\n"
                 "            return f.read(1)\n"
                 "    except OSError:\n"
                 "        return b''\n", strict=True)
    got = board.pyval("ws.with_sd(lambda: ws._g['_deep_inits'](__import__('cart_files')"
                      ".folder_of(%r) + '/inits'))" % path, timeout=30, strict=True)
    return got[0] if got else 0


def _assert_stack_trap(err):
    assert "native stack overflow" in err and STACK_NOTE.search(err), err
    assert "wasm_open wants" not in err and "operand stack" not in err, err


def wasm_init_trap_is_the_carts_own_error(board, board_dir, stopped=False):
    """Deep Init traps in _init, after its module loaded: the trap is the
    cart's own error -- "native stack overflow" with the note the stack check
    names its numbers in -- never a retry on the interpreter, which would run
    _init a second time or be refused by the session still open. Its written
    "inits" counts one more run. With `stopped`, the run is the S3s' with the VM down
    (`vmstop force`, native/moy_play/moy_play_stop.c), whose panel the board
    prints as "STOP error:" and the dev channel's `end` releases. The hello
    cart runs after it. Returns the error."""
    import time
    path = _deep_init_push(board, board_dir)
    before = _deep_init_inits(board, path)
    if not stopped:
        err = _wasm_run_error(board, DEEP_INIT_TITLE)
    else:
        line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
        assert line is not None and "force" in line, line
        n0 = len(board.lines)
        ended = False
        try:
            line = board.cmd("run %s" % DEEP_INIT_TITLE.lower(), wait_for="REMOTE run",
                             timeout=30)
            assert line is not None and DEEP_INIT_TITLE in line, line
            said = None
            end = time.time() + 60
            while said is None and time.time() < end:
                said = next((ln for ln in board.lines[n0:] if "STOP error:" in ln), None)
                if said is None:
                    board.drain(0.2)
            assert said is not None, "the stop never said its error"
            err = said.split("STOP error:", 1)[1].strip()
            # the panel waits with the VM down; the kernel's `state` names it,
            # and the dev channel's `end` releases it and brings the VM back
            st = board.state()
            assert st.get("screen") == "panel" and st.get("vm") is False, st
            assert st["run"]["vm_down"] is True, st
            board.cmd("end", wait_for="REMOTE end", retry=False)
            ended = _said_since(board, n0, "STOP 1/1 ended", 30)
            assert ended, "the run never ended"
            _desk_back(board)
        finally:
            if not ended and not _said_since(board, n0, "STOP 1/1 ended", 0):
                board.ser.write(b"\x03")
                board.ser.flush()
                board.wait_line("STOP 1/1 ended", 30)
                _desk_back(board)
            board.cmd("vmstop need", wait_for="REMOTE vmstop")
    _assert_stack_trap(err)
    assert _deep_init_inits(board, path) == (before + 1) % 256, err
    print("\nWASM init trap%s: %r" % (" (VM down)" if stopped else "", err))
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return err


# -- Doom, built by the recipe (experiments/wasm_aot/doom/build_cart.py) --------
#
# Opt-in by construction: the cart links GPL code and carries the shareware
# WAD, so it is never in the repository or in CI, and these skip, saying so,
# until the developer has built it. What they hold: the cart runs from the
# launcher, the frame Doom renders at each named gametic is the frame the
# host renders there (frames.py; the attract loop's transitions excluded by
# name), and the run's median drawn fps holds the floor a suite pins.

DOOM_TICS = 3000


def _doom():
    import importlib.util
    path = ROOT / "experiments" / "wasm_aot" / "doom" / "frames.py"
    spec = importlib.util.spec_from_file_location("doom_frames", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not os.path.isfile(os.path.join(mod.CART, "main.wasm")):
        pytest.skip("the recipe's Doom cart is not built (python3 experiments/"
                    "wasm_aot/doom/build_cart.py): doomgeneric and the WAD are "
                    "never in the repository or CI")
    return mod


_DOOM_HOST = {}


def doom_host_crcs(tics=DOOM_TICS):
    """The host run's frame CRCs, once per session."""
    frames = _doom()
    if tics not in _DOOM_HOST:
        _DOOM_HOST[tics] = frames.host_crcs(tics=tics)[0]
    return _DOOM_HOST[tics]


def doom_push(board, board_dir):
    """The recipe's cart into the store as doom.moy with one module: this
    chip's, for this tree's format and the cart's own main.wasm -- the
    recipe's when it is that, else one compiled and signed here. Whatever
    else doom.moy held (a Get Carts install's module, say) is gone after
    the push (`push_cart.push_files`). `_push_folder` -> `push_file_raw`
    reads the already-current hash in pieces (`push_cart.HELPERS`), so the
    4 MB WAD is left out when it is current the same way any other file is
    -- no second copy of that check here."""
    import shutil
    import tempfile
    from tools import wasm_cart, wasm_module
    frames = _doom()
    key = wasm_signing_key()
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_doom_")
    local = os.path.join(tmp, "doom.moy")
    shutil.copytree(frames.CART, local)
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
            current = wasm_module.key_matches(f.read(), wasm, chip)
    if not current:
        wasm_module.build(wasm, chip, module, sign_with=key)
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
    return frames


# A file doom1.wad's size (4196020 bytes): what regressed "the board did not
# arm the raw upload (no reply)" -- push_cart's already-current check read a
# file that size whole instead of in pieces, long past `cmd`'s 30s wait, whose
# retry then queued a second whole read behind the first and starved the
# `recv` meant to arm the upload right after. On a throwaway cart folder,
# never doom.moy, so an installed Doom is never put at risk here. Pushing the
# file once (there is nothing on the board under this name, so this is this
# test's "changed") and once more unchanged exercises both sides. The send is
# the store's pace -- about a minute for 4MB on a P4's flash, seconds on an SD
# card -- and the skip is one hash on the board.
BIG_PUSH_NAME = "_bigpush.moy"
BIG_PUSH_SIZE = 4196020


def big_push_skips_when_current_and_sends_when_changed(board, board_dir):
    """Push BIG_PUSH_SIZE bytes to a throwaway cart, confirm the board's own
    hash agrees, then push the SAME bytes again and confirm nothing goes back
    over the wire. Returns (send_s, skip_s). Removes the throwaway cart
    whether this passes or raises."""
    import hashlib
    import shutil
    import tempfile
    import time
    import push_cart as pc
    from tools import board_config

    tmp = tempfile.mkdtemp(prefix="moy_bigpush_")
    local = os.path.join(tmp, BIG_PUSH_NAME)
    os.mkdir(local)
    path = os.path.join(local, "big.bin")
    data = bytes((i * 2654435761 + 1) % 256 for i in range(BIG_PUSH_SIZE))
    with open(path, "wb") as f:
        f.write(data)

    ser = board_config.load(board_dir)["serial"]
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    dest = root.rstrip("/") + "/" + BIG_PUSH_NAME
    file_dest = dest + "/big.bin"
    try:
        link = pc.raw_link(board, ser)
        assert board.pyexec(pc.HELPERS), "could not install the upload helpers"
        board.pyval("ws._g['_mkdirs'](%r)" % [dest])

        t0 = time.time()
        assert pc.push_file_raw(board, path, file_dest, link) is True, (
            "a file with nothing on the board under its name must be sent")
        send_s = time.time() - t0
        want = hashlib.sha256(data).hexdigest()[:12]
        got = board.pyval("ws._g['_sha'](%r)" % file_dest, timeout=60,
                          strict=True)
        assert got == want, (got, want)

        t0 = time.time()
        assert pc.push_file_raw(board, path, file_dest, link) is False, (
            "an unchanged big file must be skipped, not resent")
        skip_s = time.time() - t0
        assert skip_s < 20, (
            "the already-current check took %.1fs: it read the file whole "
            "again instead of in pieces" % skip_s)
    finally:
        board.pyexec("""
import os
try: os.remove(%r)
except Exception: pass
try: os.rmdir(%r)
except Exception: pass
""" % (file_dest, dest))
        shutil.rmtree(tmp, ignore_errors=True)
    return send_s, skip_s


def doom_frames_match_the_host(board, board_dir, tics=DOOM_TICS, short=None,
                               pushed=None, floor=None):
    """Doom from the launcher, WiFi off, until gametic `tics`: every frame CRC
    the board records at a named gametic is the host's, outside the named
    transitions, and the median drawn fps over the run is at least `floor`
    when one is given. Returns (median drawn fps, compared, excluded).
    `short` is the reason a board's cart-runtime reserve cannot hold the
    cart, which skips it -- the floor verdict, stated where the board's suite
    calls this. `pushed` is doom_push's answer when the caller has already
    pushed."""
    import time
    from runtime.perf_line import parse_perf
    if short:
        pytest.skip(short)
    frames = pushed or doom_push(board, board_dir)
    need, have = wasm_fit(board, "Doom")
    print("\nDOOM fit: footprint %r, free %r" % (need, have))
    host = doom_host_crcs(tics)
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    pm = ("(lambda a: (__import__('moycore').pmem_image(a), list(a))[1])"
          "(__import__('array').array('i', bytearray(1024)))")
    with perf_diag(board):             # its fps is read off PERF
        line = board.cmd("run doom", wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            board.drain(5.0)
            n0 = len(board.lines)
            end = time.time() + tics / 35.0 * 3 + 60
            while True:
                st = board.state(timeout=30)
                assert st.get("cart") == "Doom", st.get("cart")
                assert not st.get("cart_error"), st["cart_error"]
                assert not st.get("notice"), st["notice"]
                img = board.pyval(pm, timeout=30, strict=True)
                if img[frames.PM_GAMETIC] >= tics:
                    break
                assert time.time() < end, "gametic %d of %d" % (img[frames.PM_GAMETIC], tics)
                board.drain(5.0)
            got = [parse_perf(ln) for ln in board.perf_lines(n0)]
        finally:
            board.leave_cart()
            board.drain(1.5)
    assert not frames.error(img), frames.error(img)
    mine = frames.crcs(img)
    compared, skipped = [], []
    for tic, crc in sorted(host.items()):
        why = frames.excluded(tic)
        if why:
            skipped.append((tic, why))
            continue
        assert mine.get(tic) == crc, "gametic %d: board %08x, host %08x" % (
            tic, mine.get(tic, 0), crc)
        compared.append(tic)
    drawn = sorted([g["fps"][0] for g in got if g.get("cart") == "Doom"][1:])
    fps = drawn[len(drawn) // 2] if drawn else None
    print("\nDOOM frames: %d gametics match the host, excluded %r; drawn fps %s"
          % (len(compared), skipped, drawn))
    assert compared, "no gametic compared"
    if floor is not None:
        assert fps is not None and fps >= floor, (
            "Doom drew %s fps over the run, under the floor %s" % (fps, floor))
    return fps, compared, skipped


# A compiled cart's frame to the glass from its own memory (moy_fold.h's frame
# fold, on the banded boards). The proof re-arms the fold, between two frames,
# over the copy of the last frame the flush was handed, writes the composite
# that frame makes into the back buffer in Python -- black, then every pixel
# through the frame's own palette or byte swap -- and has the panel module
# synthesize every band from the fold and compare it with the same band
# gathered from that buffer (`fold_test`): 0 differing bytes, on the chip.

_FRAME_FOLD_PROOF = """
def _ff_proof():
    import moy_alloc
    cf = ws.run.cart_frame
    comp = ws.comp
    gc = ws.run.canvas
    gw = gc.w
    gh = gc.h
    fmt = cf.fmt
    ox, oy, scale = ws.wm.viewport()
    fbw, fbh = comp.size()
    comp.fold_fence()
    comp.snap_fence()
    n = gw * gh * (1 if fmt == 2 else 2)
    frame = memoryview(cf._scratch)[cf.kept_off:cf.kept_off + n]
    scr = moy_alloc.alloc(len(cf._scratch), moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
    back = comp._back
    fb = comp._fbs[back]
    try:
        comp.frame_fold(frame, fmt, cf.lut if fmt == 2 else None, scr, gw, gh,
                        0, 0, gw, gh, ox, oy, scale, None, None)
        comp.snap_fence()
        z = bytes(2 * fbw)
        for y in range(fbh):
            fb[2 * fbw * y:2 * fbw * (y + 1)] = z
        lut = cf.lut
        row = bytearray(2 * gw * scale)
        for y in range(gh):
            if fmt == 2:
                for x in range(gw):
                    v = lut[frame[y * gw + x]]
                    for s in range(scale):
                        i = 2 * (x * scale + s)
                        row[i] = v & 0xFF
                        row[i + 1] = v >> 8
            else:
                for x in range(gw):
                    j = 2 * (y * gw + x)
                    for s in range(scale):
                        i = 2 * (x * scale + s)
                        row[i] = frame[j + 1]
                        row[i + 1] = frame[j]
            for s in range(scale):
                a = 2 * ((oy + y * scale + s) * fbw + ox)
                fb[a:a + len(row)] = row
        return comp._lcd.fold_test(back)
    finally:
        comp.disarm_scale_fold()
        moy_alloc.free(scr)
"""


def compiled_frames_go_to_the_glass_from_the_cart(board, title, fmt,
                                                  seconds=6.0):
    """The frame fold on a banded board, on the console's frame: run `title`
    from the launcher with the FPS chip on -- the default, and an opaque rect
    over every frame -- and the kernel's front held off (its own fold is
    a_compiled_run_shows_its_frames_in_front's), and every frame it draws is
    folded from the cart's memory (the frame fold's count climbs with the
    fold's own), the snapshot DMA takes them all and never times out, frames
    are in layout `fmt` (1 blit565, 2 blit), and the proof above reads 0.
    Returns the frames folded in `seconds`."""
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    st = board.state()
    fps_was = board.pyval("ws.show_fps", strict=True)
    board.pyexec("ws.show_fps = True\nws._g['_bind_was'] = ws.front_bind\n"
                 "ws.front_bind = lambda: False", strict=True)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(3.0)
        st = board.state()
        assert st.get("cart") == title and not st.get("cart_error"), st
        snaps0 = board.pyval("ws.comp.snap_stats()", strict=True)
        f0, ff0 = st["fold"], st["ffold"]
        board.drain(seconds)
        st = board.state()
        f1, ff1 = st["fold"], st["ffold"]
        snaps1 = board.pyval("ws.comp.snap_stats()", strict=True)
        assert board.pyval("ws.run.cart_frame.fmt", strict=True) == fmt
        assert board.pyexec(_FRAME_FOLD_PROOF, strict=True)
        bad = board.pyval("ws._g['_ff_proof']()", timeout=120, strict=True)
    finally:
        board.leave_cart()
        board.drain(1.0)
        board.pyexec("ws.show_fps = %r\nws.front_bind = ws._g['_bind_was']"
                     % bool(fps_was))
    print("\nFRAME FOLD %s: folded %d of %d flushes' folds in %.0fs, snap %r -> %r, "
          "proof %r" % (title, ff1 - ff0, f1 - f0, seconds, snaps0, snaps1, bad))
    assert ff1 - ff0 > 0, "no frame was folded from the cart's memory"
    assert ff1 - ff0 >= f1 - f0 - 1, (
        "folds %d, frame folds %d: frames settled into the canvas" % (f1 - f0,
                                                                     ff1 - ff0))
    assert snaps1[2] == snaps0[2], "a snapshot copy timed out"
    assert snaps1[1] == snaps0[1], "a snapshot was a CPU copy"
    assert bad == 0, "the folded frame differs from its composite: %d bytes" % bad
    return ff1 - ff0


# A VM-free Lua run in the kernel's front on a banded panel larger than its
# game canvas (the Guition S3, moy_glass.front): every present arms the fold
# over the game canvas and the scratch the binder hands it. The proof, between
# two front frames: the fold over those same arguments synthesizes the bands
# of the composite the console's blit_game makes of the same snapshot -- 0
# differing bytes -- and the composite one pixel off does not.
_FRONT_FOLD_PROOF = """
def _front_proof(shift):
    comp = ws.comp
    gc = ws.run.canvas
    gw, gh = gc.w, gc.h
    ox, oy, scale = ws.wm.play_viewport()
    assert scale == 1, scale
    fbw, fbh = comp.size()
    scr = ws.sys_canvas.front_scratch(gw, gh)
    comp.fold_fence()
    comp.snap_fence()
    back = comp._back
    fb = comp._fbs[back]
    try:
        comp.snap_scale_fold(gc._buf, 0, scr, gw, gh, 0, gw, ox, oy, scale)
        comp.snap_fence()
        z = bytes(2 * fbw)
        for y in range(fbh):
            fb[2 * fbw * y:2 * fbw * (y + 1)] = z
        src = memoryview(scr)
        for y in range(gh):
            a = 2 * ((oy + y) * fbw + ox + shift)
            fb[a:a + 2 * gw] = src[2 * gw * y:2 * gw * (y + 1)]
        return comp._lcd.fold_test(back)
    finally:
        comp.disarm_scale_fold()
"""


def a_lua_run_folds_to_the_glass_in_front(board, title="Brick Siege Lua", seconds=4.0):
    """`title` runs in the kernel's front, its frames folded through the
    flush (the fold's count climbs), and the proof above reads 0 -- and not 0
    for the composite one pixel off. Returns the folds counted. A test
    fixture is pushed for the check (`push_fixture`)."""
    push_fixture(board, title)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(3.0)
        assert board.pyval("__import__('moy_play').front_live()", strict=True), \
            "the run did not take the front"
        f0 = board.pyval("ws.comp.fold_count", strict=True)
        board.drain(seconds)
        f1 = board.pyval("ws.comp.fold_count", strict=True)
        assert board.pyexec(_FRONT_FOLD_PROOF, strict=True)
        bad = board.pyval("ws._g['_front_proof'](0)", timeout=120, strict=True)
        off = board.pyval("ws._g['_front_proof'](1)", timeout=120, strict=True)
        live = board.pyval("__import__('moy_play').front_live()", strict=True)
    finally:
        board.leave_cart()
        board.drain(1.0)
    print("\nFRONT FOLD %s: %d folds in %.0fs, proof %r, one pixel off %r"
          % (title, f1 - f0, seconds, bad, off))
    assert f1 - f0 > 20 * seconds, "the front's frames were not folded"
    assert bad == 0, "the front's fold differs from its composite: %d bytes" % bad
    assert off > 0, "the proof cannot see a one-pixel shift"
    assert live, "the proof took the run out of the front"
    return f1 - f0


# A compiled cart's direct-colour frame on a P4: the PPA scales it from the
# cart's memory and the GDMA snapshots it into the run's scratch
# (device/p4_canvas.py, present_frame). The proof, between two frames: no blit
# wrote the game canvas while the cart drew frame after frame; settling the
# kept snapshot puts exactly its bytes into the canvas; and, on a board whose
# composite lands in a scan buffer as it is (`glass`, the Waveshare), the game
# rect on the buffer last composited is byte for byte the PPA's scale of that
# snapshot -- rows above the console's patches (the FPS chip, the perf HUD
# line), which come from the canvas.

_P4_FRAME_PROOF = """
def _p4_canvas_crc(rows):
    import binascii
    gc = ws.run.canvas
    return binascii.crc32(memoryview(gc._buf)[:2 * gc.w * rows])

def _p4_frame_proof(glass):
    import binascii, moy_alloc, moy_ppa
    cf = ws.run.cart_frame
    comp = ws.comp
    gc = ws.run.canvas
    sc = ws.sys_canvas
    gw = gc.w
    gh = gc.h
    n = 2 * gw * gh
    moy_ppa.sync()
    moy_ppa.snap_wait()
    kept = cf.kept_view(cf._scratch, cf.kept_off, n)
    bad = -1
    if glass:
        win = ws.wm.windows.get("desktop")
        ox, oy, scale = ws.wm._player_view(win)
        fbw, fbh = comp.size()
        dst = moy_alloc.alloc(2 * fbw * fbh, moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
        try:
            moy_ppa.blit_scale(dst, fbw, fbh, ox, oy, kept, gw, gh, scale)
            fb = comp._fbs[(comp._back - 1) % len(comp._fbs)]
            bad = 0
            for y in range(oy, oy + (gh - 24) * scale):
                a = 2 * (y * fbw + ox)
                b = a + 2 * gw * scale
                if fb[a:b] != dst[a:b]:
                    bad += sum(1 for i in range(a, b) if fb[i] != dst[i])
        finally:
            moy_alloc.free(dst)
    want = binascii.crc32(kept)
    cf.settle()
    return (bad, binascii.crc32(gc._buf) == want)
"""


def p4_compiled_frames_go_to_the_glass_from_the_cart(board, title, glass,
                                                     seconds=4.0):
    """A P4's frame path for a blit565 cart: run `title` from the launcher
    with the FPS chip on (an opaque rect over every frame), and every frame
    it draws is snapshotted by the GDMA (no memcpy, no timeout), the game
    canvas above the chip is never written while the frames change, and the
    proof above reads 0 and a settle that reproduces the snapshot. Returns
    the snapshots taken in `seconds`."""
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    fps_was = board.pyval("ws.show_fps", strict=True)
    board.pyexec("ws.show_fps = True", strict=True)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(3.0)
        st = board.state()
        assert st.get("cart") == title and not st.get("cart_error"), st
        assert board.pyexec(_P4_FRAME_PROOF, strict=True)
        rows = "ws.run.canvas.h - 24"
        crc0 = board.pyval("ws._g['_p4_canvas_crc'](%s)" % rows, strict=True)
        snaps0 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        f0 = st["frames"]
        board.drain(seconds)
        st = board.state()
        f1 = st["frames"]
        snaps1 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        crc1 = board.pyval("ws._g['_p4_canvas_crc'](%s)" % rows, strict=True)
        assert board.pyval("ws.run.cart_frame.fmt", strict=True) == 1
        bad, settled = board.pyval("ws._g['_p4_frame_proof'](%r)" % bool(glass),
                                   timeout=120, strict=True)
    finally:
        board.leave_cart()
        board.drain(1.0)
        board.pyexec("ws.show_fps = %r" % bool(fps_was))
    print("\nP4 FRAMES %s: %d snapshots over %d frames in %.0fs, snap %r -> %r, "
          "glass %r, settle %r" % (title, snaps1[0] - snaps0[0], f1 - f0,
                                   seconds, snaps0, snaps1, bad, settled))
    assert snaps1[0] - snaps0[0] >= (f1 - f0) // 2 > 0, (
        "the frames were not snapshotted from the cart's memory")
    assert snaps1[1] == snaps0[1], "a snapshot was a CPU copy"
    assert snaps1[2] == snaps0[2], "a snapshot copy timed out"
    assert crc1 == crc0, "a blit565 frame was written into the game canvas"
    assert settled, "the settled canvas is not the snapshot"
    if glass:
        assert bad == 0, "the glass differs from the snapshot's scale: %d bytes" % bad
    return snaps1[0] - snaps0[0]


# A compiled run in the kernel's front with the VM up (moy_glass.front's
# frame op, native/moy_play/moy_play.h): its frames go to the glass from the
# cart's memory in C. The proof, between two front frames, over the copy the
# front kept (`moy_glass.front_stats`: how many it showed, where the last
# copy sits in the run's scratch, its layout) and the game rect it was bound
# to: on a DSI board ("dsi") the buffer the last frame drew into holds, in
# that rect, byte for byte the PPA's scale of the copy; on the rotated one
# ("rot") the scan buffer it was shown in holds the PPA's scale and rotate of
# it; on a banded panel ("fold") the fold over the copy synthesizes the bands
# of the CPU composite of it. Each is taken again one pixel off, which must
# differ. Every family: the copy settles into the canvas exactly.

_FRONT_FRAME_PROOF = """
def _ff_rect():
    wm = ws.wm
    r = getattr(ws, 'render_scale', 1)
    if getattr(wm, 'mode', None) == 'desktop':
        ox, oy, scale = wm._player_view(wm.windows['desktop'])
    else:
        ox, oy, scale = wm.play_viewport()
    return ox * r, oy * r, scale * r

def _front_frame_proof(kind, shift):
    import binascii, moy_glass
    cf = ws.run.cart_frame
    comp = ws.comp
    gc = ws.run.canvas
    gw, gh = gc.w, gc.h
    st = moy_glass.front_stats()
    off, fmt = st[1], st[2]
    n = gw * gh * (1 if fmt == 2 else 2)
    kept = memoryview(cf._scratch)[off:off + n]
    ox, oy, scale = _ff_rect()
    bad = -1
    if kind == 'fold':
        import array, moy_alloc
        comp.fold_fence()
        comp.snap_fence()
        fbw, fbh = comp.size()
        scr = moy_alloc.alloc(len(cf._scratch), moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
        back = comp._back
        fb = comp._fbs[back]
        # The palette the front resolved: the fold's own copy, after the
        # frame's 64-aligned span (the console never saw this frame's).
        tail = (off + n + 63) & ~63
        lut = array.array('H', bytes(memoryview(cf._scratch)[tail:tail + 512]))
        try:
            comp.frame_fold(kept, fmt, lut if fmt == 2 else None, scr, gw, gh,
                            0, 0, gw, gh, ox, oy, scale, None, None)
            comp.snap_fence()
            z = bytes(2 * fbw)
            for y in range(fbh):
                fb[2 * fbw * y:2 * fbw * (y + 1)] = z
            row = bytearray(2 * gw * scale)
            for y in range(gh):
                for x in range(gw):
                    if fmt == 2:
                        v = lut[kept[y * gw + x]]
                        lo, hi = v & 0xFF, v >> 8
                    else:
                        j = 2 * (y * gw + x)
                        lo, hi = kept[j + 1], kept[j]
                    for s in range(scale):
                        row[2 * (x * scale + s)] = lo
                        row[2 * (x * scale + s) + 1] = hi
                for s in range(scale):
                    a = 2 * ((oy + y * scale + s) * fbw + ox + shift)
                    m = min(len(row), len(fb) - a)
                    fb[a:a + m] = row[:m]
            bad = comp._lcd.fold_test(back)
        finally:
            comp.disarm_scale_fold()
            moy_alloc.free(scr)
        return bad
    import moy_alloc, moy_ppa
    moy_ppa.sync()
    moy_ppa.snap_wait()
    if kind == 'dsi':
        fbw, fbh = comp.size()
        fb = comp._fbs[(comp._back - 1) % len(comp._fbs)]
        x0, y0, w, h = ox, oy, gw * scale, gh * scale
        dst = moy_alloc.alloc(2 * fbw * fbh, moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
        try:
            moy_ppa.blit_scale(dst, fbw, fbh, ox + shift, oy, kept, gw, gh, scale)
            bad = _ff_diff(fb, dst, fbw, x0, y0, w, h)
        finally:
            moy_alloc.free(dst)
        return bad
    comp.sync()
    pw, ph = comp._pw, comp._ph
    lw, lh = comp._w, comp._h
    angle = comp.angle
    w, h = gw * scale, gh * scale
    if angle == 90:
        x0, y0 = oy, lw - (ox + shift) - w
    else:
        x0, y0 = lh - oy - h, ox + shift
    fb = comp._fbs[comp._front]
    dst = moy_alloc.alloc(2 * pw * ph, moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
    try:
        moy_ppa.rotate_scale(dst, pw, ph, x0, y0, kept, gw, gh, scale, angle)
        if angle == 90:
            x0, y0 = oy, lw - ox - w
        else:
            x0, y0 = lh - oy - h, ox
        bad = _ff_diff(fb, dst, pw, x0, y0, h, w)
    finally:
        moy_alloc.free(dst)
    return bad

def _ff_diff(fb, dst, stride, x0, y0, w, h):
    bad = 0
    for y in range(y0, y0 + h):
        a = 2 * (y * stride + x0)
        b = a + 2 * w
        if fb[a:b] != dst[a:b]:
            bad += sum(1 for i in range(a, b) if fb[i] != dst[i])
    return bad

def _front_settle_proof(kind):
    import binascii, moy_glass, moycore
    st = moy_glass.front_stats()
    gc = ws.run.canvas
    n = gc.w * gc.h * (1 if st[2] == 2 else 2)
    kept = memoryview(ws.run.cart_frame._scratch)[st[1]:st[1] + n]
    # The front's frame fence first, as its hand-back takes it: the copy
    # of the frame shown last may still be landing.
    if kind == 'fold':
        ws.comp.snap_fence()
    else:
        import moy_ppa
        moy_ppa.snap_wait()
    want = binascii.crc32(kept)
    moycore.frame_settle()
    if st[2] == 2:
        return True
    if kind != 'fold':
        return binascii.crc32(gc._buf) == want
    # An S3 canvas holds the panel's byte order, the cart's frame its own.
    # A front over the whole panel draws the run into the compositor's back
    # buffer, which its present flips; the console's canvas re-points only
    # on its own frames, so the frame shown last is the compositor's.
    buf = gc._buf
    if gc is ws.sys_canvas:
        buf = ws.comp.last_buffer() or buf
    c = memoryview(buf)
    for i in range(0, n, 2):
        if c[i] != kept[i + 1] or c[i + 1] != kept[i]:
            return False
    return True
"""


def a_compiled_run_shows_its_frames_in_front(board, title, kind, seconds=4.0):
    """`title`, a compiled cart, plays fullscreen in the kernel's front with
    the VM up: the front is live, the frames it shows from the cart's memory
    (`front_stats`) climb with the frames drawn, the game canvas is never
    written meanwhile, and the proof above for this board's family (`kind`:
    "dsi", "rot" or "fold") reads 0 -- and not 0 one pixel off. Returns the
    frames shown."""
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    crc = "__import__('binascii').crc32(ws.run.canvas._buf)"
    try:
        board.drain(3.0)
        assert board.pyval("__import__('moy_play').front_live()", strict=True), \
            "the run did not take the front"
        assert board.pyexec(_FRONT_FRAME_PROOF, strict=True)
        s0 = board.pyval("__import__('moy_glass').front_stats()", strict=True)
        c0 = board.pyval(crc, strict=True)
        f0 = board.state()["frames"]
        board.drain(seconds)
        f1 = board.state()["frames"]
        s1 = board.pyval("__import__('moy_glass').front_stats()", strict=True)
        c1 = board.pyval(crc, strict=True)
        bad = board.pyval("ws._g['_front_frame_proof'](%r, 0)" % kind, timeout=180,
                          strict=True)
        off = board.pyval("ws._g['_front_frame_proof'](%r, 1)" % kind, timeout=180,
                          strict=True)
        settled = board.pyval("ws._g['_front_settle_proof'](%r)" % kind, timeout=60,
                              strict=True)
        live = board.pyval("__import__('moy_play').front_live()", strict=True)
    finally:
        board.leave_cart()
        board.drain(1.0)
    print("\nFRONT FRAMES %s (%s): %d shown over %d frames in %.0fs, proof %r, "
          "one pixel off %r, settle %r" % (title, kind, s1[0] - s0[0], f1 - f0, seconds,
                                           bad, off, settled))
    assert s1[0] - s0[0] >= (f1 - f0) // 2 > 0, "the front did not show its frames"
    assert c1 == c0, "a frame was written into the game canvas"
    assert bad == 0, "the glass differs from the front's frame: %d bytes" % bad
    assert off > 0, "the proof cannot see a one-pixel shift"
    assert settled, "the settled canvas is not the front's copy"
    assert live, "the proof took the run out of the front"
    return s1[0] - s0[0]


def p4_palette_frames_keep_the_blit(board, title, seconds=2.0):
    """A P4 shows blit565's frames from the cart's memory and leaves blit's
    to the blit (ESP-IDF disables the PPA's palette mode): the run holds a
    CartFrame, yet the palette fixture's frames are written into the game
    canvas frame after frame and no snapshot is taken. The board has no
    frame fold, and says so by absence."""
    assert board.state().get("ffold") is None
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(2.5)
        st = board.state()
        assert st.get("cart") == title and not st.get("cart_error"), st
        assert board.pyval("ws.run.cart_frame is not None", strict=True) is True
        crc = ("__import__('binascii').crc32(ws.run.canvas._buf)")
        snaps0 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        crc0 = board.pyval(crc, strict=True)
        board.drain(seconds)
        snaps1 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        crc1 = board.pyval(crc, strict=True)
        assert board.pyval("ws.run.cart_frame.fmt", strict=True) == 0
    finally:
        board.leave_cart()
        board.drain(1.0)
    assert snaps1[:2] == snaps0[:2], "a palette frame was snapshotted"
    assert crc1 != crc0, "the blit did not write the canvas"


def doom_runs_or_opens_the_notice(board, board_dir, floor=None):
    """Doom on a board whose free PSRAM sits near the cart's footprint and
    moves with what the shell holds: the fit check decides, and the board
    does what it said. Where the footprint fits what the board reports free,
    the cart runs, its frames are the host's and it holds `floor`
    (doom_frames_match_the_host); where it does not, launching it opens the
    fit notice -- never an error panel or a crash -- and a compiled cart runs
    after it. Returns ("runs", fps, compared, excluded) or ("notice", notice,
    need, have)."""
    frames = doom_push(board, board_dir)
    need, have = wasm_fit(board, "Doom")
    print("\nDOOM fit: footprint %r, free %r" % (need, have))
    if need[0] <= have[0] and need[1] <= have[1]:
        return ("runs",) + doom_frames_match_the_host(board, board_dir,
                                                     pushed=frames, floor=floor)
    notice = _notice_on_launch(board, "Doom")
    print("\nDOOM fit notice: %r" % notice)
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return "notice", notice, need, have


OTHER_CHIP_TITLE = "Other Chip Wasm"
NO_MODULE_TITLE = "No Module Wasm"
STALE_FORMAT_TITLE = "Stale Format Wasm"


def wasm_a_module_for_another_chip_runs_on_the_interpreter(board, board_dir):
    """A compiled cart whose only module was built for another chip is
    simply the wrong file name to this console (2026-09-30, "A cart survives
    its firmware") -- never opened, never refused -- so it plays on the
    interpreter with the short "needs an update" notice, exactly a hello
    cart with no module at all does."""
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    other = "esp32p4" if chip == "esp32s3" else "esp32s3"
    _wasm_fixture_variant(board, board_dir, other, OTHER_CHIP_TITLE, "otherchip")
    return _runs_on_interpreter(board, OTHER_CHIP_TITLE, check=hello_read_its_greeting)


def wasm_no_module_at_all_runs_on_the_interpreter(board, board_dir):
    """The hello cart with NO compiled module in its folder at all -- just
    main.wasm, as moy-spec's `moy build` leaves it -- plays on the
    interpreter from the launcher, with the short "needs an update" notice,
    on every console board."""
    _wasm_fixture_variant(board, board_dir, _wasm_chip(board_dir),
                          NO_MODULE_TITLE, "nomodule", chips=())
    return _runs_on_interpreter(board, NO_MODULE_TITLE, check=hello_read_its_greeting)


def wasm_stale_format_module_runs_on_the_interpreter(board, board_dir):
    """A module left over from a format this console's engine has moved
    past (a firmware update that bumped MOY_WASM_FORMAT_VERSION, ESP 88's
    fix): named for the OLD format, so this console never finds it by name
    and the cart plays on the interpreter instead -- the stale file stays in
    the cart folder, still counting toward its size, until a refresh or a
    push replaces it (nothing evicts it to make room)."""
    wasm_signing_key()
    chip = _wasm_chip(board_dir)

    def _leave_only_a_stale_module(folder):
        from tools import wasm_cart, wasm_module
        # The real, current module this variant's build already wrote:
        # delete it, so the ONLY module in the folder is the stale one.
        current = os.path.join(folder, wasm_cart.aot_name("main.wasm", chip))
        os.remove(current)
        stale = os.path.join(folder, wasm_cart.aot_name("main.wasm", chip, "0"))
        with open(os.path.join(folder, "main.wasm"), "rb") as f:
            wasm = f.read()
        wasm_module.build(wasm, chip, stale, sign_with=wasm_signing_key(),
                          format="0")

    _wasm_fixture_variant(board, board_dir, chip, STALE_FORMAT_TITLE, "staleformat",
                          change=_leave_only_a_stale_module)
    return _runs_on_interpreter(board, STALE_FORMAT_TITLE,
                                check=hello_read_its_greeting)


# -- shared bodies of the windowed desk's tour and the OTA checks ------------
# Hoisted from the Waveshare P4's suite (2026-11-22) so the second board of
# its tier makes them too; `board_id` is the board's `[board] ota`.

SIGNED_MANIFEST = {
    "channel": "unstable", "version": 1785665581, "size": 4292512,
    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "url": "https://example/app.bin", "label": "beta",
}


def appearance_cart_is_claimed(board):
    """The Appearance app must claim its cart on the DEVICE store, or Settings'
    APPEARANCE row silently does nothing."""
    st = board.state()
    cart = st.get("appearance_cart")
    assert cart, "no Appearance cart in the device store"
    assert cart.get("is_app") is True, cart


def settings_rows_scroll_on_swipe(board):
    st = board.state()
    y0 = board.settings_scrolled(st)
    board.swipe_settings(st)
    st = board.state()
    assert y0 is not None and board.settings_scrolled(st) < y0, st["settings"]


def scroll_survives_release(board):
    """Letting go must NOT snap the rows back to the top (the on-glass
    'thrown at the start' report): a release may coast on in the swipe's
    direction, then the rows hold where it stopped."""
    y = board.settings_scrolled(board.state())
    board.drain(1.0)
    st = board.state()
    rest = board.settings_scrolled(st)
    assert rest <= y, st["settings"]
    board.drain(1.0)
    st = board.state()
    assert board.settings_scrolled(st) == rest, st["settings"]


def play_parks_the_windows_and_the_back_brings_them_back(board):
    """Console mode on glass (docs/theme_and_shell_2026-11.md §8.1): the desk's
    PLAY parks the open windows and truncates the route to the home; the
    home's back, tapped where the bar draws it, puts every window back; the
    HOME key shows the desktop and brings the windows back."""
    before = board.state().get("order")
    assert before, "no window open to park"
    board.pyexec("ws.home.open_library()", strict=True)
    st = board._settle(lambda s: s.get("desk") is False, 0.5)
    assert st.get("stack") == ["launcher"], st.get("stack")
    assert not st.get("order") and st.get("parked") == before, st
    x, y, w, h = board.pyval("ws.bar_layer.back_rect('home') or ws.layout.context_x_btn",
                             strict=True)
    board.tap(x + w // 2, y + h // 2)
    st = board._settle(lambda s: s.get("desk") is True, 0.5)
    assert st.get("order") == before and not st.get("parked"), st
    # The HOME key on the desk minimises every window and closes none; HOME
    # again brings them back (owner, 2026-10-13).
    mins = "[ws.wm.windows[k].minimized for k in ws.wm.z_order]"
    board.pyexec("ws.home.home_key()", strict=True)
    board.drain(0.5)
    assert board.pyval(mins, strict=True) == [True] * len(before)
    assert board.state().get("order") == before
    board.pyexec("ws.home.home_key()", strict=True)
    board.drain(0.5)
    assert board.pyval(mins, strict=True) == [False] * len(before)


def window_buffers_are_single_retained_surfaces(board):
    """(#113) A window buffer holds the LAST paint, so it must advertise
    RETAINED_FRAMES = 1. The class default 2 describes the root DPI ping-pong;
    inheriting it made a picker drag shift by ~twice the real delta and ghost a
    duplicate of every card (owner-reported on glass, 2026-07-25)."""
    ret = board.state().get("win_retained") or {}
    assert ret, "no window buffers to check"
    assert all(v == 1 for v in ret.values()), ret


def window_chrome_freezes_during_a_content_scroll(board):
    """(#155) A window's title strip is disjoint from its content stamp, so a
    quiet frame must leave it alone once both ping-pong buffers hold it -- 8.2ms
    of a 70ms picker-scroll frame before the freeze. Probed MID-gesture: the
    freeze only engages while the desk serves its cache.

    tools/p4_chrome_freeze.py is the deeper version (it byte-compares the strip
    out of both ping-pong buffers); this pins that the freeze engages at all."""
    board.open("settings")
    board.drain(1.0)
    w = board.state()["wins"]["settings"]
    cx = w[0] + 1 + w[2] // 2
    ctop = w[1] + 1 + w[4]
    board.swipe_async(cx, ctop + (w[3] - w[4]) - 40, cx, ctop + 40, frames=200)
    board.drain(1.5)                     # let the streak reach both buffers
    quiet = board.pyval("ws.wm.chrome_quiet")
    streak = board.pyval("ws.wm.windows['settings']._chrome_streak")
    board.wait_line("swipe done", 30)
    assert quiet is True, "the scroll frame never went quiet"
    assert (streak or 0) >= 2, "chrome never froze (streak=%s)" % (streak,)


def a_drag_touches_no_storage_and_rebuilds_no_cache(board):
    """The two invariants this board's UI perf now rests on, asserted on the real
    console via ws.perf.note_cost (reported in `state` as "costs").

    Both were bugs found the slow way on 2026-07-26, each costing a day because
    neither produced any signal -- they just made two frames per gesture 5x
    slower:

      * cover blob reads (58ms each on this flash, 22ms even when the file is
        absent) landed on DRAG frames, because a cover was only loaded when its
        card first scrolled into view. Now prefetched on idle frames, so a drag
        must read nothing at all.
      * the bar's strip cache rebuilt on every switch between the WM's two draw
        destinations (root canvas via viewport / window buffer) -- 72ms of an 86ms
        frame. Now cached per destination, so a long drag must build ~once, not
        once per frame.

    Counted on the build/read side only, so this net costs nothing when healthy."""
    board.open("projects")
    board.drain(16.0)                    # let the idle prefetch finish the store
    g = board.pyval("ws.wm.windows['projects'].ctx.layout.lib_grid")
    assert g is not None, "the projects window did not open"
    w = board.state()["wins"]["projects"]
    ox, oy = w[0] + 1, w[1] + 1 + w[4]
    gx, gy, gw, gh = g
    cy = oy + gy + gh // 2
    board.pyexec("ws.costs.clear()")
    f0 = board.state()["frames"]
    for _ in range(3):
        board.swipe(ox + gx + gw - 40, cy, ox + gx + 60, cy, 30)
    st = board.state()
    costs = st.get("costs") or {}
    painted = st["frames"] - f0
    assert painted > 60, "the drags painted only %d frames" % painted
    assert costs.get("cover.blob.read", 0) == 0, (
        "a drag read %d cover blobs from flash -- the idle prefetch is not "
        "covering the store (costs=%r)" % (costs.get("cover.blob.read"), costs))
    # A handful over ~135 frames is the healthy shape; one per frame is the bug.
    assert costs.get("bar.strip.render", 0) <= 4, (
        "the bar strip rebuilt %d times across %d frames (costs=%r)"
        % (costs.get("bar.strip.render"), painted, costs))


def ota_verification_is_fast_enough(board):
    """It runs once per update check, behind a screen already waiting on the
    network; the bound catches an order-of-magnitude regression only."""
    import json as _json
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "tests"))
    from test_ota_signing import TEST_KEYS, sign_with_test_key

    manifest = dict(SIGNED_MANIFEST)
    manifest["sig"] = sign_with_test_key(manifest)
    assert board.pyexec(
        "import time\n"
        "KEYS = %r\n"
        "M = %r\n"
        "t0 = time.ticks_us()\n"
        "for _ in range(5):\n"
        "    __import__('moy_net').ota_judge(M, None, True, KEYS)\n"
        "VERIFY_US = time.ticks_diff(time.ticks_us(), t0) // 5\n"
        % (TEST_KEYS, _json.dumps(manifest)),
        timeout=60), board.last_error
    us = board.pyval("ws._g['VERIFY_US']", strict=True)
    print("\nota_judge: %dus (%.1fms)" % (us, us / 1000.0))
    assert 0 < us < 500_000, "verify took %dus -- something got much slower" % us


def ota_updater_is_live(board, board_id, saw_boot=True, update_dir="/moy/update"):
    """#53 on a P4 board. The partition table has been OTA-shaped since bring-up and
    update_ui frozen in all along; what was missing was moy_ota itself, the
    staging directory (this board has no SD), the identity stamp and the
    mark_valid call. Verified on glass 2026-08-02 by installing the board's OWN
    running image into the inactive slot: 3,085,216 bytes in 11 steps, reboot
    came up on ota_1 and marked itself valid there.

    Asserted here rather than re-run: a full install is ~90s and leaves the
    board on the other slot, which every test after this one would inherit."""
    assert board.pyval("ws.updater is not None") is True
    assert board.pyval("ws.updater.available()") is True, "not an OTA build"
    assert board.pyval("__import__('moy_ota').BOARD") == board_id
    assert board.pyval("ws.updater.update_dir") == update_dir
    assert board.pyval("ws.updater.slot()") in ("ota_0", "ota_1")
    # The manifest it would fetch is this board's, not another's -- an OTA
    # payload is an app-partition image, so the wrong one cannot boot.
    url = board.pyval("ws.updater.manifest_url('unstable')")
    assert url.endswith("/latest-%s.json" % board_id), url
    # mark_valid ran; without it the bootloader reverts every OTA. A board the
    # suite attaches to (`saw_boot=False`) printed it before the session
    # opened: rollback_confirm_comes_from_the_frame_loop pins the confirm there.
    if saw_boot:
        assert any("marked app valid" in ln for ln in board.lines), \
            "no mark_valid at boot -- rollback would undo every update"


def rollback_confirm_comes_from_the_frame_loop(board):
    """The confirm has to be worth something, and where it is made decides that.

    Made on the boot path it certifies an image that has never drawn a pixel --
    a board that boots to a black screen (this project shipped one, #56) would
    confirm itself and lose the safety net. So it waits for a painted frame AND
    for the loop to keep running afterwards, and this asserts the loop is what
    actually got there on a live board.

    The full pass -- install, reboot into the new slot, and a reset inside the
    confirm window to force the bootloader to revert -- was run on glass
    2026-08-02: 15/15, both directions, banner and verdict correct each time.
    Not re-run here because one install is ~2min and leaves the board on the
    other slot, which every later test would inherit."""
    # The kernel's loop makes it (native/moy_kernel/moy_loop.c, its two
    # thresholds pinned in tests/test_moy_loop.py) and its service upcall
    # tells the updater; the loop has run at least that many frames since.
    assert board.pyval("ws.updater.confirmed") is True
    frames = board.pyval("__import__('moy_loop').frames()")
    assert frames >= 120, "confirmed after %s loop frames" % frames
    assert board.pyval("ws.frame_state.frames_drawn") >= 1


def pending_marker_becomes_a_verdict(board):
    """The marker round trip against the real filesystem, without a 3MB install.

    What is device-specific here is exactly what a host test cannot reach: this
    board's card has a bus of its own, so `with_sd` is a plain call-through, and
    the marker lands on the internal VFS whatever the store is -- the same path
    that has to hold a rollback's evidence across a reboot.

    The mkdirs are not scaffolding, they are the firmware's own step:
    `update_dir` does NOT exist on a board whose VFS has never taken an OTA, nor
    does its parent `/moy` when the store is the card, and `finish()` creates
    every level before its first write. This test writes the marker directly,
    so it has to do the same -- without it the test passes only on a board that
    happens to have the directories already, and fails on any freshly-flashed
    one (a cable flash that moves the store formats the VFS).

    AND IT HAS TO BE ITS OWN SHORT COMMAND, not a line of the snippet below.
    `pyexec` uploads a multi-line snippet in chunks; `cmd` sends one line. A
    real `os.mkdir` is a flash erase+write that stalls the frame loop for long
    enough that, with PERF diag streaming (the module fixture sends `diag 1`),
    a diag line interleaves into the chunk exchange and the reader parses the
    fragment as a serial COMMAND instead of Python -- surfacing as the baffling
    `PY ERR SyntaxError: invalid syntax for integer with base 10`. It reproduces
    only when the mkdir actually creates something: with the directory already
    present mkdir raises EEXIST immediately, never stalls, and the upload is
    clean. Any device call that blocks on flash belongs outside a chunked
    upload for the same reason."""
    for d in ("/moy", "/moy/update"):     # the path test_the_ota_updater_is_live_on_this_board pins
        board.cmd("py (lambda: (__import__('os').mkdir(%r), 1)[1])()" % d,
                  wait_for="PY", timeout=20)     # EEXIST if it is already there
    assert board.pyexec(
        "import json\n"
        "f = open(ws.updater._pending_path(), 'w')\n"
        "f.write(json.dumps({'slot': 'nowhere', 'label': 'v99'}))\n"
        "f.close()\n"
        "V = ws.updater.boot_check()\n"), \
        "the device raised while writing the pending marker"
    verdict = board.pyval("eval('V', ws._g)")
    assert verdict[0] == "rolled_back", verdict
    # Reading it must NOT consume it: an image that reports and then dies has to
    # still have its marker on the boot after the rollback.
    listing = board.pyval("__import__('os').listdir(ws.updater.update_dir)")
    assert "pending.json" in listing, listing
    board.pyexec("import os\n"
                 "os.remove(ws.updater._pending_path())\n"
                 "ws.updater.boot_verdict = None\n"
                 "ws.notice_up = None\n")
    assert "pending.json" not in board.pyval(
        "__import__('os').listdir(ws.updater.update_dir)")
