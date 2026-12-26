# What a first image is made of beside its own main.c.
set(N ${CMAKE_CURRENT_LIST_DIR}/../../native)
set(FIRST_LIGHT_SRCS ${CMAKE_CURRENT_LIST_DIR}/common.c
    ${N}/moy_gfx/moy_scr.c ${N}/moy_gfx/moy_path.c ${N}/moy_gfx/moy_gfx_base.c
    ${N}/moy_kernel/moy_platform.c ${N}/moy_kernel/moy_kmem.c ${N}/moy_kernel/moy_mem.c)
set(FIRST_LIGHT_INCS ${CMAKE_CURRENT_LIST_DIR} ${N}/moy_gfx ${N}/moy_kernel ${N}/moy_spine)
set(FIRST_LIGHT_REQS esp_lcd esp_driver_spi esp_driver_gpio esp_driver_i2c esp_psram esp_mm
    esp_timer spi_flash esp_driver_usb_serial_jtag)
