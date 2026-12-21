"""Switching on a handheld under load: a station Music plays, Moy Mesh's
service and its window, Doom in the kernel's front, and the switches a
person makes between them, repeated -- the notification banner pressed over
the game, Super's task manager (Switch to, Home), the home's launches
back. The console's own work runs as the shell whenever the home is up.

After every step the console answers `state` (the board neither reset nor
wedged: its uptime only grows, the crash record is the one it had), the
heaps are intact (IDF's integrity walk over every heap_caps heap,
`moy_elf.check`; a full collect of the Python heap, and a cart read whole
through the store into a fresh dict, the read the T-Deck's panic was in),
and internal SRAM is read: its free and largest block after the step, and
its least free during it (`moy_kernel.sram_watch`'s window).

MARGIN_KB is test_sram.py's: what a board keeps free under any start, the
WiFi driver's dynamic receive buffers and lwIP's pbufs taken from it while
the station plays, the display's DMA bands and the decoder's frames beside
them. The heaps and the console are held at every step; internal SRAM is
held once the run is over, so a board under the margin still runs every
switch and the record names each step's figures.

Doom and Moy Mesh are the published carts (on_glass.published): the check
pushes them for itself and takes off again each the store did not hold."""

import json
import time


import glass
from glass import needs

MARGIN_KB = glass.floor("SRAM_MARGIN_KB", 16)
DOOM, MESH, MUSIC = "Doom", "Moy Mesh", "Music"
# The compiled game the cycles switch to: Jet Teapot fits beside the station
# and Moy Mesh every time, where Doom's launch there may stop the VM (its
# own step below), and with the VM down nothing answers a switch.
GAME = "Jet Teapot"
GAME_FOLDER = "jet_teapot.moy"
CYCLES = 4                      # six switches a cycle
SETTLE = 2.5                    # a switch's frames, its first notice included

# moy_kmem's internal SRAM (native/moy_kernel/moy_kmem.h, MOY_KMEM_SRAM_CAPS):
# INTERNAL | 8BIT on an S3.
_HEAP = "__import__('esp32').idf_heap_info(0x804)"
_SRAM = ("(sum(r[1] for r in %s), max(r[2] for r in %s), "
         "__import__('moy_kernel').sram_watch(False))" % (_HEAP, _HEAP))
_INTACT = ("(__import__('gc').collect(), __import__('moy_elf').check()[0], "
           "len(__import__('moy_store').load(%r) or ()))")
_UP = "__import__('time').ticks_ms()"
_CRASH = "__import__('crash_guard').last_crash()"
_PID = "__import__('moy_log').current()"   # the process the console's own work runs as


def _launch(board, title):
    """The home's launch of `title`: a run started, or the held one brought
    back (Procs.switch)."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line


def _super(board):
    """Super, held as a key is held until the task manager is up: the
    kernel's front gives the frame back for its press, the console's frame
    opens the task manager over the run (a handheld's Super). The press is
    the table's own source's: the keyboard's driver rewrites its source's
    mask from the keys under the finger."""
    src = "ws.input.source('local')"
    assert board.pyexec("%s.set_button('start', True)" % src), board.last_error
    try:
        end = time.monotonic() + 6.0
        while "tasks" not in (board.state(keys=("stack",)).get("stack") or ()):
            assert time.monotonic() < end, "the task manager never opened: %r" % (
                board.state(keys=("cart", "front", "stack")),)
            board.drain(0.3)
    finally:
        assert board.pyexec("%s.set_button('start', False)" % src), board.last_error


def _home(board):
    """Super, then the task manager's Home: the run in front joins the
    running set held, the console goes home (tasks_ui's HOME verb)."""
    _super(board)
    assert board.pyexec("ws.close_tasks(home=True)"), board.last_error


def _switch_to(board, title):
    """Super, then the task manager's Switch to on `title`'s row
    (tasks_ui's SWITCH verb)."""
    _super(board)
    assert board.pyexec("ws.tasks_switch([p.key for p in ws.procs.list "
                        "if p.title() == %r][0])" % title), board.last_error


def _banner(board, posted):
    """A Moy Mesh notification over the game, its banner pressed: the game
    minimised, Moy Mesh opened (console_notices.Notices.note_pressed)."""
    nid = board.pyval(
        "__import__('notifications').NOTES.post("
        "__import__('scheduler').SCHED.find('moymesh').pid, 'Bench', 'over the game')",
        strict=True)
    assert nid, "Moy Mesh's service could not post"
    posted.append(nid)
    board.drain(0.6)
    line = board.cmd("tap 160 14", wait_for="REMOTE tap")
    assert line is not None, "the tap was not taken"


# A cycle: from the game in front back to it. The banner opens Moy Mesh over
# the game, the home and Switch to bring each back; Super last, over the
# game a switch brought back.
STEPS = (
    ("banner over the game", lambda b, n: _banner(b, n), MESH),
    ("Moy Mesh home", lambda b, n: _home(b), None),
    ("Moy Mesh from home", lambda b, n: _launch(b, MESH), MESH),
    ("game by Switch to", lambda b, n: _switch_to(b, GAME), GAME),
    ("game home", lambda b, n: _home(b), None),
    ("game from home", lambda b, n: _launch(b, GAME), GAME),
)


def _gone(board, what):
    """The board stopped answering: its crash record and internal SRAM once
    it is back, for the failure's message."""
    end = time.monotonic() + 120.0
    while time.monotonic() < end:
        try:
            if board.state(keys=("cart",)) is not None:
                break
        except Exception:  # noqa: BLE001 -- a board between resets
            pass
        board.drain(2.0)
    crash = board.pyval("__import__('crash_guard').last_crash()", timeout=10)
    sram = board.cmd("sram", wait_for="SRAM", timeout=10)
    return "%s; crash %s; %s" % (what, json.dumps(crash), sram)


def _measure(board, label, crash0, up, want):
    """The step's figures, and the console's and the heaps' health."""
    st = board.state(keys=("cart", "front", "stack", "cart_error", "vm"))
    assert st, _gone(board, "%s: `state` did not answer" % label)
    assert st.get("vm") is not False, (
        "%s: the launch stopped the VM, the running set and the station's client "
        "with it: %r" % (label, st))
    now = board.pyval(_UP, timeout=10)
    assert isinstance(now, int) and now > up[0], _gone(
        board, "%s: the board restarted (ticks %r after %r)" % (label, now, up[0]))
    up[0] = now
    crash = board.pyval(_CRASH, timeout=10)
    assert crash == crash0, "%s: a crash was recorded: %r" % (label, crash)
    assert not st.get("cart_error"), "%s: %r" % (label, st["cart_error"])
    if want is not None:
        assert st.get("cart") == want, "%s: %r in front, not %s" % (label, st, want)
    else:
        assert not st.get("cart") and not st.get("front"), "%s: not home: %r" % (label, st)
    free, largest, low = board.pyval(_SRAM, timeout=10, strict=True)
    path = board.pyval("[c['path'] for c in ws.carts.all if c['title'] == %r][0]" % DOOM,
                       timeout=10, strict=True)
    got = board.pyval(_INTACT % path, timeout=30)
    assert isinstance(got, tuple) and got[1] is True and got[2] > 0, _gone(
        board, "%s: the heaps are not intact: %r" % (label, got))
    board.pyval("__import__('moy_kernel').sram_watch(True)", timeout=10)
    return {"step": label, "free": free, "largest": largest, "low": low,
            "front": st.get("front"), "cart": st.get("cart"),
            "pid": board.pyval(_PID, timeout=10)}


@needs("console", "handheld", "media", "wasm", "lora", "elf", "net")
def test_switching_under_music_mesh_and_doom(board):
    from on_glass import published
    with published(board, glass.BOARD_DIR, "doom", "moymesh") as titles:
        assert titles == [DOOM, MESH], titles
        _switching(board)


def _switching(board):
    n0 = len(board.lines)
    st = board.state(keys=("cart",))
    assert not st.get("cart") and board.pyval("len(ws.procs.list)", strict=True) == 0, (
        "the check starts at the home with nothing running: %r" % st)
    assert board.pyval("__import__('dev_media').running()", strict=True) == 0, \
        "something already plays"
    assert board.pyval(_PID, strict=True) == 1, "the home runs as the shell"
    crash0 = board.pyval(_CRASH, strict=True)
    up = [board.pyval(_UP, strict=True)]
    posted = []
    rows = []
    from on_glass import give_consent_back, jet_push, take_consent
    consent = take_consent(board)
    jet_push(board, glass.BOARD_DIR)
    try:
        board.pyval("__import__('moy_kernel').sram_watch(True)", timeout=10)
        # the station a person picks in Music: what its first row's play does
        _launch(board, MUSIC)
        board.drain(SETTLE)
        assert board.pyexec("m = __import__('music_app')\nst = m.STREAM.stations[0]\n"
                            "m.STREAM.play('radio', st[0], st[2])"), board.last_error
        end = time.monotonic() + 20.0
        while (board.pyval("(__import__('dev_media').now() or {}).get('state')")
               != "playing"):
            assert time.monotonic() < end, board.pyval("__import__('dev_media').now()")
            board.drain(0.5)
        rows.append(_measure(board, "Music", crash0, up, MUSIC))
        _home(board)
        board.drain(SETTLE)
        rows.append(_measure(board, "Music home", crash0, up, None))
        _launch(board, MESH)
        board.drain(SETTLE)
        rows.append(_measure(board, "Moy Mesh", crash0, up, MESH))
        _home(board)
        board.drain(SETTLE)
        rows.append(_measure(board, "Moy Mesh home", crash0, up, None))
        # Doom beside them: it runs beside the console, or the console stops
        # the VM for it; either way its end gives the console back, with no
        # crash and the station still playing (a VM stop keeps the music).
        _launch(board, DOOM)
        # The run is in front once its load is done (a stop's restart of the
        # VM included); a refusal stays the console's, with its notice.
        end = time.monotonic() + 30.0
        while True:
            st = board.state(keys=("front", "notice"))
            if st and st.get("front"):
                break
            assert time.monotonic() < end, "Doom did not come up: %r" % (st,)
            board.drain(0.5)
        board.drain(SETTLE)
        assert board.cmd("end", wait_for="REMOTE", timeout=20.0) == "REMOTE end"
        # The console is back when `state` is its own again: a run in front
        # answers the kernel's, which carries `front`.
        end = time.monotonic() + 90.0
        while True:
            st = board.state(keys=("front", "stack"))
            if st and not st.get("front") and st.get("stack"):
                break
            assert time.monotonic() < end, _gone(board, "Doom's end: the console did not come back")
            board.drain(1.0)
        board.leave_cart()
        board.drain(SETTLE)
        rows.append(_measure(board, "after Doom", crash0, up, None))
        assert board.pyval("(__import__('dev_media').now() or {}).get('state')") \
            == "playing", "the station stopped across Doom's run"
        _launch(board, GAME)
        board.drain(SETTLE)
        rows.append(_measure(board, "game", crash0, up, GAME))
        for c in range(CYCLES):
            for name, act, want in STEPS:
                label = "%d %s" % (c + 1, name)
                act(board, posted)
                board.drain(SETTLE)
                rows.append(_measure(board, label, crash0, up, want))
                assert board.pyval("(__import__('dev_media').now() or {}).get('state')") \
                    == "playing", "%s: the station stopped" % label
    finally:
        # the kernel's verdict on a launch that stopped the VM: its shape and need
        for line in board.lines[n0:]:
            if "STOP " in line:
                print(line.strip())
        for r in rows:
            print("SWITCH %-22s free %6d largest %6d low %6d  pid %s  %s%s" % (
                r["step"], r["free"], r["largest"], r["low"], r["pid"], r["cart"],
                " (front)" if r["front"] else ""))
        _back(board, posted)
        import push_cart
        push_cart.drop_folders(board, [GAME_FOLDER])
        give_consent_back(board, consent)
    stale = [(r["step"], r["pid"]) for r in rows if r["cart"] is None and r["pid"] != 1]
    assert not stale, "the home runs as another process: %r" % stale
    least = min(rows, key=lambda r: r["low"])
    assert least["low"] >= MARGIN_KB * 1024, (
        "internal SRAM went to %d bytes at `%s` (margin %d KB)"
        % (least["low"], least["step"], MARGIN_KB))


def _back(board, posted):
    """The board as the check found it: nothing running, nothing playing,
    its notifications gone."""
    try:
        if board.state(keys=("cart",)) is None:
            return
    except Exception:  # noqa: BLE001 -- the failure's own message says why
        return
    if "tasks" in (board.state(keys=("stack",)).get("stack") or ()):
        board.pyexec("ws.close_tasks()")
        board.drain(1.0)
    board.leave_cart()
    board.pyexec("[ws.procs.close(p) for p in list(ws.procs.list)]")
    board.drain(1.0)
    # The station is the shell's: stopped as the shell, whatever process the
    # console's work runs as after the switches.
    board.pyexec("L = __import__('moy_log')\nw = L.current()\nL.current(1)\n"
                 "try:\n    __import__('dev_media').stop()\nfinally:\n    L.current(w)")
    for nid in posted:
        board.pyexec("__import__('notifications').NOTES.clear(%d)" % nid)
