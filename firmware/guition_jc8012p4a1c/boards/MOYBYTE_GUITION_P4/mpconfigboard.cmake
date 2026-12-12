# Moybyte Guition P4: Guition JC8012P4A1C (ESP32-P4NRW32 + ESP32-C6, 10.1"
# 800x1280 MIPI-DSI). Bakes in the C6_WIFI variant of ESP32_GENERIC_P4 (same
# in-tree sdkconfig fragments) plus the board fragment (PSRAM @200MHz for the
# DSI scan-out, 16MB flash, the OTA-shaped partition table).
set(IDF_TARGET esp32p4)

set(SDKCONFIG_DEFAULTS
    boards/sdkconfig.base
    boards/sdkconfig.p4
    boards/sdkconfig.p4_wifi_common
    boards/sdkconfig.p4_wifi_c6
    ${MICROPY_BOARD_DIR}/sdkconfig.board
)

# A debug image's extra fragment (native/moy_kernel/sdkconfig.heaptrace) when
# the build names one; moybyte_sdkconfig_guard stamps it.
if(NOT "$ENV{MOYBYTE_SDKCONFIG_EXTRA}" STREQUAL "")
    list(APPEND SDKCONFIG_DEFAULTS $ENV{MOYBYTE_SDKCONFIG_EXTRA})
endif()

# The GSL3680's firmware, which the kernel's touch driver uploads
# (MOY_INPUT_TOUCH_FW in mpconfigboard.h).
list(APPEND MICROPY_SOURCE_BOARD ${MICROPY_BOARD_DIR}/gsl_fw_jc8012.c)

list(APPEND MICROPY_DEF_BOARD
    MICROPY_HW_BOARD_NAME="Moybyte Guition P4 (JC8012P4A1C, C6 WiFi)"
    # No `network.WLAN`: the station is the kernel's (MOY_NET_WIFI in
    # mpconfigboard.h), and the port's class is the Zero's fallback alone
    # (device/device_wifi.py kernel_wlan, tests/test_no_vm_calls_in_drivers.py).
    MICROPY_PY_NETWORK_WLAN=0
    # No `bluetooth` module: the BLE keyboard is the kernel's central over
    # NimBLE (native/moy_input, MOY_INPUT_BLE in mpconfigboard.h).
    MICROPY_PY_BLUETOOTH=0
    # The PANEL the shared native/p4/moy_dsi drives: this board's JD9365
    # (800x1280 portrait-native, reset GPIO27, 2-lane DSI @1500Mbps, DPI
    # 60MHz -- the factory demo's numbers). The panel facts live behind this
    # one name in modmoy_dsi.c.
    MOY_DSI_PANEL_JD9365=1
    # The panel's NATIVE scan, unmirrored: the desk is rotated onto it by the
    # PPA (device/dsi_panel.py RotatedCompositor), and which way is up is
    # guition_p4_display.ROTATION (90/270) -- one knob, not two. (The factory
    # demo mirrors both axes for its portrait image; 1 reproduces that.)
    MOY_DSI_MIRROR_XY=0
    # Its backlight, which moy_dsi drives (backlight(), and the kernel's
    # recovery floor): GPIO23, active HIGH.
    MOY_DSI_BL_GPIO=23
    MOY_DSI_BL_ACTIVE_LOW=0
)
