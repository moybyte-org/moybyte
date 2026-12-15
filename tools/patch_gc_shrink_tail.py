#!/usr/bin/env python3
"""A grown area of MicroPython's split heap gives its free tail back.

    python3 tools/patch_gc_shrink_tail.py <micropython checkout>

Stock MicroPython gives a grown area back only when a sweep finds it wholly
empty (`gc_sweep_free_blocks`), so an area that holds one survivor keeps all
of its bytes: on the T-Deck, Get Carts' first visit grew the heap a sixth
512 KB area whose few live blocks kept it, and the C side's PSRAM with it
(#386).

With MOYBYTE_GC_SHRINK_MIN defined (a board's mpconfigboard.h), the sweep
cuts every grown area (never the first) whose blocks past its last used one
add up to that many bytes or more: the area's pool ends after the allocation
table byte that holds its last used block, the table shrinks to it, and the
port gives the cut bytes back to its heap with the area's block kept where
it is (`moybyte_gc_shrink_area`). An area's tables stay where gc_setup_area
put them, sized for the pool it had; only the pool's end moves, so every
block that was live keeps its address and its table bits. The cut table
byte past the new end holds only free blocks, which is what the gap byte
after the allocation table must be.

THE LENT AREAS (a second layer, its own marker, applied over the first):
only an area grown while a run reserves its need, which lends the heap the
reserve down to its lent figure (`moybyte_gc_lent`, the ledger's
`moy_mem_heap_lent`: a compiled or native cart's run, native/moy_kernel/moy_mem.h's
THE RUNS) is cut. Cut at the desk, the boot's areas lost the free tails the
next 9-32 KB requests were served from, and each such request grew a fresh
512 KB area that a few survivors pinned (the CoreS3, 2026-12-12: cut to
1,143,144 B in 6 areas at boot, a seventh area of 75 KB holding 32 B after a
short session; the P4s, which decline the shrink, the same). An area grown
while a run reserves is the one the console made beside a big run, and its tail is
what the run's end gives back. The areas so grown are kept in a table of
MOYBYTE_GC_LENT_MAX, each forgotten as the sweep frees it; one past the
table's room is not cut.

The esp32 port's `moybyte_gc_shrink_area` is the PSRAM ledger's
`moy_mem_resize` (native/moy_kernel/moy_mem.h, THE HEAP: every area is a
block of its HEAP row, `tools/patch_gc_ledger.py`), which cuts an area of
pages where it stands and trims a heap block in place (`tlsf_realloc`'s
`block_trim_used`), refusing where the heap moves every reallocated block
(comprehensive poisoning); the row's bytes follow the cut. So a board takes
this patch over the ledger's, and a board without the ledger never defines
MOYBYTE_GC_SHRINK_MIN, and its sweep is stock.

Applied by `moybyte_patch_gc_shrink_tail` in tools/esp32_build_lib.sh, to
`py/gc.c` and `ports/esp32/gccollect.c`. All-or-nothing: every hunk must
match exactly once or nothing is written and the exit is non-zero. A tree
carrying this version of a layer is left as it is, and one carrying another
version of it is refused, naming the reset (tools/patch_key.py). The host's unix build applies
none of the gc patches. Independent of the other gc patches: no hunk touches
their lines.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: area tail shrink"

_SHRINK = """\
#if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_SHRINK_MIN)
// %s (tools/patch_gc_shrink_tail.py): a grown area whose
// blocks past its last used one add up to MOYBYTE_GC_SHRINK_MIN bytes or
// more ends after the table byte holding that block, and the port takes the
// cut bytes back with the area's block kept in place. The tables stay where
// they are; the cut entries are all free, as the gap byte after them must be.
bool moybyte_gc_shrink_area(void *area, size_t bytes);
static void moybyte_gc_shrink_tail(mp_state_mem_area_t *area) {
    size_t atb = (area->gc_last_used_block + BLOCKS_PER_ATB) / BLOCKS_PER_ATB;
    size_t had = area->gc_alloc_table_byte_len;
    if (had <= atb || (had - atb) * BLOCKS_PER_ATB * BYTES_PER_BLOCK < (size_t)(MOYBYTE_GC_SHRINK_MIN)) {
        return;
    }
    byte *end = area->gc_pool_end;
    area->gc_alloc_table_byte_len = atb;
    area->gc_pool_end = area->gc_pool_start + atb * BLOCKS_PER_ATB * BYTES_PER_BLOCK;
    if (!moybyte_gc_shrink_area(area, (size_t)(area->gc_pool_end - (byte *)area))) {
        area->gc_alloc_table_byte_len = had;
        area->gc_pool_end = end;
        return;
    }
    if (area->gc_last_free_atb_index > atb) {
        area->gc_last_free_atb_index = atb;
    }
}
#endif

""" % MARKER

_PORT = """\
#if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_SHRINK_MIN)
// %s (tools/patch_gc_shrink_tail.py): the area, a block of the
// PSRAM ledger's HEAP row, ends at area + bytes and keeps its address
// (moy_mem_resize: pages cut where they stand, a heap block trimmed in place,
// refused where the heap would move it), and the row's bytes follow it.
void *moy_mem_resize(void *p, size_t n);
bool moybyte_gc_shrink_area(void *area, size_t bytes) {
    return moy_mem_resize(area, bytes) == area;
}
#endif

""" % MARKER

HUNKS = [
    ("py/gc.c", "helper",
     "// Free unmarked heads and their tails\n"
     "static void gc_sweep_free_blocks(void) {\n",
     _SHRINK +
     "// Free unmarked heads and their tails\n"
     "static void gc_sweep_free_blocks(void) {\n"),
    ("py/gc.c", "sweep",
     "            MP_PLAT_FREE_HEAP(area);\n"
     "            area = prev_area;\n"
     "        }\n"
     "        prev_area = area;\n",
     "            MP_PLAT_FREE_HEAP(area);\n"
     "            area = prev_area;\n"
     "        }\n"
     "        #ifdef MOYBYTE_GC_SHRINK_MIN\n"
     "        else if (prev_area != NULL) {\n"
     "            moybyte_gc_shrink_tail(area); // %s\n"
     "        }\n"
     "        #endif\n"
     "        prev_area = area;\n" % MARKER),
    ("ports/esp32/gccollect.c", "port",
     "#if MICROPY_GC_SPLIT_HEAP_AUTO\n"
     "\n"
     "// The largest new region that is available to become Python heap is the largest\n",
     _PORT +
     "#if MICROPY_GC_SPLIT_HEAP_AUTO\n"
     "\n"
     "// The largest new region that is available to become Python heap is the largest\n"),
]


LENT_MARKER = "Moybyte: area tail shrink, lent areas"

_LENT = """\
#if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_SHRINK_MIN)
// %s (tools/patch_gc_shrink_tail.py): the areas grown
// while the port lends the heap its reserve (a compiled cart's run), the only
// ones the sweep cuts; each forgotten as the sweep frees it.
bool moybyte_gc_lent(void);
#define MOYBYTE_GC_LENT_MAX 8
static void *moybyte_gc_lent_areas[MOYBYTE_GC_LENT_MAX];
static void moybyte_gc_lent_note(void *area, bool lent) {
    for (size_t i = 0; i < MOYBYTE_GC_LENT_MAX; i++) {
        if (moybyte_gc_lent_areas[i] == area) {
            moybyte_gc_lent_areas[i] = lent ? area : NULL;
            return;
        }
    }
    for (size_t i = 0; lent && i < MOYBYTE_GC_LENT_MAX; i++) {
        if (moybyte_gc_lent_areas[i] == NULL) {
            moybyte_gc_lent_areas[i] = area;
            return;
        }
    }
}
static bool moybyte_gc_lent_had(void *area) {
    for (size_t i = 0; i < MOYBYTE_GC_LENT_MAX; i++) {
        if (moybyte_gc_lent_areas[i] == area) {
            return true;
        }
    }
    return false;
}
#endif

""" % LENT_MARKER

_LENT_PORT = """\
#if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_SHRINK_MIN)
// %s (tools/patch_gc_shrink_tail.py): whether a run is lent
// the reserve now (the PSRAM ledger's moy_mem_heap_lent).
bool moy_mem_heap_lent(void);
bool moybyte_gc_lent(void) {
    return moy_mem_heap_lent();
}
#endif

""" % LENT_MARKER

LENT_HUNKS = [
    ("py/gc.c", "lent table",
     "static bool gc_try_add_heap(size_t failed_alloc) {\n",
     _LENT + "static bool gc_try_add_heap(size_t failed_alloc) {\n"),
    ("py/gc.c", "lent grown",
     "    gc_add(new_heap, (void *)new_heap + to_alloc);\n",
     "    gc_add(new_heap, (void *)new_heap + to_alloc);\n"
     "    #if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_SHRINK_MIN)\n"
     "    moybyte_gc_lent_note(new_heap, moybyte_gc_lent()); // %s\n"
     "    #endif\n" % LENT_MARKER),
    ("py/gc.c", "lent freed",
     "            MP_PLAT_FREE_HEAP(area);\n"
     "            area = prev_area;\n",
     "            #if MICROPY_GC_SPLIT_HEAP_AUTO && defined(MOYBYTE_GC_SHRINK_MIN)\n"
     "            moybyte_gc_lent_note(area, false); // %s\n"
     "            #endif\n"
     "            MP_PLAT_FREE_HEAP(area);\n"
     "            area = prev_area;\n" % LENT_MARKER),
    ("py/gc.c", "lent gate",
     "static void moybyte_gc_shrink_tail(mp_state_mem_area_t *area) {\n",
     "static void moybyte_gc_shrink_tail(mp_state_mem_area_t *area) {\n"
     "    if (!moybyte_gc_lent_had(area)) { // %s\n"
     "        return;\n"
     "    }\n" % LENT_MARKER),
    ("ports/esp32/gccollect.c", "lent port",
     "#if MICROPY_GC_SPLIT_HEAP_AUTO\n"
     "\n"
     "// The largest new region that is available to become Python heap is the largest\n",
     _LENT_PORT +
     "#if MICROPY_GC_SPLIT_HEAP_AUTO\n"
     "\n"
     "// The largest new region that is available to become Python heap is the largest\n"),
]


def _apply_layer(texts, mpy_dir, marker, hunks):
    """`hunks` over `texts` unless the tree carries this version of them
    (tools/patch_key.py): whether any was applied; exits naming a hunk that
    did not match exactly once, or a tree with another version."""
    k, hunks = patch_key.keyed(marker, hunks)
    if patch_key.state(texts, marker, k, mpy_dir, "gc tail-shrink patch") == "applied":
        return False
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc tail-shrink patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    return True


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    first = _apply_layer(texts, mpy_dir, MARKER, HUNKS)
    lent = _apply_layer(texts, mpy_dir, LENT_MARKER, LENT_HUNKS)
    if not (first or lent):
        return "already"
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (py/gc.c, ports/esp32/gccollect.c)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/gc.c: a grown area gives its free tail back (when MOYBYTE_GC_SHRINK_MIN is defined)")


if __name__ == "__main__":
    main()
