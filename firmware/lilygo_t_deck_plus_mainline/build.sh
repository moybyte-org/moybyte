#!/usr/bin/env bash
# Moybyte T-Deck on MAINLINE MicroPython -- THE T-Deck build (the only one since
# the lvgl_micropython fork was deleted, 2026-08-17: this port measured 2ms/frame
# faster on the Bench referee and is the only build whose serial RX works).
#
# One build strategy for both boards: mainline MicroPython + an out-of-tree
# board definition + USER_C_MODULES, exactly like the P4 -- and since
# 2026-08-17 the SHARED HALF of that strategy is literally shared:
# tools/esp32_build_lib.sh carries the steps both build.sh scripts used to
# carry as near-verbatim twins (toolchain setup, native staging, OTA stamp,
# frozen manifest, sdkconfig guard, size guard). What stays HERE is this
# board's own half: the patch ladder and the sdkconfig facts.
#
# Build -> flash -> look:
#
#   ./build.sh
#   make firmware-flash-tdeck-mainline PORT=/dev/ttyACM0
#
# The flash target drives the board into the ROM loader itself: board.toml's
# [flash] declares `before = "usb_reset"`, esptool's USB-Serial/JTAG sequence.
# No button, and no BOOT button exists to press -- the trackball click is GPIO0
# and holding it while powering on is the last resort, not the procedure.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
MPY_DIR="${BUILD_DIR}/micropython"
BOARD="MOYBYTE_TDECK"
BOARD_DIR="${SCRIPT_DIR}/boards/${BOARD}"
DIST_DIR="${REPO_ROOT}/dist/tdeck_mainline"
# The shared trees are repo-root (native/ the shared C usermods -- staged by
# board.toml [native.shared], never referenced by name here; patches/ the
# IDF/MicroPython patches). Nothing here may resolve inside a BOARD directory.
PATCH_DIR="${REPO_ROOT}/patches"
MODULES_DIR="${SCRIPT_DIR}/modules"
MANIFEST="${BUILD_DIR}/moybyte_tdeck_manifest.py"

# shellcheck source=../../tools/esp32_build_lib.sh
source "${REPO_ROOT}/tools/esp32_build_lib.sh"
moybyte_resolve_build_python

mkdir -p "${BUILD_DIR}" "${DIST_DIR}"

# ---------------------------------------------------------------------------
# 1) Toolchain: MicroPython at the pinned tag (our OWN checkout -- sharing one
#    with the P4 would mean two boards racing the same sed-patched
#    esp32_common.cmake and the same build-<BOARD>/ sdkconfig guards), and
#    ESP-IDF, reusing the P4's checkout when it exists.
# ---------------------------------------------------------------------------
moybyte_clone_micropython
moybyte_setup_idf esp32s3 \
  "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf"

# ---------------------------------------------------------------------------
# 2) The patch ladder -- THIS BOARD'S half of the build. All marker-guarded,
#    because both .build trees persist across builds.
# ---------------------------------------------------------------------------

# 2a) moy_lcd needs esp_lcd in the main component's REQUIRES.
moybyte_idf_component esp_lcd

# 2b) REPR_C unboxed floats (#66) -- the chip-class lever this board measured --
#     and the map-lookup cache index re-aimed for it (#77), which pays with the
#     512-slot table mpconfigboard.h declares and measured null alone.
moybyte_patch_repr_c
moybyte_patch_map_cache_for_repr_c
# Size-class run hints for gc_alloc (#66): every console board takes it; the
# lib and tools/patch_gc_run_hints.py say why, and the verdict is per board.
moybyte_patch_gc_run_hints
# The gc meters (gc.pauses, gc.areas, gc.since): every console board takes them,
# for the PERF line's gc= field, the dev channel's `heapcaps` word and when the
# console collects (`Workstation.heap_tidy`).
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
# An equal-length slice store moves no tail: every board takes it, and
# tools/patch_slice_store.py carries the measurement.
moybyte_patch_slice_store
# An attribute deleted lets go of what it held: every board takes it
# (tools/patch_attr_del.py).
moybyte_patch_attr_del
# A recursion at its limit keeps the stack its C needs: every board takes it
# (tools/patch_stack_margin.py).
moybyte_patch_stack_margin
# FatFS's long-name buffer on the calling task's stack, which the re-entrant
# oofatfs needs (mpconfigboard.h, tools/patch_fatfs_lfn.py).
moybyte_patch_fatfs_lfn
# A FAT file's close is final: every board that carries FAT takes it (tools/patch_fatfs_close.py).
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
# A found extensible built-in enters sys.modules: every board takes it,
# and tools/patch_import_cache.py carries the measurement.
moybyte_patch_import_cache
# The firmware's qstr pools are sorted by hash and searched by it: every board
# takes it, and tools/patch_qstr_hash_order.py carries the measurement.
moybyte_patch_qstr_hash_order
# DECLINED moybyte_patch_qstr_hash_near -- its table is internal SRAM, which an
#    S3 is short of beside its radios, and is measured on a P4 alone.
# A hash map grows at three quarters full: every console board takes it, and
# tools/patch_map_load.py carries the measurement.
moybyte_patch_map_load
# A world's actor is a value (tools/patch_actor_value.py): every console takes it.
moybyte_patch_actor_value
# The VM's thread state is a `__thread` variable, not a FreeRTOS TLS slot
# whose lookup masks interrupts: tools/patch_thread_state_tls.py carries the
# measurement.
moybyte_patch_thread_state_tls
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

# 2d) esp_lcd tx_color no-acquire (#66), applied to the IDF tree.
#     A continuation colour write (lcd_cmd < 0) is queue-only, but esp_lcd still
#     calls spi_device_acquire_bus first, which waits for the device's in-flight
#     transactions -- so every banded flush blocks on the previous band's DMA.
#     Confirmed still present on IDF master: no esp_lcd_spi_flags_t controls it.
#
#     THE FLUSH OVERLAP DEPENDS ON THIS, as of the kick/pump/drain split. It
#     used to be optional here ("show() fences on its own completion counter, so
#     without the patch it is merely serialized") and that is no longer true:
#     without it, every band queued by moy_lcd_pump would first wait out the
#     previous band's DMA, INSIDE the interpreter -- in a 2ms timer callback and
#     in moy_gfx's draw gate, ~3ms a time. That is plausibly slower than the
#     blocking flush it replaced. The build has no way to check this at runtime,
#     so the on-glass tell is a PUMP line whose pump= is near the whole transfer
#     (~14ms) instead of ~3-4ms.
moybyte_patch_esp_lcd_tx_color

# 2e) Un-static esp_native_code_free_all (#66) -- shared with the P4.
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

# The console is the SoC's USB-Serial/JTAG: it takes, when it starts, what a
# host sent during the bootloader, instead of leaving it in the FIFO for a
# whole boot (tools/patch_usj_rx_init.py).
moybyte_patch_usj_rx_init
# DECLINED moybyte_patch_usj_improv -- Improv's frames off the console: a
# console with a screen sets its Wi-Fi on glass
# (docs/web_console_online_2026-11.md §7).

# machine.PWM takes its LEDC channels and timers from the kernel's book,
# as the compiled programs' PWM handles and the backlight do
# (tools/patch_pwm_ledc_book.py).
moybyte_patch_pwm_ledc_book
# The cable image puts the OS in ota_0 beside the installer's factory (#385).
moybyte_patch_makeimg_slot

# 2f) PSRAM temperature retune (#169) -- REQUIRED by this board's 120MHz octal
#     MSPI setting in sdkconfig.board, not optional alongside it.
moybyte_patch_psram_retune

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

# The mDNS responder's scratch and its task's stack are PSRAM while it runs
# (the SSH server's `<name>.local`), not internal SRAM
# (tools/patch_mdns_psram.py).
moybyte_patch_mdns_psram
# A TCP connection's control block is a fixed slot, not a heap block made at
# its SYN: one PSRAM block made before app_main, beside lwIP's other blocks.
moybyte_patch_lwip_pcb_pool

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

# ---------------------------------------------------------------------------
# 3) Stage: the shared native modules (board.toml [native.shared] -- the
#    C-module list is DATA, exactly like the Python one; there is no module
#    list in this script and there must never be one again) with the browser
#    console blob generated into the staged copy; then the shared PYTHON
#    modules (#161 Phase 3, board.toml [modules.*] -- runtime/ by denylist,
#    device/ by allowlist, with the stager pruning untracked strays); then the
#    C engine's compiled pages, the UI tree's Lua layer and the GENERATED
#    modules (`keep` in board.toml names them).
# ---------------------------------------------------------------------------
moybyte_stage_native
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" stage "${SCRIPT_DIR}"
moybyte_stage_uitree_pages
moybyte_stage_uitree_lua
moybyte_stage_handbook

#    carts_data.py is built from system_carts/ so the seed + embedded-fallback
#    carts can never drift from the host source of truth. PACKED (2026-08-30):
#    one raw-deflate blob per cart instead of 732 KB of literal source, because
#    the roster only grows and the slot does not. `moy_carts.seed_any` picks the
#    decoder off the roster's FORM, so nothing else in the boot changed.
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/gen_device_carts.py" --packed "${MODULES_DIR}/carts_data.py"

#    fonts_data.py: the font set this board's tier takes (tools/make_font.py,
#    native/moy_ui/fonts/), frozen so its bytes stay in flash.
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/make_font.py" module "${SCRIPT_DIR}" "${MODULES_DIR}/fonts_data.py"

#    The OTA identity stamp (#53). BOARD "tdeck" is the same id the deleted
#    fork build stamped, kept on purpose: an OTA payload is an app-partition
#    image and the manifest is per board.
moybyte_ota_identity tdeck "${REPO_ROOT}/device/moy_ota.py"

# ---------------------------------------------------------------------------
# 4) Frozen manifest + partition table + the stale-sdkconfig guard.
# ---------------------------------------------------------------------------
moybyte_frozen_manifest "${MANIFEST}"
moybyte_sdkconfig_guard "${BOARD_DIR}" \
  "${MPY_DIR}/ports/esp32/build-${BOARD}/sdkconfig"

# ---------------------------------------------------------------------------
# 5) Build + collect (shared lib: mpy-cross, the port, the two images and the
#    #168 size guard -- moybyte_app_size_guard runs in there). The merged
#    image cable-flashes at 0x0 (the S3's bootloader offset; the P4's is
#    0x2000).
# ---------------------------------------------------------------------------
moybyte_build_and_collect "${BOARD_PARTITION_CSV}" \
  moybyte_tdeck "full image, cable flash at 0x0"
# The installer in the factory partition (native/moy_installer).
moybyte_build_installer moybyte_tdeck
