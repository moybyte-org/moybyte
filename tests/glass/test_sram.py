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
from on_glass import cart_up, station_up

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


# What a radio's start, a join and its end may take from the largest block for
# good: nothing but the rounding of a neighbour. What ESP-IDF makes at the
# first of each and keeps is made at boot (native/moy_net/moy_wifi.c,
# moy_wifi_reserve).
JOIN_KEPT = 2048


@needs("console", "net", "esp32s3")
def test_a_failed_join_gives_the_largest_block_back(board):
    """On a chip whose radio is its own, a join to a network that is not
    there, retried and then ended with the radio, leaves internal SRAM's
    largest block as it stood. The driver keeps an 84-byte semaphore for each
    task that calls it, the retry's timer task among them, and one made then
    halved the block until the next boot (#389). Only a boot's first failed
    join makes it, and no other check fails a join."""
    net = "__import__('moy_net')"
    largest = "max(r[2] for r in __import__('esp32').idf_heap_info(%d))" % CAPS

    def off(most=30.0):
        end = time.monotonic() + most
        while station_up(board):
            assert time.monotonic() < end, "the station never stopped"
            board.drain(0.5)
        board.drain(3.0)                # the driver's end, a moment after

    assert not board.state(keys=("wifi_held",)).get("wifi_held"), "a radio hold is left"
    off()
    before = board.pyval(largest, timeout=10, strict=True)
    assert board.pyexec("ws.spine.wifi_hold('dev')"), board.last_error
    try:
        board.drain(2.0)
        assert board.pyexec("%s.wifi_connect('moybyte-no-such-net', 'nopassword')" % net), \
            board.last_error
        end = time.monotonic() + 20.0
        while not board.pyval("%s.wifi_status()[5]" % net, strict=True):
            assert time.monotonic() < end, "the join to no network never failed"
            board.drain(0.5)
        board.drain(5.0)                # the retry, on the timer task
    finally:
        board.pyexec("ws.spine.wifi_release('dev')")
    off()
    after = board.pyval(largest, timeout=10, strict=True)
    print("JOIN %s: largest %d -> %d" % (glass.BOARD, before, after))
    assert after >= before - JOIN_KEPT, (
        "internal SRAM's largest block went from %d to %d bytes over a failed join"
        % (before, after))


# Whether a process holds a radio port (runtime/system/dev_handles.py): the
# state a cart is in front of names no radio holders.
NET_OPEN = ("any(type(x).__name__ == '_Net' for d in "
            "__import__('dev_handles').HANDLES.values() for x in d.values())")


@needs("console", "lua", "net")
@glass.xfail_on("guition_p4", reason="#257: its C6 runs Guition's ESP-Hosted "
                "2.3.2 slave, which has no ESP-NOW shim, so a radio port's open "
                "fails EIO with any heap (2026-12-01)")
def test_the_radio_starts_under_a_grown_lua_heap(board, sram_grow):
    """A multiplayer cart whose heap has grown to its floor opens a radio
    port: the station starts and the port opens (an open that fails ends
    the run with its error), and internal SRAM never goes under the margin."""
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
        st = board.state()
    assert not st.get("cart_error"), st["cart_error"]
    assert opened, "the run's port never opened"
    assert up is True, "the station is not up under the run's port: %r" % (up,)
    perf.took("sram low radio start", w["low"] / 1024.0, "KiB", perf_pass.HIGHER, sram=True)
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
