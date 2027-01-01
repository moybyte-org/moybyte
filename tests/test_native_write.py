"""A native game's write (native/moy_elf/moy_os.c, THE WRITE OFF THE FRAME):
tests/fixtures/wasm/saver.moy, a compiled cart run as the host's native
module, writes a 64 KB file from a thread of its own. The console's frames
go on while the bytes wait for the medium, a stop that finds a write on its
way leaves the file whole (the one before or the new one), and the store's
lock is free after it.
"""

import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

from runtime import host_app
from tests.test_compiled_cart import _built, _opt
from ws_helpers import frames_until, no_unlock_banner, open_cart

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
    _until(ws, NONE)
    return p


def _until(ws, state):
    def frame():
        _frames(ws)
        time.sleep(0.005)
    assert frames_until(frame, lambda: _state(ws) == state), \
        "the write's state is %d, not %d" % (_state(ws), state)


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
    assert frames_until(lambda: _frames(ws), lambda: _save(ws) == b"\x02" * N)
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
    assert frames_until(lambda: _frames(ws), lambda: _save(ws)[0] > 1)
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
    a host: it gives the thread up with the file the one before, and when
    the medium lets go the thread ends its write (the staged file is the
    file), the lock is free, and the process ends with its memory given back."""
    import stat
    from runtime import elf_binding
    pid = _start(ws).lua.pid
    _frames(ws, 1, press="a")
    _until(ws, KEPT)
    save = os.path.join(ws.saver_kept, "saves%2fa.sav")
    part = save + "~part"
    os.mkfifo(part)
    _frames(ws, 1, press="a")
    _until(ws, ON_ITS_WAY)
    assert frames_until(lambda: _frames(ws), lambda: not _lock_is_free(ws))
    seen, took = set(), []

    def frame():
        t0 = time.monotonic()
        _frames(ws)
        took.append(time.monotonic() - t0)
        seen.add(ws.run.canvas.pix(1, 0))
    assert frames_until(frame, lambda: len(seen) >= 8)
    assert max(took) < 2.0, "the frames waited for the write"
    assert _state(ws) == ON_ITS_WAY
    left = elf_binding.stats()["leaked"]
    old = []

    def medium():
        # It lets go once the stop has given the thread up.
        for _ in range(1000):
            if elf_binding.stats()["leaked"] > left:
                break
            time.sleep(0.01)
        old.append(_save(ws))
        with open(part, "rb") as f:
            f.read()

    t = threading.Thread(target=medium, daemon=True)
    t.start()
    _quit(ws)                               # its frame's store read waits for the lock
    t.join(5)
    assert elf_binding.stats()["leaked"] == left + 1
    assert elf_binding.info(pid) is not None
    assert old == [b"\x01" * N]
    assert ws.screen == "launcher", ws.screen
    for _ in range(500):
        if stat.S_ISFIFO(os.stat(save).st_mode):
            break
        time.sleep(0.01)
    assert stat.S_ISFIFO(os.stat(save).st_mode) and not os.path.exists(part)
    assert _lock_is_free(ws)
    end = time.monotonic() + 5
    while elf_binding.late() > 0 and time.monotonic() < end:
        time.sleep(0.01)
    assert elf_binding.late() == 0 and elf_binding.info(pid) is None


# A board that booted with no card, as the module's thread finds it: every
# path is the internal flash's (littlefs), which only the console's task may
# write (native/moy_store/moy_kvfs.c, A WRITE NEEDS AN INTERNAL STACK). Laid
# over the host library's own moy_vol_at. No littlefs stands behind it, so a
# module's thread that writes there is refused, as on a board.
FLASH = """
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <unistd.h>
#include "moy_vol.h"
int moy_vol_at(const char *path, moy_vol_t *v, const char **rest) {
    int console = syscall(SYS_gettid) == getpid();
    v->kind = console ? MOY_VOL_KIND_POSIX : MOY_VOL_KIND_LFS2;
    v->fs = NULL;
    *rest = path;
    const char *seen = console ? NULL : getenv("FLASH_SEEN");
    FILE *f = seen != NULL ? fopen(seen, "a") : NULL;
    if (f != NULL) {
        fprintf(f, "%s\\n", path);
        fclose(f);
    }
    return 0;
}
"""


def test_a_write_to_internal_flash_is_the_console_s_task_s(tmp_path):
    """With no card the store is the internal flash, which a thread whose
    stack is in PSRAM never writes itself: the game's write is made whole by
    the console's task, and is the file. Played by this file's own tests of a
    write and of a stop, in a process where the flash stands in."""
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None or not sys.platform.startswith("linux") or os.environ.get("MOYHOST_ASAN"):
        pytest.skip("no C compiler, or no library to lay over the host's")
    (tmp_path / "flash.c").write_text(FLASH)
    lib, seen = tmp_path / "flash.so", tmp_path / "seen"
    subprocess.run([cc, "-shared", "-fPIC", "-I", os.path.join(ROOT, "native", "moy_store"),
                    "-I", os.path.join(ROOT, "native", "moy_kernel"),
                    str(tmp_path / "flash.c"), "-o", str(lib)], check=True)
    me = os.path.relpath(os.path.abspath(__file__), ROOT)
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist",
         "--basetemp", str(tmp_path / "runs"), "-rs",
         me + "::test_its_thread_s_write_is_the_file",
         me + "::test_a_stop_with_a_write_on_its_way_leaves_the_file_whole"],
        cwd=ROOT, capture_output=True, text=True, timeout=240,
        env=dict(os.environ, LD_PRELOAD=str(lib), FLASH_SEEN=str(seen)))
    if "skipped" in r.stdout and "failed" not in r.stdout:
        pytest.skip(r.stdout[-300:])
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert "~part" in seen.read_text(), "no thread of the module's asked for the file's volume"
