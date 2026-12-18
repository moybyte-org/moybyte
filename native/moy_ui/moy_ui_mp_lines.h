// A MicroPython object a text view reads its lines from in place (moy_ui_api_text_view's
// `L`), with no list made: its type's protocol slot holds this, `name` MP_QSTR_moy_ui_lines
// (moy_uitree.Doc's lines, native/moy_uitree/modmoy_uitree_doc.c). A list or a tuple of str
// is the other way a caller hands its lines.
#ifndef MOY_UI_MP_LINES_H
#define MOY_UI_MP_LINES_H

#include "py/obj.h"
#include "moy_ui_api.h"

typedef struct {
    uint16_t name;
    void (*lines)(mp_obj_t o, moy_ui_lines_t *L);
} moy_ui_lines_p_t;

#endif
