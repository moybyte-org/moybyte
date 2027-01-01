"""The one wall clock in C (native/moy_kernel/moy_platform.h, THE WALL CLOCK): seconds since 1970 on every tier.

A board's system clock counts from 2000 and a PC's from 1970, so a bare time() works in every test here and is 30
years off on glass: an alarm of a Lua or a compiled program never went off on a board (v0.26). Nobody of ours reads
the system clock but the one function, and the alarms are run here over a system clock that counts from 2000."""

import ctypes
import re
import shutil
import subprocess
import time

import pytest

from test_evq_wait import KERNEL, SOURCES
from test_ticks import NATIVE, ROOT, code, sources

RAW = re.compile(r"\btime\s*\(\s*(?:NULL|0|&\w+)\s*\)|\bgettimeofday\s*\(|\bCLOCK_REALTIME\b")
# {file: how many reads of its own, each for the reason beside it}
OWN = {
    "moy_kernel/moy_platform.h": 1,         # the function itself
    "moy_kernel/moy_kernel.c": 1,           # mbedtls's clock, which adds MicroPython's own name for the epoch
    "moy_kernel/moy_sync.h": 1,             # a host's timed wait: from now and till then, by one clock
    "moy_net/moy_wifi.c": 1,                # the step an answer makes: two reads of one clock
    "moy_elf/moy_os.c": 3,                  # two of a C program's rows, each put on 1970, and the host's timed wait
    "moy_wasm/moy_wasi.c": 2,               # a WASI program's, put on 1970
    "moycore/moycore_svc.c": 1,             # Lua's os.time, which counts from the system's epoch (docs/app_api_v1.md §9)
    "moy_app/moy_app_lua.c": 1,             # the same
}
FROM_2000 = """#include <time.h>
static time_t moy_test_time(time_t *t) { time_t now = time(t) - 946684800; if (t) *t = now; return now; }
#define time(t) moy_test_time(t)
"""
PID, ALARMS = 9, 2
SECOND = 1000


def test_nobody_of_ours_reads_the_system_clock_bare():
    found = {}
    for p in sources():
        n = len(RAW.findall(code(p.read_text(errors="replace"))))
        name = p.relative_to(NATIVE).as_posix()
        if n and not name.startswith("moy_elf/moy_os_"):    # (the table that names a C program's calls)
            found[name] = n
    assert found == OWN, "moy_unix_time() (moy_platform.h) is the wall clock; or say above why this one is its own"


def test_what_stands_on_it_counts_from_1970():
    os_c = (NATIVE / "moy_elf" / "moy_os.c").read_text()
    for row in ("moy_unix_time()", "ts->tv_sec += MOY_CLOCK_EPOCH", "tv->tv_sec += MOY_CLOCK_EPOCH"):
        assert row in os_c
    assert (NATIVE / "moy_wasm" / "moy_wasi.c").read_text().count("tv_sec + MOY_CLOCK_EPOCH") == 2
    assert "#ifdef MOY_ON_BOARD\n#define MOY_CLOCK_EPOCH 946684800" in (NATIVE / "moy_kernel" / "moy_platform.h").read_text()


@pytest.fixture(scope="module")
def board(tmp_path_factory):
    """The kernel's queues as a board has them: its system clock counts from 2000."""
    if shutil.which("cc") is None:
        pytest.skip("needs a C compiler")
    d = tmp_path_factory.mktemp("wall_clock")
    (d / "from_2000.h").write_text(FROM_2000)
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-std=gnu99", "-w", "-D_GNU_SOURCE", "-DMOY_CLOCK_EPOCH=946684800",
                    "-include", str(d / "from_2000.h"), "-I" + KERNEL] + SOURCES + ["-o", str(d / "evq.so"), "-lpthread"],
                   check=True)
    k = ctypes.CDLL(str(d / "evq.so"))
    k.moy_evq_open.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
    k.moy_evq_at.argtypes = [ctypes.c_uint32, ctypes.c_int64, ctypes.POINTER(ctypes.c_uint32)]
    k.moy_evq_clock.argtypes = [ctypes.c_int64]
    k.moy_evq_clock_source.argtypes = [ctypes.c_void_p]
    return k


@pytest.fixture
def q(board):
    """(the queues, the timers' clock in ms, which a test moves)."""
    now = [5000]
    fn = ctypes.CFUNCTYPE(ctypes.c_uint64)(lambda: now[0])
    board.moy_evq_reset()
    board.moy_evq_clock_source(ctypes.cast(fn, ctypes.c_void_p))
    assert board.moy_evq_open(PID, b"clock", None, ALARMS) == 0
    yield board, now
    board.moy_evq_reset()
    board.moy_evq_clock_source(None)


def _goes_off(k, now, ms):
    """Whether an alarm waits `ms` from now."""
    now[0] += ms
    k.moy_evq_timers_run()
    return k.moy_evq_wait(PID, 0) > 0


def _at(k, secs):
    got = ctypes.c_uint32()
    assert k.moy_evq_at(PID, int(time.time()) + secs, ctypes.byref(got)) == 0 and got.value
    return got.value


def test_an_alarm_goes_off_at_its_second_where_the_clock_counts_from_2000(q):
    k, now = q
    _at(k, 10)
    assert not _goes_off(k, now, 8 * SECOND)
    assert _goes_off(k, now, 3 * SECOND)


def test_one_that_is_past_goes_off_at_once(q):
    k, now = q
    _at(k, -3)
    assert _goes_off(k, now, 1)


@pytest.mark.parametrize("step", [3600, -3600])
def test_it_keeps_its_wall_time_where_the_clock_is_set_as_it_waits(q, step):
    k, now = q
    _at(k, 7200)
    k.moy_evq_clock(step * SECOND)
    assert not _goes_off(k, now, (7200 - step - 5) * SECOND)
    assert _goes_off(k, now, 10 * SECOND)
