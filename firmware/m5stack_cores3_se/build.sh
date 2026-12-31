#!/usr/bin/env bash
# Moybyte M5Stack CoreS3 SE on MAINLINE MicroPython: the T-Deck's build with
# this board's facts. The shared half is tools/esp32_build_lib.sh; what is here
# is the board's patch ladder -- the T-Deck's, since the panel is the same
# esp_lcd SPI path (native/moy_lcd), each patcher's why in its function -- and
# its sdkconfig facts.
#
#   ./build.sh
#   tools/board_flash.py flash firmware/m5stack_cores3_se --port /dev/ttyACM0
#
# The flash drives the board into the ROM loader itself (board.toml's [flash]
# `before = "usb_reset"`); holding the reset button about 3 s until the green
# LED lights is the manual way (README.md).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
MPY_DIR="${BUILD_DIR}/micropython"
BOARD="MOYBYTE_CORES3"
BOARD_DIR="${SCRIPT_DIR}/boards/${BOARD}"
DIST_DIR="${REPO_ROOT}/dist/cores3"
PATCH_DIR="${REPO_ROOT}/patches"
MODULES_DIR="${SCRIPT_DIR}/modules"
MANIFEST="${BUILD_DIR}/moybyte_cores3_manifest.py"

source "${REPO_ROOT}/tools/esp32_build_lib.sh"
moybyte_resolve_build_python

mkdir -p "${BUILD_DIR}" "${DIST_DIR}"

moybyte_clone_micropython
moybyte_setup_idf esp32s3 \
  "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf"

# moy_lcd needs esp_lcd in the main component's REQUIRES (native/moy_lcd's
# micropython.cmake has why a usermod cannot ask for it).
moybyte_idf_component esp_lcd

moybyte_patch_repr_c
moybyte_patch_map_cache_for_repr_c
moybyte_patch_gc_run_hints
moybyte_patch_gc_meters
# The mark rejects a word outside the heap's areas before it walks them:
# every board takes it (tools/patch_gc_ptr_bounds.py, #363).
moybyte_patch_gc_ptr_bounds
# An allocation steps over the used blocks one before it walked: every board
# takes it (tools/patch_gc_skip_used.py, #414).
moybyte_patch_gc_skip_used
# A sweep frees a grown area only when no block of it is live: every board
# takes it (tools/patch_gc_empty_area.py, #389).
moybyte_patch_gc_empty_area
# A block grown in place to its area's end sent a collect past the area.
# Every board takes it (tools/patch_gc_last_block.py).
moybyte_patch_gc_last_block

# Every board takes it (tools/patch_uzlib_codes.py).
moybyte_patch_uzlib_codes
# The mark stack in PSRAM, 4096 deep: every board with PSRAM takes it
# (tools/patch_gc_stack_psram.py, #363).
moybyte_patch_gc_stack_psram
moybyte_patch_slice_store
# An attribute deleted lets go of what it held: every board takes it
# (tools/patch_attr_del.py).
moybyte_patch_attr_del
# A recursion at its limit keeps the stack its C needs: every board takes it
# (tools/patch_stack_margin.py).
moybyte_patch_stack_margin
moybyte_patch_fatfs_lfn
moybyte_patch_fatfs_close
# A FAT volume's names are UTF-8: every board that carries FAT takes it
# (tools/patch_fatfs_names.py).
moybyte_patch_fatfs_names
# A FAT rename the power cuts is finished at the next mount: every board that
# carries FAT takes it (tools/patch_fatfs_move.py).
moybyte_patch_fatfs_move
# A damaged FAT folder ends with an error: every board that carries FAT takes
# it (tools/patch_fatfs_loop.py).
moybyte_patch_fatfs_loop
# A folder that will not read to its end raises: every board takes it
# (tools/patch_listing_error.py).
moybyte_patch_listing_error
# DECLINED moybyte_patch_no_native_emit -- the Player compiles a cart's functions with the native emitter.
moybyte_patch_import_cache
# The firmware's qstr pools are sorted by hash and searched by it: every board
# takes it, and tools/patch_qstr_hash_order.py carries the measurement.
moybyte_patch_qstr_hash_order
# DECLINED moybyte_patch_qstr_hash_near -- its table is internal SRAM, which an
#    S3 is short of beside its radios, and is measured on a P4 alone.
moybyte_patch_map_load
# The VM's thread state is a `__thread` variable, not a FreeRTOS TLS slot
# whose lookup masks interrupts: tools/patch_thread_state_tls.py carries the
# measurement.
moybyte_patch_thread_state_tls
# A world's actor is a value (tools/patch_actor_value.py): every console takes it.
moybyte_patch_actor_value
# The gc heap's areas are the PSRAM ledger's (native/moy_kernel/memory_budget.md
# section 4.2): pages where they can be, the reserve kept for the C side.
moybyte_patch_gc_ledger
# DECLINED moybyte_patch_gc_split_reserve -- the reserve for a board without
#    PSRAM; the PSRAM ledger holds this one's heap (moybyte_patch_gc_ledger).
moybyte_patch_gc_grow_step
# A grown area gives its free tail back at a sweep, past
# MOYBYTE_GC_SHRINK_MIN (mpconfigboard.h, #386).
moybyte_patch_gc_shrink_tail
# A request of MOYBYTE_GC_SOLO_MIN or more grows an area of its own, which
# the sweep frees once it dies (mpconfigboard.h, #389).
moybyte_patch_gc_solo

# The esp_lcd tx_color no-acquire patch (#66), the T-Deck's: the feeder's bands
# queue without re-acquiring the bus per band.
moybyte_patch_esp_lcd_tx_color

moybyte_patch_native_code_free
# Its machine code in PSRAM, run through the I-bus: no internal SRAM.
moybyte_patch_native_code_psram
# DECLINED moybyte_patch_native_code_icache -- its commit does the cache work
# (moybyte_patch_native_code_psram above).
# A cart's native function raises where bytecode raises, and names its line.
moybyte_patch_native_lines
# A socket's waits are named, and a name's lookup is off the watchdog
# (tools/patch_socket_wait.py).
moybyte_patch_socket_wait
# The save fields on RAM-compiled code alone (MOY_CODE_SAVE, #320).
moybyte_patch_code_save
# A saved copy's machine code runs in place from the code area (#320).
moybyte_patch_native_in_place
moybyte_patch_usj_rx_init
moybyte_patch_pwm_ledc_book
# The cable image puts the OS in ota_0 beside the installer's factory (#385).
moybyte_patch_makeimg_slot
moybyte_patch_mdns_psram
# A TCP connection's control block is a fixed slot, not a heap block made at
# its SYN: one PSRAM block made before app_main, beside lwIP's other blocks.
moybyte_patch_lwip_pcb_pool


# The T-Deck's declines, for the T-Deck's reasons (the same chip and the same
# panel and card arrangement):

# DECLINED moybyte_patch_usj_improv -- Improv's frames off the console: a
# console with a screen sets its Wi-Fi on glass
# (docs/web_console_online_2026-11.md §7).

# DECLINED moybyte_patch_tinyusb_msc_psram -- this board's MSC endpoint buffer
# is one 64-byte full-speed packet (native/moy_usbdisk/moy_tusb_config.h); its
# sector is already gathered in PSRAM.

# DECLINED moybyte_patch_p4_dsi_underrun -- an ESP32-P4 silicon patch (#106):
# the MIPI-DSI bridge-underrun ISR. This board has no DSI peripheral.

# DECLINED moybyte_patch_p4_ppa_srm_mb_order -- an ESP32-P4 silicon patch: the
# PPA SRM engine's macro-block-order bypass. This board has no PPA.

# DECLINED moybyte_patch_p4_ppa_blend_l8 -- an ESP32-P4 silicon patch: the
# PPA blend's 256-colour input. This board has no PPA.

# DECLINED moybyte_patch_p4_coredump_dram -- an ESP32-P4 linker patch: the
# rev < v3 P4's high-SRAM data section. The S3's linker script has none.

# DECLINED moybyte_patch_p4_pie_state -- an ESP32-P4 FreeRTOS patch: the P4's
# vector unit between tasks. This board is no P4.

# DECLINED moybyte_patch_p4_fpu_first_use -- an ESP32-P4 FreeRTOS patch: the
# P4's FPU between tasks. This board is no P4.

# DECLINED moybyte_patch_p4_restart_system -- an ESP32-P4 restart patch: the
# P4's SDMMC host's DMA, which this chip's boards do not use.

# DECLINED moybyte_patch_p4_one_sram_region -- an ESP32-P4 link option.
# DECLINED moybyte_patch_p4_heap_low_sram -- an ESP32-P4 heap patch: the
# rev < v3 P4's low-SRAM heap priority. The S3 has no such region.

# DECLINED moybyte_patch_p4_ppa_trans_context -- an ESP32-P4 driver patch: the
# PPA's transaction elements. This board has no PPA.
# DECLINED moybyte_patch_p4_ppa_idle -- an ESP32-P4 driver patch: when the PPA
# engine counts as free. This board has no PPA.

# DECLINED moybyte_patch_p4_clk_switch -- an ESP32-P4 startup patch: the
# P4's CPU clock switch. This board is an ESP32-S3.

# DECLINED moybyte_patch_p4_usb_fsls_only -- the ESP32-P4 USB host's bus
# speed. This board is an ESP32-S3, with no USB host.

# DECLINED moybyte_patch_p4_usb_hcd_buffer_flash -- the ESP32-P4 USB host
# driver's buffer fill from flash. This board is an ESP32-S3, with no USB
# host.

# DECLINED moybyte_patch_p4_usb_keep -- the ESP32-P4 USB host library's
# blocks kept across a stop. This board is an ESP32-S3.

# The USB host's reset recovery behind a hub (the lib says why).
moybyte_patch_usb_ext_port_recovery

# DECLINED moybyte_patch_hosted_rx_psram -- ESP-Hosted's SDIO transport, the
# P4s' C6 link; this board's radio is on-die and its lwIP buffers already PSRAM
# where it has PSRAM (CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP).

# DECLINED moybyte_patch_esp_hosted_bump -- the ESP-Hosted 2.12.12 bump. That
# component is the P4's radio: a C6 slave over SDIO. This board's WiFi and BLE
# are on-die, and nothing in its build pulls esp_hosted in at all.

# DECLINED moybyte_patch_lfs_sizes -- LittleFS sized for a flash store. The
# store is the SD card; the internal VFS it falls back to without one keeps the
# stock sizes, unmeasured here.

# DECLINED moybyte_patch_sdcard_runs -- machine.SDCard in multi-block runs.
# This board's card is not machine.SDCard, which hangs it by re-initialising the
# panel's SPI host: it is native/moy_sd, which moves its runs itself.

# DECLINED moybyte_patch_stdin_ring -- the 4 KB stdin ring for a UART console.
# This board's serial is the SoC's USB-Serial/JTAG, whose ISR takes only what
# the ring has room for while the USB host waits with the rest, so a heap
# collection costs it throughput and never a byte; the internal SRAM stays.


# DECLINED moybyte_patch_psram_retune -- the #169 temperature retune is
# octal PSRAM's (IDF's Kconfig depends on SPIRAM_MODE_OCT); this board's
# PSRAM is quad (sdkconfig.board).

# A card transfer asked on a PSRAM stack takes no internal DMA block: sdspi's
# command bytes go through the slot's bounce (patches/sdspi_stack_bounce.patch).
moybyte_patch_sdspi_stack_bounce

# A bus whose DMA channel is refused is not made (patches/spi_dma_connect_error.patch).
moybyte_patch_spi_dma_connect

# A task on core 1 runs at the tick that ends its wait, not half a tick later
# (the lib says why).
moybyte_patch_tick_wakes_other_core
moybyte_patch_heap_alloc_top
# DECLINED moybyte_patch_p4_lasting_dma -- an ESP32-P4 patch: the radios here
# need the DMA reserve.
moybyte_patch_i2s_ring
moybyte_patch_intr_table
moybyte_patch_timer_table
moybyte_patch_nimble_queues

# The AES DMA never touches PSRAM: a PSRAM buffer goes through internal DMA
# memory (patches/esp_aes_dma_psram_bounce.patch), so a seal made on a PSRAM
# stack opens.
moybyte_patch_aes_dma_psram_bounce

moybyte_stage_native
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" stage "${SCRIPT_DIR}"
moybyte_stage_uitree_pages
moybyte_stage_uitree_lua
moybyte_stage_handbook
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/gen_device_carts.py" --packed "${MODULES_DIR}/carts_data.py"
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/make_font.py" module "${SCRIPT_DIR}" "${MODULES_DIR}/fonts_data.py"
moybyte_ota_identity cores3 "${REPO_ROOT}/device/moy_ota.py"
moybyte_frozen_manifest "${MANIFEST}"

moybyte_sdkconfig_guard "${BOARD_DIR}" \
  "${MPY_DIR}/ports/esp32/build-${BOARD}/sdkconfig"

moybyte_build_and_collect "${BOARD_PARTITION_CSV}" \
  moybyte_cores3 "full image, cable flash at 0x0"
# The installer in the factory partition (native/moy_installer).
moybyte_build_installer moybyte_cores3
