// modmoycore_svc.h -- the `moycore` module's service rows (modmoycore_svc.c):
// the Lua tier's services as Python reaches them, and the app's run a start
// or a launch hands over.
//
// A whole moycore (modmoycore.c) puts these rows in its own table. A
// services-only one (board.toml's `part = "services"` on its moycore take)
// compiles modmoycore_svc.c without it, and modmoycore_services.c's table of
// these rows alone is then `moycore`.

#ifndef MODMOYCORE_SVC_H
#define MODMOYCORE_SVC_H

#include "py/obj.h"

MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(modmoycore_svc_start_obj);
MP_DECLARE_CONST_FUN_OBJ_1(modmoycore_svc_stop_obj);
MP_DECLARE_CONST_FUN_OBJ_1(modmoycore_svc_info_obj);
MP_DECLARE_CONST_FUN_OBJ_1(modmoycore_svc_reap_obj);
MP_DECLARE_CONST_FUN_OBJ_0(modmoycore_svc_tasks_obj);
MP_DECLARE_CONST_FUN_OBJ_0(modmoycore_svc_step_obj);
MP_DECLARE_CONST_FUN_OBJ_0(modmoycore_svc_reset_obj);
MP_DECLARE_CONST_FUN_OBJ_0(modmoycore_svc_budget_obj);
MP_DECLARE_CONST_FUN_OBJ_0(modmoycore_svc_room_obj);

// The app's run a launch hands over: the bytes moy_app's `run()` answers (a
// moy_app_run_t, native/moy_app/moy_app_run.h), read in place for the open
// that copies it, or NULL for None and in an image without native/moy_app.
struct moy_app_run;
const struct moy_app_run *moycore_app_run(mp_obj_t o);

#endif
