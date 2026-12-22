#!/usr/bin/env python3
"""Which of a split heap's empty areas a sweep gives back.

    python3 tools/patch_gc_empty_area.py <micropython checkout>

AN AREA IS EMPTY WHEN ITS FIRST BLOCK IS FREE TOO. MicroPython's sweep frees a
grown area whose last used block is number 0, and an area whose one live
object lies in block 0 reads the same: the object's memory went back to the
system under it, and the next thing placed there overwrote it. A heap grown
for a one-block object, whose later neighbours died, did it at any collect.

A COLLECT MADE FOR A REQUEST KEEPS THE EMPTY AREA THAT REQUEST FITS (with
MOYBYTE_GC_GROW_GAP defined, a board's mpconfigboard.h). `gc_alloc` collects
when it finds no room and grows the heap when that did not make any: the sweep
gave the emptied area back and the same request grew it again, a file read of
16 KB over and over (#389). One area is kept, of the request's own kind
(tools/patch_gc_solo.py) and at most MOYBYTE_GC_GROW_GAP larger than the
request, so a whole growth step still goes back; any other collect,
`gc.collect()` among them, keeps none.

Applied by `moybyte_patch_gc_empty_area` in tools/esp32_build_lib.sh, and by
the unix builds (Makefile), to `py/gc.c`. Independent of the other gc patches:
no hunk touches their lines. All-or-nothing: every hunk must match exactly
once or nothing is written and the exit is non-zero. A tree carrying this
version is left as it is; one carrying another version is refused, naming the
reset (tools/patch_key.py).
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: empty areas"

HUNKS = [
    ("py/gc.c", "rule",
     "static void gc_sweep_free_blocks(void);\n",
     "static void gc_sweep_free_blocks(void);\n"
     "\n"
     "#if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_GROW_GAP)\n"
     "// %s (tools/patch_gc_empty_area.py): the request the collect\n"
     "// running now was made for, 0 for any other, and whether its sweep keeps\n"
     "// `area`, empty, for it.\n"
     "static size_t moybyte_gc_wanted;\n"
     "static bool moybyte_gc_keep(mp_state_mem_area_t *area) {\n"
     "    size_t pool = area->gc_pool_end - area->gc_pool_start;\n"
     "    if (moybyte_gc_wanted == 0 || pool < moybyte_gc_wanted\n"
     "        || pool - moybyte_gc_wanted > (size_t)(MOYBYTE_GC_GROW_GAP)) {\n"
     "        return false;\n"
     "    }\n"
     "    #ifdef MOYBYTE_GC_SOLO_MIN\n"
     "    if (area->moybyte_gc_solo != (moybyte_gc_wanted >= (size_t)(MOYBYTE_GC_SOLO_MIN))) {\n"
     "        return false;\n"
     "    }\n"
     "    #endif\n"
     "    moybyte_gc_wanted = 0;\n"
     "    return true;\n"
     "}\n"
     "#define MOYBYTE_GC_WANTED(n) (moybyte_gc_wanted = (n))\n"
     "#else\n"
     "#define moybyte_gc_keep(area) (false)\n"
     "#define MOYBYTE_GC_WANTED(n) ((void)0)\n"
     "#endif\n" % MARKER),
    ("py/gc.c", "sweep",
     "        if (last_used_block == 0 && prev_area != NULL) {\n",
     "        // %s: block 0 of an area whose last used block it is may be live\n"
     "        bool empty = last_used_block == 0 && ATB_GET_KIND(area, 0) == AT_FREE;\n"
     "        if (empty && prev_area != NULL && moybyte_gc_keep(area)) {\n"
     "            // Kept: the request this collect is for is placed in it.\n"
     "        } else if (empty && prev_area != NULL) {\n" % MARKER),
    ("py/gc.c", "collect",
     "        DEBUG_printf(\"gc_alloc(\" UINT_FMT \"): no free mem, triggering GC\\n\", n_bytes);\n"
     "        gc_collect();\n",
     "        DEBUG_printf(\"gc_alloc(\" UINT_FMT \"): no free mem, triggering GC\\n\", n_bytes);\n"
     "        MOYBYTE_GC_WANTED(n_bytes); // %s\n"
     "        gc_collect();\n"
     "        MOYBYTE_GC_WANTED(0);\n" % MARKER),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "gc empty-area patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc empty-area patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its py/gc.c)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/gc.c: a sweep frees an area only when no block of it is live")


if __name__ == "__main__":
    main()
