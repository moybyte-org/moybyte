#!/usr/bin/env python3
"""A board that saves its compiles keeps its frozen code's records as they were.

    python3 tools/patch_code_save.py <micropython checkout>

A board built with MOY_CODE_SAVE compiles a source cart and saves the result
(`moy_code.compile`, native/moy_store/moy_code.c; #320). Saving needs each
compiled function's size and children, which MicroPython keeps only with
MICROPY_PERSISTENT_CODE_SAVE, as fields of `mp_raw_code_t` that frozen code's
records carry too: mpy-tool then also gives every leaf bytecode function a
record of its own where it keeps a bare pointer, and on the T-Deck the image
grew 215,968 B, past its slot. The saver only ever walks code this board
compiled in RAM, so with MOY_CODE_SAVE the fields move to the end of the full
record (which the compiler allocates) and leave the truncated one (which
frozen code uses), mpy-tool writes frozen code as it does without saving, and
a function's `__code__` (which builds a truncated record) stays. A native
function keeps its line table (tools/patch_native_lines.py, which leaves it
out of what mpy-cross saves): the copy is this firmware's own, its prelude
saved with its code.

Applied by `moybyte_patch_code_save` in tools/esp32_build_lib.sh, after
the native-lines patch, to py/emitnative.c, py/emitglue.h, py/objfun.c and
tools/mpy-tool.py. Each edit is inert where
MOY_CODE_SAVE is not defined. All-or-nothing: every stock text must match
exactly once or nothing is written and the exit is non-zero. A tree already
carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the save fields on RAM-compiled code alone"

FULL_OLD = (
    "    struct _mp_raw_code_t **children;\n"
    "    #if MICROPY_PERSISTENT_CODE_SAVE\n"
    "    uint32_t fun_data_len; // for mp_raw_code_save\n")
FULL_NEW = (
    "    struct _mp_raw_code_t **children;\n"
    "    // " + MARKER + "\n"
    "    #if MICROPY_PERSISTENT_CODE_SAVE && !MOY_CODE_SAVE\n"
    "    uint32_t fun_data_len; // for mp_raw_code_save\n")
TAIL_OLD = (
    "    uint32_t asm_type_sig : 24; // compressed as 2-bit types; ret is MSB, then arg0, arg1, etc\n"
    "    #endif\n"
    "} mp_raw_code_t;\n")
TAIL_NEW = (
    "    uint32_t asm_type_sig : 24; // compressed as 2-bit types; ret is MSB, then arg0, arg1, etc\n"
    "    #endif\n"
    "    #if MICROPY_PERSISTENT_CODE_SAVE && MOY_CODE_SAVE\n"
    "    #if MICROPY_PY_SYS_SETTRACE\n"
    "    #error \"MOY_CODE_SAVE keeps no trace fields\"\n"
    "    #endif\n"
    "    uint32_t fun_data_len;\n"
    "    uint16_t n_children;\n"
    "    #if MICROPY_EMIT_INLINE_ASM || MICROPY_ENABLE_NATIVE_CODE\n"
    "    uint16_t prelude_offset;\n"
    "    #endif\n"
    "    #endif\n"
    "} mp_raw_code_t;\n")
TRUNC_OLD = (
    "    struct _mp_raw_code_t **children;\n"
    "    #if MICROPY_PERSISTENT_CODE_SAVE\n"
    "    uint32_t fun_data_len;\n")
TRUNC_NEW = (
    "    struct _mp_raw_code_t **children;\n"
    "    #if MICROPY_PERSISTENT_CODE_SAVE && !MOY_CODE_SAVE\n"
    "    uint32_t fun_data_len;\n")
OBJFUN_OLD = (
    "            #if MICROPY_PERSISTENT_CODE_SAVE\n"
    "            #error \"MICROPY_PERSISTENT_CODE_SAVE can't be enabled at this level of MICROPY_PY_BUILTINS_CODE\"\n")
OBJFUN_NEW = (
    "            #if MICROPY_PERSISTENT_CODE_SAVE && !MOY_CODE_SAVE\n"
    "            #error \"MICROPY_PERSISTENT_CODE_SAVE can't be enabled at this level of MICROPY_PY_BUILTINS_CODE\"\n")
TOOL_MIN_OLD = '            print("#if MICROPY_PERSISTENT_CODE_SAVE")\n'
TOOL_MIN_NEW = '            print("#if MICROPY_PERSISTENT_CODE_SAVE && !MOY_CODE_SAVE")\n'
TOOL_FIELDS_OLD = (
    '        print("    #if MICROPY_PERSISTENT_CODE_SAVE")\n'
    '        print("    .fun_data_len = %u," % len(self.fun_data))\n')
TOOL_FIELDS_NEW = (
    '        print("    #if MICROPY_PERSISTENT_CODE_SAVE && !MOY_CODE_SAVE")\n'
    '        print("    .fun_data_len = %u," % len(self.fun_data))\n')

LINES_OLD = "#if !MP_NATIVE_LINES || MICROPY_PERSISTENT_CODE_SAVE\n"
LINES_NEW = "#if !MP_NATIVE_LINES || (MICROPY_PERSISTENT_CODE_SAVE && !MOY_CODE_SAVE)\n"

EDITS = (
    ("py/emitnative.c", ((LINES_OLD, LINES_NEW),)),
    ("py/emitglue.h", ((FULL_OLD, FULL_NEW), (TAIL_OLD, TAIL_NEW), (TRUNC_OLD, TRUNC_NEW))),
    ("py/objfun.c", ((OBJFUN_OLD, OBJFUN_NEW),)),
    ("tools/mpy-tool.py", ((TOOL_MIN_OLD, TOOL_MIN_NEW), (TOOL_FIELDS_OLD, TOOL_FIELDS_NEW))),
)


def apply(mpy_dir):
    """Each edit judged on its own: one whose text is there already is left,
    because the native-lines patch writes py/emitnative.c afresh from the
    checkout on every build while the other files keep this patch."""
    texts = {}
    for name, edits in EDITS:
        with open(os.path.join(mpy_dir, name), encoding="utf-8") as fh:
            texts[name] = fh.read()
    todo = []
    for name, edits in EDITS:
        for old, new in edits:
            if new in texts[name]:
                continue
            n = texts[name].count(old)
            if n != 1:
                sys.stderr.write("patch_code_save: %s: a stock text matches %d times, not once\n"
                                 % (name, n))
                return None
            todo.append((name, old, new))
    if not todo:
        return "already"
    for name, old, new in todo:
        texts[name] = texts[name].replace(old, new)
    for name in {t[0] for t in todo}:
        with open(os.path.join(mpy_dir, name), "w", encoding="utf-8") as fh:
            fh.write(texts[name])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch")
    a = ap.parse_args(argv)
    got = apply(a.mpy_dir)
    if got is None:
        return 1
    if got == "patched":
        print("== patched for MOY_CODE_SAVE: the save fields on RAM code, native lines kept")
    return 0


if __name__ == "__main__":
    sys.exit(main())
