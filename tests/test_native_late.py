"""A native process its stop gave up (native/moy_elf/moy_os.h, ENDING;
moy_os_late): what its late end gives back, what the next game hears of it,
and what a reap and a soft reset do while it still runs.
"""

import ctypes
import fcntl
import os
import shutil
import stat
import struct
import termios
import threading
import time

import pytest

from runtime import elf_binding, moy_evq, moy_play, notifications, scheduler as S
from tests.test_native_write import (KEPT, _frames, _quit, _start, _until,  # noqa: F401
                                     ws)
from tests.test_native_services import _polled, svc  # noqa: F401
from ws_helpers import frames_until

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Medium:
    """The storage holds a save: its staging file is a FIFO that takes 4 KB
    and that nobody reads, until `go` or `fail`."""

    def __init__(self, ws):
        self.part = os.path.join(ws.saver_kept, "saves%2fa.sav~part")
        os.mkfifo(self.part)
        self.held = os.open(self.part, os.O_RDWR)
        fcntl.fcntl(self.held, 1031, 4096)      # F_SETPIPE_SZ

    def saving(self, ws):
        """A pressed, and frames until the save's first bytes are here: its
        thread is in the write."""
        _frames(ws, 1, press="a")
        assert frames_until(lambda: _frames(ws), lambda: struct.unpack(
            "i", fcntl.ioctl(self.held, termios.FIONREAD, b"\0" * 4))[0])

    def go(self):
        with open(self.part, "rb") as f:
            os.close(self.held)
            f.read()

    def fail(self):
        """The bytes taken, and the staged file gone from its folder."""
        at = os.open(self.part, os.O_PATH)
        os.unlink(self.part)
        with open("/proc/self/fd/%d" % at, "rb") as f:
            os.close(self.held)
            f.read()
        os.close(at)


def _given_up(ws):
    """A game left with its write on its way, past the stop's time."""
    pid = _start(ws).lua.pid
    _frames(ws, 1, press="a")
    _until(ws, KEPT)
    m = Medium(ws)
    m.saving(ws)
    # Stopped here and not by the Player: its frame after a stop reads the
    # store, which the write still holds.
    left = elf_binding.stats()["leaked"]
    elf_binding.game_stop(pid)
    assert elf_binding.stats()["leaked"] == left + 1
    return pid, m


def _late_end(pid):
    end = time.monotonic() + 5
    while elf_binding.late() > 0 and time.monotonic() < end:
        moy_evq.serve()
        time.sleep(0.01)
    assert elf_binding.info(pid) is None


def _in_use():
    class Info(ctypes.Structure):
        _fields_ = [(n, ctypes.c_size_t) for n in
                    ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks", "fsmblks",
                     "uordblks", "fordblks", "keepcost")]
    f = ctypes.CDLL(None).mallinfo2
    f.restype = Info
    i = f()
    return i.uordblks + i.hblkhd


def test_a_late_end_gives_the_game_s_file_list_back(ws):
    os.makedirs(ws.saver_kept, exist_ok=True)
    for i in range(3000):
        open(os.path.join(ws.saver_kept, "saves%%2f%s%04d.sav" % ("x" * 60, i)), "wb").close()

    def run(stop):
        pid = _start(ws).lua.pid
        if stop:
            _frames(ws, 1, press="a")
            _until(ws, KEPT)
            m = Medium(ws)
            m.saving(ws)
            elf_binding.game_stop(pid)
            m.go()
            _late_end(pid)
            save = os.path.join(ws.saver_kept, "saves%2fa.sav")
            os.unlink(save)             # the FIFO, now the file
        _quit(ws)

    run(False)
    run(False)
    a = _in_use()
    run(False)
    b = _in_use()
    run(True)
    c = _in_use()
    assert c - b < 60000, "an end in time keeps %d bytes, a late one %d" % (b - a, c - b)


def test_a_late_refusal_is_not_the_next_game_s(ws):
    """The game left without saving is not the one said to have lost its save."""
    said = []
    post = notifications.NOTES.post
    notifications.NOTES.post = lambda *a, **k: (said.append(a[1:]), post(*a, **k))[1]
    try:
        pid = _start(ws).lua.pid
        _frames(ws, 1, press="a")
        _until(ws, KEPT)
        m = Medium(ws)
        m.saving(ws)
        left = elf_binding.stats()["leaked"]

        def medium():
            while elf_binding.stats()["leaked"] == left:
                time.sleep(0.01)
            m.fail()

        t = threading.Thread(target=medium, daemon=True)
        t.start()
        _quit(ws)                           # its frames read the store: the medium first
        t.join(5)
        _late_end(pid)
        assert said == []
        _start(ws)
        _quit(ws)
    finally:
        del notifications.NOTES.post
    assert said == [], "the next game, which wrote nothing: %r" % (said,)


def test_a_soft_reset_does_not_wait_again_for_one_given_up(ws):
    pid, m = _given_up(ws)
    left = elf_binding.stats()["leaked"]
    t0 = time.monotonic()
    elf_binding.services_end()
    took = time.monotonic() - t0
    m.go()
    _late_end(pid)
    _quit(ws)
    assert took < 1.0, "%.1f s" % took
    assert elf_binding.stats()["leaked"] == left


def _slowly(m, done):
    """The storage takes the bytes a little at a time, for about a second."""
    with open(m.part, "rb", buffering=0) as f:
        os.close(m.held)
        while f.read(4096):
            time.sleep(0.06)
    done.set()


def test_a_restart_waits_for_a_save_on_its_way(ws):
    """The console goes away (Restart, an update's reset) while a given-up
    game's write is still running: that save is the file first."""
    pid, m = _given_up(ws)
    save = m.part[:-len("~part")]
    done = threading.Event()
    t = threading.Thread(target=_slowly, args=(m, done), daemon=True)
    t.start()
    time.sleep(0.1)
    went = []
    ws.go_away(lambda: went.append((sorted(os.listdir(ws.saver_kept)),
                                    stat.S_ISFIFO(os.stat(save).st_mode))))
    assert done.wait(10)
    t.join(5)
    _late_end(pid)
    os.unlink(save)
    _quit(ws)
    assert went == [(["saves%2fa.sav"], True)], "restarted in the middle of the save"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """elf_svc whose helper thread does the files round, main at its poll."""
    from tools import elf_cart
    tmp = tmp_path_factory.mktemp("elfsvc")
    src = str(tmp / "src" / "elf_svc.moy")
    shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "elf", "elf_svc.moy"), src)
    p = os.path.join(src, "src", "main.c")
    with open(p) as f:
        text = f.read()
    for old, new in (("    for (;;) {\n        sleep(10);\n    }\n    return NULL;",
                      "    while (!go) {\n        usleep(1000);\n    }\n    files_round(1);\n"
                      "    return NULL;"),
                     ("static void *nap(", "static volatile int go;\nstatic void *nap("),
                     ("            files_round(rounds);\n", "            go = 1;\n")):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    with open(p, "w") as f:
        f.write(text)
    dst = str(tmp / "elf_svc.moy")
    elf_cart.build(src, dst, ["host"], signed=False)
    return dst


def test_a_service_given_up_at_its_stop_is_not_reaped_again(svc):  # noqa: F811
    ws, s, cart, peer = svc
    pid = S.start_cart(ws, cart, s)
    assert _polled(s, lambda: moy_evq.send(peer, "elf.svc", "ping", "[1]")[0] == 1)
    d = moy_play._files_lib()
    held, let = threading.Event(), threading.Event()

    def hold():
        g = d.moy_vol_gate_enter(b"/")
        held.set()
        let.wait(30)
        d.moy_vol_gate_leave(g)

    assert moy_evq.send(peer, "elf.svc", "ping", "[1]")[0] == 1
    t = threading.Thread(target=hold, daemon=True)
    t.start()
    assert held.wait(5)
    try:
        assert moy_evq.send(peer, "elf.svc", "files", "[1]")[0] == 1
        time.sleep(0.3)
        left = elf_binding.stats()["leaked"]
        t0 = time.monotonic()
        s.stop(pid)
        stop = time.monotonic() - t0
        assert elf_binding.stats()["leaked"] == left + 1, "the stop took %.1f s" % stop
        t0 = time.monotonic()
        got = elf_binding.reap()
        took = time.monotonic() - t0
        again = elf_binding.stats()["leaked"] - left - 1
    finally:
        let.set()
        t.join(5)
    _late_end(pid)
    assert (list(got), again) == ([], 0) and took < 0.5, (list(got), again, took)
