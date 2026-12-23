"""A native game's write (native/moy_elf/moy_os.c, THE WRITE OFF THE FRAME):
tests/fixtures/wasm/saver.moy, a compiled cart run as the host's native
module, writes a 64 KB file from a thread of its own. The console's frames
go on while the bytes wait for the medium, a stop that finds a write on its
way leaves the file whole (the one before or the new one), and the store's
lock is free after it.
"""

import os
import threading
import time

import pytest

from runtime import host_app
from tests.test_compiled_cart import _built, _opt
from ws_helpers import no_unlock_banner, open_cart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "wasm", "saver.moy")
DT = 1 / 30
N = 65536
NONE, ON_ITS_WAY, KEPT, REFUSED = 0, 1, 2, 3


@pytest.fixture
def ws(tmp_path):
    from runtime.moy_input import InputTable
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    cart = _built(FIXTURE, os.path.join(root, "saver.moy"))
    ws = no_unlock_banner(host_app.build_workstation(root))
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    _opt(ws, "local.saver", "Saver C")
    ws.input = InputTable()
    ws.saver_kept = str(tmp_path / "apps" / "saver")
    ws.saver_cart = cart
    yield ws
    lua = ws.run.player.lua
    if lua is not None:
        lua.close()


def _frames(ws, n=1, press=None):
    """`n` frames, `press` down for the first and let go after it."""
    src = ws.input.source("kbd")
    for i in range(n + (press is not None)):
        if press is not None:
            src.set_button(press, i == 0)
        ws.input.begin_frame()
        ws.frame(DT)


def _state(ws):
    return ws.run.canvas.pix(0, 0) - 4


def _start(ws):
    open_cart(ws, "Saver C")
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    assert type(p.lua).__name__ == "ElfGame"
    _frames(ws, 3)
    assert _state(ws) == NONE
    return p


def _until(ws, state, frames=120):
    for _ in range(frames):
        if _state(ws) == state:
            return
        _frames(ws)
        time.sleep(0.005)
    raise AssertionError("the write's state is %d, not %d" % (_state(ws), state))


def _save(ws):
    with open(os.path.join(ws.saver_kept, "saves%2fa.sav"), "rb") as f:
        return f.read()


def _quit(ws):
    ws.pause.show()
    ws.pause.choose_row("Quit")
    _frames(ws, 2)


def _lock_is_free(ws):
    """Whether a task takes the store's lock for the game's folder."""
    from runtime import moy_play
    d = moy_play._files_lib()
    took = []
    t = threading.Thread(target=lambda: took.append(d.moy_vol_gate_leave(
        d.moy_vol_gate_enter(ws.saver_kept.encode()))), daemon=True)
    t.start()
    t.join(2)
    return bool(took)


def test_its_thread_s_write_is_the_file(ws):
    _start(ws)
    _frames(ws, 1, press="a")
    _until(ws, KEPT)
    assert _save(ws) == b"\x01" * N
    assert os.listdir(ws.saver_kept) == ["saves%2fa.sav"]
    _frames(ws, 1, press="a")
    for _ in range(120):
        if _save(ws) == b"\x02" * N:
            break
        _frames(ws)
    assert _save(ws) == b"\x02" * N
    _until(ws, KEPT)


def test_a_stop_with_a_write_on_its_way_leaves_the_file_whole(ws):
    """The stop waits for a thread inside a row, so a write that is under
    way ends as a write does: the file is the one before or the new one."""
    from runtime import elf_binding, moy_play
    p = _start(ws)
    pid = p.lua.pid
    _frames(ws, 1, press="a")
    _until(ws, KEPT)
    _frames(ws, 1, press="left")            # write after write until its end
    _frames(ws, 3)
    _quit(ws)
    assert elf_binding.info(pid) is None, "the game's process outlived its run"
    assert _lock_is_free(ws)
    moy_play.Files(ws.saver_cart).close()         # the next open
    assert os.listdir(ws.saver_kept) == ["saves%2fa.sav"]
    got = _save(ws)
    assert len(got) == N and got == got[:1] * N and got[0] >= 1


def test_frames_go_on_while_the_bytes_wait_and_a_stop_comes_back(ws):
    """The medium holds the write (the staging file is a FIFO nobody reads):
    the game's thread waits in it with the store's lock, and the console's
    frames go on until one needs the store. A stop cannot end that thread on
    a host: it gives the thread up, and when the medium lets go the lock is
    free and the file is the one before, or the staged one where the
    thread's last hop was served."""
    import stat
    from runtime import elf_binding, moy_play
    _start(ws)
    _frames(ws, 1, press="a")
    _until(ws, KEPT)
    save = os.path.join(ws.saver_kept, "saves%2fa.sav")
    part = save + "~part"
    os.mkfifo(part)
    _frames(ws, 1, press="a")
    seen = set()
    t0 = time.monotonic()
    for _ in range(12):
        _frames(ws)
        seen.add(ws.run.canvas.pix(1, 0))
    assert time.monotonic() - t0 < 2.0, "the frames waited for the write"
    assert len(seen) >= 8 and _state(ws) == ON_ITS_WAY
    assert not _lock_is_free(ws)
    assert _save(ws) == b"\x01" * N
    left = elf_binding.stats()["leaked"]

    def medium():
        # It lets go once the stop has given the thread up.
        for _ in range(1000):
            if elf_binding.stats()["leaked"] > left:
                break
            time.sleep(0.01)
        with open(part, "rb") as f:
            f.read()

    t = threading.Thread(target=medium, daemon=True)
    t.start()
    _quit(ws)                               # its frame's store read waits for the lock
    t.join(5)
    assert elf_binding.stats()["leaked"] == left + 1
    assert ws.screen == "launcher", ws.screen
    for _ in range(200):
        if _lock_is_free(ws):
            break
        time.sleep(0.01)
    assert _lock_is_free(ws)
    if not stat.S_ISFIFO(os.stat(save).st_mode):
        moy_play.Files(ws.saver_cart).close()       # the next open
        assert os.listdir(ws.saver_kept) == ["saves%2fa.sav"]
        assert _save(ws) == b"\x01" * N
