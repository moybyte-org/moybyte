# moy_elf for the unix port: its in-place part alone (moy_xip.h), which a host
# reads a C3's modules with, fills their tables for and runs none of; the
# host's own modules load through runtime/host/moyhost_elf.c.

MOY_ELF_DIR := $(USERMOD_DIR)
SRC_USERMOD_C += $(MOY_ELF_DIR)/modmoy_xip.c
SRC_USERMOD_LIB_C += $(MOY_ELF_DIR)/moy_xip.c $(MOY_ELF_DIR)/moy_elf_check.c
# No include path of its own: moy_app reads moy_os.h's presence on its path as
# the process model's (moy_app.h), which a host has not got. Its headers are
# found beside its sources, the rest on the paths their modules add.
