#!/usr/bin/env python3
"""The firmware's qstr pools are sorted by hash, and searched by it.

    python3 tools/patch_qstr_hash_order.py <micropython checkout>

Every str the interpreter makes (a concatenation, a `%`, a slice, a name out
of a directory listing, a key out of a JSON file, an identifier a cart's
source holds) asks `qstr_find_strn` whether the text is interned already. The
answer is mostly no, and stock pays for a no in full: the console's frozen
pool holds some 19,000 strings sorted by their text, so the search bisects it
with `strncmp`, two reads far apart in flash (the pointer, then the string) a
step, and does it again in the C build's own pool. A PC profile of a Guition
S3 (moy_prof, 2026-12-25) put a tenth of opening Files there.

Both ROM pools carry each string's 16-bit hash beside it. The patch writes
the pools in the hash's order and searches the hashes alone: the first steps
aim at where the wanted hash lies between the bounds, since hashes are spread
evenly, and the rest halve what is left. A text that is not interned is
settled in a few cache lines of one array and reads no string. No RAM, and
the pools keep their size. The static pool, whose order is part of the .mpy
format, and the pools made at run time are read in order, as in stock.

A pool sorted this way says 2 in `is_sorted`; a frozen_content.c left from
before the patch says 1 and is read in order, which is slow and still right.
A build whose qstrs carry no hash (mpy-cross) keeps stock's order and search.

Applied by `moybyte_patch_qstr_hash_order` in tools/esp32_build_lib.sh, by
firmware/web_runner/build.sh and by `make unix-micropython`, to py/qstr.c,
py/qstr.h, py/makeqstrdata.py, py/mkrules.cmake and tools/mpy-tool.py.
All-or-nothing: each hunk must match exactly once or nothing is written and
the exit is non-zero. A tree already carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the ROM pools are sorted by hash"

# (file, stock, patched)
HUNKS = (
    ("py/qstr.h",
     "    size_t total_prev_len : (8 * sizeof(size_t) - 1);\n"
     "    size_t is_sorted : 1;\n",
     "    size_t total_prev_len : (8 * sizeof(size_t) - 2);\n"
     "    size_t is_sorted : 2; // %s (2)\n" % MARKER),
    ("py/qstr.c",
     "    MP_QSTRnumber_of_static,\n"
     "    true,               // is_sorted\n",
     "    MP_QSTRnumber_of_static,\n"
     "    2,                  // is_sorted, by hash\n"),
    ("py/qstr.c",
     "    // search pools for the data\n"
     "    for (const qstr_pool_t *pool = MP_STATE_VM(last_pool); pool != NULL; pool = pool->prev) {\n"
     "        size_t low = 0;\n",

     "    // search pools for the data\n"
     "    for (const qstr_pool_t *pool = MP_STATE_VM(last_pool); pool != NULL; pool = pool->prev) {\n"
     "        #if MICROPY_QSTR_BYTES_IN_HASH\n"
     "        // %s (tools/patch_qstr_hash_order.py):\n"
     "        // `at` becomes the first entry whose hash is not below str_hash. The\n"
     "        // hashes in [at, high) lie in [below, above], and are spread evenly.\n"
     "        const qstr_hash_t *hashes = pool->hashes;\n"
     "        const bool by_hash = pool->is_sorted == 2;\n"
     "        size_t at = 0;\n"
     "        if (by_hash) {\n"
     "            size_t high = pool->len;\n"
     "            size_t below = 0;\n"
     "            size_t above = (size_t)1 << (8 * MICROPY_QSTR_BYTES_IN_HASH);\n"
     "            for (size_t step = 0; at < high; step++) {\n"
     "                size_t mid = (at + high) / 2;\n"
     "                if (step < 6) {\n"
     "                    mid = MIN(high - 1, at + (str_hash - below) * (high - at) / (above - below));\n"
     "                }\n"
     "                if (hashes[mid] < str_hash) {\n"
     "                    at = mid + 1;\n"
     "                    below = hashes[mid];\n"
     "                } else {\n"
     "                    high = mid;\n"
     "                    above = hashes[mid];\n"
     "                }\n"
     "            }\n"
     "        }\n"
     "        for (; at < pool->len; at++) {\n"
     "            if (hashes[at] == str_hash) {\n"
     "                if (pool->lengths[at] == str_len\n"
     "                    && memcmp(pool->qstrs[at], str, str_len) == 0) {\n"
     "                    return pool->total_prev_len + at;\n"
     "                }\n"
     "            } else if (by_hash) {\n"
     "                break;\n"
     "            }\n"
     "        }\n"
     "        #else\n"
     "        size_t low = 0;\n" % MARKER),
    ("py/qstr.c",
     "                return pool->total_prev_len + at;\n"
     "            }\n"
     "        }\n"
     "    }\n",
     "                return pool->total_prev_len + at;\n"
     "            }\n"
     "        }\n"
     "        #endif\n"
     "    }\n"),
    ("py/makeqstrdata.py",
     "    # add remaining qstrs to the sorted (by value) pool (unless they're in\n"
     "    # unsorted_qstr_list, in which case add them to the unsorted pool)\n"
     "    for ident, qstr in sorted(qstrs.values(), key=lambda x: x[1]):\n",
     "    # add remaining qstrs to the sorted pool (unless they're in\n"
     "    # unsorted_qstr_list, in which case add them to the unsorted pool)\n"
     "    # %s\n"
     "    for ident, qstr in sorted(\n"
     "        qstrs.values(),\n"
     "        key=lambda x: (cfg_bytes_hash and compute_hash(bytes_cons(x[1], \"utf8\"), cfg_bytes_hash), x[1]),\n"
     "    ):\n" % MARKER),
    ("tools/mpy-tool.py",
     "    # Sort by string value (because this is a sorted pool).\n"
     "    new = sorted(new.values(), key=lambda x: x[2])\n",
     "    # %s\n"
     "    new = sorted(\n"
     "        new.values(),\n"
     "        key=lambda x: (\n"
     "            config.MICROPY_QSTR_BYTES_IN_HASH\n"
     "            and qstrutil.compute_hash(x[3], config.MICROPY_QSTR_BYTES_IN_HASH),\n"
     "            x[2],\n"
     "        ),\n"
     "    )\n" % MARKER),
    ("tools/mpy-tool.py",
     "    print(\"    true, // is_sorted\")\n",
     "    print(\"    2, // is_sorted, by hash\")\n"),
    # the CMake build remakes the header when the script that writes it moves,
    # as the make one does
    ("py/mkrules.cmake",
     "    DEPENDS ${MICROPY_QSTRDEFS_PREPROCESSED}\n",
     "    DEPENDS ${MICROPY_QSTRDEFS_PREPROCESSED} ${MICROPY_PY_DIR}/makeqstrdata.py\n"),
)


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a stock hunk does not match exactly once."""
    texts = {}
    for name, _stock, _patched in HUNKS:
        if name not in texts:
            with open(os.path.join(mpy_dir, name), encoding="utf-8") as fh:
                texts[name] = fh.read()
    if MARKER in texts["py/qstr.c"]:
        return "already"
    for i, (name, stock, patched) in enumerate(HUNKS):
        n = texts[name].count(stock)
        if n != 1:
            sys.exit("!! qstr hash-order patch did not apply -- hunk %d matches %d times "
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
        print("== patched the qstr pools: sorted by hash, searched by it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
