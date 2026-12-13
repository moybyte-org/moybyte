// moy_mem's MicroPython binding: the PSRAM ledger (moy_mem.h) as the module
// `moy_mem`, its names those face.json lists, every row generated into
// modmoy_mem_face.h.
//
//   stats()            (psram_free, psram_largest, table_cap, table_used,
//                      table_high, rows, rows_high, refused, over,
//                      cache_refused, drops, drop_bytes, strays, stale)
//   held(kind)         a kind's rows: their blocks and charges, in bytes
//   why()              the last refusal, with its fix
//   kind_name(kind)
//   PROCS .. CACHE, KINDS, ROW_MIN

#include "py/runtime.h"

#include "moy_mem.h"

#include "modmoy_mem_face.h"

static const mp_rom_map_elem_t mem_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_mem) },
    MOY_FACE_MOY_MEM_ROWS
};
static MP_DEFINE_CONST_DICT(mem_globals, mem_globals_table);

const mp_obj_module_t moy_mem_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&mem_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_mem, moy_mem_module);
