"""Check the PlayStation module's two faster ways against its plain one.

    python3 experiments/retro_go/check_ps1.py [DISC ...] [--updates N] [--lag US]
        [--batch N] [--rec] [--press FROM-TO:BUTTON ...]

Builds port/ps1_check.c with port/ps1.c and the core (.pcsx/, fetch.sh) for
this machine, with no console, and plays each DISC (the homebrew discs
fetch.sh makes, roms/ps1-*.iso) over the same presses, the interpreter
running the PlayStation's CPU and the emulator's thread drawing its GPU with
the core's own polygons (build.py, PLAIN): the picture each update shows and
the sound are what the other ways are held to, which draw with pcsx-esp32's
(on a P4 its rows in assembly) in a video memory of its padded rows.

The GPU drawn on its own thread (port/ps1.c, THE RENDERER), twice. Waited
for after every frame, it shows every update the same picture and makes the
same sound, which has a thread of its own (all but one frame in a thousand,
SOUND_OTHER). Left to run behind, each of its turns held up by up to --lag
microseconds, the sound is the same, the pictures the core hands over are
the same ones in the same order (each hashed as it leaves video memory),
and what the updates show are the emulator's pictures in its order, some of
them never shown (an update shows the newest whole one). --batch N runs N
frames an update, as a console behind its game does, most with the picture
skipped; an update then may show a picture the emulator's own drawing
passed within its update, so what a thread behind shows is not held to it.

The emulator on a thread of its own as well (port/ahead.h), which no update
waits for: the same again, behind.

Then waited for again, on a console that scales a picture of the game's own
size and on one that says so and takes none: the same pictures, the scale
the nearest one ps1.c has. How many had another size than the screen is
said: none of the homebrew discs' has.

--rec: the CPU run by the RV32 recompiler, the module built as a P4 has it
and run by qemu's user mode (qemu-riscv32): every picture and the sound the
same as the interpreter's, built for that machine too (the core's renderer
draws some pictures otherwise on a 32-bit machine than on this one).

--flips FILE: no check here, the list for one on a console. The one DISC is
played by the interpreter under qemu, a frame an update and every frame
drawn, and its presses and each picture's hash written to FILE: the
flips.ref of a cart whose module is a check build (build.py ps1 --flips,
port/ps1_script.c), which plays the same presses on the console's recompiler
and its two cores and counts the pictures that differ.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

sys.path.insert(0, os.path.join(build.ROOT, "tools"))
import elf_cart  # noqa: E402

SKIP = ("moy_files.c", "moy_time.c")
WRAP = "-Wl,--wrap=retro_run"
MMAN = """#include <stddef.h>
#define PROT_READ 1
#define PROT_WRITE 2
#define MAP_PRIVATE 2
#define MAP_ANONYMOUS 0x20
#define MAP_FAILED ((void *)-1)
void *mmap(void *addr, size_t len, int prot, int flags, int fd, long off);
int munmap(void *addr, size_t len);
"""
# newlib's stdio asks the program for its reentrancy record.
REENT = """#include <reent.h>
static struct _reent r = _REENT_INIT(r);
struct _reent *__getreent(void) { return &r; }
"""


def compile_all(out_dir, cc, cxx, flags, sources, link):
    """The program at out_dir/ps1_check, its objects compiled side by side."""
    os.makedirs(out_dir)
    jobs, objects = [], []
    for i, src in enumerate(sources):
        obj = os.path.join(out_dir, "%d.o" % i)
        cmd = [cxx, "-std=c++17"] if src.endswith(".cpp") else [cc]
        jobs.append(subprocess.Popen(cmd + flags + ["-c", src, "-o", obj]))
        objects.append(obj)
    if any(j.wait() for j in jobs):
        sys.exit("ps1_check did not compile")
    exe = os.path.join(out_dir, "ps1_check")
    wraps = [] if build.FLIPS else [WRAP]       # with ps1_script.c, ps1.c calls its run itself
    if subprocess.call([cxx, "-o", exe, *objects, *wraps, "-Wl,--wrap=malloc,--wrap=calloc"] + link):
        sys.exit("ps1_check did not link")
    return exe


def sources(chip):
    return [s for s in build.ps1_sources(chip) if os.path.basename(s) not in SKIP] + [
        os.path.join(build.PORT, "ps1_check.c")]


def host(tmp, defines, name="host"):
    flags = build.ps1_flags("host") + defines + ["-O2", "-I" + os.path.join(build.ROOT, "sdk", "include")]
    return compile_all(os.path.join(tmp, name), os.environ.get("CC", "cc"), os.environ.get("CXX", "c++"),
                       flags, sources("host"),
                       ["-pthread", "-Wl,--wrap=pthread_create,--wrap=renderer_do_cmd_list"])


def riscv(tmp, defines, chip):
    """The module as a program of qemu's user mode, newlib's simulator
    target, whose calls are the machine's: a P4's build (`esp32p4`, the
    recompiler), or the build with the interpreter (`host`)."""
    cc = elf_cart.toolchain("esp32p4")[0]
    inc = os.path.join(tmp, "inc")
    if not os.path.isdir(inc):
        os.makedirs(os.path.join(inc, "sys"))
        with open(os.path.join(inc, "sys", "mman.h"), "w") as f:
            f.write(MMAN)
    reent = os.path.join(tmp, "reent.c")
    with open(reent, "w") as f:
        f.write(REENT)
    # qemu's CPU (6.2) has no Zcb, which a P4 has: the module's own C is built
    # without it, and the recompiler compresses nothing.
    flags = [f for f in build.ps1_flags(chip) if f != build.P4_ISA] + elf_cart.CHIPS["esp32p4"]["flags"] + [
        build.P4_OPT, "-DRV32REC_NO_RVC", "--specs=sim.specs", "-I" + inc,
        "-I" + os.path.join(build.ROOT, "sdk", "include")] + defines
    return compile_all(os.path.join(tmp, "riscv_" + chip), cc, cc[:-3] + "g++", flags, sources(chip) + [reent],
                       ["--specs=sim.specs"] + (["-Wl,--wrap=free"] if chip == "esp32p4" else []) + elf_cart.CHIPS["esp32p4"]["flags"])


def plain(make, *args):
    """What `make` makes, with the core's own polygons and video memory
    (build.py, PLAIN): what the module's are held to."""
    build.PLAIN.append("polys")
    try:
        return make(*args)
    finally:
        build.PLAIN.clear()


def play(cmd, cwd):
    pcm = os.path.join(cwd, "sound.pcm")
    cmd = cmd + ["sound=" + pcm]
    run = subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)
    out = run.stdout.splitlines()
    if len(out) < 2 or not out[-1].startswith("handed "):
        sys.exit("%s drew no picture" % " ".join(cmd))
    sound = array("h")
    with open(pcm, "rb") as f:
        sound.frombytes(f.read())
    return out[:-1], out[-1], sound, int(run.stderr.rsplit("sized ", 1)[1].split()[0])


# What the sound's thread may change: the core gives a block the volume that
# stands when it collects it, and its last few are not yet collected at the end.
SOUND_OTHER, SOUND_LATE = 1000, 4 * 1024      # one frame in, and frames


def same_made(name, what, a, b, threads=False):
    """The last lines agree: the pictures the core handed over, each and in
    order, and the sound, with `threads` but for what the sound's may change."""
    handed, sound = a[1].split(" sound "), b[1].split(" sound ")
    if handed[0] != sound[0]:
        sys.exit("%s: %s hands over other pictures (%s, the emulator's %s)" % (name, what, sound[0], handed[0]))
    if handed[1] != sound[1]:
        other = sum(x != y for x, y in zip(a[2], b[2]))
        late = len(a[2]) - len(b[2])
        if not threads or other * SOUND_OTHER > len(a[2]) or not 0 <= late <= SOUND_LATE:
            sys.exit("%s: %s makes another sound: %d of %d frames, %d late" % (
                name, what, other, len(a[2]), late))


def same(name, what, a, b, threads=False):
    differ = [x.split()[0] for x, y in zip(a[0], b[0]) if x != y]
    if len(a[0]) != len(b[0]) or differ:
        sys.exit("%s: %s shows other pictures: %d of %d (%s)" % (
            name, what, len(differ) + abs(len(a[0]) - len(b[0])), len(a[0]), " ".join(differ[:12])))
    same_made(name, what, a, b, threads)


# The screen before its first picture: 320x240 zeros, as ps1_check.c hashes them.
BLANK = "%016x" % (1469598103934665603 * pow(1099511628211, 320 * 240, 1 << 64) % (1 << 64))


def in_order(name, what, a, b):
    """b's pictures are a's, in a's order, each shown some updates on, after
    the blank screen b starts with. How many it shows, of how many."""
    want = [x.split()[1] for x in a[0]]
    at = 0
    last = BLANK
    shown = 0
    for line in b[0]:
        update, picture = line.split()
        if picture == last:
            continue
        while at < len(want) and want[at] != picture:
            at += 1
        if at == len(want):
            sys.exit("%s: %s shows at update %s a picture that is none of the emulator's next" % (
                name, what, update))
        last = picture
        shown += 1
    return shown, 1 + sum(x != y for x, y in zip(want, want[1:]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("discs", nargs="*")
    ap.add_argument("--updates", type=int, default=600)
    ap.add_argument("--lag", type=int, default=300)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--rec", action="store_true")
    ap.add_argument("--flips")
    ap.add_argument("--press", action="append", default=[])
    ap.add_argument("--define", action="append", default=[], help="a -D of the builds, for a trial")
    ap.add_argument("--keep", help="build into this new folder and leave the programs there")
    ap.add_argument("--tree", help="another copy of pcsx-esp32 than .pcsx/")
    args = ap.parse_args()
    if args.tree:
        build.PCSX = os.path.join(os.path.abspath(args.tree), "components", "pcsx")
    if not os.path.isdir(build.PCSX):
        sys.exit("experiments/retro_go/.pcsx is missing: run fetch.sh")
    discs = args.discs or sorted(glob.glob(os.path.join(HERE, "roms", "ps1-*.iso")))
    qemu = shutil.which("qemu-riscv32-static") or shutil.which("qemu-riscv32")
    if (args.rec or args.flips) and (qemu is None or not elf_cart.available("esp32p4")):
        sys.exit("--rec and --flips need qemu-riscv32 and the esp32p4 toolchain")
    defines = ["-D" + d for d in args.define]
    if args.flips:
        build.FLIPS.extend(["-DPS1_SCRIPT", "-DPS1_FLIPS"])
        if len(discs) != 1:
            sys.exit("--flips takes one disc")
    with tempfile.TemporaryDirectory(prefix="ps1_check_") as tmp:
        if args.keep:
            os.makedirs(args.keep)
            tmp = os.path.abspath(args.keep)
        if args.flips:
            interp = plain(riscv, tmp, defines, "host")
        elif args.rec:
            rec, interp = riscv(tmp, defines, "esp32p4"), plain(riscv, tmp, defines, "host")
        else:
            exe, own = host(tmp, defines), plain(host, tmp, defines, "plain")
        for i, disc in enumerate(discs):
            name = os.path.basename(disc)
            # The frontend's name for its disc is short: a link beside the program.
            link = "disc%d%s" % (i, os.path.splitext(disc)[1])
            os.symlink(os.path.abspath(disc), os.path.join(tmp, link))
            tail = [link, str(args.updates), "batch=%d" % args.batch] + args.press
            if args.flips:
                out = play([qemu, interp] + tail + ["flips=" + os.path.abspath(args.flips)], tmp)
                print("%s: %d frames' pictures listed in %s" % (name, len(out[0]), args.flips))
                continue
            if args.rec:
                want = play([qemu, interp] + tail, tmp)
                same(name, "the recompiler", want, play([qemu, rec] + tail, tmp))
                print("%s: %d pictures and the sound, the recompiler's the interpreter's" % (name, len(want[0])))
                continue
            want = play([own] + tail + ["inline"], tmp)
            same(name, "the thread, waited for,", want, play([exe] + tail + ["settle", "lag=%d" % args.lag], tmp),
                 threads=True)
            for wide, what in ((1, "the picture at its own size,"), (2, "a console that takes no such picture,")):
                got = play([exe] + tail + ["settle", "wide=%d" % wide], tmp)
                same(name, what, want, got, threads=True)
                sized = got[3] if wide == 1 else sized
            behind = play([exe] + tail + ["lag=%d" % args.lag], tmp)
            same_made(name, "the thread, behind,", want, behind, threads=True)
            said = "%s: %d updates' pictures and the sound, the thread's the emulator's own; behind, each of the %s" \
                " it hands over" % (name, len(want[0]), want[1].split()[1])
            if args.batch == 1:
                said += ", and %d of %d shown" % in_order(name, "the thread, behind,", want, behind)
            if args.batch == 1 and not args.press:      # a press is of an update, not of a frame
                tail[1] = str(args.updates - 1)
                ahead = play([exe] + tail + ["ahead", "lag=%d" % args.lag], tmp)
                same_made(name, "the emulator's own thread", want, ahead, threads=True)
                said += "; %d with the emulator on its own thread" % in_order(
                    name, "the emulator's own thread", want, ahead)[0]
            print("%s; %d at the game's own size" % (said, sized))


if __name__ == "__main__":
    main()
