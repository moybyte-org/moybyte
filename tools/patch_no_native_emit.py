#!/usr/bin/env python3
"""No machine code emitter: the VM of a board that compiles no Python to it.

    python3 tools/patch_no_native_emit.py <micropython checkout>

MicroPython's esp32 port compiles its native emitter (`@micropython.native`,
`@micropython.viper`), the machine's assembler and the loader of native .mpy
files into every image, with no switch a board can name: mpconfigport.h
defines MICROPY_EMIT_RV32 and MICROPY_EMIT_XTENSAWIN after it includes the
board's header. A console's Player compiles a cart's functions with it
(runtime/run/player.py). A Zero runs no cart and none of its modules asks for
it, so there it is code in every slot that nothing calls. The bytecode
compiler stays: the REPL and a pushed module compile as before, and the
decorators raise SyntaxError.

Applied by `moybyte_patch_no_native_emit` in tools/esp32_build_lib.sh, by
the two Zeros. All-or-nothing: each hunk must match exactly once or nothing
is written and the exit is non-zero, naming it. A tree already carrying this
version is left as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: no native emitter"

HUNKS = [
    ("ports/esp32/mpconfigport.h", "rv32",
     "#define MICROPY_EMIT_RV32                   (1)\n",
     "#define MICROPY_EMIT_RV32                   (0) // %s (tools/patch_no_native_emit.py)\n" % MARKER),
    ("ports/esp32/mpconfigport.h", "xtensawin",
     "#define MICROPY_EMIT_XTENSAWIN              (1)\n",
     "#define MICROPY_EMIT_XTENSAWIN              (0) // %s (tools/patch_no_native_emit.py)\n" % MARKER),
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
    if patch_key.state(texts, MARKER, k, mpy_dir, "native emitter patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! native emitter patch did not apply -- %s hunk %r matches %d times "
                     "(the stock line changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its ports/esp32)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched ports/esp32/mpconfigport.h: no native emitter")


if __name__ == "__main__":
    main()
