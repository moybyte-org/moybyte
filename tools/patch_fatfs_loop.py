#!/usr/bin/env python3
"""A FAT folder whose cluster chain comes round on itself ends with an error.

    python3 tools/patch_fatfs_loop.py <micropython checkout>

FatFS follows a folder's chain in the allocation table until it ends or the
folder has its greatest size: 2 MB on FAT32, 256 MB on exFAT. A damaged card
can lead a chain back to a cluster it has been at. A listing then gives the
same entries over and over, 65,536 on FAT32 and 8 million on exFAT, and a
lookup reads as many, with the card's volume held: minutes for a console.

A folder read now remembers one cluster of the chain, a later one each time
the steps since have doubled (Brent's cycle finding), so a chain that comes
round meets it within a few times its length, and the read answers
FR_INT_ERR, an OSError EIO that `os.listdir` raises too
(tools/patch_listing_error.py). It costs 12 bytes an open folder and a
comparison a cluster.

A file's chain needs none of this: a read ends at the file's size, and a
removal frees each cluster as it passes, which ends it on its own trail.

Applied by `moybyte_patch_fatfs_loop` in tools/esp32_build_lib.sh and by the
Makefile's unix build, to `lib/oofatfs/ff.h` and `ff.c`.
All-or-nothing: each hunk must match exactly once or nothing is written and
the exit is non-zero, naming it. A tree already carrying this version is left
as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: a folder's chain that comes round is an error"

HUNKS = [
    ("lib/oofatfs/ff.h", "folder",
     "    BYTE*   dir;            /* Pointer to the directory item in the win[] */\n",
     "    BYTE*   dir;            /* Pointer to the directory item in the win[] */\n"
     "    // %s\n"
     "    // (tools/patch_fatfs_loop.py): a cluster passed, the steps since, and at how\n"
     "    // many a later one is taken.\n"
     "    DWORD   seen;\n"
     "    DWORD   steps, turn;\n" % MARKER),
    ("lib/oofatfs/ff.c", "start",
     "    dp->clust = clst;                   /* Current cluster# */\n",
     "    dp->clust = clst;                   /* Current cluster# */\n"
     "    // %s\n"
     "    // (tools/patch_fatfs_loop.py).\n"
     "    dp->seen = clst; dp->steps = 0; dp->turn = 1;\n" % MARKER),
    ("lib/oofatfs/ff.c", "step",
     "                dp->clust = clst;       /* Initialize data for new cluster */\n",
     "                if (clst == dp->seen) return FR_INT_ERR;    /* The chain came round */\n"
     "                if (++dp->steps == dp->turn) {\n"
     "                    dp->seen = clst; dp->steps = 0; dp->turn *= 2;\n"
     "                }\n"
     "                dp->clust = clst;       /* Initialize data for new cluster */\n"),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "FAT folder loop patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! FAT folder loop patch did not apply -- %s hunk %r matches %d times "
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
        print("== patched lib/oofatfs: a folder whose chain comes round ends with an error")


if __name__ == "__main__":
    main()
