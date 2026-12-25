# moy_app for the unix and webassembly ports: the twin of micropython.cmake.
# The app ABI's kernel half (README.md); it reads native/moy_spine's tables
# and settings rows, so it builds beside it, and reads native/moy_input's
# pointer type. It also builds native/moy_store's user-files layer and its
# module `moy_ufiles` (moy_ufiles.h): the files role's server, which an image
# that denies this module carries none of. The layer reads covers
# with native/moy_png and writes pictures with the port's `deflate` compressor.
# A Lua app's role names (moy_app_lua.c) build against native/moy_lua's
# headers, and to nothing in an image without them.

MOY_APP_DIR := $(USERMOD_DIR)

SRC_USERMOD_C += $(MOY_APP_DIR)/modmoy_app.c $(MOY_APP_DIR)/../moy_store/modmoy_ufiles.c
SRC_USERMOD_LIB_C += $(MOY_APP_DIR)/moy_app.c $(MOY_APP_DIR)/moy_app_wasm.c $(MOY_APP_DIR)/moy_app_lua.c $(MOY_APP_DIR)/moy_app_lua_dev.c $(MOY_APP_DIR)/../moy_store/moy_ufiles.c
CFLAGS_USERMOD += -I$(MOY_APP_DIR) -I$(MOY_APP_DIR)/../moy_spine -I$(MOY_APP_DIR)/../moy_input \
    -I$(MOY_APP_DIR)/../moy_store -I$(MOY_APP_DIR)/../moy_png -I$(MOY_APP_DIR)/../moy_net \
    -I$(MOY_APP_DIR)/../moy_lua/lua

# The user-files layer's generated face (gen_os, modmoy_ufiles_face.h) holds
# names only modmoy_ufiles.c uses: a change to it alone re-scans every source.
QSTR_GLOBAL_DEPENDENCIES += $(wildcard $(MOY_APP_DIR)/../moy_store/*_face.h)
