# moy_store for the unix and webassembly ports: the twin of micropython.cmake.

MOY_STORE_DIR := $(USERMOD_DIR)
SRC_USERMOD_C += $(MOY_STORE_DIR)/modmoy_store.c $(MOY_STORE_DIR)/moy_card.c $(MOY_STORE_DIR)/moy_code.c
SRC_USERMOD_LIB_C += $(MOY_STORE_DIR)/moy_cache.c $(MOY_STORE_DIR)/moy_vol.c $(MOY_STORE_DIR)/moy_kvfs.c $(MOY_STORE_DIR)/moy_fs.c $(MOY_STORE_DIR)/moy_pmem.c $(MOY_STORE_DIR)/moy_plog.c $(MOY_STORE_DIR)/moy_save.c \
    $(MOY_STORE_DIR)/moy_cat.c $(MOY_STORE_DIR)/moy_seed.c $(MOY_STORE_DIR)/moy_journal.c \
    $(MOY_STORE_DIR)/moy_pack.c $(MOY_STORE_DIR)/moy_img.c $(MOY_STORE_DIR)/moy_files.c $(MOY_STORE_DIR)/moy_shelf.c \
    $(MOY_STORE_DIR)/moy_removed.c $(MOY_STORE_DIR)/moy_gone.c \
    $(MOY_STORE_DIR)/../moy_spine/moy_json.c $(MOY_STORE_DIR)/../moy_spine/moy_sha256.c
# LFS2_SHRINKNONRELOCATING: the give-back's shrink (micropython.cmake has why);
# CFLAGS_USERMOD is every source's, lib/littlefs/lfs2.c's too.
CFLAGS_USERMOD += -I$(MOY_STORE_DIR) -I$(MOY_STORE_DIR)/../moy_spine -DMOY_STORE_MICROPYTHON=1 \
    -DLFS2_SHRINKNONRELOCATING=1
