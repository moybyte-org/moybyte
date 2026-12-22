#!/usr/bin/env python3
"""The stack check's reserve: what a Python-running task keeps under its
deepest Python frame for the C that frame calls.

    python3 tools/patch_stack_margin.py <micropython checkout>

MicroPython raises "maximum recursion depth exceeded" where a task's stack
use passes its limit, checked at each Python call, and the limit is the
task's stack less MICROPY_STACK_CHECK_MARGIN. The esp32 port's margin is
1024 bytes, counted from a stack pointer taken inside the task's entry and
passed by the frame that runs between two checks, so a recursion at its
limit left the VM task about 100 bytes: the C the deepest frame then called
(the exception printed, a collect, a draw verb, a file read through the
store) ran past the stack's end, and the board reset with "A stack overflow
in task mp_task".

RESERVE is that margin for every task that runs Python: the VM task (whose
limit native/moy_kernel/moy_kernel.c counts from its real stack), a `_thread`
(py/runtime.h's mp_thread_init_state; its default stack is the port's
minimum plus the margin, so it keeps its depth) and a Bluetooth handler (no
board builds them). It is sized from the deepest C a Python frame calls,
read with moy_kernel.stack_watch on the boards: a card read through the
store, about 2.4 KB on an S3 and a long name's buffer more where FatFS keeps
it on the stack (tools/patch_fatfs_lfn.py); a draw verb and the printed
exception are under 1 KB each. tests/glass/test_memory.py holds what a
recursion at its limit leaves.

Applied by `moybyte_patch_stack_margin` in tools/esp32_build_lib.sh, to
`ports/esp32/mpconfigport.h`. All-or-nothing: the hunk must match exactly
once or nothing is written and the exit is non-zero, naming it. A tree
already carrying this version is left as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: the stack check's reserve"
RESERVE = 4096

HUNKS = [
    ("ports/esp32/mpconfigport.h", "margin",
     "#define MICROPY_STACK_CHECK_MARGIN          (1024)\n",
     "// %s (tools/patch_stack_margin.py).\n"
     "#define MICROPY_STACK_CHECK_MARGIN          (%d)\n" % (MARKER, RESERVE)),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the reset a
    tree carrying another version needs."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state(texts, MARKER, k, mpy_dir, "stack reserve patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! stack reserve patch did not apply -- %s hunk %r matches %d times "
                     "(the stock line changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its ports/esp32)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched ports/esp32/mpconfigport.h: the stack check keeps %d bytes" % RESERVE)


if __name__ == "__main__":
    main()
