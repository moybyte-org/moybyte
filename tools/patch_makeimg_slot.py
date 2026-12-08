#!/usr/bin/env python3
"""The merged image puts the OS in `ota_0` when the table has one.

    python3 tools/patch_makeimg_slot.py <micropython checkout>

The esp32 port's `makeimg.py` merges the bootloader, the table and the app
into the cable image, the app at the table's FIRST app partition. On a board
with an installer (native/moy_installer) that is `factory`, the installer's
1.25 MiB, and the OS does not fit there: the merge fails the build. The patch
makes it the `ota_0` partition where the table has one, else the first app
partition as stock, so every other table merges as before; the installer is
then written into the image's `factory` by `tools/installer_build.py place`.

Applied by `moybyte_patch_makeimg_slot` in tools/esp32_build_lib.sh, to
`ports/esp32/makeimg.py`. All-or-nothing: the hunk must match exactly once or
nothing is written and the exit is non-zero. A file already carrying the
marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the OS's slot beside an installer"
FILE = "ports/esp32/makeimg.py"
HUNKS = (
    ("    elif part.type == gen_esp32part.APP_TYPE and offset_application == 0:\n",
     "    # %s (tools/patch_makeimg_slot.py): ota_0 wins.\n"
     "    elif part.type == gen_esp32part.APP_TYPE and (offset_application == 0\n"
     "                                                  or part.name == \"ota_0\"):\n" % MARKER),
)


def patch_text(text):
    """The patched source, or SystemExit naming the hunk that does not match
    exactly once."""
    for i, (stock, patched) in enumerate(HUNKS):
        n = text.count(stock)
        if n != 1:
            sys.exit("!! makeimg slot patch did not apply -- hunk %d matches %d times "
                     "in %s (the merge changed shape); nothing written" % (i, n, FILE))
        text = text.replace(stock, patched)
    return text


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a hunk does not match exactly once."""
    path = os.path.join(mpy_dir, FILE)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if MARKER in text:
        return "already"
    text = patch_text(text)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched %s: the OS goes in ota_0 beside an installer" % FILE)


if __name__ == "__main__":
    main()
