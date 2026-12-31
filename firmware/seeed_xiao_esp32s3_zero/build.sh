#!/usr/bin/env bash
# Moybyte Zero (Seeed XIAO ESP32-S3) -- the headless cart-store board, built
# through the #202 port kit like every other board since the Guition:
# everything shared lives in tools/esp32_build_lib.sh, the staged module sets
# are board.toml data, and what remains here is this board's (very short) patch
# ladder and the note beside each patch it DECLINES.
#
# This board was promoted to a real build target on 2026-08-29 (owner call).
# It spent 2026-07..2026-08 running stock MicroPython with the shared modules
# PUSHED as plain files -- see README.md for what that bought and why it ended.
#
# Build -> flash -> look:
#
#   ./build.sh
#   make firmware-flash-zero PORT=/dev/ttyACM0
#   mpremote connect /dev/ttyACM0 repl
#
# If an image ever wedges the USB device: hold the board's BOOT button while
# powering on to reach the ROM loader. From a RUNNING MicroPython the safe way
# in is `machine.bootloader()`, and the way OUT is
# `esptool --after watchdog_reset` -- NOT hard_reset, which does nothing here.
# An esptool DTR dance against the running TinyUSB CDC has wedged the USB
# device before (README, hardware facts).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
MPY_DIR="${BUILD_DIR}/micropython"
BOARD="MOYBYTE_ZERO"
BOARD_DIR="${SCRIPT_DIR}/boards/${BOARD}"
DIST_DIR="${REPO_ROOT}/dist/zero"
MODULES_DIR="${SCRIPT_DIR}/modules"
MANIFEST="${BUILD_DIR}/moybyte_zero_manifest.py"

# shellcheck source=../../tools/esp32_build_lib.sh
source "${REPO_ROOT}/tools/esp32_build_lib.sh"
moybyte_resolve_build_python

mkdir -p "${BUILD_DIR}" "${DIST_DIR}"

# ---------------------------------------------------------------------------
# 1) Toolchain: our OWN MicroPython checkout (sharing one would race the other
#    boards' sed-patched esp32_common.cmake -- and this board patches NEITHER,
#    so a shared tree would silently hand it the siblings' patches), and
#    ESP-IDF reused from the P4, which owns the shared checkout.
# ---------------------------------------------------------------------------
moybyte_clone_micropython
moybyte_setup_idf esp32s3 \
  "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf"

# ---------------------------------------------------------------------------
# 2) The patch ladder -- ONE patch, and that is this board's shortest
#    description. Every shared patch is per-board and OPT-IN, and a board that
#    does not call one declines it HERE IN WRITING (`# DECLINED <fn> <reason>`
#    -- board.toml's `[[deny]] why=` in the one file that is not board.toml).
#    Silence is neither, and `tests/test_board_routing.py` fails a build.sh
#    that is silent.
#
# Un-static esp_native_code_free_all: the kernel's VM service (native/
# moy_kernel, the entry here as on every board) frees the native-code arena in
# its teardown, which links against the port's function.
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
# DECLINED moybyte_patch_code_save -- MOY_CODE_SAVE (a console saving its own compiles, #320) is the console boards'; this headless board runs no game cart and its header does not carry it
# DECLINED moybyte_patch_native_in_place -- it runs the machine code of a copy this board saves (MOY_CODE_SAVE), which it does not
#
# An equal-length slice store moves no tail: every board takes it, and
# tools/patch_slice_store.py carries the measurement.
moybyte_patch_slice_store
# An attribute deleted lets go of what it held: every board takes it
# (tools/patch_attr_del.py).
moybyte_patch_attr_del
# A recursion at its limit keeps the stack its C needs: every board takes it
# (tools/patch_stack_margin.py).
moybyte_patch_stack_margin
# DECLINED moybyte_patch_fatfs_lfn -- the long-name buffer on the stack, for a
# re-entrant oofatfs: no card and no drive mounts here, so the image carries
# no FAT (mpconfigboard.h).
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
# A found extensible built-in enters sys.modules: every board takes it,
# and tools/patch_import_cache.py carries the measurement.
moybyte_patch_import_cache
# The firmware's qstr pools are sorted by hash and searched by it: every board
# takes it, and tools/patch_qstr_hash_order.py carries the measurement.
moybyte_patch_qstr_hash_order
# DECLINED moybyte_patch_qstr_hash_near -- internal SRAM for a frame loop this
#    board has not got.

# machine.PWM takes its LEDC channels and timers from the kernel's book,
# as the compiled programs' PWM handles and the backlight do
# (tools/patch_pwm_ledc_book.py).
moybyte_patch_pwm_ledc_book
# DECLINED moybyte_patch_makeimg_slot -- two slots and no installer: its app is ota_0, the first app partition, as stock.

# The console is the SoC's USB-Serial/JTAG, and Improv's setup (below) writes
# to it while the board boots, right after a flash: it takes what arrived
# during the bootloader instead of leaving it in the FIFO, where a close and
# reopen turns the host's line-state request into a Ctrl-C to the boot
# (tools/patch_usj_rx_init.py).
moybyte_patch_usj_rx_init
# Improv Wi-Fi's frames off the console before the REPL sees them: first
# setup over the cable (native/moy_kernel/moy_improv.h, MOY_IMPROV in
# mpconfigboard.h; tools/patch_usj_improv.py).
moybyte_patch_usj_improv

# DECLINED moybyte_patch_thread_state_tls -- the VM's thread state as a
#    `__thread` variable: measured where a person waits for a frame, and this
#    board draws none.
#
# DECLINED moybyte_patch_repr_c -- unboxed 30-bit floats (#66). The lever is a
#    CART INTERPRETER tax: REPR_A boxes every float RESULT in 16 bytes of heap,
#    sakura measured ~73KB of that per frame, and the heap-wrap collect it
#    forces is the 130-175ms micro-stutter. Every term in that sentence is a
#    cart frame loop, and this board has neither: carts run in the BROWSER when
#    they are paired with a Zero, and this image compiles in neither moy_lua nor
#    moycore. What is left is a non-default object representation carried by the
#    board with the least on-glass coverage in the fleet, for no measurable win.
#    Revisit the day something on this flash executes a cart.
#
# DECLINED moybyte_patch_map_cache_for_repr_c -- the map-lookup cache index
#    re-aim (#77) is a consequence of REPR_C: it shifts by the tag width REPR_C
#    uses, and on this REPR_A image the stock index already reaches every slot,
#    so taking it would fold four qstrs into one. The patch refuses a tree
#    without REPR_C anyway. Goes with REPR_C the day this board takes that.
#
# DECLINED moybyte_patch_gc_run_hints -- size-class free-run hints for gc_alloc
#    (#66). The walk they remove is paid per multi-block allocation inside a
#    frame loop, and this board has no frame loop: its webhost allocates per
#    request. Taken the day something here allocates at a rate, with the
#    rebuild and the boot check that costs.
#
# DECLINED moybyte_patch_actor_value -- the 2D world's actors as values, for a
#    board that runs carts; this one denies moy_world.
#
# DECLINED moybyte_patch_map_load -- a hash map grown at three quarters full
#    shortens the probe a missing attribute walks, paid for in heap on every
#    map above twelve slots. It is bought per frame and this board has no
#    frame loop. Taken the day something here looks names up at a rate.
#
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
# DECLINED moybyte_patch_gc_meters -- gc.pauses() feeds the PERF line and
#    gc.areas() the dev channel's `heapcaps`; this board runs neither.
#
# The mDNS responder's scratch and its task's stack are PSRAM, not internal
# SRAM (tools/patch_mdns_psram.py). This board's responder runs for its whole
# power-on (it is found by name), so both would otherwise hold internal SRAM
# for good: the scratch as .bss, the 4 KB stack from the heap.
moybyte_patch_mdns_psram
# A TCP connection's control block is a fixed slot, not a heap block made at
# its SYN: one PSRAM block made before app_main, beside lwIP's other blocks.
moybyte_patch_lwip_pcb_pool

# DECLINED moybyte_patch_tinyusb_msc_psram -- this board denies
# native/moy_usbdisk, so TinyUSB's MSC class is not built.

# DECLINED moybyte_patch_esp_lcd_tx_color -- the SPI colour write without the
# bus acquire, which the T-Deck's and CoreS3's banded feeders queue on:
# the board has no panel.
# DECLINED moybyte_patch_psram_retune -- the #169 vendor-gate patch. This is
#    NOT a "no carts" argument, because the PSRAM is real (8MB octal, and the
#    heap and the lwIP buffers both live in it). It is a dependency argument:
#    the patch relaxes a vendor gate inside IDF's MSPI *timing tuning* task,
#    which is only compiled in by
#    CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR -- a member of the
#    five-flag 120MHz profile. sdkconfig.board keeps this board at
#    CONFIG_SPIRAM_SPEED_80M (its reasoning is beside the block), so the tuner
#    never runs and the patch would be inert. The repo already states this rule
#    in the direction that matters: a board that takes the patch must be on the
#    120MHz profile, and the spike suite fails one that is not. The empirical
#    half agrees -- this board has run 80MHz octal PSRAM unpatched since
#    2026-08-25 on stock MicroPython, which carries no such patch at all.
#    These two move together: take the 120MHz profile and take this with it.
#
# DECLINED moybyte_patch_gc_shrink_tail -- a grown area's free tail given
#    back to the C side; headless, no app opens and closes here, and the
#    heap grows in small steps that leave no large tail to cut.
# DECLINED moybyte_patch_gc_grow_step -- the split heap's growth step cap, for
#    a console whose canvas and layers share PSRAM with the heap; headless, this
#    board has neither.
# DECLINED moybyte_patch_gc_solo -- a big request's own area, given back to
#    a C side whose canvas and layers share PSRAM with the heap; headless,
#    this board has neither.
# DECLINED moybyte_patch_gc_ledger -- the gc heap's areas as the PSRAM ledger's
#    HEAP rows, as pages, held to a reserve: for a console whose canvas and
#    layers share PSRAM with the heap; headless, this board has neither, and
#    its heap grows in small steps that pages do not serve.
# DECLINED moybyte_patch_gc_split_reserve -- caps split-heap growth so PSRAM
#    stays available to the C side (#66). What needs that PSRAM on a console is
#    the canvas and the layer pool; this board is headless and has neither.
#
# DECLINED moybyte_patch_p4_dsi_underrun -- an ESP32-P4 silicon patch (#106):
#    the MIPI-DSI bridge-underrun ISR. No DSI peripheral, no panel.
#
# DECLINED moybyte_patch_p4_ppa_srm_mb_order -- an ESP32-P4 silicon patch: the
#    PPA SRM engine's macro-block-order bypass. No PPA.
#
# DECLINED moybyte_patch_p4_ppa_blend_l8 -- an ESP32-P4 silicon patch: the
#    PPA blend's 256-colour input. No PPA.
#
# DECLINED moybyte_patch_p4_coredump_dram -- an ESP32-P4 linker patch: the
#    rev < v3 P4's high-SRAM data section. The S3's linker script has none.
#
# DECLINED moybyte_patch_p4_one_sram_region -- an ESP32-P4 link option.
# DECLINED moybyte_patch_p4_heap_low_sram -- an ESP32-P4 heap patch: the
#    rev < v3 P4's low-SRAM heap priority. The S3 has no such region.
#
# DECLINED moybyte_patch_p4_ppa_trans_context -- an ESP32-P4 driver patch: the
#    PPA's transaction elements. This board has no PPA.
# DECLINED moybyte_patch_p4_ppa_idle -- an ESP32-P4 driver patch: when the PPA
#    engine counts as free. This board has no PPA.
# DECLINED moybyte_patch_p4_clk_switch -- an ESP32-P4 startup patch: the
#    P4's CPU clock switch. This board is an ESP32-S3.

# DECLINED moybyte_patch_p4_pie_state -- an ESP32-P4 FreeRTOS patch: the P4's
# vector unit between tasks. This board is no P4.

# DECLINED moybyte_patch_p4_fpu_first_use -- an ESP32-P4 FreeRTOS patch: the
# P4's FPU between tasks. This board is no P4.

# DECLINED moybyte_patch_p4_restart_system -- an ESP32-P4 restart patch: the
# P4's SDMMC host's DMA, which this chip's boards do not use.

# DECLINED moybyte_patch_sdspi_stack_bounce -- the board has no card.

# A bus whose DMA channel is refused is not made (patches/spi_dma_connect_error.patch).
moybyte_patch_spi_dma_connect

# A task on core 1 runs at the tick that ends its wait, not half a tick later
# (the lib says why).
moybyte_patch_tick_wakes_other_core
moybyte_patch_heap_alloc_top
# DECLINED moybyte_patch_p4_lasting_dma -- an ESP32-P4 patch.
# DECLINED moybyte_patch_i2s_ring -- no speaker.
moybyte_patch_intr_table
moybyte_patch_timer_table
# DECLINED moybyte_patch_nimble_queues -- no NimBLE in this image.

# The AES DMA never touches PSRAM: a PSRAM buffer goes through internal DMA
# memory (patches/esp_aes_dma_psram_bounce.patch), so a seal made on a PSRAM
# stack opens.
moybyte_patch_aes_dma_psram_bounce

# DECLINED moybyte_patch_p4_usb_fsls_only -- the ESP32-P4 USB host's bus
# speed. This board is an ESP32-S3, with no USB host.
#
# DECLINED moybyte_patch_p4_usb_hcd_buffer_flash -- the ESP32-P4 USB host
# driver's buffer fill from flash. This board is an ESP32-S3, with no USB
# host.
#
# DECLINED moybyte_patch_p4_usb_keep -- the ESP32-P4 USB host library's
# blocks kept across a stop. This board is an ESP32-S3.
#
# DECLINED moybyte_patch_hosted_rx_psram -- ESP-Hosted's SDIO transport, the
# P4s' C6 link; this board's radio is on-die and no ESP-Hosted transport is built.

# DECLINED moybyte_patch_usb_ext_port_recovery -- the USB host's reset
# recovery behind a hub. This board has no USB host.

# DECLINED moybyte_patch_esp_hosted_bump -- the ESP-Hosted 2.12.12 bump. That
#    component is the P4's radio (a C6 slave over SDIO); this board's WiFi is
#    on-die and its build pulls esp_hosted in nowhere.
#
# DECLINED moybyte_patch_lfs_sizes -- LittleFS sized for a flash store.
#    Its store is the record, and the sizes were measured on the P4s' flash only.
#
# DECLINED moybyte_patch_sdcard_runs -- machine.SDCard in multi-block runs.
#    This board has no card: its store is the internal flash VFS.
#
# DECLINED moybyte_patch_stdin_ring -- the 4 KB stdin ring for a UART console.
#    This board speaks USB-Serial/JTAG, which backpressures: its ISR takes only
#    what the ring has room for and the USB host waits with the rest, so a
#    collection costs it throughput and never a byte.
#
#    Also not applied, and never were: the esp_lcd tx_color no-acquire patch
#    (there is no panel) and the #69 I2C GIL release (no input poller, no I2C
#    device on the bus).
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 3) Stage: the shared native modules (board.toml [native.shared] -- moy_web
#    and nothing else) with the web blob generated INTO the staged copy, then
#    the shared Python modules (board.toml [modules.*]).
#
#    ...then the seed roster, PACKED (2026-08-30: one raw deflate stream a
#    cart, which `zero_host.seed_carts()` seeds as a console seeds its own),
#    and only the carts board.toml's `[roster] image` names (the core carts,
#    every app and five games): the rest are official carts the release
#    publishes, which the page this board serves installs and an update keeps
#    current (runtime/carts/web_addon.py). `--packed` and `--only` are the
#    differences from the console boards' invocation: same generator, same
#    manifests, same declarations.
# ---------------------------------------------------------------------------
moybyte_stage_native
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" stage "${SCRIPT_DIR}"
ZERO_ONLY="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" roster-only "${SCRIPT_DIR}")"
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/gen_device_carts.py" --packed \
  "${MODULES_DIR}/carts_data.py" --only "${ZERO_ONLY}"

#    The OTA identity stamp (#53). `xiao_zero` is the board id inside the signed
#    manifest -- reserved in board.toml since this board's rebuild and wired for
#    real on 2026-08-29.
moybyte_ota_identity xiao_zero "${REPO_ROOT}/device/moy_ota.py"

# ---------------------------------------------------------------------------
# 4) Frozen manifest (MicroPython's half is boards/MOYBYTE_ZERO/manifest.py) +
#    partition table + the stale-sdkconfig guard.
# ---------------------------------------------------------------------------
moybyte_frozen_manifest "${MANIFEST}" "${BOARD_DIR}/manifest.py"
moybyte_sdkconfig_guard "${BOARD_DIR}" \
  "${MPY_DIR}/ports/esp32/build-${BOARD}/sdkconfig"

# ---------------------------------------------------------------------------
# 5) Build + collect (shared lib: mpy-cross, the port, the two images and the
#    #168 size guard, which reads the ota_0 size out of this board's own CSV).
#    The merged image cable-flashes at 0x0 (S3 bootloader offset).
# ---------------------------------------------------------------------------
moybyte_build_and_collect "${BOARD_PARTITION_CSV}" \
  moybyte_zero "full image, cable flash at 0x0"
