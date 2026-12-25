#!/usr/bin/env python3
"""A FAT volume's names are text: FatFS answers and takes them as UTF-8.

    python3 tools/patch_fatfs_names.py <micropython checkout>

oofatfs ships with its API in a code page (ffconf.h: FF_LFN_UNICODE 0, page
437). A name's characters outside that page cannot be answered: on FAT32
FatFS answers the entry's 8.3 alias (`_____~1.MP3`), on exFAT, which has no
alias, the name `?`, which nothing can open. A name inside the page comes
back in its bytes, which are not UTF-8, and a str made of them raises
UnicodeError in the middle of a listing. And a name the console writes
itself goes to the card with each UTF-8 byte read as a page 437 character,
so a computer shows it garbled.

With FF_LFN_UNICODE 2 the API is UTF-8 both ways, and every name FatFS
answers is valid UTF-8: the name itself, its alias where the name does not
fit FILINFO's 255 bytes (FF_LFN_BUF) or is damaged, or `?`. The code page
stays 437 and only makes and reads 8.3 aliases. FILINFO and the name's
working buffer keep their sizes.

Applied by `moybyte_patch_fatfs_names` in tools/esp32_build_lib.sh and by the
Makefile's unix build, to `lib/oofatfs/ffconf.h`. All-or-nothing: the hunk
must match exactly once or nothing is written and the exit is non-zero,
naming it. A tree already carrying this version is left as it is; VfsFat's
listing is stock under this patch, and a tree whose listing carries the
marker is another version.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: a FAT volume's names are UTF-8"

LISTING = "extmod/vfs_fat.c"

HUNKS = [
    ("lib/oofatfs/ffconf.h", "api",
     "#define FF_LFN_UNICODE  0\n",
     "// %s (tools/patch_fatfs_names.py).\n"
     "#define FF_LFN_UNICODE  2\n" % MARKER),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the reset a
    tree carrying another version needs."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    with open(os.path.join(mpy_dir, LISTING), encoding="utf-8") as fh:
        if os.path.basename(__file__) in fh.read():
            sys.exit("!! FAT names patch: %s in the tree at %s carries another version of "
                     "this patch: reset the tree to stock and build again -- git -C %s "
                     "checkout -- . -- every patcher applies from stock"
                     % (LISTING, mpy_dir, mpy_dir))
    if patch_key.state(texts, MARKER, k, mpy_dir, "FAT names patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! FAT names patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its oofatfs)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched lib/oofatfs/ffconf.h: FatFS answers and takes names as UTF-8")


if __name__ == "__main__":
    main()
