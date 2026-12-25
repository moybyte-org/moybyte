#!/usr/bin/env python3
"""Collection pauses, heap areas and growth stalls, read through MicroPython's
`gc` module.

    python3 tools/patch_gc_meters.py <micropython checkout>

MicroPython neither counts nor times its collections or its heap's growths,
and does not say how many areas a `MICROPY_GC_SPLIT_HEAP_AUTO` heap has grown
to. The patch adds all three, as functions on the stock `gc` module:

    gc.pauses() -> (collections, pause_us, longest_us)
        Every collection `gc_collect()` runs -- an explicit `gc.collect()` and
        the automatic one inside `gc_alloc` alike -- timed from the top of
        `gc_collect_start` to the end of `gc_collect_end`: one
        `mp_hal_ticks_us()` read at each end. The first two count since boot
        and wrap at 2**32; the third is the longest pause since the previous
        call, which resets it, so it has ONE reader: the PERF line
        (the kernel's sampler, native/moy_kernel/moy_perf.c, reads the
        counters directly and resets the longest the same way). `gc_sweep_all` at a VM stop runs
        `gc_collect_end` without `gc_collect_start` and is not counted.

    gc.since() -> bytes
        What the heap has given out since the last collection, less what was
        handed back by name (a call's spilled frame, a buffer let go): about
        what a collection could find. A resize in place is not counted. The
        console collects while nobody waits by it (`Workstation.heap_tidy`).

    gc.areas() -> (areas, held_bytes)
        The heap's areas and the bytes they take from the system allocator,
        tables and pool. Read by the dev channel's `heapcaps` word.

    gc.grows() -> (tries, added, stall_us, longest_us)
        THE GROWTH STALL: every time an allocation no collection could place
        asks the heap to grow (`gc_try_add_heap`, a split heap's), whether it
        added an area, and the time the ask took, from its call to its
        answer: since boot, wrapping, and the longest since the previous call,
        which resets it. Read by the dev channel's `mem` word, the board
        pass's `mem grow stall` (native/moy_kernel/memory_budget.md section 7).

A host without the patch has none of them, and its readers report absence.

Applied by `moybyte_patch_gc_meters` in tools/esp32_build_lib.sh, to
`py/gc.c` and `py/modgc.c`. All-or-nothing: every hunk must match exactly once
or neither file is written and the exit is non-zero, naming the hunk. A tree
already carrying the marker is left as it is. Independent of
tools/patch_gc_run_hints.py: no hunk of either touches the other's lines.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: gc meters"

_COUNTERS = """\
// %s (tools/patch_gc_meters.py): [0] collections and [1] their pause us,
// since boot, wrapping; [2] the longest pause since gc.pauses() last read it.
// Built where the gc module is: mpy-cross compiles this file with no clock.
#if MICROPY_PY_GC
uint32_t moybyte_gc_pause[3];
static uint32_t moybyte_gc_pause_t0;
static bool moybyte_gc_pause_open;
int32_t moybyte_gc_out; // the blocks given out since the last collection, less those freed
#define MOYBYTE_GC_OUT(n) (moybyte_gc_out += (int32_t)(n))
#define MOYBYTE_GC_PAUSE_START() do { \\
        moybyte_gc_pause_t0 = (uint32_t)mp_hal_ticks_us(); \\
        moybyte_gc_pause_open = true; \\
} while (0)
#define MOYBYTE_GC_PAUSE_END() do { \\
        if (moybyte_gc_pause_open) { \\
            uint32_t us = (uint32_t)mp_hal_ticks_us() - moybyte_gc_pause_t0; \\
            moybyte_gc_pause_open = false; \\
            moybyte_gc_out = 0; \\
            moybyte_gc_pause[0] += 1; \\
            moybyte_gc_pause[1] += us; \\
            if (us > moybyte_gc_pause[2]) { \\
                moybyte_gc_pause[2] = us; \\
            } \\
        } \\
} while (0)
// [0] growths asked, [1] areas added, [2] their us, since boot, wrapping;
// [3] the longest since gc.grows() last read it.
uint32_t moybyte_gc_grow[4];
static inline void moybyte_gc_grow_note(uint32_t t0, bool added) {
    uint32_t us = (uint32_t)mp_hal_ticks_us() - t0;
    moybyte_gc_grow[0] += 1;
    moybyte_gc_grow[1] += added ? 1 : 0;
    moybyte_gc_grow[2] += us;
    if (us > moybyte_gc_grow[3]) {
        moybyte_gc_grow[3] = us;
    }
}
#define MOYBYTE_GC_GROW(e) ({ \
        uint32_t moybyte_t0_ = (uint32_t)mp_hal_ticks_us(); \
        bool moybyte_ok_ = (e); \
        moybyte_gc_grow_note(moybyte_t0_, moybyte_ok_); \
        moybyte_ok_; \
})
#else
#define MOYBYTE_GC_PAUSE_START()
#define MOYBYTE_GC_PAUSE_END()
#define MOYBYTE_GC_OUT(n)
#define MOYBYTE_GC_GROW(e) (e)
#endif

""" % MARKER

_ACCESSORS = """\
// %s (tools/patch_gc_meters.py).
extern uint32_t moybyte_gc_pause[3];

// pauses(): (collections, pause us, longest pause us). The longest is since
// the previous call, which resets it.
static mp_obj_t gc_pauses(void) {
    uint32_t n = moybyte_gc_pause[0];
    uint32_t us = moybyte_gc_pause[1];
    uint32_t longest = moybyte_gc_pause[2];
    moybyte_gc_pause[2] = 0;
    mp_obj_t t[3] = {
        mp_obj_new_int_from_uint(n),
        mp_obj_new_int_from_uint(us),
        mp_obj_new_int_from_uint(longest),
    };
    return mp_obj_new_tuple(3, t);
}
MP_DEFINE_CONST_FUN_OBJ_0(gc_pauses_obj, gc_pauses);

// since(): the bytes given out since the last collection, less those freed.
extern int32_t moybyte_gc_out;
static mp_obj_t gc_since(void) {
    int32_t n = moybyte_gc_out;
    return mp_obj_new_int_from_uint(n < 0 ? 0 : (size_t)n * MICROPY_BYTES_PER_GC_BLOCK);
}
MP_DEFINE_CONST_FUN_OBJ_0(gc_since_obj, gc_since);

// areas(): (areas, bytes held). An area after the first starts with its own
// struct; the first's is static.
static mp_obj_t gc_areas(void) {
    size_t n = 0;
    size_t held = 0;
    for (mp_state_mem_area_t *area = &MP_STATE_MEM(area); area != NULL;) {
        n++;
        held += (size_t)(area->gc_pool_end
            - (area == &MP_STATE_MEM(area) ? area->gc_alloc_table_start : (byte *)area));
        #if MICROPY_GC_SPLIT_HEAP
        area = area->next;
        #else
        area = NULL;
        #endif
    }
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(n), mp_obj_new_int_from_uint(held)};
    return mp_obj_new_tuple(2, t);
}
MP_DEFINE_CONST_FUN_OBJ_0(gc_areas_obj, gc_areas);

// grows(): (tries, added, stall us, longest us). The longest is since the
// previous call, which resets it.
extern uint32_t moybyte_gc_grow[4];
static mp_obj_t gc_grows(void) {
    mp_obj_t t[4];
    for (int i = 0; i < 4; i++) {
        t[i] = mp_obj_new_int_from_uint(moybyte_gc_grow[i]);
    }
    moybyte_gc_grow[3] = 0;
    return mp_obj_new_tuple(4, t);
}
MP_DEFINE_CONST_FUN_OBJ_0(gc_grows_obj, gc_grows);

""" % MARKER

# (file, name, stock text, patched text). Each stock text must occur exactly
# once, or the whole patch is refused.
HUNKS = [
    ("py/gc.c", "include",
     '#include "py/gc.h"\n'
     '#include "py/runtime.h"\n',
     '#include "py/gc.h"\n'
     '#include "py/runtime.h"\n'
     '#if MICROPY_PY_GC // %s\n'
     '#include "py/mphal.h"\n'
     '#endif\n' % MARKER),
    ("py/gc.c", "collect start",
     "void gc_collect_start(void) {\n"
     "    gc_collect_start_common();\n",
     _COUNTERS +
     "void gc_collect_start(void) {\n"
     "    MOYBYTE_GC_PAUSE_START(); // Moybyte: gc meters\n"
     "    gc_collect_start_common();\n"),
    ("py/gc.c", "collect end",
     "    GC_EXIT();\n"
     "    #if MICROPY_PY_WEAKREF\n"
     "    gc_weakref_sweep();\n"
     "    #endif\n"
     "}\n",
     "    GC_EXIT();\n"
     "    #if MICROPY_PY_WEAKREF\n"
     "    gc_weakref_sweep();\n"
     "    #endif\n"
     "    MOYBYTE_GC_PAUSE_END(); // Moybyte: gc meters\n"
     "}\n"),
    ("py/gc.c", "alloc",
     "    MP_STATE_MEM(gc_alloc_amount) += n_blocks;\n",
     "    MP_STATE_MEM(gc_alloc_amount) += n_blocks;\n"
     "    MOYBYTE_GC_OUT(n_blocks); // Moybyte: gc meters\n"),
    # the run's blocks, by its two ends: the free's own loop is stock's
    ("py/gc.c", "free, its head",
     "        area->gc_last_free_atb_index = block / BLOCKS_PER_ATB;\n"
     "    }\n"
     "\n"
     "    // free head and all of its tail blocks\n",
     "        area->gc_last_free_atb_index = block / BLOCKS_PER_ATB;\n"
     "    }\n"
     "    MOYBYTE_GC_OUT(block); // Moybyte: gc meters\n"
     "\n"
     "    // free head and all of its tail blocks\n"),
    ("py/gc.c", "free, its end",
     "    GC_EXIT();\n"
     "\n"
     "    #if EXTENSIVE_HEAP_PROFILING\n"
     "    gc_dump_alloc_table(&mp_plat_print);\n"
     "    #endif\n"
     "}\n"
     "\n"
     "size_t gc_nbytes(const void *ptr) {\n",
     "    MOYBYTE_GC_OUT(-(int32_t)block); // Moybyte: gc meters\n"
     "    GC_EXIT();\n"
     "\n"
     "    #if EXTENSIVE_HEAP_PROFILING\n"
     "    gc_dump_alloc_table(&mp_plat_print);\n"
     "    #endif\n"
     "}\n"
     "\n"
     "size_t gc_nbytes(const void *ptr) {\n"),
    ("py/gc.c", "grow",
     "            if (!added && gc_try_add_heap(n_bytes)) {\n",
     "            if (!added && MOYBYTE_GC_GROW(gc_try_add_heap(n_bytes))) { // Moybyte: gc meters\n"),
    ("py/modgc.c", "accessors",
     "static const mp_rom_map_elem_t mp_module_gc_globals_table[] = {\n",
     _ACCESSORS +
     "static const mp_rom_map_elem_t mp_module_gc_globals_table[] = {\n"),
    ("py/modgc.c", "table",
     "    { MP_ROM_QSTR(MP_QSTR_mem_alloc), MP_ROM_PTR(&gc_mem_alloc_obj) },\n",
     "    { MP_ROM_QSTR(MP_QSTR_mem_alloc), MP_ROM_PTR(&gc_mem_alloc_obj) },\n"
     "    { MP_ROM_QSTR(MP_QSTR_pauses), MP_ROM_PTR(&gc_pauses_obj) }, // %s\n"
     "    { MP_ROM_QSTR(MP_QSTR_since), MP_ROM_PTR(&gc_since_obj) },\n"
     "    { MP_ROM_QSTR(MP_QSTR_areas), MP_ROM_PTR(&gc_areas_obj) },\n"
     "    { MP_ROM_QSTR(MP_QSTR_grows), MP_ROM_PTR(&gc_grows_obj) },\n" % MARKER),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit naming the hunk that did not match exactly once."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    if all(MARKER in texts[rel] for rel in paths):
        return "already"
    if any(MARKER in texts[rel] for rel in paths):
        sys.exit("!! %s: only some of %s carry the marker -- a half-applied tree"
                 % (MARKER, ", ".join(paths)))
    for rel, name, old, new in HUNKS:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc meters patch did not apply -- %s hunk %r matches %d times "
                     "in %s (the stock line changed shape); nothing written"
                     % (rel, name, n, rel))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its py/ is what changes)")
    a = ap.parse_args(argv)
    what = apply(a.mpy_dir)
    if what == "patched":
        print("== patched py/gc.c + py/modgc.c: gc.pauses(), gc.areas() and gc.grows()")


if __name__ == "__main__":
    main()
