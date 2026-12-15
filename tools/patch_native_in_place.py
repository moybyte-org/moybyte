#!/usr/bin/env python3
"""A Python cart's machine code runs where it lies in the code area.

    python3 tools/patch_native_in_place.py <micropython checkout>

MicroPython's loader (py/persistentcode.c) reads a module's bytecode in place
when its bytes are mapped (`mp_reader_try_read_rom`, MICROPY_VFS_ROM), but
reads every native function's machine code into a buffer and commits it to
executable memory (`MP_PLAT_ALLOC_EXEC`, `MP_PLAT_COMMIT_EXEC`): on the S3
consoles a PSRAM copy run through its I-bus alias, on a P4 a gc block. A
compiled copy in the code area (native/moy_store/code_area.md) therefore paid
its machine code again in RAM at every run.

Two edits, both in py/persistentcode.c:

- **The loader.** Where the port defines `MP_PLAT_EXEC_ROM` (a function:
  the mapped bytes of a function's code and their length to the address they
  execute at, or NULL), a native Python function whose bytes the reader
  holds in place is offered to it, and the address it answers is the
  function's code: no buffer, no commit. Its prelude is read from the
  mapped bytes (a data load reads them on every chip); on xtensawin the
  loader still copies it to the heap, as stock does because the I-bus faults
  a byte load: the call path reads it on every call, and read from flash it
  cost the T-Deck's games frames the copy does not (#320). A NULL answer, or
  bytes that are not mapped, take the stock path. Only `MP_CODE_NATIVE_PY` is
  offered: its code never takes a relocation (`MP_SCOPE_FLAG_VIPERRELOC`
  rides only a viper function's flags, which mpy_ld writes), while viper and
  inline assembler may carry rodata and BSS written at load. The board's
  hook is `moy_code_exec` (native/moy_store/moy_code.h), which answers only
  for a whole, 4-byte-aligned function inside an extent the boot holds.

- **The saver.** Machine code wants its first byte 4-byte aligned (Xtensa's
  L32R finds its literal pool from an aligned PC, and the function's first
  word is read as data), and the `.mpy` format aligns nothing. The saver
  counts the bytes it writes and gives each native function's kind-and-length
  number leading 0x80 bytes (a varuint read as the same number) until the
  code after it starts on a multiple of 4 from the module's first byte. Every
  loader reads such a file as it reads any other; `code_area.romfs` then
  starts each file's bytes 4-aligned in the extent. mpy-cross, built from
  the same tree, writes its native modules the same way.

Applied by `moybyte_patch_native_in_place` in tools/esp32_build_lib.sh and
by `make unix-micropython`. Inert where `MP_PLAT_EXEC_ROM` is not defined,
but for the saver's alignment. All-or-nothing: each stock text must match
exactly once or nothing is written and the exit is non-zero. A tree already
carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: native code runs in place"
FILE = "py/persistentcode.c"

DECL_OLD = (
    "    size_t prelude_offset = 0;\n"
    "    mp_uint_t native_scope_flags = 0;\n")
DECL_NEW = (
    "    size_t prelude_offset = 0;\n"
    "    mp_uint_t native_scope_flags = 0;\n"
    "    // %s (tools/patch_native_in_place.py): where a native\n"
    "    // function's bytes read, and whether its code runs there.\n"
    "    const uint8_t *rom = NULL;\n"
    "    bool in_place = false;\n"
    "    (void)in_place;                 // read only where the port commits its code\n" % MARKER)

LOAD_OLD = (
    "        size_t fun_alloc;\n"
    "        MP_PLAT_ALLOC_EXEC(fun_data_len, (void **)&fun_data, &fun_alloc);\n"
    "        read_bytes(reader, fun_data, fun_data_len);\n"
    "\n"
    "        if (kind == MP_CODE_NATIVE_PY) {\n"
    "            // Read prelude offset within fun_data, and extract scope flags.\n"
    "            prelude_offset = read_uint(reader);\n"
    "            const byte *ip = fun_data + prelude_offset;\n")
LOAD_NEW = (
    "        size_t fun_alloc;\n"
    "        #if defined(MP_PLAT_EXEC_ROM) && MICROPY_VFS_ROM\n"
    "        // A native Python function whose bytes are mapped runs where they\n"
    "        // lie when the port answers an address for them; else it is copied.\n"
    "        const void *MP_PLAT_EXEC_ROM(const void *code, size_t len);\n"
    "        if (kind == MP_CODE_NATIVE_PY) {\n"
    "            rom = mp_reader_try_read_rom(reader, fun_data_len);\n"
    "        }\n"
    "        if (rom != NULL && (fun_data = (uint8_t *)MP_PLAT_EXEC_ROM(rom, fun_data_len)) != NULL) {\n"
    "            in_place = true;\n"
    "        } else {\n"
    "            MP_PLAT_ALLOC_EXEC(fun_data_len, (void **)&fun_data, &fun_alloc);\n"
    "            if (rom != NULL) {\n"
    "                memcpy(fun_data, rom, fun_data_len);\n"
    "            } else {\n"
    "                read_bytes(reader, fun_data, fun_data_len);\n"
    "            }\n"
    "            rom = fun_data;\n"
    "        }\n"
    "        #else\n"
    "        MP_PLAT_ALLOC_EXEC(fun_data_len, (void **)&fun_data, &fun_alloc);\n"
    "        read_bytes(reader, fun_data, fun_data_len);\n"
    "        rom = fun_data;\n"
    "        #endif\n"
    "\n"
    "        if (kind == MP_CODE_NATIVE_PY) {\n"
    "            // Read prelude offset within fun_data, and extract scope flags.\n"
    "            prelude_offset = read_uint(reader);\n"
    "            const byte *ip = rom + prelude_offset;\n")

PRELUDE_OLD = "            void *buf = fun_data + prelude_offset;\n"
PRELUDE_NEW = (
    "            // Read where it is readable: the mapped bytes of code run in place.\n"
    "            const void *buf = rom + prelude_offset;\n")

COMMIT_OLD = (
    "        void *opt_ri = (native_scope_flags & MP_SCOPE_FLAG_VIPERRELOC) ? &ri : NULL;\n"
    "        fun_data = MP_PLAT_COMMIT_EXEC(fun_data, fun_data_len, opt_ri);\n")
COMMIT_NEW = (
    "        void *opt_ri = (native_scope_flags & MP_SCOPE_FLAG_VIPERRELOC) ? &ri : NULL;\n"
    "        if (!in_place) {\n"
    "            fun_data = MP_PLAT_COMMIT_EXEC(fun_data, fun_data_len, opt_ri);\n"
    "        }\n")

SAVE_RC_OLD = (
    "static void save_raw_code(mp_print_t *print, const mp_raw_code_t *rc) {\n"
    "    // Save function kind and data length\n"
    "    mp_print_uint(print, (rc->fun_data_len << 3) | ((rc->n_children != 0) << 2) | (rc->kind - MP_CODE_BYTECODE));\n")
SAVE_RC_NEW = (
    "// %s (tools/patch_native_in_place.py): the saver counts\n"
    "// what it writes, so a native function's code can start 4-byte aligned.\n"
    "typedef struct {\n"
    "    const mp_print_t *out;\n"
    "    size_t at;\n"
    "} moy_counted_t;\n"
    "\n"
    "static void moy_counted_strn(void *data, const char *str, size_t len) {\n"
    "    moy_counted_t *c = data;\n"
    "    c->at += len;\n"
    "    c->out->print_strn(c->out->data, str, len);\n"
    "}\n"
    "\n"
    "static void save_raw_code(mp_print_t *print, const mp_raw_code_t *rc) {\n"
    "    // Save function kind and data length\n"
    "    size_t kind_len = (rc->fun_data_len << 3) | ((rc->n_children != 0) << 2) | (rc->kind - MP_CODE_BYTECODE);\n"
    "    if (rc->kind != MP_CODE_BYTECODE && print->print_strn == moy_counted_strn) {\n"
    "        // Leading 0x80 bytes, which read as nothing, until the code after\n"
    "        // the number starts on a multiple of 4 from the module's start.\n"
    "        size_t n = 1;\n"
    "        for (size_t v = kind_len >> 7; v != 0; v >>= 7) {\n"
    "            ++n;\n"
    "        }\n"
    "        for (size_t pad = (4 - (((moy_counted_t *)print->data)->at + n) %% 4) %% 4; pad > 0; --pad) {\n"
    "            mp_print_bytes(print, (const byte *)\"\\x80\", 1);\n"
    "        }\n"
    "    }\n"
    "    mp_print_uint(print, kind_len);\n" % MARKER)

SAVE_OLD = (
    "void mp_raw_code_save(mp_compiled_module_t *cm, mp_print_t *print) {\n")
SAVE_NEW = (
    "void mp_raw_code_save(mp_compiled_module_t *cm, mp_print_t *print_out) {\n"
    "    moy_counted_t counted = {print_out, 0};\n"
    "    mp_print_t counted_print = {&counted, moy_counted_strn};\n"
    "    mp_print_t *print = &counted_print;\n")

EDITS = (
    (DECL_OLD, DECL_NEW),
    (LOAD_OLD, LOAD_NEW),
    (PRELUDE_OLD, PRELUDE_NEW),
    (COMMIT_OLD, COMMIT_NEW),
    (SAVE_RC_OLD, SAVE_RC_NEW),
    (SAVE_OLD, SAVE_NEW),
)


def apply(mpy_dir):
    path = os.path.join(mpy_dir, FILE)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if MARKER in text:
        return "already"
    for old, _new in EDITS:
        n = text.count(old)
        if n != 1:
            sys.stderr.write("patch_native_in_place: %s: a stock text matches %d times, not once\n"
                             % (FILE, n))
            return None
    for old, new in EDITS:
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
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
        print("== patched: native code runs in place, saved aligned")
    return 0


if __name__ == "__main__":
    sys.exit(main())
