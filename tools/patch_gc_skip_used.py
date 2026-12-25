#!/usr/bin/env python3
"""`gc_alloc` steps over the stretch of used blocks it already walked.

    python3 tools/patch_gc_skip_used.py <micropython checkout>

`gc_alloc` looks for free blocks one table byte (four blocks) at a time from a
hint, and `gc_free` pulls the hints back to what it freed. A running cart
frees a call's frame low in the heap every frame and takes the place again,
so the frame's next allocation of each other length walks from there, over
every block handed out since the last collection. That stretch has no hole in
it and grows with every frame until a collection.

The patch keeps, for each area, the longest stretch of table bytes a walk
found nothing free in, and the next walk goes from its start to its end. A
walk tests a word (sixteen blocks) at a time, and one that meets the stretch
makes it longer. A free inside it keeps the longer side, and a
sweep forgets it. The first fit found is the stock walk's: only bytes with
nothing free in them are stepped over.

Applied by `moybyte_patch_gc_skip_used` in tools/esp32_build_lib.sh, to
`py/gc.c` and `py/mpstate.h`. All-or-nothing: every hunk must match exactly
once or nothing is written and the exit is non-zero. Independent of the other
gc patches: no hunk touches their lines.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import patch_key   # noqa: E402

MARKER = "Moybyte: used blocks stepped over"

HUNKS = [
    ("py/mpstate.h", "fields",
     "    byte *gc_pool_end;\n",
     "    byte *gc_pool_end;\n"
     "\n"
     "    // %s (tools/patch_gc_skip_used.py): no block is free in\n"
     "    // the table bytes [lo, hi).\n"
     "    size_t moybyte_gc_used_lo;\n"
     "    size_t moybyte_gc_used_hi;\n" % MARKER),
    ("py/gc.c", "setup",
     "    area->gc_alloc_table_start = (byte *)start;\n",
     "    area->gc_alloc_table_start = (byte *)start;\n"
     "    area->moybyte_gc_used_lo = area->moybyte_gc_used_hi = 0; // %s\n" % MARKER),
    ("py/gc.c", "sweep",
     "        area->gc_last_used_block = last_used_block;\n",
     "        area->gc_last_used_block = last_used_block;\n"
     "        area->moybyte_gc_used_lo = area->moybyte_gc_used_hi = 0; // %s\n" % MARKER),
    ("py/gc.c", "helpers",
     "void *gc_alloc(size_t n_bytes, unsigned int alloc_flags) {\n",
     "// %s: the first table byte from i on that may have a free\n"
     "// block.\n"
     "static inline size_t moybyte_gc_skip_used(mp_state_mem_area_t *area, size_t i) {\n"
     "    const byte *atb = area->gc_alloc_table_start;\n"
     "    size_t lo = area->moybyte_gc_used_lo;\n"
     "    size_t hi = area->moybyte_gc_used_hi;\n"
     "    size_t from = i;\n"
     "    for (;;) {\n"
     "        if (i >= lo && i < hi) {\n"
     "            i = hi;\n"
     "        }\n"
     "        if (((uintptr_t)(atb + i) & 3) != 0 || i + 4 > area->gc_alloc_table_byte_len) {\n"
     "            break;\n"
     "        }\n"
     "        uint32_t w = *(const uint32_t *)(const void *)(atb + i);\n"
     "        if (((w | w >> 1) & 0x55555555u) != 0x55555555u) {\n"
     "            break;\n"
     "        }\n"
     "        i += 4;\n"
     "    }\n"
     "    if (i == from) {\n"
     "        return i;\n"
     "    }\n"
     "    if (from <= hi && i >= lo) {\n"
     "        area->moybyte_gc_used_lo = MIN(lo, from);\n"
     "        area->moybyte_gc_used_hi = i;\n"
     "    } else if (i - from > hi - lo) {\n"
     "        area->moybyte_gc_used_lo = from;\n"
     "        area->moybyte_gc_used_hi = i;\n"
     "    }\n"
     "    return i;\n"
     "}\n"
     "\n"
     "// Blocks [start, end) were just freed. A stretch cut at its top ends on a\n"
     "// word's edge, where the next walk goes on from it.\n"
     "static void moybyte_gc_used_cut(mp_state_mem_area_t *area, size_t start, size_t end) {\n"
     "    size_t lo = area->moybyte_gc_used_lo;\n"
     "    size_t hi = area->moybyte_gc_used_hi;\n"
     "    size_t a = start / BLOCKS_PER_ATB;\n"
     "    size_t b = (end + BLOCKS_PER_ATB - 1) / BLOCKS_PER_ATB;\n"
     "    if (a >= hi || b <= lo) {\n"
     "        return;\n"
     "    }\n"
     "    a -= MIN(a, (uintptr_t)(area->gc_alloc_table_start + a) & 3);\n"
     "    a = MAX(a, lo);\n"
     "    b = MIN(b, hi);\n"
     "    if (a - lo >= hi - b) {\n"
     "        area->moybyte_gc_used_hi = a;\n"
     "    } else {\n"
     "        area->moybyte_gc_used_lo = b;\n"
     "    }\n"
     "}\n"
     "\n"
     "void *gc_alloc(size_t n_bytes, unsigned int alloc_flags) {\n" % MARKER),
    ("py/gc.c", "scan",
     "                MICROPY_GC_HOOK_LOOP(i);\n"
     "                byte a = area->gc_alloc_table_start[i];\n",
     "                MICROPY_GC_HOOK_LOOP(i);\n"
     "                size_t next = moybyte_gc_skip_used(area, i); // %s\n"
     "                if (next != i) {\n"
     "                    n_free = 0;\n"
     "                    i = next;\n"
     "                    if (i >= area->gc_alloc_table_byte_len) {\n"
     "                        break;\n"
     "                    }\n"
     "                }\n"
     "                byte a = area->gc_alloc_table_start[i];\n" % MARKER),
    ("py/gc.c", "free",
     "    GC_EXIT();\n"
     "\n"
     "    #if EXTENSIVE_HEAP_PROFILING\n"
     "    gc_dump_alloc_table(&mp_plat_print);\n"
     "    #endif\n"
     "}\n"
     "\n"
     "size_t gc_nbytes(const void *ptr) {\n",
     "    moybyte_gc_used_cut(area, BLOCK_FROM_PTR(area, ptr), block); // %s\n"
     "    GC_EXIT();\n"
     "\n"
     "    #if EXTENSIVE_HEAP_PROFILING\n"
     "    gc_dump_alloc_table(&mp_plat_print);\n"
     "    #endif\n"
     "}\n"
     "\n"
     "size_t gc_nbytes(const void *ptr) {\n" % MARKER),
    ("py/gc.c", "realloc shrink",
     "        // set the last_free pointer to end of this block if it's earlier in the heap\n",
     "        moybyte_gc_used_cut(area, block + new_blocks, block + n_blocks); // %s\n"
     "        // set the last_free pointer to end of this block if it's earlier in the heap\n" % MARKER),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "gc skip-used patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc skip-used patch did not apply -- %s hunk %r matches %d times "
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
        print("== patched py/gc.c: gc_alloc steps over the used blocks it already walked")


if __name__ == "__main__":
    main()
