#!/usr/bin/env python3
"""The gc heap's areas are the PSRAM ledger's.

    python3 tools/patch_gc_ledger.py <micropython checkout>

Stock MicroPython's esp32 port grows its split heap from ESP-IDF's heap
directly: `gc_get_max_new_split` is the largest free block, and
`gc_try_add_heap` refuses a growth that block cannot hold, else adds an area
of up to that block. On a board whose PSRAM the Python heap shares with the
C side, the PSRAM ledger owns that decision
(native/moy_kernel/memory_budget.md section 4.2, moy_mem.h's THE HEAP):

- every area is a block of the ledger's HEAP row: the first through
  `MP_PLAT_ALLOC_HEAP` (`moy_mem_heap_area`), each one freed through
  `MP_PLAT_FREE_HEAP` (`moy_mem_give`);
- `gc_try_add_heap`, which runs after `GC_EXIT`, asks the ledger for an area
  of at least `needed` bytes and at most the growth step
  (`moy_mem_heap_grow`), which leaves the C side its reserve and takes the
  area as PSRAM pages where the board has a window, so a growth needs free
  64 KB-aligned runs and not one contiguous block; a growth that cannot have
  `needed` bytes is refused whole, never cut to an area too small for the
  request;
- `gc_get_max_new_split` stays a pure query (`gc_info` and `gc.mem_free()`
  call it under the gc's mutex): the ledger's `moy_mem_heap_room`, the
  smaller of PSRAM's largest block and its free bytes less the reserve.

It replaces `moybyte_patch_gc_split_reserve` on every board whose PSRAM the
ledger keeps; a board without PSRAM keeps that one. The growth step's cap
(`tools/patch_gc_grow_step.py`) and the lent areas' tail cut
(`tools/patch_gc_shrink_tail.py`) apply over it.

Applied by `moybyte_patch_gc_ledger` in tools/esp32_build_lib.sh, to
`py/gc.c`, `ports/esp32/gccollect.c` and `ports/esp32/mpconfigport.h`.
All-or-nothing: every hunk must match exactly once or nothing is written and
the exit is non-zero. A tree carrying this version is left as it is; one
carrying another version (tools/patch_key.py) or the split-reserve patch is
refused, naming the reset.
The host's unix build applies none of the gc patches.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: gc ledger"
# What moybyte_patch_gc_split_reserve leaves in gccollect.c.
SPLIT_RESERVE = "MOYBYTE_GC_SPLIT_RESERVE"

HUNKS = [
    ("py/gc.c", "query",
     "    size_t avail = gc_get_max_new_split();\n"
     "\n"
     "    DEBUG_printf(\"gc_try_add_heap failed_alloc \" UINT_FMT \", \"\n"
     "        \"needed \" UINT_FMT \", avail \" UINT_FMT \" bytes \\n\",\n"
     "        failed_alloc,\n"
     "        needed,\n"
     "        avail);\n"
     "\n"
     "    if (avail < needed) {\n"
     "        // Can't fit this allocation, or system heap has nearly run out anyway\n"
     "        return false;\n"
     "    }\n",
     "    // %s (tools/patch_gc_ledger.py): the PSRAM ledger decides the\n"
     "    // growth below, the reserve and the pages its own (moy_mem_heap_grow).\n"
     "    DEBUG_printf(\"gc_try_add_heap failed_alloc \" UINT_FMT \", \"\n"
     "        \"needed \" UINT_FMT \" bytes \\n\",\n"
     "        failed_alloc,\n"
     "        needed);\n" % MARKER),
    ("py/gc.c", "grow",
     "    size_t to_alloc = MIN(avail, MAX(total_heap, needed));\n"
     "\n"
     "    mp_state_mem_area_t *new_heap = MP_PLAT_ALLOC_HEAP(to_alloc);\n",
     "    size_t to_alloc = 0;\n"
     "    mp_state_mem_area_t *new_heap = moy_mem_heap_grow(needed, MAX(total_heap, needed),\n"
     "        &to_alloc); // %s\n" % MARKER),
    ("py/gc.c", "refused",
     "    if (new_heap == NULL) {\n"
     "        // This should only fail:\n"
     "        // - In a threaded environment if another thread has\n"
     "        //   allocated while this function ran.\n"
     "        // - If there is a bug in gc_get_max_new_split().\n"
     "        return false;\n"
     "    }\n",
     "    if (new_heap == NULL) {\n"
     "        return false; // %s: refused, and moy_mem_why() says why\n"
     "    }\n" % MARKER),
    ("ports/esp32/gccollect.c", "room",
     "// free block in the ESP-IDF system heap.\n"
     "size_t gc_get_max_new_split(void) {\n"
     "    return heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT);\n"
     "}\n",
     "// free block in the ESP-IDF system heap, less the C side's reserve: what the\n"
     "// PSRAM ledger lets one growth take. %s (tools/patch_gc_ledger.py).\n"
     "size_t gc_get_max_new_split(void) {\n"
     "    return moy_mem_heap_room();\n"
     "}\n" % MARKER),
    ("ports/esp32/mpconfigport.h", "areas",
     "#define MICROPY_GC_INITIAL_HEAP_SIZE        (64 * 1024)\n"
     "#endif\n"
     "#endif\n",
     "#define MICROPY_GC_INITIAL_HEAP_SIZE        (64 * 1024)\n"
     "#endif\n"
     "#endif\n"
     "\n"
     "// %s (tools/patch_gc_ledger.py): the gc heap's areas are blocks\n"
     "// of the PSRAM ledger's HEAP row (native/moy_kernel/moy_mem.h, THE HEAP).\n"
     "#ifndef __ASSEMBLER__\n"
     "#include <stddef.h>\n"
     "void *moy_mem_heap_area(size_t n);\n"
     "void *moy_mem_heap_grow(size_t needed, size_t want, size_t *got);\n"
     "size_t moy_mem_heap_room(void);\n"
     "int moy_mem_give(void *p);\n"
     "#endif\n"
     "#define MP_PLAT_ALLOC_HEAP(size) moy_mem_heap_area(size)\n"
     "#define MP_PLAT_FREE_HEAP(ptr) ((void)moy_mem_give(ptr))\n" % MARKER),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the patch an
    older tree carries in its place."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state(texts, MARKER, k, mpy_dir, "gc ledger patch") == "applied":
        return "already"
    if SPLIT_RESERVE in texts["ports/esp32/gccollect.c"]:
        sys.exit("!! gc ledger patch: %s carries moybyte_patch_gc_split_reserve, which this "
                 "patch replaces: reset the tree to stock and build again -- git -C %s "
                 "checkout -- . -- every patcher applies from stock" % (mpy_dir, mpy_dir))
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc ledger patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (py/gc.c, "
                    "ports/esp32/gccollect.c, ports/esp32/mpconfigport.h)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/gc.c, gccollect.c, mpconfigport.h: the gc heap's areas are "
              "the PSRAM ledger's")


if __name__ == "__main__":
    main()
