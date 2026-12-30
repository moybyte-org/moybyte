#!/usr/bin/env python3
"""The frame's hot code list (native/moy_kernel/moy_hot.ld), and its guard.

    tools/hot_code.py write --board tdeck [CART...]   profile the carts in play,
                                                      write the list
    tools/hot_code.py check BUILD_DIR                 what every S3 board build
                                                      runs (exit 1 on a failure)

THE LIST is the functions the PC sampler (`tools/prof_sample.py`, its
capture) finds in flash text while each cart plays: the perf ledger's roster
by default, each run from the launcher into play as `tools/p4_perf.py` runs
it. moy_hot.ld is a linker section ordering (`--section-ordering-file`): the
literals, then the code, of every listed function first in .flash.text,
ending at `_moy_hot_text_end`, which moy_hot.c serves from PSRAM where a board
asks for it. A function sampled in IRAM or ROM is not listed: it misses no
flash.

THE READ-ONLY DATA is named, not sampled (no sampler sees a data address):
RODATA's section patterns, first in .flash.rodata, ending at
`_moy_hot_rodata_end`.

THE CHECK reads the linked ELF's symbols. It fails a build where a listed
function the image has in flash text lies outside the packed region (the
ordering did not take), an image without either region, and one that serves
the region from PSRAM whose region holds fewer than MIN_SHARE of the list
(the code moved on and the list was not written again).
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST = os.path.join(ROOT, "native", "moy_kernel", "moy_hot.ld")
HEADER_C = os.path.join(ROOT, "native", "moy_kernel", "moy_hot.h")
MIN_SHARE = 0.75
FLASH_TEXT = (0x42000000, 0x44000000)

HEADER = ("The frame's hot code, first in the S3's flash text (moy_hot.c). "
          "Written by tools/hot_code.py from the sampled profile of %s; "
          "`tools/hot_code.py check` holds each build to it.")


def names_in(text):
    """The function names a moy_hot.ld text lists, from its `.text.` entries."""
    out = []
    for tok in text.replace("(", " ").replace(")", " ").split():
        if tok.startswith(".text."):
            out.append(tok[len(".text."):])
    return out


# The read-only data a frame reads in flash, by section pattern: the type
# objects and their method tables, the qstr pools with their hashes and
# lengths (a map lookup that misses hashes its key from them), the VM's
# dispatch table, the console's theme and metrics and the fonts it draws
# text with. No sampler sees a data address, so these are named, not measured.
RODATA = ("mp_type_*", "*_locals_dict_table", "*_locals_dict", "*_globals_table",
          "*_globals", "mp_qstr_*", "entry_table*", "moy_theme_*", "moy_ui_*",
          "moy_font_*", "font_*", "PF_*")


def render(names, what):
    """moy_hot.ld for `names`: one statement of literals, one of code, then
    the region's end."""
    names = sorted(set(names))

    def stmt(prefix):
        lines, line = [], "  *("
        for n in names:
            tok = "%s.%s " % (prefix, n)
            if len(line) + len(tok) > 78:
                lines.append(line.rstrip())
                line = "    "
            line += tok
        lines.append(line.rstrip() + ")")
        return "\n".join(lines)

    head = "/* " + "\n * ".join(textwrap.wrap(HEADER % what, 72)) + " */\n"
    rodata = "  *(" + "\n    ".join(".rodata.%s" % p for p in RODATA) + ")"
    return (head + ".flash.text : {\n%s\n%s\n  _moy_hot_text_end = ABSOLUTE(.);\n}\n"
            ".flash.rodata : {\n%s\n  _moy_hot_rodata_end = ABSOLUTE(.);\n}\n"
            % (stmt(".literal"), stmt(".text"), rodata))


def symbols(elf, nm):
    """{name: [address]} of the ELF's defined text symbols, and {mark:
    address} of the packed regions' bounds the image defines."""
    out = subprocess.run([nm, "--defined-only", elf], check=True,
                         capture_output=True, text=True).stdout
    funcs, marks = {}, {}
    for line in out.splitlines():
        f = line.split()
        if len(f) != 3:
            continue
        addr, kind, name = int(f[0], 16), f[1], f[2]
        if name in ("_text_start", "_moy_hot_text_end", "_flash_rodata_start",
                    "_moy_hot_rodata_end"):
            marks[name] = addr
        elif kind in "Tt":
            funcs.setdefault(name, []).append(addr)
    return funcs, marks


def verdict(listed, funcs, lo, hi, served=True):
    """(errors, in region, in flash) of a build against the list. `served`:
    the image serves the region from PSRAM (it links moy_hot_boot), where a
    list the code moved away from costs the frame; an image that only packs
    (a board without MOY_HOT_PSRAM, a headless Zero without the console's
    code) is held to the placement alone."""
    if lo is None or hi is None:
        return ["the image has no packed region (_moy_hot_text_end)"], 0, 0
    inside = outside = 0
    strays = []
    for n in listed:
        flash = [a for a in funcs.get(n, ()) if FLASH_TEXT[0] <= a < FLASH_TEXT[1]]
        if not flash:
            continue
        if any(lo <= a < hi for a in flash):
            inside += 1
        else:
            outside += 1
            strays.append(n)
    errors = []
    if strays:
        errors.append("%d listed functions lie outside the packed region (%s): "
                      "the section ordering did not take"
                      % (len(strays), ", ".join(strays[:5])))
    if served and listed and inside < MIN_SHARE * len(listed):
        errors.append("the packed region holds %d of the %d listed functions: "
                      "write the list again (tools/hot_code.py write)"
                      % (inside, len(listed)))
    return errors, inside, inside + outside


def pages(lo, hi):
    """(pages, copied, last) of a packed region: those it touches, those moy_hot_boot copies (moy_hot_pages) and the
    bytes in the last, by the numbers of moy_hot.h."""
    with open(HEADER_C) as f:
        page, least = (int(re.search(r"#define %s 0x([0-9A-Fa-f]+)u" % n, text)[1], 16)
                       for text in [f.read()] for n in ("MOY_HOT_PAGE", "MOY_HOT_LEAST"))
    n = (hi + page - 1) // page - lo // page
    last = (hi - 1) % page + 1
    return n, n - 1 if n > 1 and last < least else n, last


def served(funcs, marks):
    """{region: `pages`} of an image that serves its packed regions from PSRAM, else {}."""
    if "moy_hot_boot" not in funcs:
        return {}
    return {"text": pages(marks["_text_start"], marks["_moy_hot_text_end"]),
            "read-only data": pages(marks["_flash_rodata_start"], marks["_moy_hot_rodata_end"])}


def record(build_dir):
    """`served` of a build, for its record in the image ledger; {} for one that serves nothing."""
    if not os.path.exists(os.path.join(build_dir, "sdkconfig")) or target_of(build_dir) != "esp32s3":
        return {}
    funcs, marks = symbols(os.path.join(build_dir, "micropython.elf"), tool_for(build_dir, "nm"))
    return served(funcs, marks) if len(marks) == 4 else {}


def tool_for(build_dir, name):
    found = shutil.which("xtensa-esp32s3-elf-" + name)
    if found:
        return found
    tools = os.environ.get("IDF_TOOLS_PATH") or os.path.expanduser("~/.espressif")
    cands = sorted(glob.glob(os.path.join(tools, "tools", "xtensa-esp-elf", "*", "xtensa-esp-elf",
                                          "bin", "xtensa-esp32s3-elf-" + name)))
    if not cands:
        raise SystemExit("hot_code: no xtensa-esp32s3-elf-%s on PATH or under %s"
                         % (name, tools))
    return cands[-1]


def target_of(build_dir):
    with open(os.path.join(build_dir, "sdkconfig")) as f:
        for line in f:
            if line.startswith("CONFIG_IDF_TARGET="):
                return line.split("=", 1)[1].strip().strip('"')
    return None


def check(build_dir):
    if target_of(build_dir) != "esp32s3":
        return 0
    with open(LIST) as f:
        listed = names_in(f.read())
    funcs, marks = symbols(os.path.join(build_dir, "micropython.elf"),
                           tool_for(build_dir, "nm"))
    lo, hi = marks.get("_text_start"), marks.get("_moy_hot_text_end")
    errors, inside, flash = verdict(listed, funcs, lo, hi, "moy_hot_boot" in funcs)
    rlo, rhi = marks.get("_flash_rodata_start"), marks.get("_moy_hot_rodata_end")
    if rlo is None or rhi is None:
        errors.append("the image has no packed read-only data (_moy_hot_rodata_end)")
    for e in errors:
        print("!! hot_code: %s" % e, file=sys.stderr)
    if not errors:
        print("hot_code: %d of %d listed functions packed in %d bytes at the head of "
              "flash text, %d bytes of read-only data at the head of its own"
              % (inside, len(listed), hi - lo, rhi - rlo))
        for what, (n, copied, last) in served(funcs, marks).items():
            print("hot_code: %d of %d pages of %s from PSRAM; the last holds %d bytes%s"
                  % (copied, n, what, last, "" if copied == n else " and stays in flash"))
    return 1 if errors else 0


def write(board_name, carts, secs):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from p4_autotest import P4Board, board_dirs
    import p4_perf
    import prof_sample
    import push_cart

    bdir = board_dirs()[board_name]
    elf = prof_sample.board_elf(bdir)
    funcs, _, _ = symbols(elf, tool_for(None, "nm"))
    at = {a: n for n, addrs in funcs.items() for a in addrs}
    carts = carts or p4_perf.DEFAULT_ROSTER
    board = P4Board("auto", board_dir=bdir, log=lambda s: None)
    pushed = push_cart.push_fixtures(board, bdir, carts)
    tally = {}
    try:
        idx = board.pyval("__import__('moy_prof').SELF", timeout=30)
        for title in carts:
            board.leave_cart()
            line = board.cmd("run %s" % title, wait_for="REMOTE run", timeout=25.0)
            running = (line or "").split("REMOTE run ", 1)[-1].strip() or title
            for button in p4_perf.TITLE_START.get(running, ()):
                p4_perf.press(board, button)
            board.drain(4)
            got, _ = prof_sample.capture(board, 1000, 1200, idx, secs, print)
            for pc, n in got.items():
                tally[pc] = tally.get(pc, 0) + n
            board.leave_cart()
    finally:
        board.pyval("__import__('moy_prof').free()", timeout=25)
        board.leave_cart()
        if pushed:
            push_cart.drop_folders(board, pushed)
    a2l = prof_sample.addr2line_for(elf)
    pcs = sorted(pc for pc in tally if FLASH_TEXT[0] <= pc < FLASH_TEXT[1])
    names = [n for n in prof_sample.symbolize(elf, a2l, pcs) if n in funcs]
    with open(LIST, "w") as f:
        f.write(render(names, "%s on the %s" % (", ".join(carts), board_name)))
    print("hot_code: %d functions -> %s" % (len(set(names)), os.path.relpath(LIST, ROOT)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    w = sub.add_parser("write")
    w.add_argument("--board", required=True)
    w.add_argument("--secs", type=float, default=20.0)
    w.add_argument("carts", nargs="*")
    c = sub.add_parser("check")
    c.add_argument("build_dir")
    a = ap.parse_args(argv)
    if a.verb == "check":
        return check(a.build_dir)
    return write(a.board, a.carts, a.secs)


if __name__ == "__main__":
    sys.exit(main())
