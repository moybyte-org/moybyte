#!/usr/bin/env python3
"""What takes a frame's time on the loop's core besides the frame.

    MOYBYTE_STEAL_METER=1 firmware/<board>/build.sh          # a bench image, S3s
    python3 tools/frame_steal.py --board tdeck --cart "Brick Siege" --label alone
    python3 tools/frame_steal.py --board tdeck --label "wifi+bt" --out runs.jsonl

Reads the meter native/moy_prof/modmoy_steal.c compiles into a bench image:
over up to 1024 frames of the game in front, the time other tasks ran while
the frame could have (`taken`, by task), the time the frame waited for
something itself (and who ran meanwhile, on both cores), the interrupts, each
place the frame waits at with the waits that ended on the 100 Hz tick, and
which frames ran past their slot: `due` are those that would have met it
without what was taken.

Without --cart it reads the game already in front, so the case beside it (the
radios, a service) is the caller's to set up. A run needs the image this tree
built: the waits' places are named from its ELF.
"""

import argparse
import base64
import json
import os
import struct
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from p4_autotest import P4Board, add_board_args   # noqa: E402
import prof_sample                                 # noqa: E402

# frame_t of modmoy_steal.c
FRAME = struct.Struct("<6I2H4B")
FIELDS = ("us", "stolen", "longest", "waited", "ints", "masked", "switches", "waits",
          "slot", "drew", "by", "on_tick")
CHUNK = 64                      # frames a read


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p / 100.0))] if xs else 0


def read(board, secs):
    M = "__import__('moy_steal')"
    board.pyval(M + ".start()", timeout=20)
    if board.last_error:
        sys.exit("no meter: %s (built with MOYBYTE_STEAL_METER=1?)" % board.last_error)
    time.sleep(secs)
    n, calls, cycles, dropped, site_full = board.pyval(M + ".stop()", timeout=20)
    raw = b""
    for i in range(0, n, CHUNK):
        got = board.pyval("__import__('binascii').b2a_base64(%s.frames(%d, %d))"
                          % (M, i, CHUNK), timeout=30)
        raw += base64.b64decode(got)
    frames = [dict(zip(FIELDS, FRAME.unpack_from(raw, i * FRAME.size)))
              for i in range(len(raw) // FRAME.size)]
    return {"frames": frames, "calls": calls, "cycles": cycles, "dropped": dropped,
            "site_full": site_full, "tasks": board.pyval(M + ".tasks()", timeout=30),
            "sites": board.pyval(M + ".sites()", timeout=30)}


def summary(got, slot_ms=None, mhz=240):
    """The run's numbers, over the frames that drew. `slot_ms` is the frame's
    time where the game draws at a rate of its own under the loop's."""
    fr = [dict(f, slot=slot_ms or f["slot"]) for f in got["frames"] if f["drew"]]
    if not fr:
        sys.exit("no frame drew while the meter ran")
    late = [f for f in fr if f["us"] > f["slot"] * 1000]
    due = [f for f in late if f["us"] - f["stolen"] <= f["slot"] * 1000]
    n = len(fr)
    return {
        "frames": n, "all": len(got["frames"]), "slot_ms": pct([f["slot"] for f in fr], 50),
        "us": [pct([f["us"] for f in fr], p) for p in (50, 95, 100)],
        "taken_us": [sum(f["stolen"] for f in fr) // n]
        + [pct([f["stolen"] for f in fr], p) for p in (95, 100)],
        "longest_us": max(f["longest"] for f in fr),
        "switches": round(sum(f["switches"] for f in fr) / float(n), 2),
        "waited_us": [sum(f["waited"] for f in fr) // n]
        + [pct([f["waited"] for f in fr], p) for p in (95, 100)],
        "ints_us": [sum(f["ints"] for f in fr) // n]
        + [pct([f["ints"] for f in fr], p) for p in (95, 100)],
        "masked_us": sum(f["masked"] for f in fr) // n,
        "late": len(late), "due": len(due),
        "meter_us": round(got["cycles"] / float(mhz) / max(1, len(got["frames"])), 1),
    }


def show(s, got, names):
    print("%d drawn frames of %d, slot %d ms; work median %.1f, 95%% %.1f, longest %.1f ms"
          % ((s["frames"], s["all"], s["slot_ms"]) + tuple(u / 1000.0 for u in s["us"])))
    print("late %d, of them due to what was taken %d" % (s["late"], s["due"]))
    print("a frame, us (mean / 95%% / most): taken %d / %d / %d in %.2f stretches, longest %d; "
          "interrupts %d / %d / %d; waited %d / %d / %d"
          % (tuple(s["taken_us"]) + (s["switches"], s["longest_us"]) + tuple(s["ints_us"])
             + tuple(s["waited_us"])))
    print("critical sections, level 3 and window spills %d us a frame; the meter itself %.1f"
          % (s["masked_us"], s["meter_us"]))
    n = float(max(1, len(got["frames"])))
    print("\n core task             prio  taken us/frame  longest us  while the frame waited us/frame")
    for core, _row, name, prio, stolen, waited, _runs, longest in sorted(
            got["tasks"], key=lambda t: (-t[4], -t[5])):
        if stolen / n >= 0.5 or waited / n >= 0.5:
            print("  %d   %-16s %3d  %14.1f  %10d  %10.1f"
                  % (core, name, prio, stolen / n, longest, waited / n))
    print("\n waits a frame  mean us  longest  on the tick  at")
    for pcs, k, us, longest, tick, _tick_us in sorted(got["sites"], key=lambda x: -x[2]):
        print("  %11.2f  %7d  %7d  %6d of %-6d %s"
              % (k / n, us // k, longest, tick, k, " < ".join(names.get(p, "?") for p in pcs if p)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_board_args(ap)
    ap.add_argument("--cart", help="start this game first, and leave it after")
    ap.add_argument("--secs", type=float, default=15.0, help="how long the meter runs (15)")
    ap.add_argument("--settle", type=float, default=6.0, help="seconds before it starts (6)")
    ap.add_argument("--slot", type=int, metavar="MS",
                    help="a frame's time, for a game that draws under the loop's rate (33)")
    ap.add_argument("--label", default="", help="the case, for the record")
    ap.add_argument("--out", help="append the run as a JSON line here")
    a = ap.parse_args()
    bdir = prof_sample.board_dirs()[a.board]
    elf = prof_sample.board_elf(bdir)
    board = P4Board(port=a.port, board_dir=bdir, log=lambda s: None)
    if a.cart:
        board.leave_cart()
        if board.cmd("run %s" % a.cart, wait_for="REMOTE run", timeout=25.0) is None \
                or "no cart match" in board.lines[-1]:
            sys.exit("no cart matching %r" % a.cart)
    time.sleep(a.settle)
    try:
        got = read(board, a.secs)
    finally:
        if a.cart:
            board.leave_cart(settle=0.5)
    pcs = sorted({p for s in got["sites"] for p in s[0] if p})
    names = dict(zip(pcs, prof_sample.symbolize(elf, prof_sample.addr2line_for(elf), pcs,
                                                prof_sample.rom_elf(bdir))))
    s = summary(got, a.slot)
    print("%s, %s%s" % (a.board, a.cart or "the game in front", ", " + a.label if a.label else ""))
    show(s, got, names)
    if a.out:
        with open(a.out, "a") as f:
            f.write(json.dumps({"board": a.board, "cart": a.cart, "label": a.label, "summary": s,
                                "tasks": got["tasks"], "sites": [
                                    [[names.get(p, "?") for p in x[0] if p]] + list(x[1:])
                                    for x in got["sites"]], "frames": got["frames"]}) + "\n")


if __name__ == "__main__":
    main()
