#!/usr/bin/env bash
# Moybyte P4 port (#58): build mainline MicroPython (ESP32_GENERIC_P4, C6_WIFI
# variant) + the P4 silicon tier (native/p4: moy_dsi over the EK79007 MIPI-DSI
# panel, moy_ppa, moy_c6) for the Waveshare
# ESP32-P4-WIFI6-Touch-LCD-7B.
#
# A plain mainline build with USER_C_MODULES -- the strategy both boards use
# now (this board went mainline first, because the deleted lvgl_micropython
# fork had no P4/DSI support, and became the T-Deck port's template). The
# SHARED half of the build lives in tools/esp32_build_lib.sh since 2026-08-17;
# what stays here is this board's patch ladder and sdkconfig facts. Output
# flashes at offset 0x2000:
#   tools/board.py p4 flash   (board.toml [flash] has the offset, rate and stub)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
MPY_DIR="${BUILD_DIR}/micropython"
BOARD="MOYBYTE_P4"
BOARD_DIR="${SCRIPT_DIR}/boards/${BOARD}"
DIST_DIR="${REPO_ROOT}/dist/p4"
MODULES_DIR="${SCRIPT_DIR}/modules"
MANIFEST="${BUILD_DIR}/moybyte_p4_manifest.py"

# shellcheck source=../../tools/esp32_build_lib.sh
source "${REPO_ROOT}/tools/esp32_build_lib.sh"
moybyte_resolve_build_python
# The same board with a v3.x ESP32-P4: MOYBYTE_VARIANT=v3 (native/p4/v3.md).
moybyte_board_variant p4
MPY_DIR="${BUILD_DIR}/micropython"
MANIFEST="${BUILD_DIR}/moybyte_p4_manifest.py"

mkdir -p "${BUILD_DIR}" "${DIST_DIR}" "${MODULES_DIR}"

# ---------------------------------------------------------------------------
# 1) Toolchain: MicroPython at the pinned tag, and ESP-IDF at the lib's
#    MOYBYTE_IDF_VER -- no candidates, so this board OWNS the shared checkout:
#    `.build/esp-idf` here is what the T-Deck and the Guition name rather than
#    clone 600MB again.
#    (In CI every board is its own runner with no sibling to find, so each
#    clones its own -- the ownership only means anything on a desk.)
#
#    It used to name the T-Deck's checkout first, left over from before the
#    shared build lib (2026-08-17) pointed the T-Deck's own build here. Nothing
#    owned that directory afterwards, and BOTH this board's and the Guition's
#    CMake caches had pinned CMAKE_TOOLCHAIN_FILE into it -- an entry CMake
#    will not re-point after the first configure. So its eventual removal was a
#    build break waiting on the calendar, on two boards -- the same stale-cache
#    class that forced a wipe of the T-Deck's build dir on 2026-08-27.
#    Deleted 2026-08-27; one owner now, named in one direction only.
# ---------------------------------------------------------------------------
moybyte_clone_micropython
moybyte_setup_idf esp32p4 "${SCRIPT_DIR}/.build/esp-idf"

# ---------------------------------------------------------------------------
# 2) The patch ladder -- THIS BOARD'S half of the build. All marker-guarded,
#    because both the .build tree and a reused IDF checkout persist.
# ---------------------------------------------------------------------------

# 2a) The P4 SILICON patch (shared lib, both P4 boards): the #106 DSI
#     bridge-underrun ISR and scan-out DMA priorities in the (shared) ESP-IDF
#     checkout. It was this directory's patches/ until 2026-09-06; it lives in
#     patches/p4_*.patch now.
moybyte_patch_p4_dsi_underrun

# 2b) The P4 SRM macro-block-order bypass (shared lib, both P4 boards): the
#     DIG-734 deadlock the Guition P4's rotated present hit (the lib says why).
moybyte_patch_p4_ppa_srm_mb_order

#     The PPA blend's 256-colour input, which draws a moving wallpaper (the
#     lib says why).
moybyte_patch_p4_ppa_blend_l8

#     The core dump's DRAM region on a rev < v3 P4 (the lib says why).
moybyte_patch_p4_coredump_dram

#     A restart brings the SDMMC host's DMA to idle before resetting it (the
#     lib says why).
moybyte_patch_p4_restart_system

#     The FPU's registers zeroed at a task's first use (the lib says why).
moybyte_patch_p4_fpu_first_use

#     The vector unit's state kept whole between tasks (the lib says why).
moybyte_patch_p4_pie_state

#     The low SRAM's heap priority on a rev < v3 P4 (the lib says why).
moybyte_patch_p4_heap_low_sram

#     The link's one SRAM region (the lib says why).
moybyte_patch_p4_one_sram_region

#     The PPA transactions' internal-RAM share (the lib says why).
moybyte_patch_p4_ppa_trans_context

#     The PPA engine's idle state under its lock (the lib says why).
moybyte_patch_p4_ppa_idle

#     The CPU clock switch's suspended-cache window kept in IRAM (the lib says
#     why).
moybyte_patch_p4_clk_switch

#     The USB host's bus at full speed at most: no split transaction behind
#     a hub (the lib says why).
moybyte_patch_p4_usb_fsls_only

#     The USB host controller driver's buffer fill from flash, not IRAM (the
#     lib says why).
moybyte_patch_p4_usb_hcd_buffer_flash

# A task on core 1 runs at the tick that ends its wait, not half a tick later
# (the lib says why).
moybyte_patch_tick_wakes_other_core
moybyte_patch_heap_alloc_top
moybyte_patch_p4_lasting_dma
moybyte_patch_i2s_ring
moybyte_patch_intr_table
moybyte_patch_timer_table
moybyte_patch_nimble_queues

# The USB host's reset recovery behind a hub (the lib says why).
moybyte_patch_usb_ext_port_recovery

# The USB host library's blocks kept across a stop (the lib says why).
moybyte_patch_p4_usb_keep

# 2c) moy_dsi needs esp_lcd, moy_ppa needs esp_driver_ppa (the P4 pixel
#     accelerator) in the main component's REQUIRES.
moybyte_idf_component esp_lcd
moybyte_idf_component esp_driver_ppa
moybyte_idf_component esp_driver_bitscrambler

# 2c') ESP-Hosted 2.7.0 -> 2.12.12 -- the espnow-on-p4 track. The shared lib
#      carries the argument and the glass verdict; wifi measured at RX parity
#      here (2.9-3.0 MB/s against 2.7.0's 3.2).
moybyte_patch_esp_hosted_bump esp32p4
# Its copy of each received frame in PSRAM: lwIP holds it until the socket is
# read, and a download read slowly held a TCP window of internal SRAM (the
# lib and tools/patch_hosted_rx_psram.py say why).
moybyte_patch_hosted_rx_psram

# 2d) Un-static esp_native_code_free_all (#66) -- shared with every board.
#     The kernel's teardown links against it; on a P4 the list it frees stays
#     empty (the port defines no commit: native code lives in the gc heap).
moybyte_patch_native_code_free
# DECLINED moybyte_patch_native_code_psram -- the P4's port commits no native
# code: it runs where the emitter assembled it, in the gc heap (PSRAM).
# The I-caches let go of each new native function's range: the code runs
# from a gc block that other code may have run from.
moybyte_patch_native_code_icache
# A cart's native function raises where bytecode raises, and names its line.
moybyte_patch_native_lines
# A socket's waits are named, and a name's lookup is off the watchdog
# (tools/patch_socket_wait.py).
moybyte_patch_socket_wait
# The save fields on RAM-compiled code alone (MOY_CODE_SAVE, #320).
moybyte_patch_code_save
# A saved copy's machine code runs in place from the code area (#320).
moybyte_patch_native_in_place

# 2e) REPR_C -- applied 2026-08-24, and NOT for the S3's reason. This stood as
#     "DECLINED, an open question" for a week because the only argument was
#     perf (the S3's measured float-boxing gc hitch) and per-board perf
#     verdicts don't transfer. The espnow lockstep match (#7 Phase E) turned
#     it into a CORRECTNESS requirement: both consoles in a match run the same
#     sim from the same inputs, and a 30-bit REPR_C float (the S3s) against a
#     boxed 32-bit single (this board, until now) diverges the two worlds by
#     construction -- measured on glass, P4<->T-Deck Brick Siege: tanks
#     identical, 0/1105 world checksums agreeing, and the same accumulator
#     printing 0.21666668 on one board and 0.216666668 on the other. FLOAT
#     WIDTH IS PART OF THE LOCKSTEP CONTRACT: every board that can hold a
#     link runs REPR_C, and a future board that cannot take REPR_C is a
#     board that cannot join a match until something re-solves this. The
#     perf A/B ran the same day, paired on the same tree and flash cycle:
#     Sky Run 58.0 -> 56.5, Sakura 51.0 -> 51.5 -- ~1.5fps on one cart,
#     noise on the other. It would not have gotten a vote anyway.
#     With it, the map-lookup cache index re-aimed for REPR_C (#77), paired
#     with mpconfigboard.h's 1024-slot table.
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
# A name's hash is read from internal RAM (MOY_QSTR_HASHES in mpconfigboard.h):
# tools/patch_qstr_hash_near.py carries the measurement.
moybyte_patch_qstr_hash_near
# A hash map grows at three quarters full: every console board takes it, and
# tools/patch_map_load.py carries the measurement.
moybyte_patch_map_load
# A world's actor is a value (tools/patch_actor_value.py): every console takes it.
moybyte_patch_actor_value
# The VM's thread state in a `__thread` variable, not a FreeRTOS TLS slot
# whose lookup masks interrupts: tools/patch_thread_state_tls.py carries the
# P4 profile behind it.
moybyte_patch_thread_state_tls
# A TCP connection's control block is a fixed slot, not a heap block made at
# its SYN: one PSRAM block made before app_main.
moybyte_patch_lwip_pcb_pool

# 2f) A 4 KB stdin ring, in TCM, and a UART RX ISR that wakes the reader: this
#     board's serial is the CH343's UART, with no flow control, and the stock
#     260 bytes are 23 ms of line rate against a heap collection of up to
#     ~95 ms. tools/patch_stdin_ring.py carries the sizing, why TCM, and why
#     the wake.
moybyte_patch_stdin_ring

# machine.PWM takes its LEDC channels and timers from the kernel's book,
# as the compiled programs' PWM handles and the backlight do
# (tools/patch_pwm_ledc_book.py).
moybyte_patch_pwm_ledc_book
moybyte_patch_makeimg_slot

# DECLINED moybyte_patch_usj_improv -- Improv's frames off the USB-Serial/JTAG
# console: a console with a screen sets its Wi-Fi on glass
# (docs/web_console_online_2026-11.md §7).
# DECLINED moybyte_patch_usj_rx_init -- the USB-Serial/JTAG console's start.
# This board's console is the CH343's UART, whose ISR is installed with the
# port and takes every byte as it arrives.

# LittleFS sized for a flash store: the cart store is this board's internal
# flash, which the stock sizes program 128 bytes at a time and search for free
# blocks 256 at a time. tools/patch_lfs_sizes.py carries the measurements.
moybyte_patch_lfs_sizes

# DECLINED moybyte_patch_sdcard_runs -- machine.SDCard in multi-block runs.
# This console has no card in play: carts live on the internal flash VFS (the
# moy_sd denial in board.toml says the same for the T-Deck's module).

# The split heap's growth step cap: one growth adds at most the board's
# MOYBYTE_GC_GROW_MAX (mpconfigboard.h says why its value, #363).
moybyte_patch_gc_grow_step
# DECLINED moybyte_patch_gc_shrink_tail -- a grown area's free tail given
#    back to the C side at a sweep (#386). A P4's heap grows to its 2 MB step
#    at boot and keeps it; cut, the area's next request grows a fresh one of
#    up to the step, which its survivors then pin: more held, in more areas,
#    than the uncut heap (2026-12-12; the commit has the readings).
# The gc heap's areas are the PSRAM ledger's (native/moy_kernel/memory_budget.md
# section 4.2): pages where they can be. This board defines no reserve
# (mpconfigboard.h): a P4 keeps none at the desk (2026-12-13).
moybyte_patch_gc_ledger
# DECLINED moybyte_patch_gc_split_reserve -- the reserve for a board without
#    PSRAM; the PSRAM ledger holds this one's heap (moybyte_patch_gc_ledger).
# A request of MOYBYTE_GC_SOLO_MIN or more grows an area of its own, which
# the sweep frees once it dies (mpconfigboard.h, #389).
moybyte_patch_gc_solo

# The mDNS responder's scratch buffers are PSRAM's while it runs, not 1.8 KB of
# the static SRAM the image is held to (tools/image_ledger.py, SRAM_MAX).
moybyte_patch_mdns_psram

# The MSC endpoint buffer, CFG_TUD_MSC_EP_BUFSIZE 8192 here, is PSRAM taken at
# the drive's first start instead of 8 KB of the idle desk's internal .bss.
moybyte_patch_tinyusb_msc_psram

# DECLINED moybyte_patch_esp_lcd_tx_color -- the SPI colour write without the
# bus acquire, which the T-Deck's and CoreS3's banded feeders queue on:
# its panel is MIPI-DSI (native/p4/moy_dsi), which esp_lcd's SPI io never drives.
# DECLINED moybyte_patch_psram_retune -- not applicable. That patch relaxes the
# ESP32-S3 MSPI timing tuner's flash-vendor gate (#169); this is an ESP32-P4 and
# the file does not exist in its build. Its PSRAM constraint is a different one
# entirely (200MHz or the DSI scan-out underruns -- see this dir's README).

# DECLINED moybyte_patch_sdspi_stack_bounce -- its card is SDMMC (native/moy_sd), not sdspi.
# DECLINED moybyte_patch_aes_dma_psram_bounce -- the S3's AES DMA path; a P4's
#    AES DMA takes ESP-IDF's cache-line path, which the patch leaves alone.

# A bus whose DMA channel is refused is not made (patches/spi_dma_connect_error.patch).
moybyte_patch_spi_dma_connect

# ---------------------------------------------------------------------------
# 3) Stage: the shared native modules (board.toml [native.shared] -- the
#    denials, moy_sd/moy_audio/moy_flush, live there WITH their reasons; all
#    plain C, the S3-specific pieces are include-guarded, so they compile
#    unchanged on RISC-V) plus the P4 silicon tier ([native.p4] over
#    native/p4/), with the browser console blob generated into the staged copy
#    (never into the shared native/ tree two builds read -- this used to
#    generate there and race a concurrent T-Deck build); then the shared
#    PYTHON modules (#58 console staging, #161 Phase 3 -- board.toml holds the
#    denylist over runtime/ and the allowlist over device/, and the stager
#    prunes untracked strays); then the generated modules.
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

#    The OTA identity stamp (#53). An app image is board-specific in the
#    strongest way (Xtensa there, RISC-V here), so the manifest url carries the
#    board and the device refuses a manifest naming another one.
moybyte_ota_identity "${BOARD_ID}" "${REPO_ROOT}/device/moy_ota.py"

# ---------------------------------------------------------------------------
# 4) Frozen manifest + partition table (one app slot beside the installer, the
#    auto-vfs tail whose own tail is the code area, #385 -- the default
#    4MiBplus table's ~1.94MB app can't hold the frozen console) + the
#    stale-sdkconfig guard.
# ---------------------------------------------------------------------------
moybyte_frozen_manifest "${MANIFEST}"
moybyte_sdkconfig_guard "${BOARD_DIR}" \
  "${MPY_DIR}/ports/esp32/build-${BOARD}/sdkconfig"

# ---------------------------------------------------------------------------
# 5) Build + collect (shared lib: mpy-cross, the port, the two images and the
#    #168 size guard -- moybyte_app_size_guard runs in there).
# ---------------------------------------------------------------------------
moybyte_build_and_collect "${BOARD_PARTITION_CSV}" \
  "moybyte_${BOARD_ID}" "flash at offset 0x2000"
# The installer in the factory partition (native/moy_installer).
moybyte_build_installer "moybyte_${BOARD_ID}"
