#!/usr/bin/env python3
"""Transcribe a Silead GSLX680 firmware table into the board's C array.

    python tools/gen_gsl_fw.py <esp_lcd_gsl3680.h> <out.c>

The GSL3680 has no flash: the host uploads its firmware over I2C after every
reset, and panel vendors publish that firmware as a C array of
`{offset, value}` pairs (`struct fw_data GSLX680_FW[]`): pages, each a page
select (offset 0xF0) and the 32 words of offsets 0x00..0x7C in order. This
emits those pages, each its number then its words little-endian (PAGE bytes),
raw-deflated under zopfli in one `const uint8_t` array, which the board inflates
with the image's uzlib (native/moy_input/moy_input_task.c) for the kernel's
driver (native/moy_input/moy_touchdev.c) to upload. A table of any other shape
is refused. Run once per panel; the output is checked in beside the board,
which names it in mpconfigboard.h (MOY_INPUT_TOUCH_FW).
"""

import re
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

DOC = """// The Silead GSL3680 firmware for %(panel)s.
//
// The GSL3680 is a RAM-loaded touch controller: it has no flash of its own, so
// the kernel's driver (native/moy_input/moy_touchdev.c) uploads this over I2C
// after every reset. The table is the panel vendor's, transcribed by
// tools/gen_gsl_fw.py from the GSLX680_FW[] array in the factory demo Guition
// publishes for this exact glass (esp_lcd_gsl3680.h; provenance in
// THIRD_PARTY.md). It is PANEL-specific -- the sensor geometry is in here -- so
// it lives in the board tree, not beside the driver.
//
// Format: %(pages)d pages of 129 bytes, raw-deflated (%(n)d bytes inflated): a
// page's number, which the driver writes to the page select 0xF0 as one byte,
// then the 32-bit words of offsets 0x00..0x7C little-endian, each written as
// four. %(name)s_PAGES is the count, inflated by moy_input_task.c.

#include <stddef.h>
#include <stdint.h>

const uint8_t %(name)s[] = {
%(lines)s
};
const size_t %(name)s_LEN = sizeof(%(name)s);
const size_t %(name)s_PAGES = %(pages)d;
"""

PAGE = 129                          # the page's number, then its 32 words
PAGE_SEL = 0xF0


def transcribe(header_text):
    """The table's (offset, value) pairs."""
    i = header_text.index("GSLX680_FW[] = {")
    return [(int(o, 16), int(v, 16)) for o, v in re.findall(
        r"\{\s*0x([0-9a-fA-F]+)\s*,\s*0x([0-9a-fA-F]+)\s*\}", header_text[i:])]


def pages(entries):
    """`entries` as pages: each select's number, then its 32 words."""
    out = bytearray()
    for i in range(0, len(entries), 33):
        sel, words = entries[i], entries[i + 1:i + 33]
        if sel[0] != PAGE_SEL or sel[1] > 0xFF or [o for o, _ in words] != list(range(0, 128, 4)):
            raise SystemExit("gen_gsl_fw: entry %d is not a page select and its 32 words" % i)
        out.append(sel[1])
        out += b"".join(struct.pack("<I", v) for _, v in words)
    return bytes(out)


def deflate(data):
    """`data` raw-deflated under zopfli (tools/zopfli_gz.py's passes): its zlib
    stream without the two-byte header and the Adler-32."""
    import zopfli.zlib
    from zopfli_gz import ITERATIONS, SPLITS
    out = zopfli.zlib.compress(data, numiterations=ITERATIONS, blocksplittingmax=SPLITS)[2:-4]
    assert zlib.decompress(out, -15) == data, "zopfli's stream does not inflate to its input"
    return out


def render(paged, panel, name="moy_gsl_fw"):
    blob = deflate(paged)
    lines = []
    for k in range(0, len(blob), 15):
        chunk = blob[k:k + 15]
        lines.append("    " + " ".join("0x%02x," % c for c in chunk))
    return DOC % {"panel": panel, "pages": len(paged) // PAGE, "n": len(paged),
                  "lines": "\n".join(lines), "name": name}


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    paged = pages(transcribe(Path(argv[1]).read_text(encoding="utf-8", errors="replace")))
    text = render(paged, 'the Guition JC8012P4A1C\'s 10.1" glass')
    Path(argv[2]).write_text(text, encoding="utf-8")
    print("%s: %d pages, %d bytes inflated" % (argv[2], len(paged) // PAGE, len(paged)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
