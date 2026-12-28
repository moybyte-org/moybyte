#!/usr/bin/env python3
"""A folder that will not read to its end is an error, not a short folder.

    python3 tools/patch_listing_error.py <micropython checkout>

MicroPython's `os.ilistdir` (and `os.listdir` over it) drops the error of a
read that failed. On FAT it ends the listing there, as if the folder held no
more. On littlefs it gives out the entry of a read that gave none, again and
again while the read fails. What deletes, replaces or backs up by what a
listing lacks then takes a damaged folder for an empty one.

Both raise the filesystem's error now, the folder closed: a FAT folder's EIO,
a littlefs one's own. A listing asked again after its end ends again, as it
did.

Applied by `moybyte_patch_listing_error` in tools/esp32_build_lib.sh and by the
Makefile's unix build, to `extmod/vfs_fat.c` and `extmod/vfs_lfsx.c`.
All-or-nothing: each hunk must match exactly once or nothing is written and
the exit is non-zero, naming it. A tree already carrying this version is left
as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: a folder that will not read raises"

HUNKS = [
    ("extmod/vfs_fat.c", "fat",
     "        if (res != FR_OK || fn[0] == 0) {\n"
     "            // stop on error or end of dir\n",
     "        // %s\n"
     "        // (tools/patch_listing_error.py). One closed at its end answers\n"
     "        // FR_INVALID_OBJECT: the end again.\n"
     "        if (res == FR_INT_ERR || res == FR_DISK_ERR) {\n"
     "            f_closedir(&self->dir);\n"
     "            mp_raise_OSError(fresult_to_errno_table[res]);\n"
     "        }\n"
     "        if (res != FR_OK || fn[0] == 0) {\n"
     "            // stop on error or end of dir\n" % MARKER),
    ("extmod/vfs_lfsx.c", "littlefs",
     "        int ret = LFSx_API(dir_read)(&self->vfs->lfs, &self->dir, &info);\n",
     "        int ret = LFSx_API(dir_read)(&self->vfs->lfs, &self->dir, &info);\n"
     "        // %s\n"
     "        // (tools/patch_listing_error.py).\n"
     "        if (ret < 0) {\n"
     "            LFSx_API(dir_close)(&self->vfs->lfs, &self->dir);\n"
     "            self->vfs = NULL;\n"
     "            mp_raise_OSError(-ret);\n"
     "        }\n" % MARKER),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "listing error patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! listing error patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its FAT and littlefs)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched os.listdir: a folder that will not read raises")


if __name__ == "__main__":
    main()
