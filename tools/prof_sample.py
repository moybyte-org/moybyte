#!/usr/bin/env python3
"""Whole-image PC profile of a running board, symbolized against its own ELF.

    python3 tools/prof_sample.py --board tdeck --cart "Brick Siege Lua"
    python3 tools/prof_sample.py --board tdeck --frame 1     # attribute to CALLER
    python3 tools/prof_sample.py --board guition_s3 --secs 12 --hz 2000

This is the meter the others could not be. `VERBS` times C verbs, `LUAPROF`
samples the Lua interpreter by function, `PERFCNT` reads the CPU's counters --
each sees ONE tier, so a cost living between them is unattributable, and
docs/perf_native_gap_v1.md §9 has been carrying exactly such a hole. This
samples wherever the program counter actually is, so one capture spans libmoy's
raster kernels, the MicroPython VM's internals, the Lua verbs, IDF driver code,
the audio task and the idle hook at once.

--board IS REQUIRED and has no default, for the reason tools/p4_perf.py gives:
the boards differ in the serial line state at open and guessing wrecks the
session.

WHAT THE NUMBERS MEAN, and the two ways to misread them:

  * `--frame 0` (the default) attributes a sample to the function the CPU was
    IN. `--frame 1` attributes it to that function's CALLER, which is how you
    tell "all the time is in memcpy" from "who keeps calling memcpy". Run both;
    they answer different questions. The offset is resolved against the board's
    own `moy_prof.SELF`, so the same flag means the same thing on either arch.
  * ON THE P4 `--frame 1` IS THE INTERRUPTEE'S `ra`, read from the frame the
    interrupt entry saved. For a leaf (memcpy, a fill kernel) that is the
    caller; a function that has itself called since it was entered shows the
    last return address it took instead. So read it for the leaves at the top
    of `--frame 0`. On the S3 it is a real backtrace frame.
  * `rom:` rows are the chip's mask ROM (libgcc's soft-float and division
    helpers, memcpy), named from the ROM ELF ESP-IDF installs. `??` rows are
    addresses with no symbol in either -- the
    @micropython.native exec arena, which is generated at runtime and is in no
    ELF. A large `??` share means the cart is running native-compiled code, not
    that the profile is broken.

COST, measured on the T-Deck 2026-09-20 against Brick Siege: at 1000Hz the
median fps does not move (59 armed, 59 disarmed); at 2000Hz it costs ~2fps.
1000 is the default for that reason.

The sample ring is internal SRAM and is freed between windows, because with a
cart up the T-Deck has ~50KB free and the Guition far less. It SHRINKS TO FIT
on its own -- if it cannot arm it halves and retries, and says so -- so
`--samples` is a ceiling rather than something to tune by hand.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from p4_autotest import P4Board, board_dirs, add_board_args   # noqa: E402

# Which toolchain's addr2line resolves which board's image. Keyed by the target
# the board's build produces, not by the board -- the two P4s share one.
#
# Rooted at IDF_TOOLS_PATH (or its documented default) rather than a literal
# home directory: tests/test_no_machine_paths.py rejects the latter, and it is
# right to -- a hardcoded /home/<someone> works on exactly one machine.
_TOOLS = os.environ.get("IDF_TOOLS_PATH") or os.path.expanduser("~/.espressif")
_ADDR2LINE = {
    "xtensa": os.path.join(_TOOLS, "tools", "xtensa-esp-elf", "*", "xtensa-esp-elf",
                           "bin", "xtensa-esp32s3-elf-addr2line"),
    "riscv": os.path.join(_TOOLS, "tools", "riscv32-esp-elf", "*", "riscv32-esp-elf",
                          "bin", "riscv32-esp-elf-addr2line"),
}


def board_elf(board_dir):
    """The ELF of the image this tree flashes, from its own build. An image
    carries its ELF's SHA-256 (ESP-IDF's app description): where dist/ holds
    another build's image, this ELF would name its addresses wrong, and is
    refused."""
    import board_config
    hits = glob.glob(os.path.join(
        board_dir, ".build", "micropython", "ports", "esp32",
        "build-MOYBYTE_*", "micropython.elf"))
    if not hits:
        sys.exit("no built ELF under %s -- build the board first, and note the\n"
                 "profile is only true of the image actually flashed." % board_dir)
    image = os.path.join(ROOT, board_config.load(board_dir).get("flash", {}).get("image", ""))
    if os.path.isfile(image):
        with open(hits[0], "rb") as f:
            of = hashlib.sha256(f.read()).digest()
        with open(image, "rb") as f:
            if of not in f.read():
                sys.exit("%s is not the build of %s: no address of that image can be named"
                         % (os.path.relpath(hits[0], ROOT), os.path.relpath(image, ROOT)))
    return hits[0]


def addr2line_for(elf):
    """Pick a toolchain by asking the ELF what machine it is."""
    out = subprocess.run(["file", "-b", elf], capture_output=True, text=True).stdout
    arch = "riscv" if "RISC-V" in out else "xtensa"
    hits = sorted(glob.glob(os.path.expanduser(_ADDR2LINE[arch])))
    if not hits:
        sys.exit("no %s addr2line found; is the IDF toolchain installed?" % arch)
    return hits[-1]


def rom_elf(board_dir):
    """The chip's mask-ROM ELF, which ESP-IDF's tools install: the libgcc
    float and integer helpers, memcpy and kin live there, and a PC in them
    names no symbol of the image. The newest install; None without one."""
    import board_config
    chip = board_config.load(board_dir).get("board", {}).get("chip")
    if not chip:
        return None
    hits = sorted(glob.glob(os.path.join(_TOOLS, "tools", "esp-rom-elfs", "*",
                                         "%s_rev0_rom.elf" % chip)))
    return hits[-1] if hits else None


def symbolize(elf, a2l, addrs, rom=None):
    """Each address's function: the image's, else the ROM's (`rom:` before
    it), else `??`."""
    if not addrs:
        return []
    out = subprocess.run([a2l, "-f", "-e", elf] + [hex(a) for a in addrs],
                         capture_output=True, text=True).stdout.split("\n")
    names = out[0::2][:len(addrs)]
    miss = [i for i, n in enumerate(names) if n == "??"]
    if rom and miss:
        got = subprocess.run([a2l, "-f", "-e", rom] + [hex(addrs[i]) for i in miss],
                             capture_output=True, text=True).stdout.split("\n")
        for i, n in zip(miss, got[0::2]):
            if n and n != "??":
                names[i] = "rom:" + n
    return names


def site_names(board_dir, ras):
    """({ra: function}, None) of the return addresses a board's allocator
    sites carry (moy_kernel.kalloc_sites), named from the board's built
    image (true only of the image it runs), or ({}, why) where this tree has
    no built ELF or no toolchain for it."""
    try:
        elf = board_elf(board_dir)
        a2l = addr2line_for(elf)
    except (SystemExit, OSError) as exc:
        return {}, str(exc)
    addrs = [ra for ra in ras if ra]
    pcs = addrs
    if "xtensa" in os.path.basename(a2l):
        # the windowed ABI keeps the call's size in a return address's top bits
        pcs = [(ra & 0x3fffffff) | 0x40000000 for ra in addrs]
    return dict(zip(addrs, symbolize(elf, a2l, pcs))), None


def capture(board, hz, samples, frame, secs, log):
    """Run windows back to back and accumulate. One window is ring/hz long;
    the ring is freed between them so a cart keeps its internal SRAM."""
    # The ring is internal SRAM, and how much of that exists depends on what is
    # running -- a cart leaves the T-Deck ~50KB and the Guition far less. So
    # the ring SHRINKS TO FIT rather than making the caller guess: halve and
    # retry until it arms. The window shortens with it, and the window count
    # rises to keep --secs honest.
    while True:
        board.pyval("__import__('moy_prof').start(%d, %d)" % (hz, samples), timeout=30)
        if not board.last_error:
            board.pyval("__import__('moy_prof').stop()", timeout=25)
            board.pyval("__import__('moy_prof').free()", timeout=25)
            break
        if "MemoryError" not in str(board.last_error) or samples <= 64:
            sys.exit("could not arm: %s" % board.last_error)
        samples //= 2
        log("  ring did not fit; retrying at %d samples" % samples)

    window = max(0.2, samples / float(hz))
    windows = max(1, int(round(secs / window)))
    tally, taken = {}, 0
    for i in range(windows):
        board.pyval("__import__('moy_prof').start(%d, %d)" % (hz, samples), timeout=30)
        if board.last_error:
            sys.exit("could not arm: %s" % board.last_error)
        time.sleep(window * 1.05)
        board.pyval("__import__('moy_prof').stop()", timeout=25)
        st = board.pyval("__import__('moy_prof').stats()", timeout=25)
        hist = board.pyval(
            "[(p,c) for p,c in __import__('moy_prof').hist(%d, 120)]" % frame,
            timeout=120)
        board.pyval("__import__('moy_prof').free()", timeout=25)
        if hist:
            for pc, count in hist:
                tally[pc] = tally.get(pc, 0) + count
            if st:
                taken += min(st[1], st[2])
        log("  window %d/%d: %d samples, %d distinct"
            % (i + 1, windows, st[1] if st else 0, len(tally)))
    return tally, taken


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_board_args(ap)
    ap.add_argument("--cart", help="run this cart first (default: profile whatever is up)")
    ap.add_argument("--hz", type=int, default=1000, help="sample rate (default 1000)")
    ap.add_argument("--samples", type=int, default=1200,
                    help="ring size; internal SRAM, 24B each. Shrinks to fit if it does not arm (default 1200)")
    ap.add_argument("--secs", type=float, default=8.0, help="total capture (default 8)")
    ap.add_argument("--frame", type=int, default=0,
                    help="0 = the interrupted function, 1 = its caller "
                         "(offset from the board's moy_prof.SELF; default 0)")
    ap.add_argument("--top", type=int, default=25, help="rows to print (default 25)")
    ap.add_argument("--pages", action="store_true",
                    help="also tally the samples by memory: internal RAM, ROM, and each "
                         "64 KB page of cached code with where an S3's MMU maps it "
                         "(flash or PSRAM) and its hottest function")
    a = ap.parse_args()

    bdirs = board_dirs()
    if a.board not in bdirs:
        sys.exit("unknown board %r; have %s" % (a.board, ", ".join(sorted(bdirs))))
    bdir = bdirs[a.board]
    elf = board_elf(bdir)
    a2l = addr2line_for(elf)

    def log(msg):
        print(msg, flush=True)

    board = P4Board(port=a.port, board_dir=bdir, log=lambda s: None)
    pushed = []
    if a.cart:
        import push_cart
        # a test fixture (Brick Siege Lua), which no image carries, is pushed
        # for the run and removed after it
        pushed = push_cart.push_fixtures(board, bdir, [a.cart])
        board.leave_cart()
        if board.cmd("run %s" % a.cart, wait_for="REMOTE run", timeout=25.0) is None:
            sys.exit("board never acknowledged `run %s`" % a.cart)
        if "no cart match" in board.lines[-1]:
            sys.exit("no cart matching %r" % a.cart)
        log("running %s; letting it settle past its cold opening frames" % a.cart)
        time.sleep(4)

    self_idx = board.pyval("__import__('moy_prof').SELF", timeout=30)
    if self_idx is None:
        sys.exit("board has no moy_prof.SELF -- is moy_prof in the flashed image?")
    frames = board.pyval("__import__('moy_prof').FRAMES", timeout=30) or 1
    idx = self_idx + a.frame
    if idx >= frames:
        sys.exit("--frame %d asks for frame %d of %d: this board records no "
                 "frame that deep." % (a.frame, idx, frames))
    try:
        tally, _taken = capture(board, a.hz, a.samples, idx, a.secs, log)
        # read while the cart is up: its native code's pages go with it
        targets = s3_page_targets(board, tally) if a.pages else {}
    finally:
        # Leave the board where we found it -- on the desk, and with the ring
        # released. Every other driver in this tree makes that promise
        # (p4_autotest: "left rebooted onto the desk afterwards, ready for a
        # human") and it is not cosmetic: a cart left running is state the next
        # on-glass suite does not expect, which is exactly how this tool made
        # the T-Deck's on-glass suite fail two tests that pass on their own.
        board.pyval("__import__('moy_prof').free()", timeout=25)
        if a.cart:
            board.leave_cart(settle=0.5)
        if pushed:
            push_cart.drop_folders(board, pushed)
    if not tally:
        sys.exit("no samples -- is moy_prof in this image?")

    addrs = sorted(tally, key=lambda p: -tally[p])
    names = symbolize(elf, a2l, addrs, rom_elf(bdir))
    agg = {}
    for pc, nm in zip(addrs, names):
        agg[nm] = agg.get(nm, 0) + tally[pc]
    total = sum(agg.values())

    what = "the interrupted function" if a.frame == 0 else "caller frame +%d" % a.frame
    print("\n%s @ %dHz -- %d samples attributed to %s\n"
          % (a.cart or "(whatever was running)", a.hz, total, what))
    print("  share  samples  symbol")
    for nm, c in sorted(agg.items(), key=lambda kv: -kv[1])[:a.top]:
        print("  %5.1f%%  %7d  %s" % (100.0 * c / total, c, nm))
    shown = sum(c for _, c in sorted(agg.items(), key=lambda kv: -kv[1])[:a.top])
    if shown < total:
        print("  %5.1f%%  %7d  (%d further symbols)"
              % (100.0 * (total - shown) / total, total - shown, len(agg) - a.top))
    if a.pages:
        print_pages(tally, dict(zip(addrs, names)), targets, a.top)


# Where a PC lies, by chip. An S3's cached code is the instruction bus's
# 32 MB window, each 64 KB page one MMU entry that points at flash or at PSRAM
# (a cart's native code, a module's text); a P4 has a window for each.
_S3_IBUS = (0x42000000, 0x44000000)
_S3_MMU_TABLE = 0x600C5000
_REGIONS = (
    ((0x40370000, 0x403E0000), "iram"),          # S3 internal SRAM, I-bus
    ((0x40000000, 0x40060000), "rom"),           # S3 mask ROM
    ((0x4FF00000, 0x4FFC0000), "l2mem"),         # P4 internal SRAM
    ((0x4FC00000, 0x4FC20000), "rom"),           # P4 mask ROM
    ((0x40000000, 0x44000000), "flash"),         # P4 flash window
    ((0x48000000, 0x4C000000), "psram"),         # P4 PSRAM window
)


def s3_page_targets(board, tally):
    """Each sampled S3 I-bus page's MMU target, read off the board: 'flash',
    'psram' or 'invalid'. Empty on another chip."""
    pages = sorted({pc >> 16 for pc in tally if _S3_IBUS[0] <= pc < _S3_IBUS[1]})
    if not pages:
        return {}
    ids = [(pg << 16 & 0x1FFFFFF) >> 16 for pg in pages]
    got = board.pyval("[__import__('machine').mem32[%d + 4 * e] for e in %r]"
                      % (_S3_MMU_TABLE, ids), timeout=30) or []
    out = {}
    for pg, v in zip(pages, got):
        out[pg] = "invalid" if v & (1 << 14) else ("psram" if v & (1 << 15) else "flash")
    return out


def print_pages(tally, names, targets, top):
    total = sum(tally.values())
    rows = {}
    for pc, c in tally.items():
        if _S3_IBUS[0] <= pc < _S3_IBUS[1]:
            key = "%s 0x%08x" % (targets.get(pc >> 16, "ibus"), pc & ~0xFFFF)
        else:
            key = next((r for (lo, hi), r in _REGIONS if lo <= pc < hi), "other")
            if key in ("flash", "psram"):
                key = "%s 0x%08x" % (key, pc & ~0xFFFF)
        row = rows.setdefault(key, [0, {}])
        row[0] += c
        nm = names.get(pc, "??")
        row[1][nm] = row[1].get(nm, 0) + c
    by_kind = {}
    for key, (c, _) in rows.items():
        kind = key.split()[0]
        by_kind[kind] = by_kind.get(kind, 0) + c
    print("\n  by memory: " + ", ".join(
        "%s %.1f%%" % (k, 100.0 * c / total)
        for k, c in sorted(by_kind.items(), key=lambda kv: -kv[1])))
    print("\n  share  samples  page                 hottest function")
    for key, (c, fns) in sorted(rows.items(), key=lambda kv: -kv[1][0])[:top]:
        hot = max(fns.items(), key=lambda kv: kv[1])[0]
        print("  %5.1f%%  %7d  %-19s  %s" % (100.0 * c / total, c, key, hot))


if __name__ == "__main__":
    main()
