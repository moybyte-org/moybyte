set(N ${CMAKE_CURRENT_LIST_DIR}/../../../native)
idf_component_register(
    SRCS first_light.c ${N}/moy_gfx/moy_scr.c ${N}/moy_gfx/moy_path.c ${N}/moy_gfx/moy_gfx_base.c
         ${N}/moy_kernel/moy_platform.c ${N}/moy_kernel/moy_kmem.c ${N}/moy_kernel/moy_mem.c
    INCLUDE_DIRS ${N}/moy_gfx ${N}/moy_kernel ${N}/moy_spine
    PRIV_REQUIRES esp_lcd esp_driver_spi esp_driver_gpio esp_driver_i2c esp_psram esp_mm esp_timer
                  spi_flash esp_driver_usb_serial_jtag)
