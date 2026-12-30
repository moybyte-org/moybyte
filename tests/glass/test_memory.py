# Map (grep -n a name to jump there):
#   a_quiet_console_collects_its_garbage   the quiet collect, and a live heap left alone
#   a_ctrl_c_ends_a_front_run              Ctrl-C out of a run in front
#   soft_resets_leave_psram_flat           the soft resets, last
#   vm_stops_leave_psram_flat              the VM's stops
#   doom_runs_with_the_vm_down             a run with the VM down, and what ends a stuck one
#   a_big_buffer_the_heap_cannot_give_whole_is_pages   big buffers, and the area one gives back
#   mem_reports_the_heap                   the heap report
#   test_the_control_center_leaves_the_vm_stack_room   the VM task's stack: the control center, an app's deep page, a recursion
#   test_a_lua_heap_grows_by_a_few_blocks_of_psram     a Lua heap's blocks
"""The real allocator, late in the session: the heap report, the VM
task's stack under the deepest page, a quiet console's collector, a Ctrl-C
out of a run in front, the VM's stops and what a run with it down does, and
the soft resets, last."""

import json
import time

import pytest

import glass
from glass import needs
from on_glass import (cart_up, RESCAN, STUCK, STUCK_BUDGET_MS, _clear_to_console, _desk_back, _door,
                      _line_since, _push_folder, _said_since, _stopped_panel, push_fixture, rest_holders)


# The quiet tests' fill (`ws._qg`): 512-byte objects to 7/8 of the heap, or
# to where the heap stops giving them, less a margin. A heap that cannot
# grow (the Guition S3's PSRAM at its split reserve, the Editor built) is cut
# into runs too short for one before the 7/8, and a fill that raised there
# would leave the console no room and its objects held. `ws._qr`: the heap's
# size and what is allocated, with the fill in it.
_FILL = """import gc
gc.collect()
ws._qg = []
try:
    for _ in range(8):
        n = (gc.areas()[1] * 7 // 8 - gc.mem_alloc()) // 512
        if n <= 0:
            break
        ws._qg.extend(bytearray(496) for _ in range(n))
except MemoryError:
    del ws._qg[-32:]
ws._qr = (gc.areas()[1], gc.mem_alloc())
"""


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
    watchdog.

    The collector's count is read in the snippet that leaves the fill
    garbage, so the pause is timed from there: a second's gap between the
    harness's next lines (a host busy with every board's suite) is a quiet
    pause too, and a count read after it already holds the collect."""
    import time
    try:
        board.pyexec(_FILL + "ws._qg = None\nws._qc = gc.pauses()[0]\n", strict=True)
    finally:
        board.pyexec("ws._qg = None", strict=True)
    held, used = board.pyval("ws._qr", strict=True)
    assert used * 4 > held * 3, "the fill left the heap %d of %d bytes" % (used, held)
    c0 = board.pyval("ws._qc", strict=True)
    time.sleep(3.0)
    c1, now = board.pyval("(__import__('gc').pauses()[0], __import__('gc').mem_alloc())",
                          strict=True)
    assert c1 > c0, "no collection in a quiet pause over a heap %d of %d bytes " \
        "(%d allocated 3 s later)" % (used, held, now)


def a_quiet_console_leaves_a_live_heap_alone(board):
    """The quiet collect's retry (native/moy_kernel/moy_loop_board.c): a
    collect that leaves the heap over its mark found it live, and the pauses
    after it take none until the heap has allocated more -- a fresh S3
    boot's one-area heap is 4/5 shelf, and without the retry every line and
    keypress was followed by a whole-heap collect that freed nothing. The
    fill is kept live, in the 512-byte objects the garbage test uses."""
    import time
    try:
        board.pyexec(_FILL, strict=True)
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


def a_ctrl_c_ends_a_front_run(board, spec="bullet storm", title="Bullet Storm", clear=0,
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
    st = cart_up(board)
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
            if board.state(keys=("stack",))["stack"]:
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
    st = cart_up(board)
    try:
        assert bool(st.get("front")) is front and not st.get("cart_error"), \
            "%s did not run again after the soft reset: %r" % (title, st.get("cart_error"))
    finally:
        board.cmd("end" if st.get("front") else "py ws.spine.exit()", wait_for="REMOTE")
        board.drain(1.5)


KSTOP_JITTER = 64


def _kstop_after(line):
    """`KSTOP i/n after psram=FREE/LARGEST int=... dma=...` -> (i, free, largest)."""
    head, rest = line.split("KSTOP ", 1)[1].split(" ", 1)
    free, largest = rest.split("psram=", 1)[1].split(" ", 1)[0].split("/")
    return int(head.split("/")[0]), int(free), int(largest)


def soft_resets_leave_psram_flat(board, n=6, per_cycle=60.0):
    """`kstop N`: N soft resets of the VM with the kernel's drivers alive
    (native/moy_kernel/moy_kernel.h). With the VM down, PSRAM free
    and its largest block hold flat across the cycles (a leak a cycle shows
    by the third): whatever a VM left behind would compound into a boot
    that runs out (the Guition S3 stranded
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
            if board.state(keys=("stack",))["stack"]:
                break
        except RuntimeError:
            pass
        assert time.time() < end, "the console never came back after kstop"


def vm_stops_leave_psram_flat(board, n=20, per_cycle=60.0):
    """`kstop N stop`: N real stops and starts of the VM with no cart
    (docs/history/kernel_cartpath_2026-10.md section 5). Each cycle sets a route and a
    lease on the kernel's tables before the stop and reads them back with the
    VM down (`route=kstop lease=kstop` on the KSTOP down line); the heaps read
    then -- the first heap area freed with the VM -- hold flat from the second
    cycle, the largest block to the byte and free within KSTOP_JITTER. The
    app ABI's grants (`grants=N`, native/moy_app) read the same from the
    second cycle: each start re-registers the shipped apps onto the rows they
    had. The first stop's console ran its autostart services, whose run
    grants the stop leaves for the next start to end; each later cycle stops
    at its first frame, before they start. And the clipboard, a kernel row,
    holds what was put before the first stop."""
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
    assert grants[-1] not in ("-", "0") and len(set(grants[1:])) == 1, (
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
    so, and the VM comes back by itself, with nothing pressed: its Player
    reads the run as stuck with the VM down and opens the cart on the panel
    with the stuck words. Returns the board's stuck line."""
    title = STUCK["wasm"][0]
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    board.pyval("__import__('moy_play').watch(%d)" % STUCK_BUDGET_MS, strict=True)
    n0 = len(board.lines)
    try:
        line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=30)
        assert line is not None and title in line, line
        line, at = _line_since(board, n0, "STOP running", 60)
        assert line is not None, "the run never started"
        said = _line_since(board, at, "PLAY stuck:", STUCK_BUDGET_MS / 1000.0 + 10.0)[0]
        assert said is not None and "stuck: one frame ran over 2 s" in said, said
        # (the stop's line can share the stuck line's burst: read from it)
        assert _said_since(board, n0, "STOP refused or raised", 10), "the stop never said it raised"
        assert _said_since(board, n0, "STOP 1/1 ended", 30), "the VM never came back"
        st = _stopped_panel(board)
        assert st.get("cart") == title, st
        assert "stuck: one frame ran over 2 s" in (st.get("cart_error") or ""), st
        info = board.pyval("__import__('moy_play').info()", strict=True)
        assert info[12] is True and info[14] is True, info
        board.leave_cart()
        print("\nSTUCK down: %s" % said.strip())
        return said
    finally:
        board.pyval("__import__('moy_play').watch(0)", strict=True)
        board.cmd("vmstop need", wait_for="REMOTE vmstop")


# The PSRAM heap's largest block (esp32.idf_heap_info: the PSRAM region is the
# one over 4 MB).
_PS_LARGEST = ("max(r[2] for r in __import__('esp32').idf_heap_info(__import__('esp32').HEAP_DATA)"
               " if r[0] > (4 << 20))")

_CUT_AND_ASK = """
import moy_alloc, moy_pages, uctypes
fill = []
out = None
ink = b'\\xa5' * 4096
zero = bytes(4096)
cap = sum(r[0] for r in __import__('esp32').idf_heap_info(
    __import__('esp32').HEAP_DATA) if r[0] > (4 << 20)) // (64 * 1024)
try:
    while %(lg)s >= 128 * 1024 and len(fill) < cap:
        fill.append(moy_alloc.alloc(64 * 1024))
    fill.sort(key=uctypes.addressof)
    runs = [[fill[0]]]
    for v in fill[1:]:
        if uctypes.addressof(v) - uctypes.addressof(runs[-1][-1]) < 65 * 1024:
            runs[-1].append(v)
        else:
            runs.append([v])
    kept, holes = [], []
    for r in runs:
        for i, v in enumerate(r):
            (holes if i %% 10 and i < len(r) - 1 else kept).append(v)
    fill, kept, runs = kept, None, None
    for v in holes:
        for i in range(0, len(v) - 4095, 4096):
            v[i:i + 4096] = ink
        moy_alloc.free(v)
    nholes, holes = len(holes), None
    lg = %(lg)s
    st = (moy_pages.stats(), [r for r in __import__('esp32').idf_heap_info(
        __import__('esp32').HEAP_DATA) if r[0] > (4 << 20)], nholes)
    used = st[0][1]
    try:
        v = moy_alloc.alloc(600 * 1024)
    except MemoryError:
        v = None
    took = moy_pages.stats()[1] - used
    clean = v is not None and all(bytes(v[i:i + 4096]) == zero for i in range(0, len(v), 4096))
    if v is not None:
        moy_alloc.free(v)
    out = (lg, v is not None, took, clean, moy_pages.stats()[1] - used, st)
finally:
    for v in fill:
        moy_alloc.free(v)
ws._pg_cut = out
"""


def a_big_buffer_the_heap_cannot_give_whole_is_pages(board):
    """moy_alloc.alloc (a caps-named buffer, as big as Paint's 614,400 B drawing) takes
    PSRAM pages where the heap has no block that size
    (native/moy_alloc/modmoy_alloc.c). PSRAM is filled with 64 KB buffers,
    up to as many as its size holds (a fixed count a P4's 32 MB outgrows
    leaves it a block of megabytes), and in each run of them side by side
    all but every tenth and the run's last are inked and freed: holes of at
    most 576 KB the kept ones pin apart, so the heap's largest block is under
    the 600 KB asked while its holes hold the pages. A run shorter than
    eleven gives its middle too, which is where the pages are when PSRAM
    is cut into short runs (a long suite, the task stacks and decoders it
    keeps there). Small holes in many, not big ones in a few, so the cut gives
    pages where a long suite has left PSRAM short (800 KB a hole cost the
    400 KB halves the cut once took, and two of those cannot give 600 KB). The
    buffer comes out of the page window, zeroed over the ink, and its pages
    go back with it. The cut, the buffer and the fill's free are one exec, so
    no frame allocates between them."""
    if not board.pyval("__import__('moy_pages').stats()[0]", strict=True):
        pytest.skip("this board has no page window")
    board.pyexec(_CUT_AND_ASK % {"lg": _PS_LARGEST}, strict=True, timeout=60)
    lg, got, took, zero, kept, st = board.pyval("ws._pg_cut", strict=True)
    board.pyexec("del ws._pg_cut", strict=True)
    assert lg < 600 * 1024, "the cut left a %d-byte block" % lg
    assert got, "600 KB refused with the heap's largest block %d bytes: pages, heap %r" % (lg, st)
    assert took >= 600 * 1024, "the buffer took %d bytes of the window" % took
    assert zero, "a buffer of pages came back unzeroed"
    assert kept == 0, "%d bytes of the window stayed mapped after its free" % kept


# A big transient at the idle desk (#389, tools/patch_gc_solo.py): a request
# larger than the heap's largest gap, whatever the session before it grew,
# grows an area of its own, small objects made and kept while it lives go
# elsewhere, and once it dies a collect gives its area back. The heap's areas
# are the PSRAM ledger's heap kind. (areas before, with it, after it died, its
# bytes); None without the ledger.
_SOLO = """
import gc, moy_mem
def _solo():
    kinds = [k for k in range(moy_mem.KINDS) if moy_mem.kind_name(k) == "heap"]
    if not kinds:
        return None
    gc.collect()
    before = moy_mem.held(kinds[0])
    n = max(a[4] for a in gc.area_map()) + 64 * 1024
    big = bytearray(n)
    grown = moy_mem.held(kinds[0])
    keep = [bytes(24) for _ in range(500)]
    big = None
    gc.collect()
    after = moy_mem.held(kinds[0])
    keep = None
    return before, grown, after, n
ws._g["_solo"] = _solo
"""


def a_big_transient_gives_its_area_back(board):
    board.pyexec(_SOLO, strict=True)
    try:
        got = board.pyval("ws._g['_solo']()", strict=True, timeout=60)
    finally:
        board.pyexec("del ws._g['_solo']\nimport gc\ngc.collect()", strict=True)
    if got is None:
        pytest.skip("this board's gc heap is not the PSRAM ledger's")
    before, grown, after, big = got
    print("\nSOLO %s: gc areas %d KiB, %d with the transient, %d once it died"
          % (glass.BOARD, before // 1024, grown // 1024, after // 1024))
    assert grown >= before + big, "the transient did not grow the heap: %r" % (got,)
    assert after <= before + 64 * 1024, (
        "the heap's areas held %d bytes before a %d-byte transient and %d after it died"
        % (before, big, after))


@needs("console")
def test_a_big_transient_gives_its_area_back(board):
    a_big_transient_gives_its_area_back(board)


def mem_reports_the_heap(board):
    line = board.cmd("mem", wait_for="REMOTE mem")
    assert line is not None and "live=" in line and "free=" in line, line


@needs("console")
def test_mem_reports_the_heap(board):
    mem_reports_the_heap(board)


# What the VM task's stack keeps free under the control center (an app's
# section a page drawn inside its page) over the bar, its battery drawn as a
# level, low and
# charging (the hand-drawn glyph is a canvas the bar's page calls back into
# Python for). A CoreS3 ran its 16 KB out there on 2026-12-05. The margin is
# the UI tree walk's floor (MicroPython's 1 KB under its limit, the engine's
# UIT_STACK_RESERVE over it) and a KB more: under it, a page a little deeper
# is a frame error.
STACK_MARGIN = glass.floor("STACK_MARGIN", 4096)

_GAUGE = """
class _Gauge:
    def __init__(self, lvl, chg):
        self.lvl, self.chg = lvl, chg
    def level(self):
        return self.lvl
    def charging(self):
        return self.chg
ws._sg = (ws.battery, _Gauge)
ws.close_popover()
"""


@needs("console")
def test_the_control_center_leaves_the_vm_stack_room(board):
    board.pyexec(_GAUGE, strict=True)
    lows = []
    try:
        for lvl, chg in ((97, False), (9, False), (55, True)):
            board.pyexec("ws.battery = ws._sg[1](%r, %r)" % (lvl, chg), strict=True)
            time.sleep(0.5)
            assert board.pyval("__import__('moy_kernel').stack_watch(True)", strict=True) is True
            board.pyexec("ws.widget_tap('control')", strict=True)
            time.sleep(1.0)
            assert board.pyval("ws.sysmenu.open and ws.sysmenu.widget", strict=True) == "control"
            board.pyexec("ws.close_popover()", strict=True)
            time.sleep(0.5)
            lows.append(board.pyval("__import__('moy_kernel').stack_watch(False)", strict=True))
    finally:
        board.pyexec("ws.close_popover()\nws.battery = ws._sg[0]\nws._sg = None", strict=True)
    assert min(lows) >= STACK_MARGIN, "the VM task's stack kept %s bytes free" % lows


# An app's page draws deeper than the shell's: Python, Lua and the tree's walk
# on the one stack. The containers stand as Moy Home's do round a button of
# its Home (tests/fixtures/apps/moyhome.moy).
DEEP_PAGE = """
ui.app("Deep Page")
local s = ui.state { over = ui.enum("no", "yes", { init = "no" }), n = 7 }
ui.action("go", "Go on", function() s.n = s.n + 1 end)
local bare = { size = "large", pad = 0 }
local function split(dir, sizes, body)
  ui.split({ dir = dir, sizes = sizes, gap = 0, pad = 0 }, body)
end
ui.page("deep", function()
  ui.switch("over", { yes = function() ui.label("over it") end, no = function()
    split("col", { "1*", "2*" }, function()
      ui.label("over")
      split("row", { "2*", "1*" }, function()
        ui.group("", bare, function()
          split("col", { "1*", "2*" }, function()
            ui.label("{n} beside")
            split("row", { "1*" }, function()
              split("col", { "1*" }, function()
                split("row", { "1*" }, function()
                  ui.group("", bare, function()
                    ui.grid({ cols = 1, rows = 1, gap = 1 }, function()
                      ui.button("go", { label = "{n}  Go on", icon = "timer", kind = "tonal" })
                    end)
                  end)
                end)
              end)
            end)
          end)
        end)
        ui.label("under")
      end)
    end)
  end })
end, { title = "Deep Page" })
"""


@needs("console", "lua")
def test_an_apps_deep_page_leaves_the_vm_stack_room(board, tmp_path):
    folder = tmp_path / "deep_page.moy"
    folder.mkdir()
    (folder / "main.lua").write_text(DEEP_PAGE)
    (folder / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Deep Page", "id": "glass.deep_page", "runtime": "lua",
        "main": "main.lua", "extensions": ["moybyte.uitree"],
        "moybyte": {"type": "app", "permissions": []}}))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(folder), root + "/deep_page.moy")
    board.pyval(RESCAN, timeout=60)
    _clear_to_console(board, _door()["clear"])
    assert board.pyval("__import__('moy_kernel').stack_watch(True)", strict=True) is True
    try:
        board.cmd("run deep page", wait_for="REMOTE run")
        assert cart_up(board, "Deep Page").get("cart") == "Deep Page"
        time.sleep(2.0)
        low = board.pyval("__import__('moy_kernel').stack_watch(False)", strict=True)
    finally:
        board.leave_cart()
    assert low >= STACK_MARGIN, "the VM task's stack kept %d bytes free" % low


# What a recursion at its limit leaves the VM task: the stack check's reserve
# (tools/patch_stack_margin.py, 4096) less the frame that runs between two
# checks and the RuntimeError's own making. The C the deepest frame calls
# runs in it; the port's stock margin left about 100 bytes here and a board
# reset on "A stack overflow in task mp_task".
RECURSION_LEAVES = glass.floor("RECURSION_LEAVES", 3072)
# The depth a plain function still reaches from the dev channel's own depth.
RECURSION_DEPTH = glass.floor("RECURSION_DEPTH", 32)

_RECURSE = """
import moy_kernel
def _d1(n):
    ws._g['_n'] = n
    _d1(n + 1)
def _d2(n, a=1, b=2, c=3):
    x = a + n; y = [x, b]; z = {'k': y}
    ws._g['_n'] = n
    return _d2(n + 1, x, b, c) + len(z)
class _T:
    def walk(self, n):
        ws._g['_n'] = n
        try:
            return self.walk(n + 1)
        finally:
            pass
out = []
for fn in (_d1, _d2, _T().walk):
    moy_kernel.stack_watch(True)
    try:
        fn(0)
    except RuntimeError:
        pass
    out.append((ws._g['_n'], moy_kernel.stack_watch(False)))
ws._rec = out
"""


@needs("console")
def test_a_recursion_at_its_limit_leaves_the_vm_task_its_reserve(board):
    """Three shapes of runaway recursion (a plain call, one with locals and
    containers, a method under try/finally) each end in RuntimeError with
    the reserve still free under the deepest frame, and still reach a
    working depth."""
    board.pyexec(_RECURSE, strict=True, timeout=30)
    got = board.pyval("ws._rec", strict=True)
    board.pyexec("ws._rec = None", strict=True)
    assert min(low for _n, low in got) >= RECURSION_LEAVES, (
        "(depth reached, least stack free) by shape: %r" % (got,))
    assert min(n for n, _low in got) >= RECURSION_DEPTH, (
        "(depth reached, least stack free) by shape: %r" % (got,))


@needs("console")
def test_a_big_buffer_the_heap_cannot_give_whole_is_pages(board):
    a_big_buffer_the_heap_cannot_give_whole_is_pages(board)


@needs("console")
def test_a_quiet_console_collects_its_garbage(board):
    a_quiet_console_collects_its_garbage(board)


@needs("console")
def test_a_quiet_console_leaves_a_live_heap_alone(board):
    a_quiet_console_leaves_a_live_heap_alone(board)


@needs("console", "lua")
def test_a_ctrl_c_ends_a_run_in_front_and_reaches_the_repl(board):
    a_ctrl_c_ends_a_front_run(board, clear=_door()["clear"])


LUA_POOL = ("(lambda a: (sum(r[2] for r in __import__('moy_kernel').kalloc_sites(True)), a[6], a[5]))"
            "(__import__('moycore').alloc_stats())")


@needs("console", "lua")
def test_a_lua_heap_grows_by_a_few_blocks_of_psram(board):
    """Lua's chunks come side by side in slabs (native/moycore/moycore_lua.c):
    one block of the ledger's a chunk left an 8 KB hole beside each, and an
    app with a megabyte of Lua had no larger piece of PSRAM than 23 KB."""
    title = "Brick Siege Lua"
    push_fixture(board, title)
    _clear_to_console(board, _door()["clear"])
    board.cmd("run brick siege lua", wait_for="REMOTE run")
    assert cart_up(board, title).get("cart") == title
    try:
        blocks, chunks, cap = board.pyval(LUA_POOL, strict=True)
        err = board.pyval("ws.run.player.lua.exec('KEEP = {} for i = 1, 9000 do KEEP[i] = "
                          "{ i } end', 'grow')", timeout=20, strict=True)
        assert err is None, err
        blocks2, chunks2, cap2 = board.pyval(LUA_POOL, strict=True)
    finally:
        board.leave_cart()
    assert cap2 - cap > 400 * 1024 and chunks2 - chunks > 40
    assert blocks2 - blocks <= (chunks2 - chunks) // 3, \
        "%d chunks took %d blocks" % (chunks2 - chunks, blocks2 - blocks)


# The VM stop (docs/history/kernel_cartpath_2026-10.md section 5): the kernel stops the
# VM and starts it again with no cart, the route and the lease set before each
# stop read back after it, PSRAM flat while it is down; Doom runs with no VM
# (its fit forced to fail), `state` says so, and its end -- the dev channel's
# `end`, or a Ctrl-C -- brings a VM back. Each ends on a freshly started VM,
# as the soft resets below do.
@needs("console", "vm_stop")
def test_vm_stops_leave_psram_flat_and_the_routes_read_back(board):
    vm_stops_leave_psram_flat(board, n=5)


@needs("console", "wasm", "vm_stop")
def test_doom_runs_with_the_vm_down(board, doom):
    doom_runs_with_the_vm_down(board, doom, hold_link=True)


@needs("console", "wasm", "vm_stop")
def test_a_ctrl_c_during_a_stopped_run_reaches_a_vm(board, doom):
    doom_runs_with_the_vm_down(board, doom, ctrl_c=True)


@needs("console", "wasm", "vm_stop")
def test_a_run_off_the_shelf_keeps_the_vm_for_its_place(board, doom):
    a_run_off_the_shelf_keeps_the_vm_for_its_place(board, doom)


@needs("console", "wasm", "vm_stop")
def test_a_stuck_run_with_the_vm_down_is_ended(board, stuck_carts):
    a_stuck_run_with_the_vm_down_is_ended(board)


# LAST in the module: the soft resets end on a freshly started VM.
@needs("console")
def test_soft_resets_leave_psram_flat(board):
    soft_resets_leave_psram_flat(board)
