"""The boot's own lines, read first while the desk is as it booted: first
light, the kernel's words and lines, the signed-manifest verifier, the
internal volume, the shell's serial face, the radio at rest and what a failed
join leaves."""

import json
import os
import time
from pathlib import Path

import pytest

import board_config
import glass
import on_glass
from glass import needs, check, chaos
from on_glass import ROOT, _sh, rest_holders, station_up


# -- the checks every fullscreen-tier board shares ---------------------------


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


def the_kernel_lit_the_logo(board):
    """First light (native/moy_kernel/moy_boot.h): before any VM, the kernel
    brought the panel up, drew the boot logo and lit the glass, and says when
    (ms after the app's start). The picture is held to the Python boot screen's on
    the host (tests/test_moy_kernel.py)."""
    ms = board.pyval("__import__('moy_kernel').lit()", strict=True)
    print("\nfirst light at %s ms" % ms)
    assert isinstance(ms, int) and ms > 0, ms
    return ms


def the_first_picture_is_lit_at_the_kept_brightness(board):
    """The kernel keeps Settings' Brightness for the next start
    (native/moy_kernel/moy_boot.h, THE LIGHT): after a restart the panel's
    light read, as it was first lit and before any VM, what the console had
    set it to: the lowest, the boot animation playing. Its own level goes
    back after."""
    def set_level(v):
        board.pyexec("ws.settings_layer.set_level('brightness', %d)" % v, strict=True)
        board.drain(0.5)
        return board.pyval("__import__('moy_kernel').light()", strict=True)[1]
    had = board.pyval("ws.settings_layer.level('brightness')[0]", strict=True)
    try:
        other, want = set_level(3), set_level(0)
        assert 0 < want < other, (want, other)
        board.pyexec("getattr(__import__('moy_kernel'), 'boot_anim', bool)(True)", strict=True)
        glass.reboot(board)
        first, _now = board.pyval("__import__('moy_kernel').light()", strict=True)
        print("\nfirst lit at %s, the console's %s" % (first, want))
        assert first == want
    finally:
        set_level(had)


def an_early_wake_leaves_the_glass_to_the_animation(board, times=5):
    """The VM's task waits for the animation's first picture, and more than
    that picture wakes it: a host's byte on the console does. A start woken
    before the picture (`moy_kernel.test('wake')`) still leaves the panel to
    the animation's task alone, whose driver takes one task at a time: it
    plays to its end and the desk comes. A restart that caught the card at
    work has the next start cut its power and start again, a plain start that
    plays none."""
    if not board.pyval("hasattr(__import__('moy_kernel'), 'boot_anim')", strict=True):
        pytest.skip("this board plays no boot animation")
    kept, played = board.pyval("__import__('moy_kernel').boot_anim()", strict=True), 0
    try:
        board.pyexec("__import__('moy_kernel').boot_anim(True)", strict=True)
        for i in range(times):
            glass.reboot(board, "__import__('moy_kernel').test('wake')")
            end = time.monotonic() + 10.0
            anim = board.state(keys=("start",))["start"]["anim"]
            while anim is not None and not anim["done"] and time.monotonic() < end:
                board.drain(0.5)
                anim = board.state(keys=("start",))["start"]["anim"]
            assert anim is None or anim["done"], (i, anim)
            played += anim is not None
            # a band copy the engine never started costs 20 ms (moy_boot_play.c, TURN_LOST_US)
            assert anim is None or anim["fails"] == 0, (i, anim)
        assert played, "no start of %d played the animation" % times
    finally:
        board.pyexec("__import__('moy_kernel').boot_anim(%r)" % bool(kept), strict=True)


def a_lock_up_nothing_records_names_the_cores_tasks(board):
    """Every core with all its interrupts off (`moy_kernel.test('lock')`): no
    handler of the interrupt watchdog's runs, so its second stage resets the
    chip and there is neither a record nor a core dump. The record the next
    boot makes of the cores' last ticks (native/moy_kernel/moy_crash.h, A
    RESET WITH NO RECORD) names both cores' tasks and where they were."""
    # Only from a start the kernel confirmed: a reset before it counts against
    # the image, and a few of them write a P4's previous one back over it
    # (native/moy_installer/moy_install.h, THE BOOT LADDER).
    end = time.monotonic() + 20.0
    while not (confirmed := board.pyval("ws.updater.confirmed", strict=True)) and time.monotonic() < end:
        board.drain(0.5)
    assert confirmed is True, "the start is not confirmed, so no lock-up"
    before = board.pyval("__import__('time').ticks_ms()", strict=True)
    glass.reboot(board, "__import__('moy_kernel').test('lock')")
    rec = board.pyval("__import__('moy_crash').last()", strict=True)
    board.pyexec(glass.NO_CRASH, strict=True)
    print("\nLOCK-UP %r" % (rec,))
    assert rec["kind"] == "reset" and rec["reset"] in ("int_wdt", "wdt"), rec
    assert rec["pc"] > 0x40000000 and rec["bt"][0] > 0x40000000, rec
    assert "mp_task" in rec["task"] + rec["what"], rec
    assert before <= rec["uptime_ms"] < before + 10000, (before, rec)
    head, _, other = rec["what"].partition(", core ")
    assert head == rec["reset"] and other[:1] == str(1 - rec["core"]), rec
    return rec


def a_card_that_keeps_the_bus_ends_the_animation(board):
    """No side of the start waits for ever for the bus the panel and the card
    share (native/moy_lcd, THE BUS'S TURN): a card that keeps it three
    seconds (`moy_kernel.test('turn')`) ends the animation, whose task gives
    the glass over, and the desk comes with every cart."""
    kept = board.pyval("__import__('moy_kernel').boot_anim()", strict=True)
    carts = board.pyval("len(ws.carts.all)", strict=True)
    try:
        board.pyexec("__import__('moy_kernel').boot_anim(True)", strict=True)
        glass.reboot(board, "__import__('moy_kernel').test('turn')")
        board.drain(1.0)
        anim = board.state(keys=("start",))["start"]["anim"]
        assert anim is not None and anim["done"], anim
        assert anim["played_ms"] < 3000, anim       # its whole length is 3800
        assert board.pyval("len(ws.carts.all)", strict=True) == carts
    finally:
        board.pyexec("__import__('moy_kernel').boot_anim(%r)" % bool(kept), strict=True)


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


@needs("console")
def test_the_kernel_lit_the_logo_before_any_vm(board):
    the_kernel_lit_the_logo(board)


@needs("console", "brightness")
def test_a_start_lights_the_first_picture_at_the_kept_brightness(board):
    the_first_picture_is_lit_at_the_kept_brightness(board)


@needs("console")
def test_an_early_wake_leaves_the_glass_to_the_animation(board):
    an_early_wake_leaves_the_glass_to_the_animation(board)


@chaos
@pytest.mark.crashes_the_console
@needs("console")
def test_a_lock_up_nothing_records_names_the_cores_tasks(board):
    a_lock_up_nothing_records_names_the_cores_tasks(board)


@needs("console", "lcd", "sd")
def test_a_card_that_keeps_the_bus_ends_the_animation(board):
    a_card_that_keeps_the_bus_ends_the_animation(board)


# An S3's five GDMA pairs, each (what its receive half serves, what its send half
# does, whether it copies memory to memory), and SPI2's raw interrupt bits.
_DMA = ("(lambda m: ([(m[a + 0x48] & 63, m[a + 0xA8] & 63, m[a] >> 4 & 1)"
        " for a in range(0x6003F000, 0x6003F3C0, 0xC0)], m[0x6002403C]))"
        "(__import__('machine').mem32)")
DMA_OF = {0: "SPI2", 1: "SPI3", 3: "I2S0", 4: "I2S1", 5: "LCD_CAM", 6: "AES", 7: "SHA"}
DMA_NONE = 63
SPI_DONE, SPI_STARVED = 1 << 12, 1 << 1


@needs("console", "esp32s3")
def test_each_device_has_its_own_dma(board):
    """The panel's SPI, the card's and the speaker's I2S each have a DMA
    channel connected to them, no two channels serve one device, and no copy
    from memory to memory holds a device's number: ESP-IDF's SPI driver goes on
    without its DMA where the number is taken. The panel's driver has no other
    way to its data: its frames then end on time with SPI2's DMA queue empty,
    none of their bytes read from memory (measured on the Guition S3,
    2026-12-28), while the frame counters and a screenshot, which read the
    frame buffer, show nothing."""
    cfg = board_config.load(str(glass.BOARD_DIR))
    rows = {r.get("name") for r in cfg["hardware"]["resource"]}
    # SPI2's bits are its last transfer's, which on a shared bus may be a
    # card's that sent nothing: one fed transfer in ten looks is asked for.
    for _look in range(10):
        board.pyexec("ws.frame_state.dirty = True", strict=True)
        time.sleep(0.1)
        pairs, spi2 = board.pyval(_DMA, timeout=20, strict=True)
        if spi2 & SPI_DONE and not spi2 & SPI_STARVED:
            break
    print("DMA %s, SPI2 %#x" % (pairs, spi2))
    copies = [DMA_OF[n] for rx, tx, copy in pairs if copy for n in {rx, tx} if n in DMA_OF]
    assert not copies, "a memory copy holds the DMA number of %s: %r" % (", ".join(copies), pairs)
    ins = [rx for rx, _tx, copy in pairs if not copy and rx != DMA_NONE]
    outs = [tx for _rx, tx, copy in pairs if not copy and tx != DMA_NONE]
    for half in (ins, outs):
        assert len(half) == len(set(half)), "two DMA channels serve one device: %r" % (pairs,)
    both = [0]                      # every S3 console's panel is on SPI2
    if "spi3" in rows and board.pyval("__import__('moy_sd').sector_count()", strict=True):
        both.append(1)
    for n in both:
        assert n in ins and n in outs, "%s has no DMA channel: %r" % (DMA_OF[n], pairs)
    if glass.has("speaker"):
        n = 3 + cfg["profile"]["speaker"]["i2s"]
        assert n in outs, "the speaker's %s has no DMA channel: %r" % (DMA_OF[n], pairs)
    assert spi2 & SPI_DONE and not spi2 & SPI_STARVED, (
        "SPI2's transfers find their DMA queue empty: %#x" % spi2)


CARDS_SEEN = Path(os.path.expanduser("~")) / ".cache" / "moybyte" / "cards.json"


def card_comes_back(name, there, path=CARDS_SEEN):
    """What is wrong with `name`'s card, None where nothing is: `there` now,
    or in no run before this one on this machine."""
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    if there:
        if name not in seen:
            seen[name] = time.strftime("%Y-%m-%d")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(seen, indent=1, sort_keys=True), encoding="utf-8")
        return None
    if name in seen:
        return ("%s had a card on %s and this start found none. Where somebody took it out, "
                "take `%s` out of %s" % (name, seen[name], name, path))
    return None


@needs("console", "esp32p4")
def test_a_restart_waits_for_the_other_core_s_cache_sync(board):
    """A restart with the other core writing PSRAM back without a pause, three
    times: reset inside a cache sync, that core left the restarting one a bus
    error, a crash record, in five restarts of six
    (patches/p4_restart_after_the_cache_sync.patch)."""
    was = board.pyval(on_glass.CRASH, timeout=20)
    for _ in range(3):
        glass.reboot(board, by="__import__('moy_kernel').test('sync')")
        wrong = on_glass.crash_left(was, board.pyval(on_glass.CRASH, timeout=20))
        assert wrong is None, wrong


@needs("console", "sd")
def test_the_start_finds_the_card_it_had(board):
    """A card that was in this board's slot is found again: with none, every
    check of the card skips, and a start that lost it looks like a slot that
    is empty."""
    wrong = card_comes_back(glass.BOARD, bool(
        board.pyval("__import__('moy_sd').sector_count()", timeout=20, strict=True)))
    assert wrong is None, wrong


# A lease's owner for the check below: no process's id.
_LORA_PROBE = 0x7FFE


@needs("console")
@check("lora")
def test_the_start_leaves_the_lora_radio_answering(board):
    """The radio a board declares opens: its driver resets the chip and reads
    its version over the SPI bus it shares with the panel and the card."""
    held = board.pyval("__import__('moy_lora').owner()", strict=True)
    if held:
        pytest.skip("the radio is held by %d" % held)
    rc = board.pyval("__import__('moy_lora').open(%d)" % _LORA_PROBE, timeout=20, strict=True)
    if rc == 0:
        board.pyval("__import__('moy_lora').close(%d)" % _LORA_PROBE, timeout=20, strict=True)
    assert rc == 0, "the LoRa radio does not open: %d" % rc


@needs("console")
def test_heapcaps_mem_and_hush_are_the_kernels_words(board):
    board_words_are_the_kernels(board)


@needs("console")
def test_loop_is_the_kernels_line_with_every_stage(board):
    loop_line_is_the_kernels(board)


@needs("console")
def test_the_frame_is_the_kernels(board):
    the_frame_is_the_kernels(board)


@needs("console")
def test_the_kernel_verifies_a_signed_manifest(board):
    the_kernel_verifies_a_signed_manifest(board)


@needs("console")
def test_the_internal_volume_is_the_kernels(board):
    the_internal_volume_is_the_kernels(board)


@needs("console")
def test_the_log_word_reads_the_ring(board):
    the_log_word_reads_the_ring(board)


@needs("console")
def test_the_shell_answers_over_serial(board):
    the_shell_answers_over_serial(board)


@needs("console")
@check("radio")
def test_wifi_status_is_readable(board):
    wifi_status_is_readable(board)


@needs("console")
def test_wifi_is_off_at_rest(board):
    wifi_is_off_at_rest(board)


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
    join makes it, so the check stands here, before anything brings a radio
    up, and skips on a boot that tried a join: the station's last disconnect
    has its reason, and a join's own end leaves one too."""
    net = "__import__('moy_net')"
    largest = "max(r[2] for r in __import__('esp32').idf_heap_info(0x804))"    # INTERNAL | 8BIT

    def off(most=30.0):
        end = time.monotonic() + most
        while station_up(board):
            assert time.monotonic() < end, "the station never stopped"
            board.drain(0.5)
        board.drain(3.0)                # the driver's end, a moment after

    if board.state(keys=("wifi_held",)).get("wifi_held"):
        pytest.skip("something holds the radio at rest")
    if board.pyval("%s.wifi_status()[5]" % net, strict=True):
        pytest.skip("this boot already tried a join")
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
