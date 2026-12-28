include($ENV{MOY_INSTALLER_GEN}/installer.cmake)
set(N ${CMAKE_CURRENT_LIST_DIR}/../../..)
set(srcs installer_main.c installer_card.c installer_screen.c installer_power.c
    ${N}/moy_installer/moy_install.c
    ${N}/moy_net/moy_ota.c ${N}/moy_spine/moy_json.c ${N}/moy_spine/moy_sha256.c
    ${N}/moy_sd/moy_sd.c ${N}/moy_kernel/moy_board.c ${N}/moy_kernel/moy_kmem.c
    ${N}/moy_kernel/moy_mem.c ${N}/moy_kernel/moy_platform.c)
set(incs shim ${N}/moy_installer ${N}/moy_net ${N}/moy_spine ${N}/moy_kernel ${N}/moy_sd
    ${N}/moy_gfx $ENV{MOY_INSTALLER_GEN})
set(defs ${MOY_INSTALLER_DEFINES})
set(reqs)
if(MOY_INSTALLER_NET)
    # The network source: the station, the OS's client (moy_httpc over its
    # connection layer), and MicroPython's littlefs2, built as the port builds
    # it, to read the OS's saved networks.
    # The TLS layer's random bytes are the OS's one random source (moy_seal.h).
    list(APPEND srcs installer_net.c ${N}/moy_net/moy_net_port.c ${N}/moy_net/moy_http.c
         ${N}/moy_net/moy_seal.c
         ${MOY_INSTALLER_LFS2_DIR}/lfs2.c ${MOY_INSTALLER_LFS2_DIR}/lfs2_util.c)
    list(APPEND incs ${MOY_INSTALLER_LFS2_DIR})
    list(APPEND defs MOY_INSTALLER_HAS_NET=1
         LFS2_NO_MALLOC LFS2_NO_DEBUG LFS2_NO_WARN LFS2_NO_ERROR LFS2_NO_ASSERT)
    list(APPEND reqs esp_wifi esp_netif esp_event lwip)
    if(MOY_INSTALLER_NET STREQUAL "hosted")
        # A P4's station is its C6's, over ESP-Hosted (the OS build's copies,
        # tools/installer_build.py link_hosted).
        list(APPEND reqs espressif__esp_hosted espressif__esp_wifi_remote)
        list(APPEND defs MOY_INSTALLER_HOSTED=1)
    endif()
endif()
if(MOY_INSTALLER_SCREEN)
    # The kernel's splash, taken whole: the screen the console boots to.
    list(APPEND srcs ${N}/moy_gfx/moy_scr.c ${N}/moy_gfx/moy_path.c ${N}/moy_gfx/moy_gfx_base.c)
    list(APPEND defs MOY_INSTALLER_SCREEN=1)
    if(MOY_INSTALLER_SCREEN STREQUAL "axs15231b")
        list(APPEND srcs screen_axs.c)
        list(APPEND incs ${MOY_INSTALLER_PANEL_DIR}/moy_axs)
    elseif(MOY_INSTALLER_SCREEN STREQUAL "dsi")
        # Both vendored panel drivers, as the OS's moy_dsi builds them
        # (native/p4/moy_dsi/micropython.cmake); the board's MOY_DSI_PANEL_*
        # names the one screen_dsi.c drives.
        list(APPEND srcs screen_dsi.c ${N}/p4/moy_dsi/vendor_jd9365/esp_lcd_jd9365.c
             ${N}/p4/moy_dsi/vendor/esp_lcd_ek79007.c)
        list(APPEND incs ${N}/p4/moy_dsi ${N}/p4/moy_dsi/vendor_jd9365/include
             ${N}/p4/moy_dsi/vendor/include)
        list(APPEND defs ESP_LCD_EK79007_VER_MAJOR=2 ESP_LCD_EK79007_VER_MINOR=0
             ESP_LCD_EK79007_VER_PATCH=2)
    elseif(MOY_INSTALLER_SCREEN STREQUAL "st7789" OR MOY_INSTALLER_SCREEN STREQUAL "ili9342")
        list(APPEND srcs screen_lcd.c ${N}/moy_lcd/moy_card_power.c)
        list(APPEND incs ${N}/moy_lcd)
    endif()
endif()
if(MOY_INSTALLER_BOARD_SRCS)
    # The board's own C (its rails, its gauge: [installer] board_c) over the
    # kernel's I2C bus.
    list(APPEND srcs ${MOY_INSTALLER_BOARD_SRCS} ${N}/moy_kernel/moy_bus.c)
    list(APPEND reqs driver)
endif()
idf_component_register(
    SRCS ${srcs}
    INCLUDE_DIRS ${incs}
    PRIV_REQUIRES mbedtls app_update bootloader_support esp_partition esp_psram esp_mm
                  esp_timer spi_flash nvs_flash esp_driver_usb_serial_jtag esp_driver_uart
                  esp_driver_gpio
                  esp_lcd esp_driver_spi fatfs sdmmc esp_driver_sdmmc esp_driver_sdspi esp_adc
                  ${reqs})
target_compile_definitions(${COMPONENT_LIB} PRIVATE ${defs})
if(MOY_INSTALLER_NET)
    # moy_seal.c's board half: the chip's generator under its DRBG.
    set_source_files_properties(${N}/moy_net/moy_seal.c TARGET_DIRECTORY ${COMPONENT_LIB}
                                PROPERTIES COMPILE_DEFINITIONS MOY_ON_BOARD=1)
endif()
