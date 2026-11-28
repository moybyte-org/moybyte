"""The boot's own lines, read first while the desk is as it booted: the
engine's idle cost against a fresh boot, first light, the kernel's words and
lines, the signed-manifest verifier, the internal volume, the shell's serial
face and the radio at rest."""

import pytest

import glass
from glass import needs, check, xfail_on
from on_glass import ROOT, _ble, _internal_heap, _sh, rest_holders, station_up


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


# FIRST in the suite on purpose: the comparison is against a fresh boot, and
# the radio checks later bring the radios up. The baseline is the board's
# (floors/<id>.py, with how it was measured); a board with none cannot make
# the check until one is measured on a module-free image.
@needs("console", "wasm")
@xfail_on("cores3", reason="#351: no idle baseline measured on this board yet "
          "(a module-free image, fresh boots: floors/cores3.py)")
def test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant(board):
    baseline = glass.floor("WASM_IDLE_BASELINE")
    if baseline is None:
        pytest.fail("%s has no WASM_IDLE_BASELINE in tests/glass/floors" % glass.BOARD)
    wasm_idle_cost_is_bounded(board, baseline, ble_at_boot=glass.floor("BLE_AT_BOOT", True))


@needs("console")
def test_the_kernel_lit_the_logo_before_any_vm(board):
    the_kernel_lit_the_logo(board)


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
