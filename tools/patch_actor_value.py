#!/usr/bin/env python3
"""One more immediate object: a world's actor, a value that owns no memory.

    python3 tools/patch_actor_value.py <micropython checkout>

MicroPython's immediate objects are None, False and True: a tag and a small
number in one word (`MP_OBJ_NEW_IMMEDIATE_OBJ`, py/obj.h), with the numbers 0,
1 and 3 taken. The 2D event world's actors (native/moy_world) are the numbers
past 3, so `spawn` in play allocates nothing and a kept actor is a word. Under
REPR_C the number has 19 bits, which is what a handle is made to fit
(moy_world.h, MOY_WORLD_ID_BITS).

The patch changes `mp_obj_get_type` alone, for the two representations that
have immediates and that we build (REPR_C the consoles and the browser, REPR_A
the desktop's 64-bit build): an immediate past True answers `moy_type_actor`.
No other object's representation or type lookup changes, no float, str or
pointer test is touched, and the collector already passes an immediate by.
The type is a weak symbol, so an image without the world, and mpy-cross, link
as they did; there nothing makes such a value.

All-or-nothing: each hunk must match exactly once or nothing is written and
the exit is non-zero. A tree already carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: an immediate past True is a world's actor"
FILE = "py/obj.c"

HUNKS = (
    (
        "const mp_obj_type_t *MICROPY_WRAP_MP_OBJ_GET_TYPE(mp_obj_get_type)(mp_const_obj_t o_in) {\n",

        "// %s (tools/patch_actor_value.py).\n"
        "extern const mp_obj_type_t moy_type_actor __attribute__((weak));\n"
        "#define MOY_IS_ACTOR(o) ((uintptr_t)(o) > (uintptr_t)mp_const_true)\n"
        "\n"
        "const mp_obj_type_t *MICROPY_WRAP_MP_OBJ_GET_TYPE(mp_obj_get_type)(mp_const_obj_t o_in) {\n" % MARKER,
    ),
    (
        "        return types[(uintptr_t)o_in & 0xf];\n",

        "        if (((uintptr_t)o_in & 7) == 6 && MOY_IS_ACTOR(o_in)) {\n"
        "            return &moy_type_actor;\n"
        "        }\n"
        "        return types[(uintptr_t)o_in & 0xf];\n",
    ),
    (
        "        return types[((uintptr_t)o_in >> 3) & 3];\n",

        "        if (((uintptr_t)o_in & 8) && MOY_IS_ACTOR(o_in)) {\n"
        "            return &moy_type_actor;\n"
        "        }\n"
        "        return types[((uintptr_t)o_in >> 3) & 3];\n",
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
            sys.exit("!! actor-value patch did not apply -- %s's hunk %d matches %d times "
                     "(the stock lines changed shape); nothing written" % (FILE, i + 1, n))
    for stock, patched in HUNKS:
        text = text.replace(stock, patched)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its py/obj.c is what changes)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/obj.c: an immediate past True is a world's actor")


if __name__ == "__main__":
    main()
