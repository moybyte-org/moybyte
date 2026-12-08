set(N ${CMAKE_CURRENT_LIST_DIR}/../../../native)
# The card's components are always required: a component's CMakeLists cannot
# see -D variables while requirements expand, and an unused one links nothing.
set(card_deps fatfs sdmmc esp_driver_sdmmc esp_driver_sdspi esp_driver_spi)
set(srcs installer.c stubs.c ${N}/moy_net/moy_ota.c ${N}/moy_spine/moy_json.c)
set(incs . ${N}/moy_net ${N}/moy_spine ${N}/moy_kernel)
if(INSTALLER_DISPLAY)
    list(APPEND srcs display.c ${N}/p4/moy_dsi/vendor_jd9365/esp_lcd_jd9365.c)
    list(APPEND incs ${N}/p4/moy_dsi/vendor_jd9365/include)
endif()
idf_component_register(
    SRCS ${srcs}
    INCLUDE_DIRS ${incs}
    PRIV_REQUIRES mbedtls app_update bootloader_support esp_partition esp_psram esp_mm esp_timer
                  spi_flash esp_driver_usb_serial_jtag esp_lcd esp_driver_gpio ${card_deps})
target_compile_definitions(${COMPONENT_LIB} PRIVATE
    INSTALLER_CARD=$<BOOL:${INSTALLER_CARD}> SPIKE_BENCH=$<BOOL:${SPIKE_BENCH}>
    SPIKE_CRASH=$<BOOL:${SPIKE_CRASH}> INSTALLER_DISPLAY=$<BOOL:${INSTALLER_DISPLAY}>)
target_compile_options(${COMPONENT_LIB} PRIVATE -Wno-unused-function)
