// modmoycore_services.c -- the `moycore` module where a board takes moycore
// as its services part (board.toml's `part = "services"`, micropython.cmake's
// THE SERVICES PART): modmoycore_svc.c's rows and nothing else. A whole
// moycore's module is modmoycore.c's, which holds the same rows beside the
// cart runtime's, and only one of the two files is ever compiled.
//
// A file of its own and no #if: MicroPython's qstr and module scan
// preprocesses a usermod's sources without the usermod's compile
// definitions, so a table behind a define is never registered.

#include "py/runtime.h"

#include "modmoycore_svc.h"

static const mp_rom_map_elem_t moycore_svc_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),    MP_ROM_QSTR(MP_QSTR_moycore) },
    { MP_ROM_QSTR(MP_QSTR_svc_start),   MP_ROM_PTR(&modmoycore_svc_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_stop),    MP_ROM_PTR(&modmoycore_svc_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_info),    MP_ROM_PTR(&modmoycore_svc_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_reap),    MP_ROM_PTR(&modmoycore_svc_reap_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_tasks),   MP_ROM_PTR(&modmoycore_svc_tasks_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_step),    MP_ROM_PTR(&modmoycore_svc_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_reset),   MP_ROM_PTR(&modmoycore_svc_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_budget),  MP_ROM_PTR(&modmoycore_svc_budget_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_room),    MP_ROM_PTR(&modmoycore_svc_room_obj) },
};
static MP_DEFINE_CONST_DICT(moycore_svc_globals, moycore_svc_globals_table);

const mp_obj_module_t moycore_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moycore_svc_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moycore, moycore_user_cmodule);
