#!/usr/bin/env bash
# Moybyte Zero (ESP32-C3) -- the headless cart-store board on a C3, built
# through the #202 port kit: everything shared lives in tools/esp32_build_lib.sh,
# the staged module sets are board.toml data, and what remains here is this
# board's patch ladder and the note beside each patch it DECLINES. The ladder
# is the XIAO Zero's (firmware/seeed_xiao_esp32s3_zero/build.sh), and a decline
# that cites "the XIAO's reason" is argued in full there.
#
# Build -> flash -> look:
#
#   ./build.sh
#   make firmware-flash-c3-zero PORT=/dev/ttyACM0
#   mpremote connect /dev/ttyACM0 repl
#
# The C3's USB-Serial/JTAG takes esptool's default reset into the ROM loader
# and its default hard_reset out of it (board.toml [flash] says why not the
# XIAO's watchdog_reset). If an image ever wedges the USB device: hold BOOT
# (GPIO9) while powering on.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
MPY_DIR="${BUILD_DIR}/micropython"
BOARD="MOYBYTE_C3_ZERO"
BOARD_DIR="${SCRIPT_DIR}/boards/${BOARD}"
DIST_DIR="${REPO_ROOT}/dist/c3_zero"
MODULES_DIR="${SCRIPT_DIR}/modules"
MANIFEST="${BUILD_DIR}/moybyte_c3_zero_manifest.py"

source "${REPO_ROOT}/tools/esp32_build_lib.sh"
moybyte_resolve_build_python
mkdir -p "${BUILD_DIR}" "${DIST_DIR}"

# ---------------------------------------------------------------------------
# 1) MicroPython + ESP-IDF: reused from the P4, which owns the shared
#    checkout; `install.sh esp32c3` brings the RISC-V toolchain on a first run.
# ---------------------------------------------------------------------------
moybyte_clone_micropython
moybyte_setup_idf esp32c3 \
  "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf"

# ---------------------------------------------------------------------------
# 2) The patch ladder: the XIAO's four, and its declines.
# ---------------------------------------------------------------------------
# The kernel's entry (MICROPY_ESP_IDF_ENTRY) and the VM service it runs.
moybyte_patch_native_code_free
# DECLINED moybyte_patch_native_code_psram -- no PSRAM: native code stays in
# internal SRAM, the only executable memory this chip has.
# DECLINED moybyte_patch_native_code_icache -- its commit copies the code into
# internal SRAM, which no cache stands in front of.
# A cart's native function raises where bytecode raises, and names its line.
moybyte_patch_native_lines
# A socket's waits are named, and a name's lookup is off the watchdog
# (tools/patch_socket_wait.py).
moybyte_patch_socket_wait
# DECLINED moybyte_patch_code_save -- MOY_CODE_SAVE (a console saving its own compiles, #320) is the console boards'; this headless board runs no game cart and its header does not carry it
# DECLINED moybyte_patch_native_in_place -- it runs the machine code of a copy this board saves (MOY_CODE_SAVE), which it does not
# An equal-length slice store moves no tail: every board takes it.
moybyte_patch_slice_store
# An attribute deleted lets go of what it held: every board takes it
# (tools/patch_attr_del.py).
moybyte_patch_attr_del
# A recursion at its limit keeps the stack its C needs: every board takes it
# (tools/patch_stack_margin.py).
moybyte_patch_stack_margin
# DECLINED moybyte_patch_fatfs_lfn -- no card and no drive: the image carries
#    no FAT (mpconfigboard.h, the XIAO's reason).
# DECLINED moybyte_patch_fatfs_close -- no FAT file to close, for that reason.
# DECLINED moybyte_patch_fatfs_names -- no FAT name, for that reason.
# DECLINED moybyte_patch_fatfs_move -- no FAT rename, for that reason.
# DECLINED moybyte_patch_fatfs_loop -- no FAT folder, for that reason.
# A folder that will not read to its end raises: every board takes it
# (tools/patch_listing_error.py).
moybyte_patch_listing_error
# No native emitter: no cart is compiled here
# (tools/patch_no_native_emit.py).
moybyte_patch_no_native_emit
moybyte_patch_import_cache
# The firmware's qstr pools are sorted by hash and searched by it: every board
# takes it, and tools/patch_qstr_hash_order.py carries the measurement.
moybyte_patch_qstr_hash_order
# DECLINED moybyte_patch_qstr_hash_near -- internal SRAM for a frame loop this
#    board has not got.
# machine.PWM takes its LEDC channels and timers from the kernel's book: every
# board that links moy_kernel takes it.
moybyte_patch_pwm_ledc_book
# DECLINED moybyte_patch_makeimg_slot -- one factory slot and no installer: its app is the first app partition, as stock.
# Improv's setup over the USB-Serial/JTAG console, and the console taking what
# a host sent while the board booted (the XIAO's reasons).
moybyte_patch_usj_rx_init
moybyte_patch_usj_improv
# The split heap's growth keeps MOYBYTE_GC_SPLIT_RESERVE (mpconfigboard.h) of
# the internal heap outside the Python heap. With no PSRAM that heap is also
# WiFi's, lwIP's and the native tier's, and stock growth takes it to the last
# byte: a C3 Zero in setup mode measured 17 KB left for them.
moybyte_patch_gc_split_reserve
# DECLINED moybyte_patch_gc_ledger -- the gc heap's areas as the PSRAM
#    ledger's: this board has no PSRAM and keeps no ledger table (moy_kmem.h).
# A TCP connection's control block is a slot made with the image: made at
# its SYN, it sat for the connection's life and 2 MSL after wherever a
# session's work had left this one heap, splitting its free run.
moybyte_patch_lwip_pcb_pool

# DECLINED moybyte_patch_thread_state_tls -- measured for a console's frame;
#    this board has none (the XIAO's reason).
# DECLINED moybyte_patch_repr_c -- a cart interpreter's float tax; no cart runs
#    here (the XIAO's reason).
# DECLINED moybyte_patch_map_cache_for_repr_c -- REPR_C's consequence, and this
#    image is REPR_A (the XIAO's reason).
# DECLINED moybyte_patch_gc_run_hints -- paid inside a frame loop this board has
#    not got (the XIAO's reason).
# DECLINED moybyte_patch_actor_value -- this board runs no carts and denies
#    moy_world (the XIAO's reason).
# DECLINED moybyte_patch_map_load -- heap on every map above twelve slots, out
#    of a 32 KB Python heap, for a frame loop this board has not got (the
#    XIAO's reason).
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
# DECLINED moybyte_patch_gc_stack_psram -- no PSRAM: the mark stack stays in
#    the MP state, at mpconfigboard.h's depth.
# DECLINED moybyte_patch_gc_meters -- the PERF line and `heapcaps` it feeds run
#    on neither Zero (the XIAO's reason).
# DECLINED moybyte_patch_mdns_psram -- there is no PSRAM to move the responder's
#    buffers to.
# DECLINED moybyte_patch_tinyusb_msc_psram -- native/moy_usbdisk is denied, and
#    the C3 has no USB OTG for TinyUSB at all.
# DECLINED moybyte_patch_esp_lcd_tx_color -- the SPI colour write without the
# bus acquire, which the T-Deck's and CoreS3's banded feeders queue on:
# the board has no panel.
# DECLINED moybyte_patch_psram_retune -- the S3's MSPI timing for PSRAM; no PSRAM.
# DECLINED moybyte_patch_gc_shrink_tail -- a grown area's free tail given
#    back to the C side; headless, no app opens and closes here, and the
#    heap grows in small steps that leave no large tail to cut.
# DECLINED moybyte_patch_gc_grow_step -- a console's canvas and layers sharing
#    PSRAM with the heap; headless and without PSRAM. Tried at 16 KB steps
#    (2026-11-24) and not taken: a heap grown that slowly met
#    MOYBYTE_GC_SPLIT_RESERVE before it held the boot's release fetch, which
#    raised MemoryError.
# DECLINED moybyte_patch_gc_solo -- a big request's own area, given back to
#    a console's canvas and layers sharing PSRAM with the heap; headless and
#    without PSRAM.
# DECLINED moybyte_patch_p4_dsi_underrun -- an ESP32-P4 silicon patch.
# DECLINED moybyte_patch_p4_ppa_srm_mb_order -- an ESP32-P4 silicon patch.
# DECLINED moybyte_patch_p4_ppa_blend_l8 -- an ESP32-P4 silicon patch.
# DECLINED moybyte_patch_p4_coredump_dram -- an ESP32-P4 linker patch: the
#    rev < v3 P4's high-SRAM data section. The C3's linker script has none.
# DECLINED moybyte_patch_p4_one_sram_region -- an ESP32-P4 link option.
# DECLINED moybyte_patch_p4_heap_low_sram -- an ESP32-P4 heap patch: the
#    rev < v3 P4's low-SRAM heap priority. The C3 has no such region.
# DECLINED moybyte_patch_p4_ppa_trans_context -- an ESP32-P4 driver patch: the
#    PPA's transaction elements. No PPA.
# DECLINED moybyte_patch_p4_ppa_idle -- an ESP32-P4 driver patch: when the PPA
#    engine counts as free. This board has no PPA.
# DECLINED moybyte_patch_p4_clk_switch -- an ESP32-P4 startup patch: the
#    P4's CPU clock switch. Not this chip.
# DECLINED moybyte_patch_hosted_rx_psram -- ESP-Hosted's SDIO transport, the
# P4s' C6 link; this board's radio is on-die and no ESP-Hosted transport is built.

# DECLINED moybyte_patch_p4_pie_state -- an ESP32-P4 FreeRTOS patch: the P4's
# vector unit between tasks. This board is no P4.

# DECLINED moybyte_patch_p4_fpu_first_use -- an ESP32-P4 FreeRTOS patch: the
# P4's FPU between tasks. This board is no P4.

# DECLINED moybyte_patch_p4_restart_system -- an ESP32-P4 restart patch: the
# P4's SDMMC host's DMA, which this chip's boards do not use.

# DECLINED moybyte_patch_sdspi_stack_bounce -- no card, and no PSRAM stack to bounce from.
# DECLINED moybyte_patch_aes_dma_psram_bounce -- the S3's AES DMA off PSRAM; no PSRAM.
# DECLINED moybyte_patch_tick_wakes_other_core -- one core.
# DECLINED moybyte_patch_heap_alloc_top -- no PSRAM, so no page window.
# DECLINED moybyte_patch_p4_lasting_dma -- an ESP32-P4 patch.
# DECLINED moybyte_patch_i2s_ring -- no speaker.
# DECLINED moybyte_patch_intr_table -- one core: a table would cost its DRAM.
# DECLINED moybyte_patch_timer_table -- one core, the same.
# DECLINED moybyte_patch_nimble_queues -- no NimBLE in this image.

# A bus whose DMA channel is refused is not made (patches/spi_dma_connect_error.patch).
moybyte_patch_spi_dma_connect

# DECLINED moybyte_patch_esp_hosted_bump -- the P4's radio; this one is on-die.
# DECLINED moybyte_patch_lfs_sizes -- measured on the P4s' flash only (the
#    XIAO's reason).
# DECLINED moybyte_patch_sdcard_runs -- no card.
# DECLINED moybyte_patch_stdin_ring -- USB-Serial/JTAG backpressures (the XIAO's
#    reason).

# DECLINED moybyte_patch_p4_usb_fsls_only -- the ESP32-P4 USB host's bus
# speed. This board is an ESP32-C3, with no USB host.

# DECLINED moybyte_patch_p4_usb_hcd_buffer_flash -- the ESP32-P4 USB host
# driver's buffer fill from flash. This board is an ESP32-C3, with no USB
# host.

# DECLINED moybyte_patch_p4_usb_keep -- the ESP32-P4 USB host library's
# blocks kept across a stop. This board is an ESP32-C3.

# DECLINED moybyte_patch_usb_ext_port_recovery -- the USB host's reset
# recovery behind a hub. This board has no USB host.

# ---------------------------------------------------------------------------
# 3) Stage: the shared native modules (board.toml [native.shared]) with the web
#    blob generated INTO the staged copy, the shared Python modules (board.toml
#    [modules.*]), then the seed roster PACKED and cut to the core carts by
#    board.toml [roster] (the XIAO's carries its apps and five games too).
# ---------------------------------------------------------------------------
moybyte_stage_native
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" stage "${SCRIPT_DIR}"
ZERO_ONLY="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" roster-only "${SCRIPT_DIR}")"
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/gen_device_carts.py" --packed \
  "${MODULES_DIR}/carts_data.py" --only "${ZERO_ONLY}"

#    The version stamp (#53): `c3_zero` is the board id a manifest would name.
#    With one app slot no manifest installs here; the stamp is the version the
#    board reports.
moybyte_ota_identity c3_zero "${REPO_ROOT}/device/moy_ota.py"

# ---------------------------------------------------------------------------
# 4) Frozen manifest (MicroPython's half is boards/MOYBYTE_C3_ZERO/manifest.py)
#    + partition table + the stale-sdkconfig guard.
# ---------------------------------------------------------------------------
moybyte_frozen_manifest "${MANIFEST}" "${BOARD_DIR}/manifest.py"
moybyte_sdkconfig_guard "${BOARD_DIR}" \
  "${MPY_DIR}/ports/esp32/build-${BOARD}/sdkconfig"

# ---------------------------------------------------------------------------
# 5) Build + collect (shared lib: mpy-cross, the port, the two images and the
#    #168 size guard, which reads the factory slot out of this board's CSV).
#    The merged image cable-flashes at 0x0 (the C3's bootloader offset).
# ---------------------------------------------------------------------------
moybyte_build_and_collect "${BOARD_PARTITION_CSV}" \
  moybyte_c3_zero "full image, cable flash at 0x0"
