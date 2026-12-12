#!/usr/bin/env python3
"""A grown area of MicroPython's split heap gives its free tail back.

    python3 tools/patch_gc_shrink_tail.py <micropython checkout>

Stock MicroPython gives a grown area back only when a sweep finds it wholly
empty (`gc_sweep_free_blocks`), so an area that holds one survivor keeps all
of its bytes: on the T-Deck, Get Carts' first visit grew the heap a sixth
512 KB area whose few live blocks kept it, and the C side's PSRAM with it
(#112).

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

The esp32 port's `moybyte_gc_shrink_area` is `heap_caps_realloc` to the
smaller size: TLSF trims a block in place when it shrinks
(`tlsf_realloc`'s `block_trim_used`), and the port refuses the cut where the
heap moves every reallocated block (comprehensive poisoning). A port without
the function never defines MOYBYTE_GC_SHRINK_MIN, and the sweep is stock.

Applied by `moybyte_patch_gc_shrink_tail` in tools/esp32_build_lib.sh, to
`py/gc.c` and `ports/esp32/gccollect.c`. All-or-nothing: every hunk must
match exactly once or nothing is written and the exit is non-zero. A tree
already carrying the marker is left as it is. The host's unix build applies
none of the gc patches. Independent of the other gc patches: no hunk touches
their lines.
"""

from __future__ import annotations

import os
import sys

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
// %s (tools/patch_gc_shrink_tail.py): the area's block
// ends at area + bytes and keeps its address. TLSF trims a shrinking block
// in place; comprehensive poisoning reallocates by copying, so there the
// area keeps its bytes.
#include <assert.h>
#include "esp_heap_caps.h"
bool moybyte_gc_shrink_area(void *area, size_t bytes) {
    #if CONFIG_HEAP_POISONING_COMPREHENSIVE
    (void)area;
    (void)bytes;
    return false;
    #else
    void *kept = heap_caps_realloc(area, bytes, MALLOC_CAP_8BIT);
    assert(kept == area);
    return kept == area;
    #endif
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
            sys.exit("!! gc tail-shrink patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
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
