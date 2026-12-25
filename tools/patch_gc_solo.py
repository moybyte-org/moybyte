#!/usr/bin/env python3
"""A big request grows an area of its own, which goes back when it dies.

    python3 tools/patch_gc_solo.py <micropython checkout>

MicroPython's split heap frees a grown area only when a sweep finds it wholly
empty. A big request a collect cannot place grows an area as large as the
growth step (tools/patch_gc_grow_step.py), and the smaller requests the
session makes next are placed in its free tail before any collect runs: one
of them that lives on keeps the whole area, so a transient buffer late in a
session held its growth, and the C side's PSRAM, for good (#389).

With MOYBYTE_GC_SOLO_MIN defined (a board's mpconfigboard.h), a growth for a
request of that many bytes or more is a SOLO area: exactly the request's size
with its tables (`needed`), never the step, and `gc_alloc` places no smaller
request in it. So the area holds the big objects alone, and the sweep that
finds the last of them dead frees it whole, as stock frees any empty area. A
smaller request that finds no room collects and grows as it does without the
big one: the collect it makes is the one the session would have made had the
big request never grown the heap.

With MOYBYTE_GC_GROW_GAP defined too, the page a heap free only in pieces
grows by (tools/patch_gc_grow_step.py) is kept the same way for requests of a
32nd of it, 2 KB, or more: the small ones have the pieces, and a T-Deck's
session left 700 of them in each of its two pages, held for good. Pages are an
advance on the step: a heap that fills beside some grows by the step less them,
so it holds what it would have held without them.

Applied by `moybyte_patch_gc_solo` in tools/esp32_build_lib.sh, and by
`make host-mpy-cross` for the boards' object model (the unix build that
defines MOYBYTE_GC_SOLO_MIN, Makefile's UNIX_MP_R32_CFLAGS), to `py/gc.c`
and `py/mpstate.h`. Independent of the other gc patches: no hunk touches
their lines, so it applies over any of them in any order. All-or-nothing:
every hunk must match exactly once or nothing is written and the exit is
non-zero. A tree carrying this version is left as it is; one carrying
another version is refused, naming the reset (tools/patch_key.py).
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: solo areas"

HUNKS = [
    ("py/mpstate.h", "field",
     "    size_t gc_last_free_atb_index;\n",
     "    #ifdef MOYBYTE_GC_SOLO_MIN\n"
     "    size_t moybyte_gc_min; // %s (tools/patch_gc_solo.py): the least it holds\n"
     "    #endif\n"
     "    size_t gc_last_free_atb_index;\n" % MARKER),
    ("py/gc.c", "setup",
     "static void gc_setup_area(mp_state_mem_area_t *area, void *start, void *end) {\n",
     "#ifdef MOYBYTE_GC_SOLO_MIN\n"
     "// %s (tools/patch_gc_solo.py): the least request the area gc_add sets\n"
     "// up next holds, 0 for any; gc_try_add_heap sets it before every gc_add.\n"
     "static size_t moybyte_gc_min_next;\n"
     "#endif\n"
     "static void gc_setup_area(mp_state_mem_area_t *area, void *start, void *end) {\n"
     "    #ifdef MOYBYTE_GC_SOLO_MIN\n"
     "    area->moybyte_gc_min = moybyte_gc_min_next; // %s\n"
     "    moybyte_gc_min_next = 0;\n"
     "    #endif\n" % (MARKER, MARKER)),
    ("py/gc.c", "size",
     "    DEBUG_printf(\"total_heap \" UINT_FMT \" bytes\\n\", total_heap);\n",
     "    #ifdef MOYBYTE_GC_SOLO_MIN\n"
     "    // %s (tools/patch_gc_solo.py): a big request's area is its own\n"
     "    // size, `needed`, and holds no smaller request. The estimate above leaves\n"
     "    // out the area's header, which such an area has no spare room for.\n"
     "    moybyte_gc_min_next = 0;\n"
     "    if (failed_alloc >= (size_t)(MOYBYTE_GC_SOLO_MIN)) {\n"
     "        moybyte_gc_min_next = (size_t)(MOYBYTE_GC_SOLO_MIN);\n"
     "        needed += sizeof(mp_state_mem_area_t) + 4 * BYTES_PER_BLOCK;\n"
     "        total_heap = 0;\n"
     "    }\n"
     "    #ifdef MOYBYTE_GC_GROW_GAP\n"
     "    // An area grown for want of a long enough piece holds the long ones.\n"
     "    else if (total_heap == (size_t)(MOYBYTE_GC_GROW_GAP)\n"
     "             && failed_alloc >= (size_t)(MOYBYTE_GC_GROW_GAP) / 32) {\n"
     "        moybyte_gc_min_next = (size_t)(MOYBYTE_GC_GROW_GAP) / 32;\n"
     "    } else if (total_heap == (size_t)(MOYBYTE_GC_GROW_MAX)) {\n"
     "        // Such areas are an advance on the step: a full heap's is less by them.\n"
     "        for (mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = NEXT_AREA(a)) {\n"
     "            if (a->moybyte_gc_min == (size_t)(MOYBYTE_GC_GROW_GAP) / 32\n"
     "                && total_heap > (size_t)(MOYBYTE_GC_GROW_GAP)) {\n"
     "                total_heap -= (size_t)(MOYBYTE_GC_GROW_GAP);\n"
     "            }\n"
     "        }\n"
     "    }\n"
     "    #endif\n"
     "    #endif\n"
     "    DEBUG_printf(\"total_heap \" UINT_FMT \" bytes\\n\", total_heap);\n" % MARKER),
    ("py/gc.c", "skip",
     "        for (; area != NULL; area = NEXT_AREA(area), i = 0) {\n"
     "            n_free = 0;\n",
     "        for (; area != NULL; area = NEXT_AREA(area), i = 0) {\n"
     "            #ifdef MOYBYTE_GC_SOLO_MIN\n"
     "            if (n_bytes < area->moybyte_gc_min) {\n"
     "                continue; // %s: a smaller request is placed elsewhere\n"
     "            }\n"
     "            #endif\n"
     "            n_free = 0;\n" % MARKER),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "gc solo-area patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc solo-area patch did not apply -- %s hunk %r matches %d times "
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
        print("== patched py/gc.c: a request of MOYBYTE_GC_SOLO_MIN or more grows an area "
              "of its own (when defined)")


if __name__ == "__main__":
    main()
