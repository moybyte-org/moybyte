#!/usr/bin/env python3
"""The collector's mark rejects a word outside the split heap's bounds first.

    python3 tools/patch_gc_ptr_bounds.py <micropython checkout>

A split heap (`MICROPY_GC_SPLIT_HEAP`) finds the area of every word the mark
scans with `gc_get_ptr_area`: a block-aligned word walks the area list until
an area holds it, and a word that points into none walks all of them. Zero
(a NULL field, a cleared buffer) is block-aligned, and so is much of what a
bytearray holds, so on a heap grown to a dozen areas the walk, not the live
bytes, set much of a collection's pause (#363).

The patch takes the lowest pool start and the highest pool end of all the
areas when a collection starts, and the mark (`gc_collect_root`,
`gc_mark_subtree`) rejects a word outside them with one compare before it
walks the list. Nothing else reads the bounds: the areas cannot change while
the mark runs (an allocation inside a collection fails before it could grow
the heap), and every other caller of `gc_get_ptr_area` keeps the stock walk.

Applied by `moybyte_patch_gc_ptr_bounds` in tools/esp32_build_lib.sh, to
`py/gc.c`. All-or-nothing: every hunk must match exactly once or nothing is
written and the exit is non-zero. A tree already carrying the marker is left
as it is. Independent of the other gc patches: no hunk touches their lines.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: mark bounds"

HUNKS = [
    ("py/gc.c", "bounds",
     "            return area;\n"
     "        }\n"
     "    }\n"
     "    return NULL;\n"
     "}\n"
     "#endif\n",
     "            return area;\n"
     "        }\n"
     "    }\n"
     "    return NULL;\n"
     "}\n"
     "\n"
     "// %s (tools/patch_gc_ptr_bounds.py): the lowest pool start of\n"
     "// all areas and the span to the highest pool end, taken when a collection\n"
     "// starts. The mark rejects a word outside them before it walks the areas.\n"
     "static uintptr_t moybyte_gc_mark_lo;\n"
     "static uintptr_t moybyte_gc_mark_span;\n"
     "\n"
     "static inline mp_state_mem_area_t *gc_get_mark_area(const void *ptr) {\n"
     "    if ((uintptr_t)ptr - moybyte_gc_mark_lo >= moybyte_gc_mark_span) {\n"
     "        return NULL;\n"
     "    }\n"
     "    return gc_get_ptr_area(ptr);\n"
     "}\n"
     "\n"
     "static void gc_mark_bounds(void) {\n"
     "    uintptr_t lo = UINTPTR_MAX;\n"
     "    uintptr_t hi = 0;\n"
     "    for (mp_state_mem_area_t *area = &MP_STATE_MEM(area); area != NULL; area = NEXT_AREA(area)) {\n"
     "        if ((uintptr_t)area->gc_pool_start < lo) {\n"
     "            lo = (uintptr_t)area->gc_pool_start;\n"
     "        }\n"
     "        if ((uintptr_t)area->gc_pool_end > hi) {\n"
     "            hi = (uintptr_t)area->gc_pool_end;\n"
     "        }\n"
     "    }\n"
     "    moybyte_gc_mark_lo = lo;\n"
     "    moybyte_gc_mark_span = hi - lo;\n"
     "}\n"
     "#endif\n" % MARKER),
    ("py/gc.c", "start",
     "    MP_STATE_THREAD(gc_lock_depth) |= GC_COLLECT_FLAG;\n"
     "    MP_STATE_MEM(gc_stack_overflow) = 0;\n",
     "    MP_STATE_THREAD(gc_lock_depth) |= GC_COLLECT_FLAG;\n"
     "    MP_STATE_MEM(gc_stack_overflow) = 0;\n"
     "    #if MICROPY_GC_SPLIT_HEAP\n"
     "    gc_mark_bounds(); // %s\n"
     "    #endif\n" % MARKER),
    ("py/gc.c", "root",
     "        mp_state_mem_area_t *area = gc_get_ptr_area(ptr);\n"
     "        if (!area) {\n",
     "        mp_state_mem_area_t *area = gc_get_mark_area(ptr); // %s\n"
     "        if (!area) {\n" % MARKER),
    ("py/gc.c", "subtree",
     "            mp_state_mem_area_t *ptr_area = gc_get_ptr_area(ptr);\n",
     "            mp_state_mem_area_t *ptr_area = gc_get_mark_area(ptr); // %s\n" % MARKER),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    if all(MARKER in texts[rel] for rel in paths):
        return "already"
    for rel, name, old, new in HUNKS:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc mark-bounds patch did not apply -- %s hunk %r matches %d times "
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
        print("== patched py/gc.c: the mark rejects a word outside the heap's bounds first")


if __name__ == "__main__":
    main()
