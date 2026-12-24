# moy_world for the unix and webassembly ports: the twin of micropython.cmake.
# The 2D event world (moy_world.h) and its Python face, the module `moy_world`.
MOY_WORLD_DIR := $(USERMOD_DIR)
SRC_USERMOD_C += $(MOY_WORLD_DIR)/modmoy_world.c
SRC_USERMOD_LIB_C += $(MOY_WORLD_DIR)/moy_world.c
# MOYCORE_WORLD: a build that takes this module opens its Lua face in moycore
# (native/moycore/moycore_world.h).
CFLAGS_USERMOD += -DMOYCORE_WORLD=1 -I$(MOY_WORLD_DIR) -I$(MOY_WORLD_DIR)/../moy_kernel
