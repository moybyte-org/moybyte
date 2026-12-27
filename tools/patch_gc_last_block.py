#!/usr/bin/env python3
"""A block grown in place ends inside its heap area.

    python3 tools/patch_gc_last_block.py <micropython checkout>

An area's `gc_last_used_block` is the number of its last used block, and a
collect walks the tables up to it, that block included. MicroPython's
`gc_realloc` names the block AFTER the one it grew in place, so a block grown
to the end of its area leaves a number past the area's last. Where the area's
blocks fill the finaliser table's last byte, the collect then reads the byte
behind that table, which nobody clears, takes the memory behind the area for
an object to finalise and calls its `__del__`: a load access fault in
`mp_load_method_maybe`, minutes later, or a call into whatever lies there.
`gc_alloc` names the last block itself.

Applied by `moybyte_patch_gc_last_block` in tools/esp32_build_lib.sh, by the
unix builds (Makefile) and the browser's (firmware/web_runner/build.sh), to
`py/gc.c`. Independent of the other gc patches: no hunk touches their lines.
All-or-nothing: the line must match exactly once or nothing is written and the
exit is non-zero. A tree carrying this version is left as it is; one carrying
another version is refused, naming the reset (tools/patch_key.py).
tests/test_gc_last_block.py.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: last used block"

HUNKS = [
    ("py/gc.c", "grown in place",
     "            ATB_FREE_TO_TAIL(area, bl);\n"
     "        }\n"
     "\n"
     "        area->gc_last_used_block = MAX(area->gc_last_used_block, end_block);\n",
     "            ATB_FREE_TO_TAIL(area, bl);\n"
     "        }\n"
     "\n"
     "        // %s (tools/patch_gc_last_block.py): end_block is the one after it\n"
     "        area->gc_last_used_block = MAX(area->gc_last_used_block, end_block - 1);\n" % MARKER),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the reset a
    tree carrying another version needs."""
    path = os.path.join(mpy_dir, "py", "gc.c")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state({"py/gc.c": text}, MARKER, k, mpy_dir, "gc last-block patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = text.count(old)
        if n != 1:
            sys.exit("!! gc last-block patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its py/gc.c)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/gc.c: a block grown in place names its last block, not the one after")


if __name__ == "__main__":
    main()
