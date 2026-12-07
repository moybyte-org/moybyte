#!/usr/bin/env python3
"""A P4 runs a Python cart's machine code only after its I-caches let go of
the range the code was written to.

    python3 tools/patch_native_code_icache.py <micropython checkout>

On the ESP32-P4 the esp32 port defines no `esp_native_code_commit`
(`SOC_CPU_IDRAM_SPLIT_USING_PMP` without the split), so every function the
native emitter compiles runs where the emitter assembled it: a gc block, in
PSRAM. The gc frees that block with the function and hands it to the next
allocation, which may be the next cart's machine code. Instruction fetches
go through the two cores' L1 I-caches, which the data writes that emit the
code do not touch. Upstream's `mp_emit_glue_assign_native` (py/emitglue.c)
writes the D-cache back over the new code on RISC-V (`MP_HAL_CLEAN_DCACHE`,
an `esp_cache_msync` C2M on the P4) and stops there, so a line the I-cache
still holds from code that ran at that address before is what the new
function executes.

The patch gives that RISC-V branch a second step, `MP_HAL_INVALIDATE_ICACHE`
where the port defines one, and the esp32 port defines it on the P4
(ports/esp32/mphalport.h, mphalport.c): both cores' L1 I-caches drop their
lines over the range, widened to whole lines, under ESP-IDF's cache sync
lock, and `fence.i` drops what this core fetched ahead. That is the
ESP-IDF ELF loader's P4 path as `native/moy_elf` runs it (its patch, item 6).
The I-caches alone are invalidated: `esp_cache_msync`'s M2C drops the data
lines over the range too (`cache_hal_invalidate_addr`, CACHE_TYPE_ALL), and
a gc block shares its first and last 64-byte lines with its neighbours.

Every path that makes native code reaches that branch: the compiler's
(`mp_asm_base` through `mp_emit_glue_assign_native`), inline assembly, and
an .mpy's native code (py/persistentcode.c), which the P4 also leaves in
the gc heap.

An ESP32-S3 commits its code through `esp_native_code_commit`, which does
its own cache work (tools/patch_native_code_psram.py), and the C3 runs its
code from internal SRAM with no cache in the way: neither takes this.

Applied by `moybyte_patch_native_code_icache` in tools/esp32_build_lib.sh.
All-or-nothing: each of the three stock sites must match exactly once or
nothing is written and the exit is non-zero. A tree already carrying the
marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the I-caches let go of new native code"

STOCK_EMITGLUE = (
    "    #elif defined(__riscv) && defined(MP_HAL_CLEAN_DCACHE)\n"
    "    // Flush the D-cache.\n"
    "    MP_HAL_CLEAN_DCACHE(fun_data, fun_len);\n"
    "    #endif\n"
)

PATCHED_EMITGLUE = (
    "    #elif defined(__riscv) && defined(MP_HAL_CLEAN_DCACHE)\n"
    "    // Flush the D-cache.\n"
    "    MP_HAL_CLEAN_DCACHE(fun_data, fun_len);\n"
    "    // %s (tools/patch_native_code_icache.py):\n"
    "    // code emitted where other code ran is fetched anew.\n"
    "    #if defined(MP_HAL_INVALIDATE_ICACHE)\n"
    "    MP_HAL_INVALIDATE_ICACHE(fun_data, fun_len);\n"
    "    #endif\n"
    "    #endif\n" % MARKER
)

STOCK_HAL_H = (
    "#if CONFIG_IDF_TARGET_ESP32P4\n"
    "#define MP_HAL_CLEAN_DCACHE(data, len) \\\n"
    "    esp_cache_msync((void *)(data), (len), ESP_CACHE_MSYNC_FLAG_UNALIGNED | ESP_CACHE_MSYNC_FLAG_DIR_C2M)\n"
    "#endif\n"
)

PATCHED_HAL_H = (
    "#if CONFIG_IDF_TARGET_ESP32P4\n"
    "#define MP_HAL_CLEAN_DCACHE(data, len) \\\n"
    "    esp_cache_msync((void *)(data), (len), ESP_CACHE_MSYNC_FLAG_UNALIGNED | ESP_CACHE_MSYNC_FLAG_DIR_C2M)\n"
    "// %s (tools/patch_native_code_icache.py).\n"
    "void mp_hal_invalidate_icache(const void *data, size_t len);\n"
    "#define MP_HAL_INVALIDATE_ICACHE(data, len) mp_hal_invalidate_icache((data), (len))\n"
    "#endif\n" % MARKER
)

STOCK_HAL_C = "portMUX_TYPE mp_atomic_mux = portMUX_INITIALIZER_UNLOCKED;\n"

PATCHED_HAL_C = (
    "portMUX_TYPE mp_atomic_mux = portMUX_INITIALIZER_UNLOCKED;\n"
    "\n"
    "#if CONFIG_IDF_TARGET_ESP32P4\n"
    "#include \"esp_private/esp_cache_private.h\"\n"
    "#include \"hal/cache_ll.h\"\n"
    "\n"
    "// %s (tools/patch_native_code_icache.py):\n"
    "// both cores' L1 I-caches drop their lines over [data, data + len), widened\n"
    "// to whole lines, under ESP-IDF's cache sync lock (the P4's one sync engine\n"
    "// serves both cores and their ISRs), and fence.i drops this core's prefetch.\n"
    "void mp_hal_invalidate_icache(const void *data, size_t len) {\n"
    "    const uintptr_t line = CONFIG_CACHE_L1_CACHE_LINE_SIZE;\n"
    "    uintptr_t begin = (uintptr_t)data & ~(line - 1);\n"
    "    uintptr_t end = ((uintptr_t)data + len + line - 1) & ~(line - 1);\n"
    "    esp_cache_sync_ops_enter_critical_section();\n"
    "    cache_ll_l1_invalidate_icache_addr(CACHE_LL_ID_ALL, begin, end - begin);\n"
    "    esp_cache_sync_ops_exit_critical_section();\n"
    "    __asm__ volatile (\"fence.i\" ::: \"memory\");\n"
    "}\n"
    "#endif\n" % MARKER
)

SITES = (
    ("py/emitglue.c", STOCK_EMITGLUE, PATCHED_EMITGLUE),
    ("ports/esp32/mphalport.h", STOCK_HAL_H, PATCHED_HAL_H),
    ("ports/esp32/mphalport.c", STOCK_HAL_C, PATCHED_HAL_C),
)


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a stock site does not match exactly once."""
    texts = {}
    for rel, stock, _ in SITES:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    marked = [rel for rel in texts if MARKER in texts[rel]]
    if len(marked) == len(SITES):
        return "already"
    if marked:
        sys.exit("!! native-code-icache patch did not apply -- only %s carry the "
                 "marker; nothing written" % ", ".join(marked))
    for rel, stock, _ in SITES:
        n = texts[rel].count(stock)
        if n != 1:
            sys.exit("!! native-code-icache patch did not apply -- %s's stock "
                     "lines match %d times (they changed shape); nothing written"
                     % (rel, n))
    for rel, stock, patched in SITES:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel].replace(stock, patched))
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its "
                                    "py/emitglue.c and ports/esp32/mphalport.[ch] "
                                    "are what change)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/emitglue.c, ports/esp32/mphalport.[ch]: "
              "the P4's I-caches let go of new native code")


if __name__ == "__main__":
    main()
