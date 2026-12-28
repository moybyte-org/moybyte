# moy_ui for the unix and webassembly ports: the twin of micropython.cmake.
# The widget toolkit's bodies in C with style and strings as data (README.md).

MOY_UI_DIR := $(USERMOD_DIR)

SRC_USERMOD_C += $(MOY_UI_DIR)/modmoy_ui.c
SRC_USERMOD_LIB_C += $(MOY_UI_DIR)/moy_ui.c $(MOY_UI_DIR)/moy_ui_glyph.c $(MOY_UI_DIR)/moy_ui_draw.c $(MOY_UI_DIR)/moy_ui_paint.c $(MOY_UI_DIR)/moy_ui_depth.c $(MOY_UI_DIR)/moy_ui_parts.c \
    $(MOY_UI_DIR)/moy_ui_interact.c $(MOY_UI_DIR)/moy_ui_sink.c $(MOY_UI_DIR)/moy_ui_api.c \
    $(MOY_UI_DIR)/moy_ui_api_text.c $(MOY_UI_DIR)/moy_ui_api_kept.c $(MOY_UI_DIR)/moy_ui_api_pan.c $(MOY_UI_DIR)/moy_ui_api_table.c \
    $(MOY_UI_DIR)/moy_ui_api_pop.c $(MOY_UI_DIR)/moy_ui_api_host.c $(MOY_UI_DIR)/moy_ui_text.c $(MOY_UI_DIR)/moy_ui_run.c \
    $(MOY_UI_DIR)/moy_ui_tables.c $(MOY_UI_DIR)/moy_theme.c
CFLAGS_USERMOD += -I$(MOY_UI_DIR) -I$(MOY_UI_DIR)/../moy_gfx -I$(MOY_UI_DIR)/../moy_gfx/libmoy \
    -I$(MOY_UI_DIR)/../moy_glass \
    -I$(MOY_UI_DIR)/../moy_spine
# A generated face (gen_os, *_face.h) holds names only its includer uses, and
# the qstr pass re-scans a source only when that source changed: a face that
# changes alone re-scans every source, as a QSTR_GLOBAL_DEPENDENCIES entry.
# The override dict's keys (modmoy_ui_over.h, a key's MP_QSTR_ only there) are
# one of those.
QSTR_GLOBAL_DEPENDENCIES += $(wildcard $(MOY_UI_DIR)/*_face.h) $(MOY_UI_DIR)/modmoy_ui_over.h
