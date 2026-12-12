# Moybyte P4 (#58): Waveshare ESP32-P4-WIFI6-Touch-LCD-7B.
# Bakes in the C6_WIFI variant of ESP32_GENERIC_P4 (same in-tree sdkconfig
# fragments) plus the board fragment (PSRAM @200MHz for the DSI scan-out,
# 32MB flash).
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

list(APPEND MICROPY_DEF_BOARD
    MICROPY_HW_BOARD_NAME="Moybyte P4 (Waveshare 7B, C6 WiFi)"
    # No `network.WLAN`: the station is the kernel's (MOY_NET_WIFI in
    # mpconfigboard.h), and the port's class is the Zero's fallback alone
    # (device/device_wifi.py kernel_wlan, tests/test_no_vm_calls_in_drivers.py).
    MICROPY_PY_NETWORK_WLAN=0
    # No `bluetooth` module: the BLE keyboard is the kernel's central over
    # NimBLE (native/moy_input, MOY_INPUT_BLE in mpconfigboard.h).
    MICROPY_PY_BLUETOOTH=0
    # The PANEL the shared native/p4/moy_dsi drives: the 7B's EK79007
    # (1024x600, reset GPIO33). The panel facts live behind this one name in
    # modmoy_dsi.c; the Guition P4 names MOY_DSI_PANEL_JD9365 instead.
    MOY_DSI_PANEL_EK79007=1
    # Its backlight, which moy_dsi drives (backlight(), and the kernel's
    # recovery floor): GPIO32, active LOW.
    MOY_DSI_BL_GPIO=32
    MOY_DSI_BL_ACTIVE_LOW=1
)
