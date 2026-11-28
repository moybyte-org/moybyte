"""The one kernel wait (native/moy_kernel/moy_evq.h, moy_evq_wait) never
returns at once with nothing its caller may take.

A Lua service's task (native/moycore/moycore_svc.c's svc_task) and a
compiled program's rest (moy_wasi.c's evq_rest) loop on it. A suspended
process's queued events are not its to take (moy_super.h): a wait that
answered them at once made that loop spin, at the service's priority on the
VM's core, and the XIAO Zero then answered nothing at all, its raw REPL and
its pages alike, until a reset. A service waiting on its console call's
answer takes none of its events either, and its spin starved the very task
that answers the call. A queue that is gone under its task's loop spun the
same way. Built here with the host's threads (MOY_THREADS), whose
wait blocks as a board's task does.
"""
import ctypes
import os
import shutil
import subprocess
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
SOURCES = [os.path.join(KERNEL, n) for n in (
    "moy_evq.c", "moy_super.c", "moy_screen_slot.c", "moy_vmq.c")]
PID = 9
WAIT_MS = 120
ABORT_US = 400000                   # past moy_super.h's MOY_SUPER_ABORT_US


@pytest.fixture(scope="module")
def k(tmp_path_factory):
    so = str(tmp_path_factory.mktemp("evq_wait") / "evq.so")
    subprocess.run([shutil.which("cc"), "-shared", "-fPIC", "-O1", "-std=gnu99", "-w",
                    "-D_GNU_SOURCE", "-I" + KERNEL] + SOURCES + ["-o", so, "-lpthread"],
                   check=True)
    lib = ctypes.CDLL(so)
    U, B, Z = ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t
    for fn, args, res in (
            ("moy_evq_open", [U, B, B, U], ctypes.c_int),
            ("moy_evq_close", [U], ctypes.c_int),
            ("moy_evq_listen", [U, B, ctypes.c_bool], ctypes.c_int),
            ("moy_evq_post", [U, U, B, B, Z], ctypes.c_int),
            ("moy_evq_wait", [U, U], U),
            ("moy_evq_kick", [U], None),
            ("moy_evq_reset", [], None),
            ("moy_super_charge", [U, U, ctypes.c_bool], ctypes.c_int),
            ("moy_super_held", [U], ctypes.c_bool),
            ("moy_super_resume", [U], ctypes.c_bool),
            ("moy_super_reset", [], None),
            ("moy_vmq_post", [U, B, B, Z, ctypes.POINTER(U)], ctypes.c_int),
            ("moy_vmq_answer", [U, B, Z], ctypes.c_int),
            ("moy_vmq_waiting", [U], ctypes.c_bool),
            ("moy_vmq_reset", [], None)):
        f = getattr(lib, fn)
        f.argtypes = args
        f.restype = res
    return lib


@pytest.fixture
def q(k):
    k.moy_evq_reset()
    k.moy_super_reset()
    k.moy_vmq_reset()
    assert k.moy_evq_open(PID, b"mesh", None, 0) == 0
    assert k.moy_evq_listen(PID, b"tick", True) == 0
    yield k
    k.moy_evq_reset()
    k.moy_super_reset()
    k.moy_vmq_reset()


def _post(k):
    assert k.moy_evq_post(PID, 0, b"tick", b"[]", 2) == 0


def _suspend(k):
    for _ in range(3):
        k.moy_super_charge(PID, ABORT_US, True)
    assert k.moy_super_held(PID)


def _timed(k, pid=PID, ms=WAIT_MS):
    t = time.monotonic()
    n = k.moy_evq_wait(pid, ms)
    return n, (time.monotonic() - t) * 1000


def test_an_event_it_may_take_ends_the_wait_at_once(q):
    _post(q)
    n, ms = _timed(q)
    assert n == 1 and ms < WAIT_MS / 2, (n, ms)


def test_a_suspended_process_s_queued_event_does_not_end_its_wait(q):
    """The XIAO's silent board (2026-11-27): Moy Mesh's service struck out
    with its tick queued, and its task's every wait answered at once."""
    _post(q)
    _suspend(q)
    n, ms = _timed(q)
    assert n == 1 and ms >= WAIT_MS * 0.8, (n, ms)


def test_a_suspended_process_s_wait_ends_at_its_resume_s_kick(q):
    _post(q)
    _suspend(q)

    def resume():
        time.sleep(0.03)
        q.moy_super_resume(PID)
        q.moy_evq_kick(PID)

    threading.Thread(target=resume).start()
    n, ms = _timed(q, ms=2000)
    assert n == 1 and ms < 1000, (n, ms)
    n, ms = _timed(q)
    assert n == 1 and ms < WAIT_MS / 2, "served again: its event is its to take (%r)" % ms


def test_a_new_event_still_ends_a_suspended_process_s_wait(q):
    _suspend(q)

    def post():
        time.sleep(0.03)
        _post(q)

    threading.Thread(target=post).start()
    n, ms = _timed(q, ms=2000)
    assert n == 1 and ms < 1000, (n, ms)


def test_a_gone_queue_s_wait_blocks_its_time(q):
    """A task whose queue was closed under its loop (the consoles'
    scheduler reset, 3e5095dc3) waits out its time rather than spinning."""
    assert q.moy_evq_close(PID) == 0
    n, ms = _timed(q)
    assert n == 0 and ms >= WAIT_MS * 0.8, (n, ms)


def _call(k):
    ticket = ctypes.c_uint32()
    assert k.moy_vmq_post(PID, b"moybyte.key_shared", b"[]", 2, ctypes.byref(ticket)) == 0
    assert k.moy_vmq_waiting(PID)
    return ticket.value


def test_a_process_waiting_on_its_call_does_not_end_its_wait_on_queued_events(q):
    """The XIAO's deaf REPL beside a T-Deck (2026-11-28): a direct message
    made Moy Mesh's service ask for its key (a console call) with the radio's
    next packets queued behind it, and its task spun until a reset."""
    _call(q)
    _post(q)
    n, ms = _timed(q)
    assert n == 1 and ms >= WAIT_MS * 0.8, (n, ms)


def test_the_answer_ends_the_wait_of_a_process_waiting_on_its_call(q):
    ticket = _call(q)
    _post(q)

    def answer():
        time.sleep(0.03)
        assert q.moy_vmq_answer(ticket, b"1", 1) == 0

    threading.Thread(target=answer).start()
    n, ms = _timed(q, ms=2000)
    assert n == 1 and ms < 1000, (n, ms)
    assert not q.moy_vmq_waiting(PID)
    n, ms = _timed(q)
    assert n == 1 and ms < WAIT_MS / 2, "answered: its event is its to take (%r)" % ms


def test_a_new_event_still_ends_the_wait_of_a_process_waiting_on_its_call(q):
    _call(q)

    def post():
        time.sleep(0.03)
        _post(q)

    threading.Thread(target=post).start()
    n, ms = _timed(q, ms=2000)
    assert n == 1 and ms < 1000, (n, ms)


def test_another_process_s_call_is_not_this_one_s_wait(q):
    ticket = ctypes.c_uint32()
    assert q.moy_vmq_post(PID + 1, b"moybyte.clock", b"[]", 2, ctypes.byref(ticket)) == 0
    assert not q.moy_vmq_waiting(PID)
    _post(q)
    n, ms = _timed(q)
    assert n == 1 and ms < WAIT_MS / 2, (n, ms)
