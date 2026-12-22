#!/usr/bin/env python3
"""A FAT listing skips a name that is not text.

    python3 tools/patch_fatfs_names.py <micropython checkout>

The port's FatFS answers names in its code page (ffconf.h: FF_LFN_UNICODE 0,
code page 437), and VfsFat's listing makes a str of each, which MicroPython
checks as UTF-8. A name with a byte over 0x7f that is not UTF-8 raised
UnicodeError from the iterator, in the middle of the walk: one file named in
another script (FatFS answers its short name, in the code page) or one
damaged directory entry ended `os.listdir` for the whole folder, and with it
whatever listed the card (Music's folder, the install sweep, a sync walk).
UnicodeError is not an OSError, so the callers' own guards let it through.

The str listing now leaves such an entry out and goes on. A bytes listing
(`os.listdir(b"/sd")`) still answers every entry, and the C shell lists
them as they are. Showing a name of another script needs FatFS's UTF-8 API
(FF_LFN_UNICODE 2), which this does not turn on.

Applied by `moybyte_patch_fatfs_names` in tools/esp32_build_lib.sh and by the
Makefile's unix build, to `extmod/vfs_fat.c`. All-or-nothing: the hunk must
match exactly once or nothing is written and the exit is non-zero, naming it.
A tree already carrying this version is left as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: a listing skips a name that is not text"

HUNKS = [
    ("extmod/vfs_fat.c", "include",
     '#include "py/mperrno.h"\n',
     '#include "py/mperrno.h"\n'
     '#include "py/unicode.h"\n'),
    ("extmod/vfs_fat.c", "listing",
     "        // make 4-tuple with info about this entry\n"
     "        mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(4, NULL));\n"
     "        if (self->is_str) {\n"
     "            t->items[0] = mp_obj_new_str_from_cstr(fn);\n",
     "        // %s (tools/patch_fatfs_names.py).\n"
     "        if (self->is_str && !utf8_check((const byte *)fn, strlen(fn))) {\n"
     "            continue;\n"
     "        }\n"
     "        // make 4-tuple with info about this entry\n"
     "        mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(4, NULL));\n"
     "        if (self->is_str) {\n"
     "            t->items[0] = mp_obj_new_str_from_cstr(fn);\n" % MARKER),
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
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its extmod/vfs_fat.c)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched extmod/vfs_fat.c: a str listing skips a name that is not UTF-8")


if __name__ == "__main__":
    main()
