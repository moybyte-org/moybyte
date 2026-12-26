# moy_play for the unix and webassembly ports: the module `moy_play` and the
# tick model it carries (micropython.cmake has the board's list).

MOY_PLAY_DIR := $(USERMOD_DIR)

SRC_USERMOD_C += $(MOY_PLAY_DIR)/modmoy_play.c $(MOY_PLAY_DIR)/modmoy_match.c \
    $(MOY_PLAY_DIR)/modmoy_chrome.c
SRC_USERMOD_LIB_C += $(MOY_PLAY_DIR)/moy_tick.c $(MOY_PLAY_DIR)/moy_rt.c \
    $(MOY_PLAY_DIR)/moy_play_rule.c $(MOY_PLAY_DIR)/moy_play.c $(MOY_PLAY_DIR)/moy_play_scripts.c $(MOY_PLAY_DIR)/moy_play_cart.c $(MOY_PLAY_DIR)/moy_shares.c \
    $(MOY_PLAY_DIR)/moy_match.c $(MOY_PLAY_DIR)/moy_match_kernel.c $(MOY_PLAY_DIR)/moy_chrome.c
# A beam's bytes ride the radio's stream (moy_radio.h), which the board's
# moy_net compiles beside its lanes.
SRC_USERMOD_LIB_C += $(MOY_PLAY_DIR)/../moy_net/moy_radio_stream.c
CFLAGS_USERMOD += -I$(MOY_PLAY_DIR) -I$(MOY_PLAY_DIR)/../moy_net -I$(MOY_PLAY_DIR)/../moy_store -I$(MOY_PLAY_DIR)/../moy_spine \
    -I$(MOY_PLAY_DIR)/../moycore -I$(MOY_PLAY_DIR)/../moy_input -I$(MOY_PLAY_DIR)/../moy_kernel \
    -I$(MOY_PLAY_DIR)/../moy_glass -I$(MOY_PLAY_DIR)/../moy_gfx -I$(MOY_PLAY_DIR)/../moy_gfx/libmoy \
    -I$(MOY_PLAY_DIR)/../moy_ui -I$(MOY_PLAY_DIR)/libmoy
