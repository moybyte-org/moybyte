#!/usr/bin/env python3
"""lwIP's TCP control blocks are fixed slots, not heap blocks made at each SYN.

    python3 tools/patch_lwip_pcb_pool.py <micropython checkout>

ESP-IDF's lwIP serves every memp pool from the heap (lwipopts.h hard-codes
MEMP_MEM_MALLOC 1; no Kconfig option turns it off, and turning it off for
all pools would make every pool, pbufs and segments among them, static at
its full count). A TCP connection's control block (`struct tcp_pcb`, 208
bytes on the C3) is made at its SYN, from the tcpip task, wherever the heap
then stands, and lives until 2 MSL after the connection closes: on a board
without PSRAM, where WiFi, lwIP and the native tier share one internal
heap, one made while a session's buffers were open sat in the middle of the
free run those buffers left, halving the largest block for as long as its
connection lived (a heap walk with an allocation hook, 2026-11-28).

The esp32 port already wraps memp_malloc and memp_free (ports/esp32/
lwip_patch.c) to hold the TCP pcbs to MEMP_NUM_TCP_PCB. The patch keeps that
limit and serves it from MEMP_NUM_TCP_PCB fixed slots instead of blocks the
heap makes at each SYN: a full pool is the limit's NULL as before, after which
tcp_alloc takes a TIME_WAIT pcb back as stock lwIP does. Every other pool
goes to lwIP as it did. Every board takes it (owner, 2026-11-28).

The slots live where the board's lwIP blocks do. Where those are internal
(the C3, the P4s) the slots are internal .bss. Where lwIP's blocks are
PSRAM's (CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP, the S3s) the slots are one
block made at the start, before app_main (a constructor), with the caps
lwIP's own blocks take (lwipopts.h's mem_clib_calloc: PSRAM first), so they
cost no internal RAM. Not PSRAM's .bss or no-init segment
(EXT_RAM_BSS_ATTR, EXT_RAM_NOINIT_ATTR): ESP-IDF refuses
CONFIG_SPIRAM_IGNORE_NOTFOUND beside either option, and without it the WiFi
and lwIP Kconfig defaults turn to their PSRAM-only profile (static and
cached TX buffers, no out-of-order pbufs); on the T-Deck, BLE then did not
start beside WiFi (2026-11-28). The .bss option also moves lwIP's and the
WiFi driver's own .bss, which the S3s declined (.claude/rules/boards.md).

Applied by `moybyte_patch_lwip_pcb_pool` in tools/esp32_build_lib.sh, to
`ports/esp32/lwip_patch.c`. All-or-nothing: every hunk must match exactly
once or nothing is written and the exit is non-zero. A file already carrying
the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the TCP pcb slots"
FILE = "ports/esp32/lwip_patch.c"

HUNKS = (
    ('#include "lwip/memp.h"\n',
     '#include "lwip/memp.h"\n'
     '#include "lwip/sys.h"\n'
     '#include "lwip/tcp.h"\n'
     '#include "esp_heap_caps.h"\n'),
    ("static unsigned active_tcp_pcbs;\n",
     "// %s (tools/patch_lwip_pcb_pool.py): the limit's\n"
     "// MEMP_NUM_TCP_PCB pcbs are fixed slots, so no connection's\n"
     "// control block is made in the heap where a session's work left it.\n"
     "// They live where lwIP's blocks do: one block made before app_main\n"
     "// with lwIP's own caps (lwipopts.h's mem_clib_calloc) where those are\n"
     "// PSRAM's, internal .bss elsewhere.\n"
     "#ifdef CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP\n"
     "static struct tcp_pcb *moy_tcp_pcbs;\n"
     "__attribute__((constructor)) static void moy_tcp_pcbs_make(void) {\n"
     "    moy_tcp_pcbs = heap_caps_calloc_prefer(MEMP_NUM_TCP_PCB, sizeof(struct tcp_pcb), 2,\n"
     "        MALLOC_CAP_DEFAULT | MALLOC_CAP_SPIRAM, MALLOC_CAP_DEFAULT | MALLOC_CAP_INTERNAL);\n"
     "    assert(moy_tcp_pcbs != NULL);\n"
     "}\n"
     "#else\n"
     "static struct tcp_pcb moy_tcp_pcbs[MEMP_NUM_TCP_PCB];\n"
     "#endif\n"
     "static u8_t moy_tcp_used[MEMP_NUM_TCP_PCB];\n" % MARKER),
    ("    if (active_tcp_pcbs >= MEMP_NUM_TCP_PCB) {\n"
     "        return NULL;\n"
     "    }\n"
     "\n"
     "    void *res = __real_memp_malloc(MEMP_TCP_PCB);\n"
     "    if (res != NULL) {\n"
     "        ++active_tcp_pcbs;\n"
     "    }\n"
     "    return res;\n",
     "    void *res = NULL;\n"
     "    SYS_ARCH_DECL_PROTECT(lev);\n"
     "    SYS_ARCH_PROTECT(lev);\n"
     "    for (unsigned i = 0; i < MEMP_NUM_TCP_PCB; i++) {\n"
     "        if (!moy_tcp_used[i]) {\n"
     "            moy_tcp_used[i] = 1;\n"
     "            res = &moy_tcp_pcbs[i];\n"
     "            break;\n"
     "        }\n"
     "    }\n"
     "    SYS_ARCH_UNPROTECT(lev);\n"
     "    return res;\n"),
    ("    __real_memp_free(type, mem);\n"
     "    if (type == MEMP_TCP_PCB && mem != NULL) {\n"
     "        assert(active_tcp_pcbs);\n"
     "        --active_tcp_pcbs;\n"
     "    }\n",
     "    if (type != MEMP_TCP_PCB) {\n"
     "        __real_memp_free(type, mem);\n"
     "        return;\n"
     "    }\n"
     "    if (mem == NULL) {\n"
     "        return;\n"
     "    }\n"
     "    size_t i = (size_t)((struct tcp_pcb *)mem - moy_tcp_pcbs);\n"
     "    assert(i < MEMP_NUM_TCP_PCB && moy_tcp_used[i]);\n"
     "    SYS_ARCH_DECL_PROTECT(lev);\n"
     "    SYS_ARCH_PROTECT(lev);\n"
     "    moy_tcp_used[i] = 0;\n"
     "    SYS_ARCH_UNPROTECT(lev);\n"),
)


def patch_text(text):
    """The patched source, or SystemExit naming the hunk that does not match
    exactly once."""
    for i, (stock, patched) in enumerate(HUNKS):
        n = text.count(stock)
        if n != 1:
            sys.exit("!! lwIP TCP pcb slot patch did not apply -- hunk %d "
                     "matches %d times in %s (the port's memp wrap changed "
                     "shape); nothing written" % (i, n, FILE))
        text = text.replace(stock, patched)
    return text


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a hunk does not match exactly once."""
    path = os.path.join(mpy_dir, FILE)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if MARKER in text:
        return "already"
    text = patch_text(text)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch "
                                    "(its ports/esp32 is what changes)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched %s: the TCP pcbs are slots made with the image" % FILE)


if __name__ == "__main__":
    main()
