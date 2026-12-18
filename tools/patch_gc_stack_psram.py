#!/usr/bin/env python3
"""The collector's mark stack lives in PSRAM, 4096 entries deep.

    python3 tools/patch_gc_stack_psram.py <micropython checkout>

MicroPython keeps the mark stack as two arrays inside the MP state
(`gc_block_stack`, and `gc_area_stack` on a split heap), so its depth is
internal SRAM at 8 bytes an entry. The mark pushes every unmarked child of an
object at once, and a push past the stack is dropped and paid for with a
rescan of the whole heap. The depth the consoles' heaps need (deepest mark
~1070, #363) cost the S3 consoles 8 KB of the internal SRAM their radio and
audio starts draw on, and at 1536 the CoreS3 could no longer restart
Bluetooth.

On a build with PSRAM (`CONFIG_SPIRAM`) the patch makes the two arrays
pointers into one block allocated from PSRAM once, at the first `gc_init`
(falling back to internal RAM if the PSRAM is absent, as a P4 build allows),
and sets the default depth to 4096 entries, 32 KB of PSRAM. The mark touches
only the top of the stack, which stays in the data cache, and the heap it
walks is itself PSRAM. A build without PSRAM (the C3 Zero) compiles the stock
arrays and the board's own depth.

Applied by `moybyte_patch_gc_stack_psram` in tools/esp32_build_lib.sh, to
`py/mpstate.h`, `py/gc.c`, `ports/esp32/mpconfigport.h` and
`ports/esp32/gccollect.c`. All-or-nothing: every hunk must match exactly once
or nothing is written and the exit is non-zero. A tree already carrying the
marker in every file is left as it is. Independent of the other gc patches:
no hunk touches their lines.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: mark stack in PSRAM"

HUNKS = [
    ("py/mpstate.h", "state",
     "    int gc_stack_overflow;\n"
     "    MICROPY_GC_STACK_ENTRY_TYPE gc_block_stack[MICROPY_ALLOC_GC_STACK_SIZE];\n"
     "    #if MICROPY_GC_SPLIT_HEAP\n"
     "    // Array that tracks the area for each block on gc_block_stack.\n"
     "    mp_state_mem_area_t *gc_area_stack[MICROPY_ALLOC_GC_STACK_SIZE];\n"
     "    #endif\n",
     "    int gc_stack_overflow;\n"
     "    #if MOYBYTE_GC_STACK_PSRAM\n"
     "    // %s (tools/patch_gc_stack_psram.py): set by gc_init.\n"
     "    MICROPY_GC_STACK_ENTRY_TYPE *gc_block_stack;\n"
     "    #if MICROPY_GC_SPLIT_HEAP\n"
     "    mp_state_mem_area_t **gc_area_stack;\n"
     "    #endif\n"
     "    #else\n"
     "    MICROPY_GC_STACK_ENTRY_TYPE gc_block_stack[MICROPY_ALLOC_GC_STACK_SIZE];\n"
     "    #if MICROPY_GC_SPLIT_HEAP\n"
     "    // Array that tracks the area for each block on gc_block_stack.\n"
     "    mp_state_mem_area_t *gc_area_stack[MICROPY_ALLOC_GC_STACK_SIZE];\n"
     "    #endif\n"
     "    #endif\n" % MARKER),
    ("py/gc.c", "init",
     "    gc_setup_area(&MP_STATE_MEM(area), start, end);\n",
     "    gc_setup_area(&MP_STATE_MEM(area), start, end);\n"
     "\n"
     "    #if MOYBYTE_GC_STACK_PSRAM\n"
     "    // %s (tools/patch_gc_stack_psram.py): one block, made\n"
     "    // at the first gc_init and kept across soft resets; the area stack sits\n"
     "    // after the block stack.\n"
     "    static uint8_t *moybyte_gc_stack;\n"
     "    if (moybyte_gc_stack == NULL) {\n"
     "        moybyte_gc_stack = moybyte_gc_stack_alloc(MICROPY_ALLOC_GC_STACK_SIZE\n"
     "            * (sizeof(MICROPY_GC_STACK_ENTRY_TYPE) + sizeof(mp_state_mem_area_t *)));\n"
     "    }\n"
     "    MP_STATE_MEM(gc_block_stack) = (MICROPY_GC_STACK_ENTRY_TYPE *)moybyte_gc_stack;\n"
     "    #if MICROPY_GC_SPLIT_HEAP\n"
     "    MP_STATE_MEM(gc_area_stack) = (mp_state_mem_area_t **)(moybyte_gc_stack\n"
     "        + MICROPY_ALLOC_GC_STACK_SIZE * sizeof(MICROPY_GC_STACK_ENTRY_TYPE));\n"
     "    #endif\n"
     "    #endif\n" % MARKER),
    ("ports/esp32/mpconfigport.h", "config",
     "#include \"freertos/FreeRTOS.h\"\n",
     "#include \"freertos/FreeRTOS.h\"\n"
     "\n"
     "// %s (tools/patch_gc_stack_psram.py): a build with PSRAM\n"
     "// keeps the gc mark stack there, so its depth costs no internal SRAM.\n"
     "#if CONFIG_SPIRAM\n"
     "#define MOYBYTE_GC_STACK_PSRAM              (1)\n"
     "#ifndef MICROPY_ALLOC_GC_STACK_SIZE\n"
     "#define MICROPY_ALLOC_GC_STACK_SIZE         (4096)\n"
     "#endif\n"
     "void *moybyte_gc_stack_alloc(size_t n);\n"
     "#endif\n" % MARKER),
    ("ports/esp32/gccollect.c", "alloc",
     "#else\n"
     "#error unknown CONFIG_IDF_TARGET_ARCH\n"
     "#endif\n",
     "#else\n"
     "#error unknown CONFIG_IDF_TARGET_ARCH\n"
     "#endif\n"
     "\n"
     "#if MOYBYTE_GC_STACK_PSRAM\n"
     "#include \"esp_heap_caps.h\"\n"
     "#include \"esp_system.h\"\n"
     "\n"
     "// %s (tools/patch_gc_stack_psram.py): the stack's block,\n"
     "// from PSRAM, or internal RAM on a build whose PSRAM was not found.\n"
     "void *moybyte_gc_stack_alloc(size_t n) {\n"
     "    void *p = heap_caps_malloc_prefer(n, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT,\n"
     "        MALLOC_CAP_DEFAULT);\n"
     "    if (p == NULL) {\n"
     "        printf(\"gc mark stack allocation failed!\\n\");\n"
     "        esp_restart();\n"
     "    }\n"
     "    return p;\n"
     "}\n"
     "#endif\n" % MARKER),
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
        if n != 1 or MARKER in texts[rel]:
            sys.exit("!! gc mark-stack PSRAM patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape, or the tree is half patched); "
                     "nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched the gc mark stack: in PSRAM, 4096 deep, on a build with PSRAM")


if __name__ == "__main__":
    main()
