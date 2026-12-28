#!/usr/bin/env python3
"""ESP-Hosted's copy of each received network frame lives in PSRAM, not in
internal SRAM, and its transport's buffers start on the chip's cache line.

    python3 tools/patch_hosted_rx_psram.py <micropython checkout>

On a P4 the radio is a C6 over SDIO, and lwIP runs on the host. The
espressif/esp_hosted component's SDIO transport copies every frame the C6
hands it for the station or the AP into a block from plain malloc, which at
a frame's size is internal SRAM, and passes that block to lwIP, which holds
it until the socket's reader takes the bytes. With a 65534-byte TCP window, a
download its reader drains slowly queues a whole window of these blocks. On
the Waveshare P4, the boot's fetch of the release index (51 KB, the
browser-console add-on step) held 56 KB of internal SRAM while the connection
was open. That took the boot's internal low water from about 195 KB down to
140 KB, and the split it left took the largest block from 172 KB to 160 KB.
CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP does not reach this block, because the
transport, not lwIP, allocates it.

The patch takes the copy from PSRAM, and from internal SRAM only where PSRAM
has no room. The block goes to lwIP's task and the socket's reader, never to
an interrupt, and free() returns it to either heap.

The transport's buffers, which the SDIO host's DMA fills and drains, are
aligned to 64 bytes by a constant of the component's port. A P4's image is
linked for a 128-byte line (native/moy_kernel/moy_l2.c), which a game's start
has, and a buffer that shares its line with other data loses one of the two
at the cache's write-back. The constant becomes the configured line.

The pool a station's and an access point's outgoing frames lie in has blocks
of 1600 bytes, 25 lines of 64 and 12.5 of 128: at a 128-byte line every second
block starts in the middle of one, the SDIO host refuses it
(ESP_ERR_INVALID_ARG, 258), and ESP-Hosted restarts the console as soon as two
frames wait at once. The block becomes whole lines.

Applied by `moybyte_patch_hosted_rx_psram` in tools/esp32_build_lib.sh to the
component manager's copy,
`ports/esp32/managed_components/espressif__esp_hosted/host/drivers/transport/sdio/sdio_drv.c`,
once the build's submodules step has fetched it. All-or-nothing: every hunk
must match exactly once or nothing is written and the exit is non-zero. A
file already carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: a received frame's copy in PSRAM"
FILE = ("ports/esp32/managed_components/espressif__esp_hosted/host/drivers/"
        "transport/sdio/sdio_drv.c")

HUNKS = (
    ('\t\t\t\t/* TODO : Need to abstract heap_caps_malloc */\n'
     '\t\t\t\tuint8_t * copy_payload = (uint8_t *)g_h.funcs->_h_malloc(buf_handle->payload_len);\n',
     '\t\t\t\t/* %s, which lwIP holds until the\n'
     '\t\t\t\t * socket is read (tools/patch_hosted_rx_psram.py) */\n'
     '\t\t\t\tuint8_t * copy_payload = (uint8_t *)heap_caps_malloc_prefer(buf_handle->payload_len, 2,\n'
     '\t\t\t\t\t\tMALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);\n'
     % MARKER),
    ('#include "string.h"\n#include "sdio_drv.h"\n',
     '#include "string.h"\n#include "esp_heap_caps.h"\n#include "sdio_drv.h"\n'),
)

LINE_FILE = ("ports/esp32/managed_components/espressif__esp_hosted/host/port/esp/"
             "freertos/include/port_esp_hosted_host_os.h")
LINE_HUNK = ("#define HOSTED_MEM_ALIGNMENT_64     64\n",
             "#define HOSTED_MEM_ALIGNMENT_64     CONFIG_CACHE_L2_CACHE_LINE_SIZE /* Moybyte */\n")

POOL_FILE = ("ports/esp32/managed_components/espressif__esp_hosted/host/drivers/"
             "transport/transport_drv.c")
POOL_HUNK = ("\t\t\t.block_size = ESP_TRANSPORT_MAX_BUF_SIZE,\n",
             "\t\t\t/* Moybyte: whole cache lines */\n"
             "\t\t\t.block_size = (ESP_TRANSPORT_MAX_BUF_SIZE + HOSTED_MEM_ALIGNMENT_64 - 1)\n"
             "\t\t\t\t/ HOSTED_MEM_ALIGNMENT_64 * HOSTED_MEM_ALIGNMENT_64,\n")

# The files one line's sense changes in: (the file, the hunk, what a refusal names).
ONES = ((LINE_FILE, LINE_HUNK, "its buffers' alignment"),
        (POOL_FILE, POOL_HUNK, "its frame pool's block"))


def patch_text(text):
    """The patched source, or SystemExit naming the hunk that does not match
    exactly once."""
    for i, (stock, patched) in enumerate(HUNKS):
        n = text.count(stock)
        if n != 1:
            sys.exit("!! ESP-Hosted RX PSRAM patch did not apply -- hunk %d "
                     "matches %d times in %s (the component changed shape); "
                     "nothing written" % (i, n, FILE))
        text = text.replace(stock, patched)
    return text


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a hunk does not match exactly once."""
    path = os.path.join(mpy_dir, FILE)
    if not os.path.isfile(path):
        sys.exit("!! ESP-Hosted RX PSRAM patch: %s is not there (the component "
                 "manager has not fetched espressif/esp_hosted)" % path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    ones = []
    for name, hunk, what in ONES:
        with open(os.path.join(mpy_dir, name), encoding="utf-8") as fh:
            body = fh.read()
        if body.count(hunk[0]) + body.count(hunk[1]) != 1:
            sys.exit("!! ESP-Hosted RX PSRAM patch did not apply -- %s names %s another way "
                     "(the component changed shape); nothing written" % (name, what))
        ones.append((name, hunk, body))
    if MARKER in text and all(hunk[1] in body for _name, hunk, body in ones):
        return "already"
    if MARKER not in text:
        text = patch_text(text)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    for name, hunk, body in ones:
        with open(os.path.join(mpy_dir, name), "w", encoding="utf-8") as fh:
            fh.write(body.replace(*hunk))
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout whose managed "
                                    "esp_hosted component is patched")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched %s: a received frame's copy is PSRAM, a buffer starts on a cache line" % FILE)


if __name__ == "__main__":
    main()
