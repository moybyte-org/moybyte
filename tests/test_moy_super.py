"""The supervisor's rungs heal (native/moy_kernel/moy_super.h): each
MOY_SUPER_HEAL_US without an overrun takes one rung back, a strike before
the warning. A suspension is a pause the clock ends: a minute, five, then
thirty each time, an hour's calm starting afresh.

Rungs that only ever added up suspended a long-lived service for spikes
minutes apart: Moy Mesh on the T-Deck rose one strike for each pair check
and never came back down. Built here with a short heal so a test can wait
one out.
"""
import ctypes
import os
import shutil
import subprocess
import time

import pytest

pytestmark = pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
SOURCES = [os.path.join(KERNEL, n) for n in (
    "moy_evq.c", "moy_super.c", "moy_screen_slot.c", "moy_vmq.c")]
HEAL_US = 200000
PID = 9
OVER = 40000                        # past MOY_SUPER_SLICE_US
FINE, WARNED, STRUCK, SUSPENDED = 0, 1, 2, 3


@pytest.fixture(scope="module")
def k(tmp_path_factory):
    so = str(tmp_path_factory.mktemp("moy_super") / "super.so")
    subprocess.run([shutil.which("cc"), "-shared", "-fPIC", "-O1", "-std=gnu99", "-w",
                    "-D_GNU_SOURCE", "-DMOY_SUPER_HEAL_US=%d" % HEAL_US, "-I" + KERNEL]
                   + SOURCES + ["-o", so, "-lpthread"], check=True)
    lib = ctypes.CDLL(so)
    U = ctypes.c_uint32
    for fn, args, res in (
            ("moy_super_charge", [U, U, ctypes.c_bool], ctypes.c_int),
            ("moy_super_held", [U], ctypes.c_bool),
            ("moy_super_resume", [U], ctypes.c_bool),
            ("moy_super_pause", [U], U),
            ("moy_super_tell", [U], ctypes.c_bool),
            ("moy_super_info", [U, ctypes.POINTER(U), ctypes.POINTER(U)], None),
            ("moy_super_reset", [], None)):
        f = getattr(lib, fn)
        f.argtypes = args
        f.restype = res
    lib.moy_super_reset()
    yield lib
    lib.moy_super_reset()


def info(k):
    o, s = ctypes.c_uint32(), ctypes.c_uint32()
    k.moy_super_info(PID, ctypes.byref(o), ctypes.byref(s))
    return o.value, s.value


def test_a_clean_stretch_takes_one_rung_back_a_strike_before_the_warning(k):
    k.moy_super_reset()
    assert [k.moy_super_charge(PID, OVER, False) for _ in range(2)] == [WARNED, STRUCK]
    assert info(k) == (2, 1)
    time.sleep(HEAL_US * 1.3 / 1e6)
    assert info(k) == (1, 0)
    assert k.moy_super_charge(PID, OVER, False) == STRUCK
    time.sleep(HEAL_US * 2.3 / 1e6)
    assert info(k) == (0, 0)
    assert k.moy_super_charge(PID, OVER, False) == WARNED


def test_spikes_a_heal_apart_never_suspend_and_spikes_together_do(k):
    k.moy_super_reset()
    rungs = []
    for _ in range(6):
        rungs.append(k.moy_super_charge(PID, OVER, False))
        time.sleep(HEAL_US * 1.3 / 1e6)
    assert SUSPENDED not in rungs and not k.moy_super_held(PID)
    k.moy_super_reset()
    rungs = [k.moy_super_charge(PID, OVER, False) for _ in range(4)]
    assert rungs == [WARNED, STRUCK, STRUCK, SUSPENDED]


def test_a_suspended_process_does_not_heal_until_it_is_resumed(k):
    k.moy_super_reset()
    for _ in range(4):
        k.moy_super_charge(PID, OVER, False)
    time.sleep(HEAL_US * 2.3 / 1e6)
    assert k.moy_super_held(PID) and info(k) == (4, 3)
    assert k.moy_super_resume(PID) and info(k) == (0, 0)


def _ahead(k, s):
    ctypes.c_int64.in_dll(k, "moy_super_ahead_us").value += int(s * 1000000)


def _strike_out(k):
    return [k.moy_super_charge(PID, OVER, False) for _ in range(4)]


def test_a_pause_ends_by_itself_after_one_minute_then_five_then_thirty(k):
    k.moy_super_reset()
    assert k.moy_super_pause(PID) == 0
    for minutes in (1, 5, 30, 30, 30):
        assert _strike_out(k) == [WARNED, STRUCK, STRUCK, SUSPENDED]
        assert minutes * 60000 - 2000 < k.moy_super_pause(PID) <= minutes * 60000
        _ahead(k, minutes * 60 - 5)
        assert k.moy_super_held(PID)
        _ahead(k, 6)
        assert not k.moy_super_held(PID) and k.moy_super_pause(PID) == 0
        assert info(k) == (0, 0)                # its rungs from the start


def test_an_hour_s_calm_starts_the_pauses_afresh_and_less_does_not(k):
    k.moy_super_reset()
    _strike_out(k)
    _ahead(k, 61 + 3500)
    _strike_out(k)
    assert k.moy_super_pause(PID) > 290000
    _ahead(k, 301 + 3600)
    _strike_out(k)
    assert k.moy_super_pause(PID) <= 60000


def test_a_series_of_pauses_is_told_once(k):
    k.moy_super_reset()
    assert not k.moy_super_tell(PID)
    _strike_out(k)
    assert k.moy_super_tell(PID) and not k.moy_super_tell(PID)
    _ahead(k, 61)
    _strike_out(k)
    assert not k.moy_super_tell(PID)            # the same series
    _ahead(k, 301 + 3600)
    _strike_out(k)
    assert k.moy_super_tell(PID)                # a new one


def test_a_strike_during_a_pause_does_not_make_it_longer(k):
    k.moy_super_reset()
    _strike_out(k)
    _ahead(k, 50)
    k.moy_super_charge(PID, OVER, True)         # a wake still running when it was held
    _ahead(k, 11)
    assert not k.moy_super_held(PID) and info(k) == (0, 0)


def test_a_resume_by_hand_starts_the_pauses_afresh(k):
    k.moy_super_reset()
    _strike_out(k)
    assert k.moy_super_resume(PID)
    _strike_out(k)
    assert k.moy_super_pause(PID) <= 60000


def test_a_series_that_began_within_the_hour_is_told_at_a_later_pause():
    """The app told of, then a new process of it (a VM stop, an update) that
    is slow for good."""
    import moy_evq
    lib = moy_evq._lib()
    ahead = ctypes.c_int64.in_dll(lib, "moy_super_ahead_us")
    was = ahead.value

    def paused(pid):
        for _ in range(4):
            moy_evq.charge(pid, OVER, False)
        assert moy_evq.held(pid)
        return moy_evq.tell(pid)
    lib.moy_super_reset()
    try:
        moy_evq.open(PID, "local.slow", "", True)
        assert paused(PID)
        moy_evq.close(PID)
        moy_evq.forget(PID)
        moy_evq.open(PID + 1, "local.slow", "", True)
        got = []
        for s in (3000, 61, 301, 1801, 1801):
            ahead.value += s * 1000000
            got.append(paused(PID + 1))
        assert got == [False, False, False, True, False]
    finally:
        ahead.value = was
        moy_evq.close(PID + 1)
        lib.moy_super_reset()
