#!/usr/bin/env python3
"""A Python cart's machine code goes to PSRAM and runs from there.

    python3 tools/patch_native_code_psram.py <micropython checkout>

The esp32 port commits every function the native emitter compiles
(`esp_native_code_commit`, ports/esp32/main.c) into MALLOC_CAP_EXEC memory,
which on an ESP32-S3 is internal SRAM. The auto-native compile of a Python
cart puts its whole program there: 26.7 KiB for Moy's Jump, 55.7 KiB for
Letter Blitz. Internal SRAM is also where the radio's buffers, lwIP and every
FreeRTOS object live, and with Wi-Fi up on the Guition S3 that compile took
its free internal SRAM down to 1.3 KiB.

The ESP32-S3 can run code from PSRAM: one MMU table serves both of its cache
buses, so a PSRAM page mapped at D-bus address 0x3C000000 + X is the same
page at I-bus address 0x42000000 + X (`mmu_ll_entry_id_to_vaddr_base`). The
patched commit takes a PSRAM block, writes the code through the D-bus
address, writes the D-cache back (`esp_cache_msync` C2M), drops whatever the
I-cache held at the I-bus address (M2C), and hands the emitter the I-bus
address to run. The block is aligned to, and padded to, the larger of the two
caches' lines, so those two cache operations touch no other block's lines.
Before each commit both ends of the I-bus range are checked to resolve to
the D-bus range's physical pages (`esp_mmu_vaddr_to_paddr`).

The xtensawin emitter keeps a function's prelude apart from its machine code
(MICROPY_EMIT_NATIVE_PRELUDE_SEPARATE_FROM_MACHINE_CODE), so the only data
read from the block is the L32R literal pool, a 32-bit load the I-bus serves:
the image's own flash code keeps its literals beside it the same way.

A board that takes this keeps none of its native code in internal SRAM: a
PSRAM block that cannot be had raises MemoryError like any failed commit, and
the cart loader runs that cart's bytecode (`Player._native_fail`).

An ESP32-P4 needs none of this: its port defines no commit
(`SOC_CPU_IDRAM_SPLIT_USING_PMP` without the split), so the code stays where
the emitter assembled it, in the gc heap, which is PSRAM there.

Applied by `moybyte_patch_native_code_psram` in tools/esp32_build_lib.sh, to
`ports/esp32/main.c`. All-or-nothing: the stock commit must match exactly once
or nothing is written and the exit is non-zero. A tree already carrying the
marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: native code in PSRAM, run through the I-bus"
FILE = "ports/esp32/main.c"

STOCK = (
    "void *esp_native_code_commit(void *buf, size_t len, void *reloc) {\n"
    "    len = (len + 3) & ~3;\n"
    "    size_t len_node = sizeof(native_code_node_t) + len;\n"
    "    native_code_node_t *node = heap_caps_malloc(len_node, MALLOC_CAP_EXEC);\n"
    "    #if CONFIG_IDF_TARGET_ESP32S2\n"
    "    // Workaround for ESP-IDF bug https://github.com/espressif/esp-idf/issues/14835\n"
    "    if (node != NULL && !esp_ptr_executable(node)) {\n"
    "        free(node);\n"
    "        node = NULL;\n"
    "    }\n"
    "    #endif // CONFIG_IDF_TARGET_ESP32S2\n"
    "    if (node == NULL) {\n"
    "        m_malloc_fail(len_node);\n"
    "    }\n"
    "    node->next = native_code_head;\n"
    "    native_code_head = node;\n"
    "    void *p = node->data;\n"
    "    if (reloc) {\n"
    "        mp_native_relocate(reloc, buf, (uintptr_t)p);\n"
    "    }\n"
    "    memcpy(p, buf, len);\n"
    "    return p;\n"
    "}\n"
)

PATCHED = (
    "// %s (tools/patch_native_code_psram.py).\n"
    "#if !(CONFIG_IDF_TARGET_ESP32S3 && CONFIG_SPIRAM)\n"
    "#error \"native code in PSRAM is the ESP32-S3's I-bus alias of a PSRAM page: this target has none\"\n"
    "#endif\n"
    "#include \"esp_cache.h\"\n"
    "#include \"esp_mmu_map.h\"\n"
    "#include \"soc/ext_mem_defs.h\"\n"
    "\n"
    "#define MOY_CODE_LINE (CONFIG_ESP32S3_DATA_CACHE_LINE_SIZE > CONFIG_ESP32S3_INSTRUCTION_CACHE_LINE_SIZE \\\n"
    "    ? CONFIG_ESP32S3_DATA_CACHE_LINE_SIZE : CONFIG_ESP32S3_INSTRUCTION_CACHE_LINE_SIZE)\n"
    "\n"
    "// The I-bus address of the D-bus range [d, d + n), or NULL where an end of it\n"
    "// does not resolve to the same physical page through both buses.\n"
    "static void *moy_code_ibus(void *d, size_t n) {\n"
    "    uintptr_t i = (uintptr_t)d - SOC_DRAM0_CACHE_ADDRESS_LOW + SOC_IRAM0_CACHE_ADDRESS_LOW;\n"
    "    size_t ends[2] = {0, n - 1};\n"
    "    for (int k = 0; k < 2; k++) {\n"
    "        esp_paddr_t pd, pi;\n"
    "        mmu_target_t td, ti;\n"
    "        if (esp_mmu_vaddr_to_paddr((uint8_t *)d + ends[k], &pd, &td) != ESP_OK\n"
    "            || esp_mmu_vaddr_to_paddr((void *)(i + ends[k]), &pi, &ti) != ESP_OK\n"
    "            || pd != pi || td != ti) {\n"
    "            return NULL;\n"
    "        }\n"
    "    }\n"
    "    return (void *)i;\n"
    "}\n"
    "\n"
    "void *esp_native_code_commit(void *buf, size_t len, void *reloc) {\n"
    "    len = (len + 3) & ~3;\n"
    "    size_t len_node = (sizeof(native_code_node_t) + len + MOY_CODE_LINE - 1) & ~(size_t)(MOY_CODE_LINE - 1);\n"
    "    native_code_node_t *node = heap_caps_aligned_alloc(MOY_CODE_LINE, len_node, MALLOC_CAP_SPIRAM);\n"
    "    if (node == NULL) {\n"
    "        m_malloc_fail(len_node);\n"
    "    }\n"
    "    native_code_node_t *inode = moy_code_ibus(node, len_node);\n"
    "    if (inode == NULL) {\n"
    "        heap_caps_free(node);\n"
    "        m_malloc_fail(len_node);\n"
    "    }\n"
    "    node->next = native_code_head;\n"
    "    native_code_head = node;\n"
    "    void *p = inode->data;\n"
    "    if (reloc) {\n"
    "        mp_native_relocate(reloc, buf, (uintptr_t)p);\n"
    "    }\n"
    "    memcpy(node->data, buf, len);\n"
    "    if (esp_cache_msync(node, len_node, ESP_CACHE_MSYNC_FLAG_DIR_C2M) != ESP_OK\n"
    "        || esp_cache_msync(inode, len_node, ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_TYPE_INST) != ESP_OK) {\n"
    "        // Linked already: the next free_all gives it back.\n"
    "        m_malloc_fail(len_node);\n"
    "    }\n"
    "    return p;\n"
    "}\n" % MARKER
)


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when the stock commit does not match exactly once."""
    path = os.path.join(mpy_dir, FILE)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if MARKER in text:
        return "already"
    n = text.count(STOCK)
    if n != 1:
        sys.exit("!! native-code-psram patch did not apply -- %s's "
                 "esp_native_code_commit matches %d times (the stock lines changed "
                 "shape); nothing written" % (FILE, n))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(STOCK, PATCHED))
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its "
                                    "ports/esp32/main.c is what changes)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched ports/esp32/main.c: native code in PSRAM, run through the I-bus")


if __name__ == "__main__":
    main()
