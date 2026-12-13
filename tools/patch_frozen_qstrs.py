#!/usr/bin/env python3
"""makemanifest writes frozen_content.c again when the C build's qstrs move.

    python3 tools/patch_frozen_qstrs.py <micropython checkout>

frozen_content.c carries its own qstr pool: every qstr a frozen module uses
that the C build (genhdr/qstrdefs.generated.h) does not provide. MicroPython's
`tools/makemanifest.py` writes the file again only when a frozen .mpy is
newer than it, so a C change that adds a qstr a frozen module already used
(`moy_mem.room`, 2026-12-13) leaves the old file declaring it a second time
beside the C build's: "redeclaration of enumerator 'MP_QSTR_room'", on an
incremental build only. The patch counts the generated qstr header among the
inputs makemanifest compares, so a moved qstr set writes the file again.

Applied by every ESP32 board's build (moybyte_build_and_collect in
tools/esp32_build_lib.sh) and the browser console's
(firmware/web_runner/build.sh), to `tools/makemanifest.py`. All-or-nothing:
the hunk must match exactly once or nothing is written and the exit is
non-zero. A file already carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the C build's qstrs are an input"
FILE = "tools/makemanifest.py"
HUNKS = (
    ("    # Check if output file needs generating\n"
     "    if ts_newest < get_timestamp(args.output, 0):\n",
     "    # Check if output file needs generating\n"
     "    # %s (tools/patch_frozen_qstrs.py).\n"
     "    ts_newest = max(ts_newest, get_timestamp(\n"
     "        args.build_dir + \"/genhdr/qstrdefs.generated.h\", 0))\n"
     "    if ts_newest < get_timestamp(args.output, 0):\n" % MARKER),
)


def patch_text(text):
    """The patched source, or SystemExit naming the hunk that does not match
    exactly once."""
    for i, (stock, patched) in enumerate(HUNKS):
        n = text.count(stock)
        if n != 1:
            sys.exit("!! frozen qstrs patch did not apply -- hunk %d matches %d times "
                     "in %s (makemanifest changed shape); nothing written" % (i, n, FILE))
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
        print("== patched %s: the C build's qstrs are an input of frozen_content.c" % FILE)


if __name__ == "__main__":
    main()
