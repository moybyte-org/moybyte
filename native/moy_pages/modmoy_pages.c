// The module `moy_pages`: the window's reading (moy_pages.h).

#include "py/obj.h"
#include "py/runtime.h"

#include "moy_pages.h"

// stats(): None on a board with no window; else (window, used, longest free,
// blocks, runs, peak, made, refused), the first four and the peak in bytes.
static mp_obj_t pages_stats(void) {
    moy_pages_stats_t s;
    moy_pages_stats(&s);
    if (s.window == 0) {
        return mp_const_none;
    }
    mp_obj_t t[8] = {
        mp_obj_new_int_from_uint(s.window * MOY_PAGE),
        mp_obj_new_int_from_uint(s.used * MOY_PAGE),
        mp_obj_new_int_from_uint(s.longest * MOY_PAGE),
        MP_OBJ_NEW_SMALL_INT(s.blocks),
        MP_OBJ_NEW_SMALL_INT(s.runs),
        mp_obj_new_int_from_uint(s.peak * MOY_PAGE),
        mp_obj_new_int_from_uint(s.made),
        mp_obj_new_int_from_uint(s.refused),
    };
    return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pages_stats_obj, pages_stats);

static const mp_rom_map_elem_t pages_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_pages) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&pages_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_PAGE), MP_ROM_INT(MOY_PAGE) },
    { MP_ROM_QSTR(MP_QSTR_MIN), MP_ROM_INT(MOY_PAGES_MIN) },
};
static MP_DEFINE_CONST_DICT(pages_globals, pages_globals_table);

const mp_obj_module_t moy_pages_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&pages_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_pages, moy_pages_user_cmodule);
