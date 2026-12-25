"""The loop's pace behind a run in front (native/moy_kernel/moy_front_wait.h):
what the VM's scheduler holds runs when its interrupt wakes the sleep, and a
sleep nothing wakes is one wait. The header's body, built here over a clock
and a wait the test keeps.
"""

import ctypes
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
SRC = """
#include "moy_front_wait.h"
// interrupts at at[i] ms, each scheduling a callback where cb[i]; `rounds`
// is a tick: a wait none wakes ends at the pace rounded down to it.
static uint32_t clock_, tick_; static int n_, next_, held_;
static const uint32_t *at_; static const int *cb_;
static uint32_t ran_at_[32]; static int ran_, waits_;
static uint32_t now(void) { return clock_; }
static bool due(void) { return held_ > 0; }
static void run(void) { while (held_ > 0) { held_--; ran_at_[ran_++] = clock_; } }
static bool wait(uint32_t ms) {
    waits_++;
    uint32_t end = clock_ + (ms / tick_ > 0 ? ms / tick_ * tick_ : tick_);
    if (next_ < n_ && at_[next_] < end) {
        clock_ = at_[next_]; held_ += cb_[next_++];
        return true;
    }
    clock_ = end;
    return false;
}
int go(uint32_t ms, uint32_t tick, int held, int n, const uint32_t *at, const int *cb,
       uint32_t *ran_at, int *waits, uint32_t *end) {
    static const moy_front_wait_t o = { now, due, run, wait };
    clock_ = 0; tick_ = tick; n_ = n; next_ = 0; held_ = held; at_ = at; cb_ = cb; ran_ = waits_ = 0;
    moy_front_wait(ms, &o);
    for (int i = 0; i < ran_; i++) ran_at[i] = ran_at_[i];
    *waits = waits_; *end = clock_;
    return ran_;
}
"""


@pytest.fixture(scope="module")
def go(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler (tried $CC, cc, gcc)")
    at = tmp_path_factory.mktemp("front_wait")
    (at / "wait.c").write_text(SRC)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O1", "-shared", "-fPIC", "-I", KERNEL,
                    str(at / "wait.c"), "-o", str(at / "wait.so")], check=True)
    lib = ctypes.CDLL(str(at / "wait.so"))

    def call(ms, events=(), held=0, tick=10):
        n = len(events)
        ran, waits, end = (ctypes.c_uint32 * 32)(), ctypes.c_int(), ctypes.c_uint32()
        k = lib.go(ms, tick, held, n, (ctypes.c_uint32 * max(n, 1))(*[e[0] for e in events]),
                   (ctypes.c_int * max(n, 1))(*[e[1] for e in events]), ran, ctypes.byref(waits), ctypes.byref(end))
        return list(ran[:k]), waits.value, end.value
    return call


def test_a_sleep_nothing_wakes_is_one_wait(go):
    assert go(16) == ([], 1, 10)                # the tick's rounding is the caller's, and not slept again
    assert go(50) == ([], 1, 50)


def test_a_callback_runs_when_its_interrupt_comes_and_the_pace_is_kept(go):
    ran, waits, end = go(50, [(13, 1), (31, 1)])
    assert ran == [13, 31] and waits == 3 and end <= 50


def test_a_wake_with_nothing_to_run_costs_a_wait_and_no_callback(go):
    ran, waits, end = go(50, [(20, 0)])
    assert ran == [] and waits == 2 and end == 50


def test_a_frame_with_no_time_left_still_runs_what_is_held(go):
    assert go(0, held=3) == ([0, 0, 0], 0, 0)
    assert go(0) == ([], 0, 0)
