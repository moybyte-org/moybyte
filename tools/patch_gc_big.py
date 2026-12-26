#!/usr/bin/env python3
"""The desktop MicroPython counts the big byte buffers it makes on its gc heap.

    python3 tools/patch_gc_big.py <micropython checkout>

A `bytes`, `bytearray` or `array` of `MOY_MEM_GC_BIG` bytes or more that the
shell keeps is a BUFS block (`moy_mem.buf`), never a gc-heap object
(native/moy_kernel/memory_budget.md, decision 8). This patch makes that
checkable on the boards' object model: every storage such an object takes on
the gc heap, made or grown, is counted while the count is armed.

    gc.big(at) -> (count, [(type name, bytes, times), ...])

answers what was counted since the last call, by type and size (the first
32 kinds), and arms the count again at `at` bytes; 0 disarms it.
gc.big(at, True) arms it for every request the gc heap is asked for, a list's
or a dict's too, each under the type name "object". Its users are
tests/test_big_alloc.py and whoever chases one of its failures.

Applied by `make host-mpy-cross` (which `make unix-micropython` runs) to
`py/objstr.c`, which every build compiles and which holds the count,
`py/objarray.c`, `py/gc.c` and `py/modgc.c`; no board takes it. All-or-nothing: every hunk
must match exactly once or nothing is written and the exit is non-zero. A
tree carrying this version is left as it is; one carrying another version is
refused, naming the reset (tools/patch_key.py).
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: gc big"

_NOTE = """\
// MARKER -- gc.big(): the bytes, bytearray and array storage made or grown
// on the gc heap at a threshold or more, counted by type and size
// (tools/patch_gc_big.py).
#define MOY_BIG_KINDS 32
static size_t moy_big_at, moy_big_n;
static bool moy_big_every;
static struct { const mp_obj_type_t *type; size_t n, times; } moy_big_kind[MOY_BIG_KINDS];
void moy_gc_big_note(const mp_obj_type_t *type, size_t n) {
    if (moy_big_at == 0 || n < moy_big_at || (moy_big_every && type != &mp_type_object)) {
        return;
    }
    moy_big_n++;
    for (size_t i = 0; i < MOY_BIG_KINDS; i++) {
        if (moy_big_kind[i].times == 0) {
            moy_big_kind[i].type = type;
            moy_big_kind[i].n = n;
        }
        if (moy_big_kind[i].type == type && moy_big_kind[i].n == n) {
            moy_big_kind[i].times++;
            return;
        }
    }
}
void moy_gc_big_any(size_t n) {
    if (moy_big_every) {
        moy_gc_big_note(&mp_type_object, n);
    }
}
mp_obj_t moy_gc_big(size_t at, bool every) {
    moy_big_at = 0;
    mp_obj_t kinds = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < MOY_BIG_KINDS && moy_big_kind[i].times != 0; i++) {
        mp_obj_t t[3] = { MP_OBJ_NEW_QSTR(moy_big_kind[i].type->name),
                          mp_obj_new_int_from_uint(moy_big_kind[i].n),
                          mp_obj_new_int_from_uint(moy_big_kind[i].times) };
        mp_obj_list_append(kinds, mp_obj_new_tuple(3, t));
    }
    mp_obj_t out[2] = { mp_obj_new_int_from_uint(moy_big_n), kinds };
    mp_obj_t r = mp_obj_new_tuple(2, out);
    moy_big_n = 0;
    memset(moy_big_kind, 0, sizeof(moy_big_kind));
    moy_big_every = every;
    moy_big_at = at;
    return r;
}

"""

# (file, hunk name, stock text, patched text); MARKER becomes the key.
HUNKS = [
    ("py/objarray.c", "proto",
     "static mp_obj_array_t *array_new(char typecode, size_t n) {\n",
     "void moy_gc_big_note(const mp_obj_type_t *type, size_t n); // MARKER\n"
     "static mp_obj_array_t *array_new(char typecode, size_t n) {\n"),
    ("py/objarray.c", "new",
     "    o->items = m_new(byte, typecode_size * o->len);\n    return o;\n",
     "    o->items = m_new(byte, typecode_size * o->len);\n"
     "    moy_gc_big_note(o->base.type, typecode_size * o->len); // MARKER\n"
     "    return o;\n"),
    ("py/objarray.c", "append",
     "        self->items = m_renew(byte, self->items, item_sz * self->len, "
     "item_sz * (self->len + add_cnt));\n",
     "        self->items = m_renew(byte, self->items, item_sz * self->len, "
     "item_sz * (self->len + add_cnt));\n"
     "        moy_gc_big_note(self->base.type, item_sz * (self->len + add_cnt)); // MARKER\n"),
    ("py/objarray.c", "extend",
     "        self->items = m_renew(byte, self->items, (self->len + self->free) * sz, "
     "(self->len + len) * sz);\n",
     "        self->items = m_renew(byte, self->items, (self->len + self->free) * sz, "
     "(self->len + len) * sz);\n"
     "        moy_gc_big_note(self->base.type, (self->len + len) * sz); // MARKER\n"),
    ("py/objarray.c", "slice",
     "                        o->items = m_renew(byte, o->items, (o->len + o->free) * item_sz, "
     "(o->len + len_adj) * item_sz);\n",
     "                        o->items = m_renew(byte, o->items, (o->len + o->free) * item_sz, "
     "(o->len + len_adj) * item_sz);\n"
     "                        moy_gc_big_note(o->base.type, (o->len + len_adj) * item_sz); "
     "// MARKER\n"),
    ("py/objstr.c", "note",
     "static mp_obj_t mp_obj_new_str_type_from_vstr(const mp_obj_type_t *type, vstr_t *vstr);\n",
     "static mp_obj_t mp_obj_new_str_type_from_vstr(const mp_obj_type_t *type, vstr_t *vstr);\n\n"
     + _NOTE),
    ("py/objstr.c", "copy",
     "        byte *p = m_new(byte, len + 1);\n        o->data = p;\n",
     "        byte *p = m_new(byte, len + 1);\n"
     "        if (type != &mp_type_str) {\n"
     "            moy_gc_big_note(type, len); // MARKER\n"
     "        }\n"
     "        o->data = p;\n"),
    ("py/objstr.c", "vstr",
     "    data[vstr->len] = '\\0'; // add null byte\n",
     "    data[vstr->len] = '\\0'; // add null byte\n"
     "    if (type != &mp_type_str) {\n"
     "        moy_gc_big_note(type, vstr->len); // MARKER\n"
     "    }\n"),
    ("py/gc.c", "any proto",
     "void *gc_alloc(size_t n_bytes, unsigned int alloc_flags) {\n",
     "void moy_gc_big_any(size_t n); // MARKER\n"
     "void *gc_alloc(size_t n_bytes, unsigned int alloc_flags) {\n"),
    ("py/gc.c", "any",
     "    DEBUG_printf(\"gc_alloc(\" UINT_FMT \" bytes -> \" UINT_FMT \" blocks)\\n\", n_bytes, n_blocks);\n",
     "    DEBUG_printf(\"gc_alloc(\" UINT_FMT \" bytes -> \" UINT_FMT \" blocks)\\n\", n_bytes, n_blocks);\n"
     "    moy_gc_big_any(n_bytes); // MARKER\n"),
    ("py/modgc.c", "verb",
     "static const mp_rom_map_elem_t mp_module_gc_globals_table[] = {\n",
     "mp_obj_t moy_gc_big(size_t at, bool every); // MARKER\n"
     "static mp_obj_t gc_big(size_t n, const mp_obj_t *a) {\n"
     "    return moy_gc_big(mp_obj_get_int(a[0]), n > 1 && mp_obj_is_true(a[1]));\n"
     "}\n"
     "static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(gc_big_obj, 1, 2, gc_big);\n\n"
     "static const mp_rom_map_elem_t mp_module_gc_globals_table[] = {\n"),
    ("py/modgc.c", "row",
     "    { MP_ROM_QSTR(MP_QSTR_collect), MP_ROM_PTR(&gc_collect_obj) },\n",
     "    { MP_ROM_QSTR(MP_QSTR_collect), MP_ROM_PTR(&gc_collect_obj) },\n"
     "    { MP_ROM_QSTR(MP_QSTR_big), MP_ROM_PTR(&gc_big_obj) }, // MARKER\n"),
]
HUNKS = [(f, n, old, new.replace("MARKER", MARKER)) for f, n, old, new in HUNKS]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state(texts, MARKER, k, mpy_dir, "gc big patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! gc big patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (py/objarray.c, "
                    "py/objstr.c, py/gc.c, py/modgc.c)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/objarray.c, objstr.c, modgc.c: gc.big() counts the big "
              "byte buffers")


if __name__ == "__main__":
    main()
