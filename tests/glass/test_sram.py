"""Starts under a grown Lua heap: what takes internal SRAM mid-run starts
while a Lua cart's heap has grown to its floor, and the internal free never
drops under the margin.

A Lua run takes internal SRAM until the board's floor is left and then
spills into PSRAM (native/moycore, `sram_report`), so the idle desk's number
cannot see what a start mid-run meets. SRAM Grow (tests/fixtures) grows its
heap past the floor and keeps it; with the run up each check starts what a
cart or the console starts mid-run, the radio as a multiplayer cart opens it
(`moybyte.dev_open("net", ...)`, the start that failed on the T-Deck under
Moy Party Pack, device/moycore_glue.py's RADIO_FLOOR_KB), the USB host's
stop and start (the drive's turn at the port), and the speaker. The window's
least internal free is IDF's local low-water (`moy_kernel.sram_watch`),
from the launch to the end of the start.

MARGIN_KB is what a board keeps free under any start: the WiFi driver's
dynamic receive buffers and lwIP's pbufs come from it while the station
runs, and a start that leaves less has left the next frame's driver
allocations to chance. A board's floors file may set SRAM_MARGIN_KB.

Each start's numbers go into the suite's perf record (tests/glass/perf.py):
the window's least free, and the USB host's internal SRAM held (what its
stop gives back).
"""

import contextlib
import time

import glass
from glass import perf
import perf_pass
from glass import needs
from on_glass import JET_TITLE, cart_up, jet_push, rest_holders, station_up

MARGIN_KB = glass.floor("SRAM_MARGIN_KB", 16)

# The heap_caps set moy_kmem's internal SRAM is (native/moy_kernel/moy_kmem.h,
# MOY_KMEM_SRAM_CAPS): INTERNAL | 8BIT, and DMA on a P4, where it keeps the
# LP SRAM and the SPM out; the set IDF's local low-water is read over.
CAPS = 0x80C if glass.has("esp32p4") else 0x804
FREE = "sum(r[1] for r in __import__('esp32').idf_heap_info(%d))" % CAPS


def free(board):
    return board.pyval(FREE, timeout=10, strict=True)


@contextlib.contextmanager
def grown(board, title):
    """`title` running with its Lua heap past the floor (the allocator's
    PSRAM fallback taken), inside the low-water window; yields a dict the
    window's least free (`low`, bytes) is put in at the end."""
    board.pyval("__import__('moy_kernel').sram_watch(False)", timeout=10)
    assert board.pyval("__import__('moy_kernel').sram_watch(True)",
                       timeout=10, strict=True) is True
    out = {"low": None}
    try:
        reply = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
        assert reply is not None and "no cart match" not in reply, reply
        st = cart_up(board, title, most=10.0)
        assert st.get("cart") == title and not st.get("cart_error"), st
        end = time.monotonic() + 20.0
        report = None
        while time.monotonic() < end:
            report = board.pyval("__import__('moycore').sram_report()", timeout=10)
            if report and report[1]:
                break
            board.drain(0.3)
        assert report and report[1], (
            "the heap never left internal SRAM for PSRAM: %r" % (report,))
        yield out
    finally:
        out["low"] = board.pyval("__import__('moy_kernel').sram_watch(False)",
                                 timeout=10)
        if board.state(keys=("cart",)).get("cart"):
            board.leave_cart()


# Whether a process holds a radio port (runtime/system/dev_handles.py): the
# state a cart is in front of names no radio holders.
NET_OPEN = ("any(type(x).__name__ == '_Net' for d in "
            "__import__('dev_handles').HANDLES.values() for x in d.values())")


# Our tasks that keep a stack in internal SRAM past a cart: the VM's, the
# speaker's feeder and a panel's flush feeder. The system's and
# the radio's are ESP-IDF's and NimBLE's. Every other lasting task's stack is
# PSRAM (native/moy_kernel/moy_tasks.h), and reads as its control block.
INTERNAL_STACKS = {"mp_task", "moy_audio", "moy_lcd_feed", "moy_axs_feed"}
CONTROL_BLOCK = 1024


@needs("esp32p4")
def test_the_l2_cache_is_the_console_s_and_the_heap_has_the_rest(board):
    """The image is linked for 512 KB of L2 cache (native/moy_kernel/moy_l2.c):
    the console's start has 256 KB of 64-byte lines, and the other 256 KB are
    a region of the heap."""
    size, line = board.pyval("[__import__('machine').mem32[0x3ff10000 + a] & 0xffff"
                             " for a in (0x278, 0x27c)]", timeout=10, strict=True)
    assert (size, line) == (1 << 10, 1 << 3)
    totals = board.pyval("[r[0] for r in __import__('esp32').idf_heap_info(%d)]" % CAPS,
                         timeout=10, strict=True)
    assert max(totals) >= 250 * 1024, totals


@needs("console", "wasm")
def test_a_compiled_run_leaves_no_task_stack_in_internal_sram(board):
    """A cart whose frames the glass takes from its own memory starts what
    composites them; what of that outlives the cart holds no internal stack,
    and on a flat P4 the engine that copied its frames goes with it."""
    jet_push(board, glass.BOARD_DIR)
    reply = board.cmd("run %s" % JET_TITLE.lower(), wait_for="REMOTE run")
    assert reply is not None and "no cart match" not in reply, reply
    try:
        assert cart_up(board, JET_TITLE, most=15.0).get("cart") == JET_TITLE
        board.drain(2.0)                # its first frames are on the glass
    finally:
        board.leave_cart()
    board.drain(2.0)
    got = perf_pass.parse_sram(board.cmd("sram", wait_for="SRAM", timeout=15))
    assert got is not None, "no SRAM line"
    kept = [(n, held) for n, part, held in got[1]
            if part not in ("system", "radio") and n not in INTERNAL_STACKS
            and held > CONTROL_BLOCK]
    assert not kept, "tasks with a stack in internal SRAM on the desk: %r" % (kept,)
    if glass.has("esp32p4") and not glass.rotated(board):
        before = free(board)
        assert board.pyval("__import__('moy_ppa').copy_release()", timeout=10, strict=True)
        left = free(board) - before
        assert left < CONTROL_BLOCK, "the run's end left its copy engine: %d bytes" % left


@needs("console", "lua", "net")
@glass.xfail_on("guition_p4", reason="#257: its C6 runs Guition's ESP-Hosted "
                "2.3.2 slave, which has no ESP-NOW shim, so a radio port's open "
                "fails EIO with any heap (2026-12-01)")
def test_the_radio_starts_under_a_grown_lua_heap(board, sram_grow):
    """A multiplayer cart whose heap has grown to its floor opens a radio
    port: the station starts and the port opens (an open that fails ends
    the run with its error), and internal SRAM never goes under the margin.
    The figure is kept by how many radios of the chip's own were up: where
    the budget has no room for Wi-Fi beside a running Bluetooth, the console
    puts Bluetooth down for it, and one radio's low is no measure of two's."""
    from on_glass import _ble
    with grown(board, "SRAM Grow Net") as w:
        end = time.monotonic() + 20.0
        opened = False
        st = board.state()
        while time.monotonic() < end and not st.get("cart_error"):
            opened = board.pyval(NET_OPEN, timeout=10, strict=True)
            if opened:
                break
            board.drain(0.3)
            st = board.state()
        board.drain(2.0)
        up = station_up(board)
        both = glass.has("esp32s3") and glass.has("ble") and board.pyval(
            "bool(getattr(%s, 'available', False))" % _ble(board), strict=True)
        st = board.state()
    assert not st.get("cart_error"), st["cart_error"]
    assert opened, "the run's port never opened"
    assert up is True, "the station is not up under the run's port: %r" % (up,)
    perf.took("sram low both radios start" if both else "sram low radio start",
              w["low"] / 1024.0, "KiB", perf_pass.HIGHER, sram=True)
    assert w["low"] >= MARGIN_KB * 1024, (
        "internal SRAM went to %d bytes under the radio's start (margin %d KB)"
        % (w["low"], MARGIN_KB))


@needs("console", "lua", "usb_host")
def test_the_usb_host_stops_and_starts_under_a_grown_lua_heap(board, sram_grow):
    """The USB host's stop and start (the drive's turn at the port) under a
    grown heap: the stop gives back what the host holds, the start brings
    every device the bus had back, and internal SRAM never goes under the
    margin. With nothing on the bus, the host's start and stop are the
    check."""
    usb = "__import__('moy_usb')"
    n0 = board.pyval("%s.count()" % usb, timeout=10, strict=True)
    with grown(board, "SRAM Grow") as w:
        f0 = free(board)
        rc = board.pyval("%s.port_yield()" % usb, timeout=20)
        board.drain(1.0)
        f1 = free(board)
        board.pyval("%s.port_resume()" % usb, timeout=20)
        end = time.monotonic() + 15.0
        n = None
        while time.monotonic() < end:
            board.drain(0.5)
            n = board.pyval("%s.count()" % usb, timeout=10)
            if n == n0:
                break
    assert rc == 0, "the host's stop refused: %r" % (rc,)
    assert n == n0, "the host came back with %r devices of %d" % (n, n0)
    perf.took("sram usb host", (f1 - f0) / 1024.0, "KiB", perf_pass.LOWER, sram=True)
    perf.took("sram low usb start", w["low"] / 1024.0, "KiB", perf_pass.HIGHER, sram=True)
    assert w["low"] >= MARGIN_KB * 1024, (
        "internal SRAM went to %d bytes under the USB host's start (margin %d KB)"
        % (w["low"], MARGIN_KB))


@needs("console", "lua", "speaker")
def test_the_speaker_starts_under_a_grown_lua_heap(board, sram_grow):
    """The speaker's start under a grown heap (it starts once a boot, at the
    first focus): it runs after, and internal SRAM never goes under the
    margin. Where an earlier check started it, the start is not this one's,
    and the record says so."""
    aud = "__import__('moy_audio')"
    running = board.pyval("%s.OUT_RUNNING" % aud, timeout=10, strict=True)
    was = board.pyval("%s.out()[0]" % aud, timeout=10, strict=True)
    with grown(board, "SRAM Grow") as w:
        f0 = free(board)
        got = board.pyval("%s.start()" % aud, timeout=20, strict=True)
        board.drain(1.0)
        f1 = free(board)
    assert got[0] == running, "the speaker did not start: %r" % (got,)
    if was == running:
        perf.RUN.errors["sram audio start"] = (
            "the speaker was running before the check: its start was not measured")
    else:
        perf.took("sram audio start", (f0 - f1) / 1024.0, "KiB", perf_pass.LOWER, sram=True)
    perf.took("sram low audio start", w["low"] / 1024.0, "KiB", perf_pass.HIGHER, sram=True)
    assert w["low"] >= MARGIN_KB * 1024, (
        "internal SRAM went to %d bytes under the speaker's start (margin %d KB)"
        % (w["low"], MARGIN_KB))


# The internal DMA-capable heap THE SRAM BUDGET reads (native/moy_play).
DMA_FREE = "sum(r[1] for r in __import__('esp32').idf_heap_info(0x80C))"
DMA_LARGEST = "max(r[2] for r in __import__('esp32').idf_heap_info(0x80C))"
SPEAKER = 8 * 1024          # its row there: what the speaker's first start keeps
SONG = "halves_cbr_48k.mp3"  # 12 s
PLAY_S = 20.0


def _song(board, path):
    import base64
    data = (glass.ROOT / "tests" / "fixtures" / "media" / SONG).read_bytes()
    board.pyexec("ws._song = open(%r, 'wb')" % path, strict=True)
    try:
        for i in range(0, len(data), 900):
            board.pyexec("ws._song.write(__import__('binascii').a2b_base64(%r))"
                         % base64.b64encode(data[i:i + 900]).decode(), strict=True)
    finally:
        board.pyexec("ws._song.close()\nws._song = None", strict=True)


def _plays(board, path, secs):
    """The song played for `secs` from a stop to a stop: (gaps, how much of
    real time reached the speaker)."""
    stats = "(lambda s, t: (s[2], s[1], t))(__import__('moy_audio').stats(), " \
            "__import__('time').ticks_ms())"
    board.pyexec("__import__('dev_media').play(%r, then=[%r] * 3)" % (path, path), strict=True)
    try:
        board.drain(2.0)
        g0, w0, t0 = board.pyval(stats, strict=True)
        board.drain(secs)
        g1, w1, t1 = board.pyval(stats, strict=True)
        state = board.pyval("(__import__('dev_media').now() or {}).get('state')", strict=True)
        assert state == "playing", state
        rate = board.pyval("__import__('moy_audio').rate()", strict=True)
        return g1 - g0, (w1 - w0) * 1000.0 / rate / (t1 - t0)
    finally:
        board.pyexec("__import__('dev_media').stop()", strict=True)
        board.drain(2.0)


@needs("console", "net", "ble", "media", "speaker")
def test_both_radios_start_after_the_speaker(board):
    """The speaker first, then Bluetooth and Wi-Fi: both come up, no
    request for internal memory is refused, a song beside them plays with no
    gap, and once they stop the largest free block is what it was: ESP-IDF's
    interrupt descriptions, which it never gives back, stand in a table
    (patches/esp_intr_descriptions_in_a_table.patch)."""
    from on_glass import _ble
    ble, dip = _ble(board), "__import__('moy_kernel').sram_dip"
    song = str(board.pyval("str(ws.carts_root)", strict=True)).rsplit("/", 1)[0] + "/_glass_song.mp3"
    was_ble = board.pyval("bool(getattr(%s, 'available', False))" % ble, strict=True)
    _song(board, song)
    refused = board.pyval(dip + "()[3]", strict=True)
    try:
        assert board.pyval("__import__('moy_audio').start()[0]", timeout=20, strict=True) == 1
        _plays(board, song, 3.0)
        speaker = board.pyval(DMA_FREE, timeout=10, strict=True)
        whole = board.pyval(DMA_LARGEST, timeout=10, strict=True)
        assert board.pyval(dip + "(True)", strict=True) is True
        assert board.pyval("%s.start()" % ble, timeout=30) is True, "Bluetooth did not start"
        board.drain(3.0)
        board.pyexec("ws.spine.wifi_hold('dev')", timeout=20, strict=True)
        board.drain(3.0)
        assert station_up(board) is True, "Wi-Fi did not start"
        gaps, real = _plays(board, song, PLAY_S)
        both = board.pyval(DMA_FREE, timeout=10, strict=True)
        least, block = board.pyval(dip + "()", strict=True)[:2]
    finally:
        board.pyval(dip + "(False)", timeout=10)
        board.pyexec("ws.spine.wifi_release('dev')", timeout=20)
        if not was_ble:
            board.pyval("%s.stop()" % ble, timeout=30)
        board.pyexec("__import__('os').remove(%r)" % song)
    board.drain(6.0)
    end = board.pyval(DMA_LARGEST, timeout=10, strict=True)
    print("AFTER speaker %d both radios %d; least %d block %d; gaps %d, %.3f of real time; "
          "largest %d to %d" % (speaker, both, least, block, gaps, real, whole, end))
    assert gaps == 0 and real > 0.98, (gaps, real)
    assert board.pyval(dip + "()[3]", strict=True) == refused, "internal memory was refused"
    if not was_ble and not rest_holders(board):
        assert end >= whole, "the radios left the largest free block cut"


@needs("console", "net", "ble", "media", "speaker", "lua", "esp32s3")
def test_music_and_a_service_start_beside_both_radios(board):
    """Bluetooth, then Wi-Fi, then music, then an app's service: each starts
    beside the ones before (THE SRAM BUDGET, native/moy_play/moy_play.h; the
    chip's own radio and the speaker share its internal heap), the music
    plays with no gap, no request for internal memory is refused, and each
    stop gives back what its start took, but for the speaker, which stays."""
    from on_glass import _ble
    ble, dip = _ble(board), "__import__('moy_kernel').sram_dip"
    song = str(board.pyval("str(ws.carts_root)", strict=True)).rsplit("/", 1)[0] + "/_glass_song.mp3"
    left = lambda: board.pyval(DMA_FREE, timeout=10, strict=True)
    was_ble = board.pyval("bool(getattr(%s, 'available', False))" % ble, strict=True)
    ran = board.pyval("__import__('moy_audio').out()[0]", strict=True) == 1
    _song(board, song)
    refused = board.pyval(dip + "()[3]", strict=True)
    desk = left()
    try:
        assert board.pyval("%s.start()" % ble, timeout=30) is True, "Bluetooth did not start"
        board.drain(3.0)
        board.pyexec("ws.spine.wifi_hold('dev')", timeout=20, strict=True)
        board.drain(3.0)
        assert station_up(board) is True, "Wi-Fi did not start beside Bluetooth (%d free)" % left()
        both = left()
        assert board.pyval(dip + "(True)", strict=True) is True
        gaps, real = _plays(board, song, PLAY_S)
        after = left()
        board.pyexec("import scheduler as S\n"
                     "ws._sv = S.SCHED.start({'id': 't.beside', 'title': 'beside', "
                     "'runtime': 'lua', 'permissions': [], 'src': "
                     "'function moy_start() moybyte.every(50, function() end) end'})", strict=True)
        assert board.pyval("ws._sv is not None", strict=True), "the service was refused"
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._sv)", strict=True)
        board.drain(2.0)
        _plays(board, song, 3.0)
        again = left()
        least, block = board.pyval(dip + "()", strict=True)[:2]
    finally:
        board.pyval(dip + "(False)", timeout=10)
        board.pyexec("ws.spine.wifi_release('dev')", timeout=20)
        if not was_ble:
            board.pyval("%s.stop()" % ble, timeout=30)
        board.pyexec("__import__('os').remove(%r)" % song)
    board.drain(4.0)
    end = left()
    print("BESIDE desk %d both radios %d after music %d again %d end %d; least %d block %d; "
          "gaps %d, %.3f of real time" % (desk, both, after, again, end, least, block, gaps, real))
    assert gaps == 0 and real > 0.98, (gaps, real)
    assert board.pyval(dip + "()[3]", strict=True) == refused, "internal memory was refused"
    speaker = 0 if ran else SPEAKER
    assert both - after <= speaker + CONTROL_BLOCK, (both, after)
    assert abs(after - again) <= CONTROL_BLOCK, "a second song kept %d bytes" % (after - again)
    if not rest_holders(board):
        assert desk - end <= speaker + 2 * CONTROL_BLOCK, (desk, end)
    perf.took("sram low both radios music", least / 1024.0, "KiB", perf_pass.HIGHER, sram=True)
