#!/usr/bin/env python3
"""Check the GBA module's JIT (gpSP's, .gpsp/ with gpsp.patch) with no board.

    python3 experiments/retro_go/check_jit.py [ROM] [--updates N] [--press FROM-TO:BUTTON ...]

Builds the module's P4 sources with port/lines_check.c as a program of qemu's
user mode (check_ps1.py's way) and plays ROM (uCity Advance, with
check_lines.py's presses) three times over the same presses: with memory to
spare, with none left once the game is open, which is a console whose memory
the cartridge filled, and with tables a game fills. The core must play every
block it meets on the JIT: it takes its tables as the game opens, and a full
one never leaves the game to the interpreter.
The pictures and the sound must be the same each time."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402
import check_lines  # noqa: E402
import check_ps1  # noqa: E402
import elf_cart  # noqa: E402

# What the console and its libc give the module, over qemu's user mode: the
# code's mapping, its publish, no thread (THE LINES, port/gba.c: each line is
# drawn as it comes), and a heap that grows by room.txt's KB once the game
# is open, by all it asks for where there is none.
SHIM = r"""
#include <errno.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
// qemu's machine, by its own calls (port/ps1_check.c, the machine under the module).
static long call(long n, long a, long b, long c, long d, long e, long f) {
    register long a7 __asm__("a7") = n;
    register long a0 __asm__("a0") = a, a1 __asm__("a1") = b, a2 __asm__("a2") = c;
    register long a3 __asm__("a3") = d, a4 __asm__("a4") = e, a5 __asm__("a5") = f;
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a7), "r"(a1), "r"(a2), "r"(a3), "r"(a4), "r"(a5) : "memory");
    if (a0 < 0 && a0 > -4096) {
        errno = (int)-a0;
        return -1;
    }
    return a0;
}
void *mmap(void *at, size_t n, int prot, int flags, int fd, long off) {
    return (void *)call(222, (long)at, (long)n, 7, 0x22, -1, 0);    // RWX, private and anonymous
}
int munmap(void *at, size_t n) { return (int)call(215, (long)at, (long)n, 0, 0, 0, 0); }
int _open(const char *path, int flags, int mode) { return (int)call(56, -100, (long)path, 0, 0, 0, 0); }
off_t _lseek(int fd, off_t off, int whence) {
    long long at = 0;
    return call(62, fd, off < 0 ? -1 : 0, off, (long)&at, whence, 0) < 0 ? -1 : (off_t)at;
}
int _stat(const char *path, struct stat *st) {
    int fd = _open(path, 0, 0), r = fd < 0 ? -1 : fstat(fd, st);
    close(fd);
    return r;
}
int moy_code_publish(void *code, size_t n) { __asm__ volatile("fence.i"); return 0; }
static ptrdiff_t g_room = -1;
void jit_opened(void) {
    FILE *f = fopen("room.txt", "r");
    int kb;
    g_room = f != NULL && fscanf(f, "%d", &kb) == 1 ? (ptrdiff_t)kb * 1024 : -1;
}
void *_sbrk(ptrdiff_t n) {
    static uint8_t heap[48 << 20] __attribute__((aligned(16)));
    static ptrdiff_t end;
    if (end + n > (ptrdiff_t)sizeof heap || (g_room >= 0 && n > g_room)) {
        errno = ENOMEM;
        return (void *)-1;
    }
    g_room -= g_room >= 0 && n > 0 ? n : 0;
    end += n;
    return heap + end - n;
}
int pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *x) { return EAGAIN; }
int pthread_detach(pthread_t t) { return 0; }
pthread_t pthread_self(void) { return 1; }
int pthread_equal(pthread_t a, pthread_t b) { return a == b; }
int pthread_mutex_lock(pthread_mutex_t *m) { return 0; }
int pthread_mutex_unlock(pthread_mutex_t *m) { return 0; }
int usleep(useconds_t us) { return 0; }
"""


# Named by the core's file layer, or by a wait a match's run never makes.
NONE = "".join("long %s(void) { return -1; }\n" % f for f in (
    "ftruncate", "mkdir", "opendir", "readdir", "closedir", "_rename", "clock_gettime"))


# The core's two tables of a game's ROM code (cpu_threaded.c), small enough
# that a game fills them.
SMALL = ["-DGPSP_RV32_MIXED_REGIONS=1024", "-DGPSP_RV32_ROM_ENTRIES=4096"]


def compile_all(tmp, defines=()):
    cc = elf_cart.toolchain("esp32p4")[0]
    os.makedirs(os.path.join(tmp, "inc", "sys"))
    with open(os.path.join(tmp, "inc", "sys", "mman.h"), "w") as f:
        f.write(check_ps1.MMAN)
    shim = [os.path.join(tmp, "shim.c"), os.path.join(tmp, "none.c")]
    for path, text in zip(shim, (SHIM + check_ps1.REENT, NONE)):
        with open(path, "w") as f:
            f.write(text)
    # qemu's CPU (6.2) has no Zcb, which a P4 has.
    chip = elf_cart.CHIPS["esp32p4"]["flags"]
    flags = [f for f in build.gba_flags("esp32p4") if f not in (build.P4_ISA, "-DGPSP_RV32_USE_ZCB=1")] + chip + [
        "-D_GNU_SOURCE", "-DGPSP_RV32_USE_ZCB=0", "--specs=sim.specs", "-I" + os.path.join(tmp, "inc"),
        "-I" + os.path.join(build.ROOT, "sdk", "include"), *defines]
    sources = [s for s in build.gba_sources("esp32p4") if os.path.basename(s) not in ("moy_files.c", "moy_time.c")]
    sources += [os.path.join(build.PORT, f) for f in ("lines_check.c", "check_none.c")] + shim
    jobs, objects = [], []
    for i, src in enumerate(sources):
        obj = os.path.join(tmp, "%d.o" % i)
        cmd = [cc[:-3] + "g++", "-std=c++17"] if src.endswith(".cc") else [cc]
        jobs.append(subprocess.Popen(cmd + flags + ["-c", src, "-o", obj]))
        objects.append(obj)
    if any(j.wait() for j in jobs):
        sys.exit("check_jit did not compile")
    exe = os.path.join(tmp, "check_jit")
    if subprocess.call([cc[:-3] + "g++", "--specs=sim.specs", *chip, "-o", exe, *objects,
                        "-Wl,--wrap=pthread_create,--wrap=video_line_draw,--wrap=malloc,--wrap=calloc"]):
        sys.exit("check_jit did not link")
    return exe


def play(cmd, tmp, room=None):
    at = os.path.join(tmp, "room.txt")
    if room is not None:
        with open(at, "w") as f:
            f.write(str(room))
    elif os.path.exists(at):
        os.remove(at)
    got = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
    if got.returncode or "sound" not in got.stdout:
        sys.exit("the module ended with %d: %s" % (got.returncode, got.stderr[-600:]))
    return got.stdout.splitlines(), got.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom", nargs="?", default=os.path.join(HERE, "roms", "ucity-advance.gba"))
    ap.add_argument("--updates", type=int, default=3000)
    ap.add_argument("--press", action="append")
    args = ap.parse_args()
    qemu = shutil.which("qemu-riscv32-static") or shutil.which("qemu-riscv32")
    if qemu is None or not elf_cart.available("esp32p4"):
        sys.exit("needs qemu-riscv32 and the esp32p4 toolchain")
    if not os.path.isdir(build.GPSP):
        sys.exit("no core: run fetch.sh")
    with tempfile.TemporaryDirectory(prefix="check_jit_") as tmp:
        want = None
        for name, defines, room in (("memory to spare", [], None), ("no memory left", None, 0),
                                    ("small tables", SMALL, None)):
            at = os.path.join(tmp, "small" if defines else "whole")
            if defines is not None:
                exe = compile_all(at, defines)
                os.symlink(os.path.abspath(args.rom), os.path.join(at, "rom.gba"))  # the frontend's name is short
            got, said = play([qemu, exe, "rom.gba", str(args.updates), *(args.press or check_lines.PRESSES)], at, room)
            if "interpret" in said:
                sys.exit("with %s the game was left to the interpreter: %s" % (name, said[-300:]))
            want = want or got
            differ = [x.split()[0] for x, y in zip(want, got) if x != y]
            if len(got) != len(want) or differ:
                sys.exit("with %s the game shows other pictures: %d of %d (%s)" % (
                    name, len(differ), len(want) - 1, " ".join(differ[:8])))
            print("%s: %d pictures and the sound" % (name, len(got) - 1), flush=True)


if __name__ == "__main__":
    main()
