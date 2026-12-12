"""The supervisor's rungs heal (native/moy_kernel/moy_super.h): each
MOY_SUPER_HEAL_US without an overrun takes one rung back, a strike before
the warning, and a suspended process stays so until it is resumed.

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
