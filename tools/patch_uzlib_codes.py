#!/usr/bin/env python3
"""A deflate code that names nothing ends the stream.

    python3 tools/patch_uzlib_codes.py <micropython checkout>

uzlib's `tinf_decode_symbol` answers UZLIB_DATA_ERROR, -3, where the bits read
are no code of the block's tree, and its caller holds a length or a distance
under the end of `lookup_table` alone. A distance of -3 read the memory three
entries ahead of the table for how many bits to take and what to add; a length
of -3 went into the output as a byte of the picture. Both are the end of a
damaged stream. native/moy_store/fuzz_img.c found it, over a picture; every
reader of a deflate stream (`deflate`, a package, a PNG) goes through it.

Applied by `moybyte_patch_uzlib_codes` in tools/esp32_build_lib.sh, by the
unix builds (Makefile) and the browser's (firmware/web_runner/build.sh), to
`lib/uzlib/tinflate.c`. All-or-nothing: each line must match exactly once or
nothing is written and the exit is non-zero. A tree carrying this version is
left as it is; one carrying another version is refused, naming the reset
(tools/patch_key.py). tests/test_uzlib_codes.py.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: no such code"

HUNKS = [
    ("lib/uzlib/tinflate.c", "a length",
     "        if (d->eof) {\n"
     "            return UZLIB_DATA_ERROR;\n"
     "        }\n"
     "\n"
     "        /* literal byte */\n",
     "        /* %s (tools/patch_uzlib_codes.py): under 0 */\n"
     "        if (d->eof || sym < 0) {\n"
     "            return UZLIB_DATA_ERROR;\n"
     "        }\n"
     "\n"
     "        /* literal byte */\n" % MARKER),
    ("lib/uzlib/tinflate.c", "a distance",
     "        if (dist >= 30) {\n",
     "        if (dist < 0 || dist >= 30) {\n"),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the reset a
    tree carrying another version needs."""
    path = os.path.join(mpy_dir, "lib", "uzlib", "tinflate.c")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state({"lib/uzlib/tinflate.c": text}, MARKER, k, mpy_dir, "uzlib codes patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = text.count(old)
        if n != 1:
            sys.exit("!! uzlib codes patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its lib/uzlib)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched lib/uzlib/tinflate.c: a deflate code that names nothing ends the stream")


if __name__ == "__main__":
    main()
