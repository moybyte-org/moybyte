// THE GC WALK's three reads (moy_gcwalk.c), which moy_kernel's table names on
// a board.

#ifndef MOY_GCWALK_H
#define MOY_GCWALK_H

#include "py/obj.h"

MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gcwalk_islands_obj);
MP_DECLARE_CONST_FUN_OBJ_2(moy_gcwalk_objs_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gcwalk_refs_obj);

#endif // MOY_GCWALK_H
