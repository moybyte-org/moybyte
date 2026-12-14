set(IDF_TARGET esp32c3)

# MicroPython's ESP32_GENERIC_C3 fragments without sdkconfig.ble (no NimBLE in
# this image: mpconfigboard.h), then this board's.
set(SDKCONFIG_DEFAULTS
    boards/sdkconfig.base
    boards/sdkconfig.riscv
    boards/ESP32_GENERIC_C3/sdkconfig.c3usb
    ${MICROPY_BOARD_DIR}/sdkconfig.board
)

# A debug image's extra fragment (native/moy_kernel/sdkconfig.heaptrace) when
# the build names one; moybyte_sdkconfig_guard stamps it.
if(NOT "$ENV{MOYBYTE_SDKCONFIG_EXTRA}" STREQUAL "")
    list(APPEND SDKCONFIG_DEFAULTS $ENV{MOYBYTE_SDKCONFIG_EXTRA})
endif()

list(APPEND MICROPY_DEF_BOARD
    MICROPY_HW_BOARD_NAME="Moybyte Zero (ESP32-C3)"
    # The station asks 8.5 dBm at most: the SuperMini's antenna falls off a
    # cliff above 11 (native/moy_net/moy_net.h, THE BOARD'S CAP).
    MOY_WIFI_TXP_CAP=34u
)

set(MICROPY_PY_BTREE OFF)
