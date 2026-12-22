#!/usr/bin/env python3
"""A cap on how much one growth of MicroPython's split heap adds.

    python3 tools/patch_gc_grow_step.py <micropython checkout>

`gc_try_add_heap` (py/gc.c) adds an area as large as the whole heap, so the
heap doubles: 64 KB -> 128 KB -> ... -> 1 MB -> 2 MB -> 4 MB. The request that
triggers a growth is often small -- a 19 KB allocation the collect could not
place among a desk's holes adds a whole megabyte -- and an area holding one
survivor is never given back (docs/history/native_kernel_2026-09.md section
1.3), so on an 8 MB board the step, not the need, sets what the heap keeps.

With MOYBYTE_GC_GROW_MAX defined (a board's mpconfigboard.h), a growth adds
at most that many bytes, unless the request itself needs more: a big
allocation still gets an area of its own size. Undefined, the stock doubling
stands. The heap's ceiling stays the PSRAM ledger's reserve
(tools/patch_gc_ledger.py).

A request a collect cannot place is not always a full heap: a T-Deck's desk
kept 265 KB free in pieces of at most 8,240 bytes, and Music's open, asking for
8,920, added the whole 512 KB step, the room Doom needs beside it (#389). With
MOYBYTE_GC_GROW_GAP defined too, a capped growth of a heap that still has a
quarter of the step free adds that many bytes instead, again unless the
request needs more. A request under a 32nd of the gap (2 KB) grows by the
step: pieces too small for it are a heap that is full.

Applied by `moybyte_patch_gc_grow_step` in tools/esp32_build_lib.sh, to
`py/gc.c`. All-or-nothing: the hunk must match exactly once or nothing is
written and the exit is non-zero. A tree carrying this version is left as it
is; one carrying another version is refused, naming the reset
(tools/patch_key.py). Independent of the other gc patches: no hunk touches
their lines.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: growth step cap"

HUNKS = [
    ("py/gc.c", "step",
     "    // Round up size to the nearest multiple of BYTES_PER_BLOCK.\n"
     "    total_heap = (total_heap + BYTES_PER_BLOCK - 1) & (~(BYTES_PER_BLOCK - 1));\n",
     "    // Round up size to the nearest multiple of BYTES_PER_BLOCK.\n"
     "    total_heap = (total_heap + BYTES_PER_BLOCK - 1) & (~(BYTES_PER_BLOCK - 1));\n"
     "\n"
     "    #ifdef MOYBYTE_GC_GROW_MAX\n"
     "    // %s -- an area adds at most MOYBYTE_GC_GROW_MAX\n"
     "    // bytes; `needed` below still gives a big request its own size.\n"
     "    if (total_heap > (size_t)(MOYBYTE_GC_GROW_MAX)) {\n"
     "        total_heap = (size_t)(MOYBYTE_GC_GROW_MAX);\n"
     "        #ifdef MOYBYTE_GC_GROW_GAP\n"
     "        // Room enough, in pieces too small for this request: a small area.\n"
     "        // Counted a table word (16 blocks, 2 bits each) at a time and only as\n"
     "        // far as it takes: gc_info's walk of a console's heap is 14 ms.\n"
     "        size_t want = (size_t)(MOYBYTE_GC_GROW_MAX) / 4 / BYTES_PER_BLOCK, had = 0;\n"
     "        typedef uint32_t __attribute__((may_alias)) atb_word_t;\n"
     "        bool gap = failed_alloc >= (size_t)(MOYBYTE_GC_GROW_GAP) / 32;\n"
     "        for (mp_state_mem_area_t *a = &MP_STATE_MEM(area); gap && a != NULL && had < want; a = NEXT_AREA(a)) {\n"
     "            const atb_word_t *t = (const atb_word_t *)a->gc_alloc_table_start;\n"
     "            const atb_word_t *end = t + a->gc_alloc_table_byte_len / 4;\n"
     "            while (t < end && had < want) {\n"
     "                uint32_t w = *t++;\n"
     "                w = ~(w | w >> 1) & 0x55555555u; // a bit for each free block\n"
     "                if (w == 0x55555555u) {\n"
     "                    had += 16;\n"
     "                } else if (w != 0) { // 15 at most: the bits' sum in the top nibble\n"
     "                    had += ((w & 0x33333333u) + (w >> 2 & 0x33333333u)) * 0x11111111u >> 28;\n"
     "                }\n"
     "            }\n"
     "        }\n"
     "        if (had >= want) {\n"
     "            total_heap = (size_t)(MOYBYTE_GC_GROW_GAP);\n"
     "        }\n"
     "        #endif\n"
     "    }\n"
     "    #endif\n" % MARKER),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "gc growth-step patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc growth-step patch did not apply -- %s hunk %r matches %d times "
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
        print("== patched py/gc.c: a growth adds at most MOYBYTE_GC_GROW_MAX (when defined)")


if __name__ == "__main__":
    main()
