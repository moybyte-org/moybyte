#!/usr/bin/env python3
"""A map lookup finds a name's hash in internal RAM.

    python3 tools/patch_qstr_hash_near.py <micropython checkout>

A lookup the cache of positions does not answer hashes its key, and every
method call is one: `self.paint()` misses the instance's members before it
meets its class. A name's hash lies beside its text: `qstr_hash` walks the
pools made at run time (PSRAM) down to the firmware's, whose some 19,000
hashes are in flash, where one frame's names lie far apart. On an ESP32-P4 a
page's scroll asks some 3,600 lookups a frame, and a PC profile
(tools/prof_sample.py, elecrow_p4, 2026-12-31) put 1.1 ms of its 17 in the
walk and the wait for that one read.

The patch keeps the last hashes read in a table of MOY_QSTR_HASHES places,
indexed by the name's number: the hash, and a byte that says whose it is.
py/map.c reads it first and asks `qstr_hash` for the rest; both run under the
GIL. A board sets the number of places in its mpconfigboard.h, a power of two,
three bytes each; without one there is no table and the lookup is stock's. `qstr_init` empties it: a restart numbers the
names made at run time anew.

Applied by `moybyte_patch_qstr_hash_near` in tools/esp32_build_lib.sh and by
`make unix-micropython`, to py/map.c, py/qstr.c and py/qstr.h. All-or-nothing:
each hunk must match exactly once or nothing is written and the exit is
non-zero. A tree already carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the last hashes read"

# (file, stock, patched)
HUNKS = (
    ("py/qstr.h",
     "mp_uint_t qstr_hash(qstr q);\n",

     "mp_uint_t qstr_hash(qstr q);\n"
     "\n"
     "// %s (tools/patch_qstr_hash_near.py), and\n"
     "// whose each is, 0xff nobody's. MOY_QSTR_HASHES is the board's.\n"
     "#ifndef MOY_QSTR_HASHES\n"
     "#define MOY_QSTR_HASHES (0)\n"
     "#endif\n"
     "#if MOY_QSTR_HASHES && MICROPY_QSTR_BYTES_IN_HASH\n"
     "extern uint16_t moy_qstr_hashes[MOY_QSTR_HASHES];\n"
     "extern uint8_t moy_qstr_whose[MOY_QSTR_HASHES];\n"
     "static inline mp_uint_t moy_qstr_hash(qstr q) {\n"
     "    size_t at = q %% MOY_QSTR_HASHES, whose = q / MOY_QSTR_HASHES;\n"
     "    if (moy_qstr_whose[at] == whose) {\n"
     "        return moy_qstr_hashes[at];\n"
     "    }\n"
     "    mp_uint_t hash = qstr_hash(q);\n"
     "    if (whose < 0xff) {\n"
     "        moy_qstr_hashes[at] = (uint16_t)hash;\n"
     "        moy_qstr_whose[at] = (uint8_t)whose;\n"
     "    }\n"
     "    return hash;\n"
     "}\n"
     "#else\n"
     "#define moy_qstr_hash(q) qstr_hash(q)\n"
     "#endif\n" % MARKER),
    ("py/qstr.c",
     "void qstr_init(void) {\n",

     "#if MOY_QSTR_HASHES && MICROPY_QSTR_BYTES_IN_HASH\n"
     "MP_STATIC_ASSERT((MOY_QSTR_HASHES & (MOY_QSTR_HASHES - 1)) == 0);\n"
     "MP_STATIC_ASSERT(MICROPY_QSTR_BYTES_IN_HASH <= 2);\n"
     "uint16_t moy_qstr_hashes[MOY_QSTR_HASHES];\n"
     "uint8_t moy_qstr_whose[MOY_QSTR_HASHES];\n"
     "#endif\n"
     "\n"
     "void qstr_init(void) {\n"
     "    #if MOY_QSTR_HASHES && MICROPY_QSTR_BYTES_IN_HASH\n"
     "    memset(moy_qstr_whose, 0xff, sizeof(moy_qstr_whose)); // the names made at run time are numbered anew\n"
     "    #endif\n"),
    ("py/map.c",
     "        hash = qstr_hash(MP_OBJ_QSTR_VALUE(index));\n",
     "        hash = moy_qstr_hash(MP_OBJ_QSTR_VALUE(index));\n"),
)


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a stock hunk does not match exactly once."""
    texts = {}
    for name, _stock, _patched in HUNKS:
        if name not in texts:
            with open(os.path.join(mpy_dir, name), encoding="utf-8") as fh:
                texts[name] = fh.read()
    if MARKER in texts["py/qstr.h"]:
        return "already"
    for i, (name, stock, patched) in enumerate(HUNKS):
        n = texts[name].count(stock)
        if n != 1:
            sys.exit("!! qstr hash-near patch did not apply -- hunk %d matches %d times "
                     "in %s (the stock lines changed shape); nothing written" % (i + 1, n, name))
        texts[name] = texts[name].replace(stock, patched)
    for name, text in texts.items():
        with open(os.path.join(mpy_dir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/map.c: a lookup finds a name's hash in RAM")
    return 0


if __name__ == "__main__":
    sys.exit(main())
