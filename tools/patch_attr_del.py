#!/usr/bin/env python3
"""An attribute deleted lets go of what it held.

    python3 tools/patch_attr_del.py <micropython checkout>

`mp_map_lookup` leaves a removed slot's value for its caller to read, and
`dict.pop` and `del d[k]` clear it. `del obj.attr` and `del Class.attr`
(py/objtype.c) do not: the table then points at the value until another key
takes the slot, so the collector keeps it, and all it reaches, for as long as
the object lives. The patch clears the slot in both.

Applied by `moybyte_patch_attr_del` in tools/esp32_build_lib.sh, by
firmware/web_runner/build.sh and by `make unix-micropython`, to
`py/objtype.c`. All-or-nothing: each hunk must match exactly once or nothing
is written and the exit is non-zero. A tree already carrying the marker is
left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: a deleted attribute's slot lets go of its value"
FILE = "py/objtype.c"

HUNKS = (
    (
        "MP_MAP_LOOKUP_REMOVE_IF_FOUND);\n"
        "        return elem != NULL;\n",

        "MP_MAP_LOOKUP_REMOVE_IF_FOUND);\n"
        "        if (elem != NULL) {\n"
        "            elem->value = MP_OBJ_NULL; // %s (tools/patch_attr_del.py)\n"
        "        }\n"
        "        return elem != NULL;\n" % MARKER,
    ),
    (
        "MP_MAP_LOOKUP_REMOVE_IF_FOUND);\n"
        "                if (elem != NULL) {\n",

        "MP_MAP_LOOKUP_REMOVE_IF_FOUND);\n"
        "                if (elem != NULL) {\n"
        "                    elem->value = MP_OBJ_NULL; // as an instance's\n",
    ),
)


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a stock hunk does not match exactly once."""
    path = os.path.join(mpy_dir, FILE)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if MARKER in text:
        return "already"
    for i, (stock, _patched) in enumerate(HUNKS):
        n = text.count(stock)
        if n != 1:
            sys.exit("!! attr-del patch did not apply -- %s's hunk %d matches %d times "
                     "(the stock lines changed shape); nothing written" % (FILE, i + 1, n))
    for stock, patched in HUNKS:
        text = text.replace(stock, patched)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its py/objtype.c is what changes)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/objtype.c: a deleted attribute lets go of its value")


if __name__ == "__main__":
    main()
