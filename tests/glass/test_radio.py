# Map (grep -n a name to jump there):
#   pkg_installs_a_cart_from_the_carts_repo  an install over the network
#   the_clock_syncs_when_the_network_comes_up  the time from the network
#   radio_memory_back               what a radio at rest gives back
#   ble_stops_and_starts_again      and ble_budget_reads_as_built_and_the_picker_scans: Bluetooth
#   wasm_load_unload_under_flush_and_wifi  and wasm_low_water_with_radios_up: compiled carts beside the radios
#   test_pkg_installs_a_cart_from_the_carts_repo  the tests start here
#   test_a_requests_radio_rests_and_goes_by_itself  a request's radio, an app's or a service's
#   test_bluetooth_waits_for_a_games_memory  and test_wifi_waits_for_a_games_memory
#   test_a_lobby_round_trip_leaves_internal_sram_where_the_first_left_it  the multiplayer lobby
"""The radio: an install from the carts repo, the clock from the network,
BLE stopped and started, and the compiled tier's memory with WiFi and BLE
up."""

import time

import board_config
import pytest

import glass
from glass import needs, check
from on_glass import (cart_up, WASM_RUN_SRAM_MAX, WASM_STEP_20000, _ble, _sh, pkg_update,
                      radio_rest_end, rest_holders, snd_plays, station_up, wasm_run)
from glass.test_services import alarm_service, rang
from glass.test_sram import DMA_FREE, grown


def pkg_installs_a_cart_from_the_carts_repo(board, ident="teapot"):
    """docs/os_2026-11.md P3.2's check: `pkg install` over the serial face
    fetches moybyte-org/carts' index (its source the default, no
    system/sources), installs `ident` through the one installer, and the
    shelf has it; `pkg remove` takes it off again. A board with no network
    skips."""
    st, out = _sh(board, "pkg sources")
    assert st == 0 and out, out
    _sh(board, "pkg remove %s" % ident, timeout=60)
    out = pkg_update(board)
    assert "carts" in out[-1], out
    st, out = _sh(board, "pkg list", timeout=60)
    assert st == 0 and any(l.split()[0] == ident for l in out), out
    n0 = len(board.lines)
    st, out = _sh(board, "pkg install -y %s" % ident, timeout=600)
    why = [l for l in board.lines[n0:] if l.startswith("Moybyte carts")]
    assert st == 0 and ("%s " % ident) in out[-1] and "installed" in out[-1], (out, why)
    print("pkg install:", out[-1])
    folders = board.pyval("[str(c.get('path', '')).rsplit('/', 1)[-1] for c in ws.carts.all]",
                          strict=True)
    assert ident + ".moy" in folders, folders
    st, out = _sh(board, "pkg list", timeout=60)
    assert any(l.split()[:3][::2] == [ident, "installed"] for l in out), out
    st, out = _sh(board, "pkg remove %s" % ident, timeout=60)
    assert (st, out) == (0, [ident + " removed"]), "\n".join(out)
    if glass.has("radio_rests"):
        radio_rest_end(board)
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
        pkg_update(board)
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
        if glass.has("radio_rests"):
            radio_rest_end(board)
        assert board.pyval("sorted(ws.leases.holders())", strict=True) == \
            rest_holders(board), "the radio stayed held"
    finally:
        board.pyval("ws.toggles.set_time_zone(%r) or 1" % (was,), strict=True)
        if was is None:
            board.pyval("ws.system.delete('tz') or 1", strict=True)


def an_alarm_set_before_the_network_s_time_keeps_its_wall_time(board, off=3600, wait=15):
    """A console that starts with no clock takes an alarm by the clock it has,
    and the network's answer moves the clock under it: the alarm goes off at
    its own wall time. The clock is put an hour back here with no word to the
    alarms, as a board that kept a wrong time starts, while the station is
    down; the network is asked as it comes up (`pkg update`)."""
    step = ("import machine, time\nr = machine.RTC()\n"
            "t = time.gmtime(time.time() + %d)\n"
            "r.datetime((t[0], t[1], t[2], t[6], t[3], t[4], t[5], 0))")
    if rest_holders(board):
        pytest.skip("this console serves SSH: its radio stays")
    state = "__import__('moy_net').clock_state()"
    pkg_update(board)
    assert board.pyval(state, strict=True) == 1
    if glass.has("radio_rests"):
        radio_rest_end(board)
    radio_memory_back(board)
    board.pyexec(step % -off, strict=True)
    t0 = time.monotonic()
    try:
        assert board.pyval("__import__('moybyte').clock_synced()", strict=True) is False
        since = alarm_service(board, "early", off + wait)
        pkg_update(board)
        assert board.pyval(state, strict=True) == 1, "the network gave no time"
        answered = time.monotonic() - t0
        late = rang(board, "early", since, wait + 5)
        took = time.monotonic() - t0
        print("\nEARLY rang %r s past its time, %.0f s after it was set, the network's time within %.0f s"
              % (late, took, answered))
        # (The setting cut the clock to its second. An answer after the alarm's second finds it due.)
        assert late is not None and took > wait - 2 and (late <= 1 or answered > wait - 2), (late, took, answered)
    finally:
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._ap)")
        if board.pyval(state) != 1:
            board.pyexec(step % off)


@needs("console", "http", "lua")
def test_an_alarm_set_before_the_network_s_time_keeps_its_wall_time(board):
    an_alarm_set_before_the_network_s_time_keeps_its_wall_time(board)


RADIO_ENDS_S = 25.0         # the fetch worker's MOY_FETCH_IDLE_MS (moy_fetch.h) and the frame after it


def task_ends(board, name, seconds):
    """Seconds until the `sram` line names task `name` no more, `seconds` at
    most. Two lines in a row without it: the task list is read while the
    other core runs, and a task that core moves from one queue to another
    meanwhile is missing from it."""
    t0 = time.monotonic()
    missing = 0
    while missing < 2:
        line = board.cmd("sram", wait_for="SRAM", timeout=20)
        assert line is not None and "tasks=" in line, line
        missing = 0 if ",%s:" % name in "," + line.partition("tasks=")[2] else missing + 1
        assert missing or time.monotonic() - t0 < seconds, "task %s stayed: %s" % (name, line)
        board.drain(0.5)
    return time.monotonic() - t0


def radio_memory_back(board):
    """Seconds until the station's driver, whose task the `sram` line names,
    has given its internal memory back. Nothing here asks for the station's
    state, which ends a driver too."""
    return task_ends(board, "wifi", RADIO_ENDS_S)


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


def _image_budget(board_dir):
    """(links, peers) the central's budget in the image this tree built for
    the board (moy_ble_task.c, THE BUDGET): its sdkconfig's NimBLE
    connections, capped by the board's MOY_INPUT_BLE_LINKS, and its bonds;
    None where the tree holds no build."""
    import glob
    import os
    import re
    found = sorted(glob.glob(os.path.join(board_dir, ".build", "micropython", "ports", "esp32",
                                          "build-*", "sdkconfig")))
    if not found:
        return None
    sdk = open(found[0]).read()
    conns = int(re.search(r"^CONFIG_BT_NIMBLE_MAX_CONNECTIONS=(\d+)", sdk, re.M).group(1))
    bonds = int(re.search(r"^CONFIG_BT_NIMBLE_MAX_BONDS=(\d+)", sdk, re.M).group(1))
    header = "".join(open(h).read() for h in glob.glob(os.path.join(board_dir, "boards", "*",
                                                                    "mpconfigboard.h")))
    cap = re.search(r"#define MOY_INPUT_BLE_LINKS\s+\((\d+)\)", header)
    links = min(conns, int(cap.group(1))) if cap else conns
    return min(links, 4), min(bonds, 4)


def ble_budget_reads_as_built_and_the_picker_scans(board, board_dir, timeout=20.0):
    """moy_hid.h's SEVERAL PERIPHERALS on glass: the central's budget (links
    at once, peripherals paired) is the image's NimBLE configuration's, and
    the picker's scan runs and ends without dropping a link the board holds.
    It pairs and forgets nothing, and leaves BLE as it found it: a host it
    started is stopped again (the SRAM checks after it measure the radio's
    start from the board's own state)."""
    ble = _ble(board)
    was_up = board.pyval("bool(%s.available)" % ble, strict=True)
    if not was_up:
        assert board.pyval("%s.start()" % ble, timeout=30, strict=True) is True
    try:
        _budget_and_picker(board, ble, board_dir, timeout)
    finally:
        if not was_up:
            board.pyval("%s.stop()" % ble, timeout=30)


def _budget_and_picker(board, ble, board_dir, timeout):
    _ble_up_and_working(board, ble)
    want = _image_budget(board_dir)
    got = tuple(board.pyval("%s.budget" % ble, strict=True))
    print("ble budget: links %d, paired %d (image %r)" % (got + (want,)))
    if want is not None:
        assert got == want, (got, want)
    if not board.pyval("%s.settings_status()[0]" % ble, strict=True):
        pytest.skip("Bluetooth input is off in this board's Settings: no scan to run")
    links = board.pyval("%s.links" % ble, strict=True)
    assert board.pyval("%s.discover_devices()" % ble, strict=True) is True
    end = time.time() + timeout
    seen = set()
    while time.time() < end:
        seen.add(board.pyval("%s.settings_status()[1]" % ble, strict=True))
        if "scanning" in seen and seen - {"scanning"} and \
                board.pyval("%s.settings_status()[1]" % ble, strict=True) != "scanning":
            break
        board.drain(0.5)
    status = board.pyval("%s.settings_status()" % ble, strict=True)
    devices = board.pyval("%s.settings_devices()" % ble, strict=True)
    print("ble picker: states %r, then %r, %d listed" % (sorted(seen), status[1], len(devices)))
    assert "scanning" in seen and status[1] != "scanning" and status[4] is None, (seen, status)
    assert board.pyval("%s.links" % ble, strict=True) >= links


def wasm_load_unload_under_flush_and_wifi(board, paths, loops=200):
    """Guard 4: load / key check / instantiate / call / unload, `loops` times
    over, while a cart animates every frame and the WiFi radio is up -- the
    cache sync at each load runs with the other core busy. Every pass must
    return the same cycle count (a stale instruction cache would not)."""
    board.cmd("py ws.spine.wifi_hold('dev')", wait_for="PY", timeout=20)
    try:
        board.cmd("run Star Catcher", wait_for="REMOTE run")
        assert cart_up(board).get("cart"), "the animating cart did not start"
        seen = {}

        def _frames(b):
            seen["f0"] = b.state()["frames"]

        r = wasm_run(board, paths["hello"], "step", (20000,), loops=loops,
                     during=_frames)
        drew = board.state(keys=("frames",))["frames"] - seen["f0"]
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


@needs("console", "http")
def test_pkg_installs_a_cart_from_the_carts_repo(board):
    pkg_installs_a_cart_from_the_carts_repo(board)


@needs("console", "net", "ble")
def test_bluetooth_starts_with_wifi_on_and_a_sound_played(board):
    """Wi-Fi is up, a sound has played and is over (a console's speaker, once
    started, keeps its memory), and Bluetooth is turned on: it starts
    (native/moy_play/moy_play.h, THE SRAM BUDGET). The board leaves with both
    radios as it found them."""
    ble = _ble(board)
    was = board.pyval("bool(getattr(%s, 'available', False))" % ble, strict=True)
    if not was and not board.pyval("%s.settings_status()[0]" % ble, strict=True):
        pytest.skip("Bluetooth is turned off in this board's Settings")
    if was:
        board.pyval("%s.stop()" % ble, timeout=30)
    try:
        board.pyexec("ws.spine.wifi_hold('dev')", timeout=30, strict=True)
        board.drain(5.0)
        assert station_up(board) is True, "Wi-Fi did not start"
        if glass.has("speaker"):
            aud = "__import__('moy_audio')."
            board.pyval(aud + "start()", timeout=20, strict=True)
            s = board.pyval(aud + "snd_open(512)", strict=True)
            assert s > 0, "no stream"
            try:
                snd_plays(board, s)
            finally:
                board.pyval(aud + "snd_close(%d)" % s, timeout=20)
            board.drain(1.0)
        free = board.pyval(DMA_FREE, strict=True)
        up = board.pyval("%s.start()" % ble, timeout=30)
        board.drain(3.0)
        print("BLE beside Wi-Fi: %d bytes free before it, %d with it"
              % (free, board.pyval(DMA_FREE, strict=True)))
        assert up is True and board.pyval("bool(%s.available)" % ble, strict=True), (
            "Bluetooth did not start with %d bytes free" % free)
    finally:
        if not was:
            board.pyval("%s.stop()" % ble, timeout=30)
        board.pyexec("ws.spine.wifi_release('dev')", timeout=30)
        if was:
            board.drain(3.0)
            board.pyval("%s.start()" % ble, timeout=30)


@needs("console", "http")
def test_the_clock_syncs_when_the_network_comes_up(board):
    the_clock_syncs_when_the_network_comes_up(board)


@needs("console", "http", "radio_rests")
def test_a_requests_radio_rests_and_goes_by_itself(board):
    """On a board that names a rest, the radio stays held and joined after a
    request, and goes down by itself once the rest is over."""
    if rest_holders(board):
        pytest.skip("this console serves SSH: its radio stays")
    rest = board_config.load(glass.BOARD_DIR)["net"]["radio_rest_ms"] / 1000.0
    task_ends(board, "moy_fetch", rest + 5.0)       # one that lives has had its rest ended
    pkg_update(board)
    t0 = time.monotonic()
    while True:
        up = station_up(board)          # read first: the rest may end between the two
        if board.pyval("sorted(ws.leases.holders())", strict=True) != ["http"]:
            break
        assert up is True, "held, and the station is down"
        assert time.monotonic() - t0 < rest + 5.0, "the radio did not go after its rest"
        board.drain(1.0)
    assert time.monotonic() - t0 > rest - 5.0, "the radio did not rest"
    assert board.pyval("ws.leases.holders()", strict=True) == []
    assert station_up(board) is False


@needs("console", "http")
@pytest.mark.parametrize("asks", ["socket.open(\"ws://192.0.2.1/x\", \"\", 1024)",
                                  "http.request(\"http://192.0.2.1/x\", \"GET\", \"\", \"\", 1024)"],
                         ids=["socket", "http"])
def test_a_lua_service_that_wants_the_network_first_joins_it(board, asks):
    """With the station down, a Lua service opens a socket or asks for a page:
    on an S3 its stack is in PSRAM, which may not read the kept network from
    flash, so the console's frame dials for it (moy_wifi_frame), and the page
    waits for that as the socket does: one that ended is closed, which lets the
    radio go. The address is one of those kept for
    documents: nobody answers."""
    if rest_holders(board):
        pytest.skip("this console serves SSH: its radio stays")
    radio_memory_back(board)
    board.pyexec("import scheduler as S\n"
                 "ws._ln = S.start_cart(ws, {'id': 't.lua_net', 'title': 'lua net', 'type': 'service', "
                 "'runtime': 'lua', 'permissions': ['http'], 'src': 'function moy_start() "
                 "asked = moybyte.%s moybyte.every(200, function() if not asked then return end "
                 "local _, why = asked:state() if why and why ~= \"\" then asked:close() asked = nil end end) "
                 "end\\n'})" % asks,
                 strict=True)
    try:
        t0 = time.monotonic()
        while not board.pyval("__import__('moy_net').wifi_status()[2]", strict=True):
            assert board.pyval("__import__('scheduler').SCHED.procs[ws._ln].state", strict=True) == "background"
            assert time.monotonic() - t0 < 25.0, "nobody dialled the network"
            board.drain(0.5)
        print("\nJOINED for a Lua service in %.1f s" % (time.monotonic() - t0))
    finally:
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._ln)", strict=True)
    radio_memory_back(board)


@needs("console", "http", "esp32s3")
def test_a_request_gives_the_radios_memory_back(board):
    """The station goes down with a request's hold and its driver, which holds
    about 38 KB of internal memory, once the fetch worker has ended. The
    console at rest asks nothing of the radio, and the memory is back."""
    if rest_holders(board):
        pytest.skip("this console serves SSH: its radio stays")
    radio_memory_back(board)
    free = board.pyval(DMA_FREE, strict=True)
    pkg_update(board)
    after = radio_memory_back(board)
    left = board.pyval(DMA_FREE, strict=True)
    print("RADIO MEMORY %d free before a request, %d after, back in %.1f s" % (free, left, after))
    assert free - left < LOBBY_CYCLE_SRAM_DRIFT, (free, left)


@needs("console", "ble")
@check("radio")
def test_bluetooth_stops_and_starts_again(board):
    ble_stops_and_starts_again(board)


# (the word Settings shows of a start that failed, the notifications of it).
BLE_SAID = ("(%s.settings_status()[4], [(n.id, n.summary, n.body) for n in "
            "__import__('notifications').NOTES.list if 'Bluetooth' in n.summary and 'start' in n.summary])")
BLE_WAITS_S = 6.0           # moy_ble_frame asks again each second; the host's start beside it


@needs("console", "ble", "lua", "esp32s3")
def test_bluetooth_waits_for_a_games_memory(board, sram_grow):
    """THE SRAM BUDGET's BLE row on glass, both ways round. Beside a Lua game
    whose heap took the internal memory a start is refused with nothing made:
    Settings and one notification say why, naming the game, and Bluetooth is
    up by itself once the game ends. Refused at the desk instead (the test
    holds the memory), it waits, and a game that begins meanwhile leaves its
    room: Bluetooth comes up beside it, the game still running."""
    ble = _ble(board)
    up = lambda: board.pyval("%s.available" % ble, timeout=20, strict=True) is True
    said = lambda: board.pyval(BLE_SAID % ble, timeout=20, strict=True)

    def forget():
        for n in said()[1]:
            board.pyexec("__import__('notifications').NOTES.clear(%d)" % n[0])

    def refused():
        """A start that makes nothing: the one notification it posts, which
        reaches the list with a console frame."""
        forget()
        assert board.pyval("%s.start()" % ble, timeout=30, strict=True) is False
        end = time.monotonic() + 5.0
        while not said()[1]:
            assert time.monotonic() < end, "nobody was told: %r" % (said(),)
            board.drain(0.3)
        error, notes = said()
        assert error == "not enough memory" and len(notes) == 1, (error, notes)
        return notes[0][1:]

    def comes_up():
        t0 = time.monotonic()
        while not up():
            assert time.monotonic() - t0 < BLE_WAITS_S, "Bluetooth never came up: %r" % (said(),)
            board.drain(0.3)
        return time.monotonic() - t0

    if not board.pyval("%s.settings_status()[0]" % ble, strict=True):
        pytest.skip("Bluetooth is turned off in this board's Settings")
    was = up()
    line = board.pyval("__import__('moy_play').sram()", strict=True)
    need = line[0] + line[1 + board.pyval("__import__('moy_play').SRAM_BLE", strict=True)]
    hold = "__import__('moy_play').sram_hold(%d)"
    try:
        if was:
            assert board.pyval("%s.stop()" % ble, timeout=30, strict=True) is True
        with grown(board, "SRAM Grow"):
            free = board.pyval(DMA_FREE, strict=True)
            if free >= need:            # a paired board's game left the room already
                board.pyval(hold % (free - need + 8192), timeout=20, strict=True)
            title, why = refused()
            assert title == "Bluetooth starts after this game", title
            assert "SRAM Grow" in why and "starts by itself" in why, why
            board.drain(3.0)
            assert not up() and len(said()[1]) == 1, "it took the game's memory, or told twice"
            assert board.state(keys=("cart",)).get("cart") == "SRAM Grow"
        board.pyval(hold % 0, timeout=20, strict=True)
        after = comes_up()
        assert said()[0] is None, said()
        assert board.pyval("%s.stop()" % ble, timeout=30, strict=True) is True

        free = board.pyval(DMA_FREE, strict=True)
        assert board.pyval(hold % (free - need + 8192), timeout=20, strict=True) > 0
        title, why = refused()
        assert "not enough memory" in title and "SRAM Grow" not in why, (title, why)
        with grown(board, "SRAM Grow"):
            assert not up()
            floor = board.pyval("__import__('moycore').sram_report()[2]", strict=True)
            assert floor >= need, (floor, need)
            board.pyval(hold % 0, timeout=20, strict=True)
            beside = comes_up()
            board.drain(2.0)
            st = board.state(keys=("cart", "cart_error"))
            assert st.get("cart") == "SRAM Grow" and not st.get("cart_error"), st
            left = board.pyval(DMA_FREE, strict=True)
        assert board.pyval("__import__('moycore').sram_report()[2]", strict=True) < need
        print("BLE WAITS needs %d of internal memory; up %.1f s after the game, %.1f s beside "
              "one, %d free then" % (need, after, beside, left))
    finally:
        board.pyval(hold % 0, timeout=20)
        forget()
        if up() and not was:
            board.pyval("%s.stop()" % ble, timeout=30)
        elif was and not up():
            board.pyval("%s.start()" % ble, timeout=30)


WIFI_SAID = ("[(n.id, n.summary, n.body) for n in __import__('notifications').NOTES.list "
             "if 'Wi-Fi' in n.summary and 'start' in n.summary]")
WIFI_WAITS_S = 6.0          # moy_wifi_frame asks again each second; the station's start beside it


@needs("console", "net", "lua", "esp32s3")
def test_wifi_waits_for_a_games_memory(board, sram_grow):
    """THE SRAM BUDGET's radio row on glass: held beside a Lua game whose heap
    took the internal memory, the station is refused with one notification,
    which names the game and says Wi-Fi starts by itself; the hold stands, and
    the station is up, the kept network asked for, once the game has ended."""
    link = lambda: board.pyval("__import__('moy_net').wifi_link()", timeout=20, strict=True)
    said = lambda: board.pyval(WIFI_SAID, timeout=20, strict=True)

    def forget():
        for n in said():
            board.pyexec("__import__('notifications').NOTES.clear(%d)" % n[0])

    if link():
        pytest.skip("something holds this board's radio")
    radio_memory_back(board)        # a driver still up starts in the memory it has
    line = board.pyval("__import__('moy_play').sram()", strict=True)
    need = line[0] + line[1 + board.pyval("__import__('moy_play').SRAM_RADIO", strict=True)]
    hold = "__import__('moy_play').sram_hold(%d)"
    forget()
    try:
        with grown(board, "SRAM Grow"):
            free = board.pyval(DMA_FREE, strict=True)
            if free >= need:
                board.pyval(hold % (free - need + 8192), timeout=20, strict=True)
            board.pyexec("ws.spine.wifi_hold('dev')", timeout=20, strict=True)
            board.drain(4.0)
            notes = said()
            assert len(notes) == 1, "told once: %r" % (notes,)
            assert notes[0][1] == "Wi-Fi starts after this game", notes
            assert "SRAM Grow" in notes[0][2] and "starts by itself" in notes[0][2], notes
            assert link() == 0, "it took the game's memory"
            assert board.state(keys=("cart",)).get("cart") == "SRAM Grow"
        board.pyval(hold % 0, timeout=20, strict=True)
        t0 = time.monotonic()
        while not link():
            assert time.monotonic() - t0 < WIFI_WAITS_S, "Wi-Fi never came up"
            board.drain(0.3)
        print("WIFI WAITS needs %d of internal memory; up %.1f s after the game"
              % (need, time.monotonic() - t0))
        kept = board.pyval("len(ws.wifi.known())", timeout=20, strict=True)
        while kept and link() != 3:
            assert time.monotonic() - t0 < 40.0, "the network it knows was not joined"
            board.drain(0.5)
        assert not kept or board.pyval("ws.wifi.status()[0]", timeout=20, strict=True) is True
    finally:
        board.pyval(hold % 0, timeout=20)
        board.pyexec("ws.spine.wifi_release('dev')", timeout=20)
        forget()


@needs("console", "ble")
@check("radio")
def test_bluetooth_budget_is_the_images_and_the_picker_scans(board):
    ble_budget_reads_as_built_and_the_picker_scans(board, str(glass.BOARD_DIR))


@needs("console", "wasm", "http")
def test_load_unload_loop_under_a_live_cart_and_wifi(board, wasm):
    wasm_load_unload_under_flush_and_wifi(board, wasm)


@needs("console", "wasm", "http", "ble")
def test_a_run_with_wifi_and_ble_up_costs_at_most_a_constant(board, wasm):
    wasm_low_water_with_radios_up(board, wasm)


# The internal heap a lobby cycle may leave behind past its first, in bytes:
# what the first cycle makes for good (lwIP's tcpip task, the audio task, the
# station's own records) is the first's, and every later cycle gives back
# what it took.
LOBBY_CYCLE_SRAM_DRIFT = 4096
LOBBY_SRAM = ("(lambda g: (g['free'], g['largest']))"
              "(__import__('dev_channel').sram_here())")


def _lobby_cycle(board, title):
    """A cart run, a lobby hosted for it and left, the cart closed and the
    link put down: what a match round trip does to the console but the
    peer's half."""
    board.cmd("run %s" % title, wait_for="REMOTE run", timeout=25)
    time.sleep(3)
    board.cmd("link check on", wait_for="LINK ", timeout=30)
    assert '"active": true' in (board.cmd("link host %s" % title, wait_for="LINK ",
                                          timeout=30) or "")
    time.sleep(3)
    board.cmd("link leave", wait_for="LINK ", timeout=30)
    board.cmd("link check off", wait_for="LINK ", timeout=30)
    board.leave_cart()
    board.cmd("link off", wait_for="LINK ", timeout=30)
    time.sleep(2)
    return board.pyval(LOBBY_SRAM, strict=True)


@needs("console", "radio")
def test_a_lobby_round_trip_leaves_internal_sram_where_the_first_left_it(board):
    """A console that hosts round after round keeps its internal heap: after
    the first cycle, each later one ends with the free bytes and the largest
    block where the first left them, within LOBBY_CYCLE_SRAM_DRIFT, and the
    first leaves the largest block where it found it. A Python and a Lua cart
    alternate, as a kid's evening does."""
    titles = [t for t in ("Brick Siege", "Brick Siege Lua")
              if board.pyval("any(c['title'] == %r for c in ws.carts.all)" % t, strict=True)]
    found = board.pyval(LOBBY_SRAM, strict=True)
    first = _lobby_cycle(board, titles[0])
    seen = [first]
    for i in range(4):
        seen.append(_lobby_cycle(board, titles[i % len(titles)]))
    print("lobby cycles (free, largest):", found, seen)
    if not rest_holders(board):
        assert first[1] >= found[1] - LOBBY_CYCLE_SRAM_DRIFT, (found, seen)
    for free, largest in seen[1:]:
        assert free >= first[0] - LOBBY_CYCLE_SRAM_DRIFT, seen
        assert largest >= first[1] - LOBBY_CYCLE_SRAM_DRIFT, seen
    # The link's own tasks end with it: the P4's ESP-NOW TX task (modmoy_c6.c)
    # kept for the boot sat wherever internal SRAM had room at the first
    # link, parting its largest block for good.
    tasks = (board.cmd("sram", wait_for="SRAM", timeout=20) or "").partition("tasks=")[2]
    assert "moyc6_tx:" not in tasks, tasks
