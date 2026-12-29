# Moybyte's ESP-IDF patches -- every patcher of the ESP-IDF tree, and
# moybyte_idf_patches, which applies them all.
#
# SOURCED by tools/esp32_build_lib.sh, whose board builds call each one from
# their patch ladder, and by the board image's patch layer
# (tools/ci_image/Dockerfile), which applies the lot when the image is built:
# the image is named for this file, not the lib, so an edit to the lib leaves
# the image as it is. Each patcher reads IDF_DIR and REPO_ROOT.

# The ESP32-P4 SILICON patch, one-shot marker-guarded like the rest -- shared
# by every P4 board since 2026-09-06 (it was the Waveshare's own `patches/`
# until the Guition P4 became its second consumer):
#
#   dsi_underrun      #106: raise ESP-IDF's DSI bridge-underrun ISR to level
#                     3, keep the frame-restart DW-GDMA interrupt at level 3,
#                     both above ESP-Hosted's level-1 SDIO interrupt (a BLE
#                     burst there otherwise delays the restart past the
#                     panel's blanking window), and call the board's weak
#                     moy_dsi_note_underrun hook from the ISR so native/p4
#                     counts each underrun. Patches the (possibly shared)
#                     ESP-IDF checkout, so the marker is what makes two P4
#                     builds over one IDF safe.
moybyte_patch_p4_dsi_underrun() {
  local f="${IDF_DIR}/components/esp_lcd/dsi/esp_lcd_panel_dpi.c"
  if [ -f "${f}" ] && \
     ! grep -q "Moybyte P4: dedicated DSI bridge underrun IRQ" "${f}"; then
    echo "== applying P4 DSI bridge IRQ/priority fix (#106)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_esp_lcd_dsi_underrun_hook.patch"
  fi
}

# The ESP32-P4 SRM macro-block-order patch (both P4 boards, marker-guarded
# like the DSI one because the IDF checkout is shared): ESP-IDF's DIG-734
# workaround, which measures an operation's last transfer unit on the input
# block only, extended to measure a 90/270 rotation's turned block as well.
# The SRM's macro-block reorder deadlocks against the 2D-DMA
# RX FIFO when an operation's last transfer unit is smaller than the FIFO:
# the TX channel delivers the whole input, the RX FIFO fills and never drains,
# no EOF comes, and every later PPA transaction queues behind it -- the
# Guition P4's 500ms present-fence timeouts and the watchdog reset after them
# (a 1280x258 block turned 270 into the portrait scan buffer, caught on glass
# 2026-11-01). The patch bypasses the reorder for exactly those operations.
moybyte_patch_p4_ppa_srm_mb_order() {
  local f="${IDF_DIR}/components/esp_driver_ppa/src/ppa_srm.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: the SRM engine's macro-block reorder" "${f}"; then
    echo "== applying P4 PPA SRM macro-block-order bypass (DIG-734)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_ppa_srm_mb_order_bypass.patch"
  fi
}

# The PPA's blend engine reads 8-bit pictures through a 256-entry colour table
# the hardware has and ESP-IDF 5.5.6 leaves commented out ("TODO: Support CLUT").
# The patch names the format and its register value, and sends an opaque
# background under a foreground of no weight past the blender without reading
# the foreground: 10.4 ms a 1024x600 picture on a rev 1 P4, against 12.0 blended.
# The table's words are native/p4/moy_ppa's to load. A caller that says it has
# synced the caches itself (`caches_synced`) is not made to pay the driver's
# sync, which goes over whole rows of each picture for every block.
moybyte_patch_p4_ppa_blend_l8() {
  local f="${IDF_DIR}/components/esp_driver_ppa/src/ppa_blend.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: an opaque background" "${f}"; then
    echo "== applying the P4 PPA blend's 256-colour input"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_ppa_blend_l8.patch"
  fi
}

# The ESP32-P4 core-dump DRAM patch (both P4 boards, marker-guarded like the
# two above): ESP-IDF's linker template for a rev < v3 P4 maps dram0_data a
# second time into the high SRAM's .dram1.data. That mapping places nothing
# (the first one already took every section it names) but defines the
# SURROUND symbols again, so _coredump_dram_start/_end end up equal and a core
# dump carries none of the COREDUMP_DRAM_ATTR data: neither ESP-IDF's nor the
# kernel's module table (native/moy_elf/moy_elf_maps.c), which
# `tools/coredump.py check-elf` refuses at the end of every build. The patch
# drops the second mapping.
moybyte_patch_p4_coredump_dram() {
  local f="${IDF_DIR}/components/esp_system/ld/ld.dram.sections"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: dram0_data is mapped once" "${f}"; then
    echo "== applying P4 core-dump DRAM linker patch (one dram0_data mapping)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_coredump_dram_mapped_once.patch"
  fi
}

# The ESP32-P4 restart patch (every P4 board, marker-guarded like the ones
# above): ESP-IDF restarts a P4 with a CPU reset and resets a few peripherals
# by hand, bringing each AXI DMA master to idle before its reset but the
# SDMMC host's, which it resets in the middle of whatever transfer it is in.
# ESP-Hosted's SDIO reads keep that DMA busy, and a write burst cut there
# leaves the AXI interconnect's CPU port deadlocked (ICM_DLOCK_STATUS 0x840,
# its AHB-to-AXI bridge busy) through every CPU reset after: both of the
# host's slots, the TF card's and the C6's, then time out their data
# transfers and the boot loops to the recovery floor (1 restart in 2 to 8 on
# the Waveshare P4, 2026-12-12). The patch lets the transfer finish
# (bounded), stops the DMA, resets its FIFO and lets the bridge drain first.
# native/moy_sd's boot check is the floor under it: a boot that finds the
# deadlock recorded resets the chip through the LP watchdog. A whole-system
# reset as the restart (esp_rom_software_reset_system) hung the Waveshare P4
# silent until EN (2026-12-12).
# A second patch to the same end of a restart: ESP-IDF resets the other core
# wherever it stands, and one reset inside a cache sync leaves the cache's
# registers answering the restarting core with a bus error, a panic. The core
# is stopped first and the sync let finish (moy_kernel.test("sync") makes one).
moybyte_patch_p4_restart_system() {
  local f="${IDF_DIR}/components/esp_system/port/soc/esp32p4/system_internal.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: the SDMMC host's internal DMA is an AXI master" "${f}"; then
    echo "== applying P4 restart patch (the SDMMC DMA idled before its reset)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_restart_idles_the_sdmmc_dma.patch"
  fi
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: the other core stands still" "${f}"; then
    echo "== applying P4 restart patch (the other core reset outside a cache sync)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_restart_after_the_cache_sync.patch"
  fi
}

# The ESP32-P4 heap-priority patch (both P4 boards, marker-guarded like the
# ones above). ESP-IDF registers a rev < v3 P4's low SRAM as RETENT_RAM, which
# serves a plain internal allocation only at medium priority, after every
# L2MEM heap: each internal allocation then fills the high SRAM first, the one
# region with room for the crisp PPA path's two 64 KB DMA blocks, which the
# idle desk then no longer had. The patch puts the low SRAM at the high
# priority of the rest of L2MEM; at one priority the heaps are tried smallest
# first. The retention cap stays the low SRAM's alone.
moybyte_patch_p4_heap_low_sram() {
  local f="${IDF_DIR}/components/heap/port/esp32p4/memory_layout.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: on a rev < v3 P4 the low SRAM" "${f}"; then
    echo "== applying P4 low-SRAM heap priority patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_heap_low_sram_priority.patch"
  fi
}

# The ESP32-P4 link's one SRAM region (every P4 board, marker-guarded like the
# ones above). A rev < v3 P4's SRAM is two regions around the ROM's, and
# ESP-IDF lets the linker spill from the first to the second
# (--enable-non-contiguous-regions). An image linked for a 512 KB cache
# (native/moy_kernel/moy_l2.c) has the first alone, and the option costs it:
# the linker then places the sections at their length before relaxation, and
# 7 KB of the 183 stay unused.
moybyte_patch_p4_one_sram_region() {
  local f="${IDF_DIR}/components/esp_system/CMakeLists.txt"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: linked for a 512 KB cache" "${f}"; then
    echo "== applying P4 one-SRAM-region link patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_one_sram_region.patch"
  fi
}

# The ESP32-P4 PPA transaction patch (both P4 boards, marker-guarded like the
# ones above). ESP-IDF allocates each of a PPA client's transaction elements
# whole from internal RAM because one part of it, the 2D-DMA transaction
# context, holds an atomic; a client holds max_pending_trans_num of them for as
# long as it is registered, and moy_ppa's SRM client queues 24. The patch
# allocates the 16-byte context from internal RAM and the rest of the element
# with the driver's PPA_MEM_ALLOC_CAPS, which puts it in PSRAM.
moybyte_patch_p4_ppa_trans_context() {
  local f="${IDF_DIR}/components/esp_driver_ppa/src/ppa_core.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: only the 2D-DMA transaction context" "${f}"; then
    echo "== applying P4 PPA transaction context patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_ppa_trans_context_internal_only.patch"
  fi
}

# The PPA engine's idle state decided under its own lock (every P4 board): ESP-IDF's fix
# c1cec26bbd1e, which v5.5.6 lacks. The driver's interrupt looked for a next
# transaction and gave the engine free only after that, so one queued between
# the two from the other core was started by nobody until the next one came:
# the boot animation (core 0, the interrupt on core 1) lost 3 to 6 band copies
# a start and waited 20 ms for each. Goes over the PPA patches above.
moybyte_patch_p4_ppa_idle() {
  local f="${IDF_DIR}/components/esp_driver_ppa/src/ppa_core.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: ESP-IDF's own fix (c1cec26bbd1e)" "${f}"; then
    echo "== applying the P4 PPA idle-under-the-lock patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_ppa_idle_under_the_lock.patch" || exit 1
  fi
}

# The ESP32-P4 CPU clock switch patch (both P4 boards, marker-guarded like the
# ones above). ESP-IDF switches the CPU clock at startup with the external
# memory cache suspended, in an IRAM_ATTR helper, but the helper is static
# with one caller, esp_clk_init, which is in flash, so the compiler inlines it
# there and the code between the suspend and the resume runs from flash. An
# instruction fetch that misses the L1 cache in that window is a cache error
# at the first boot step: no console is up, the panic cannot finish with the
# cache off, and the bootloader's RTC watchdog resets the board 9 s later,
# forever. Whether a fetch misses is the image's layout: the Guition P4's
# image without the browser console put a cache line boundary inside the
# window (2026-11-17). The patch keeps the helper out of line, in IRAM.
moybyte_patch_p4_clk_switch() {
  local f="${IDF_DIR}/components/esp_system/port/soc/esp32p4/clk.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: the isolated switch stays out of line" "${f}"; then
    echo "== applying P4 CPU clock switch patch (the isolated switch out of line)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_clk_switch_out_of_line.patch"
  fi
}

# The ESP32-P4 USB host speed patch (the P4 boards with a USB host,
# marker-guarded like the ones above). ESP-IDF's host driver makes no split
# transactions on the P4's high-speed OTG controller, which can, so a
# full- or low-speed keyboard or mouse receiver behind a high-speed hub is
# never reached. The patch has the controller enumerate at full speed at most
# (HCFG.FSLSSupp, set at every root port power-on, which follows the core's
# soft reset in a port's recovery, and again as each port reset starts:
# p4_usb_host_fsls_reset.patch, as the power-on's write did not hold through
# a replug): a hub then comes up at full speed, where no split transaction is
# needed. No device the console drives (HID, CDC-ACM, USB-MIDI) needs more;
# what a hub's devices do on glass is native/moy_usb/moy_usb.h's THE BUS.
moybyte_patch_p4_usb_fsls_only() {
  local f="${IDF_DIR}/components/hal/include/hal/usb_dwc_hal.h"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: a high-speed controller enumerates at full speed" "${f}"; then
    echo "== applying P4 USB host full-speed-at-most patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_usb_host_fsls_only.patch"
  fi
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: full speed at most, set again as each reset starts" "${f}"; then
    echo "== applying P4 USB host full-speed-at-every-reset patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_usb_host_fsls_reset.patch"
  fi
}

# The USB host's reset recovery behind a hub (every board with a USB host,
# marker-guarded like the ones above). ESP-IDF counts a hub port's recovery
# delay from its reset's request, not from the reset's end, so a device that
# needs its recovery is asked for its descriptor too soon and fails (fixed in
# esp-usb 1.7.0, espressif/esp-usb issue 687; ESP-IDF's own copy has not).
moybyte_patch_usb_ext_port_recovery() {
  local f="${IDF_DIR}/components/usb/ext_port.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: the reset recovery runs from the reset's end" "${f}"; then
    echo "== applying USB hub port reset recovery patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/usb_ext_port_reset_recovery.patch"
  fi
}

# The ESP32-P4 USB host's buffer fill and exec out of IRAM (the P4 boards
# with a USB host, marker-guarded like the ones above). ESP-IDF marks the
# host controller driver's _buffer_fill and _buffer_exec IRAM_ATTR, but their
# callers (the controller's interrupt handler and the URB calls) are flash
# code, so the placement served nothing and held 1264 bytes of internal SRAM
# on the idle desk. Neither function changes.
moybyte_patch_p4_usb_hcd_buffer_flash() {
  local f="${IDF_DIR}/components/usb/hcd_dwc.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: the buffer fill and exec run from flash" "${f}"; then
    echo "== applying P4 USB host buffer-fill-from-flash patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_usb_hcd_buffer_flash.patch"
  fi
}

# The USB host library's blocks kept across a stop of the host (the P4 boards
# with a USB host, marker-guarded like the ones above). The library frees
# all it holds when the console stops the host for the USB drive and makes it
# again at the next start, and a start under a running cart's heap put two dozen
# small blocks in the middle of what is free once the cart goes. Its files
# take and give them through native/moy_usb/moy_usb_keep.h, which says how. The
# header the patch adds is written again where a tree has an earlier one.
moybyte_patch_p4_usb_keep() {
  local f="${IDF_DIR}/components/usb/usb_host.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: the host library's blocks kept across a stop" "${f}"; then
    echo "== applying P4 USB host blocks-kept patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_usb_host_blocks_kept.patch"
  fi
  local h="${IDF_DIR}/components/usb/private_include/moy_usb_keep_lib.h" new
  if [ -f "${h}" ]; then
    new="$(sed -n '/^+++ .*moy_usb_keep_lib.h$/,/^--- /{/^+++ /d;s/^+//p}' \
      "${REPO_ROOT}/patches/p4_usb_host_blocks_kept.patch")"
    [ "${new}" = "$(cat "${h}")" ] || printf '%s\n' "${new}" > "${h}"
  fi
}

# A tick's wake reaches the other core at once (every two-core board). Core 0
# alone counts ticks. For a task pinned to core 1 whose delay or timeout ends,
# ESP-IDF's xTaskIncrementTick sets a flag that core 1 reads in its own tick,
# which runs half a period after core 0's: 5 ms at the boards' 100 Hz, in which
# core 1 goes on with its idle task or a task of lower priority. Every other
# wake in the kernel interrupts the core it is for, and with the patch the
# tick's does too: one interrupt a tick at most, only for a task that goes
# before what core 1 runs, sent when the kernel's lock is released. ESP-IDF has
# the wait in every branch from 5.3 to master (looked at 2026-12-23) and its
# documents do not name it.
moybyte_patch_tick_wakes_other_core() {
  local f="${IDF_DIR}/components/freertos/FreeRTOS-Kernel/tasks.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: a tick interrupts the core" "${f}"; then
    echo "== applying FreeRTOS tick-wakes-the-other-core patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_freertos_tick_wakes_other_core.patch" || exit 1
  fi
}

# PSRAM temperature retune, un-gated by flash vendor (#169). REQUIRED by the
# 120MHz octal MSPI profile, not optional beside it: IDF only starts the retune
# for verified flash vendor IDs (0xC8/0x20) and otherwise returns
# ESP_ERR_NOT_SUPPORTED from a SECONDARY ESP_SYSTEM_INIT_FN -- which aborts the
# boot. The board then flashes cleanly, says NOTHING on serial and never reaches
# the console, which reads exactly like a PSRAM timing failure and is not one
# (measured 2026-08-16). The patch relaxes the vendor gate to warn-and-run and
# turns the task's other brick path -- an abort() when the scanned points share
# no temperature range -- into "stop adjusting", degrading to the un-mitigated
# build rather than a dead one. Inert, not wrong, at 80MHz. The retune task's
# stack, internal SRAM for the power-on, is cut from upstream's 5 KB to 3 KB
# (patches/esp_psram_retune_stack.patch has what it uses).
#
# ESP32-S3 only: the file it patches is the S3 port of the MSPI timing tuner.
# Reads IDF_DIR, REPO_ROOT.
moybyte_patch_psram_retune() {
  local f="${IDF_DIR}/components/esp_hw_support/mspi_timing_tuning/port/esp32s3/mspi_timing_by_mspi_delay.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte #169" "${f}"; then
    echo "== applying PSRAM temperature-retune vendor-gate patch (#169)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_psram_temp_retune_any_vendor.patch"
  fi
  if [ -f "${f}" ] && ! grep -q "Moybyte: the retune task's stack" "${f}"; then
    echo "== applying PSRAM retune task stack patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_psram_retune_stack.patch" || exit 1
  fi
}

# sdspi's command, token and CRC bytes through the slot's own DMA bounce when
# its caller's stack is PSRAM (patches/sdspi_stack_bounce.patch): a card
# transfer asked on a PSRAM stack (the saver's, a shell's) then takes no
# internal DMA block per transaction, with no task of its own to run on.
# native/moy_sd refuses to build an SPI card on a PSRAM board without it
# (SDSPI_HOST_STACK_BOUNCE). The IDF tree is shared, so every board's build
# sees it once one has applied it; only an SPI card's board takes it.
# Reads IDF_DIR, REPO_ROOT.
moybyte_patch_sdspi_stack_bounce() {
  local f="${IDF_DIR}/components/esp_driver_sdspi/src/sdspi_host.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: a transaction's own small buffers" "${f}"; then
    echo "== applying sdspi stack-bounce patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/sdspi_stack_bounce.patch" || exit 1
  fi
}

# A refused DMA connection is the SPI bus's error (every board,
# patches/spi_dma_connect_error.patch): ESP-IDF drops what gdma_connect answers,
# so where another channel holds the bus's DMA number spi_bus_initialize
# succeeds, and every transfer after it ends on time with no byte read from
# memory. Reads IDF_DIR, REPO_ROOT.
moybyte_patch_spi_dma_connect() {
  local f="${IDF_DIR}/components/esp_driver_spi/src/gpspi/spi_common.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: a refused connection is an error" "${f}"; then
    echo "== applying the SPI bus's DMA connection patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/spi_dma_connect_error.patch" || exit 1
  fi
}

# The ESP32-S3's AES DMA off PSRAM (patches/esp_aes_dma_psram_bounce.patch):
# ESP-IDF runs AES (every GCM, CTR and CCM of mbedTLS: the webhost's seals,
# TLS, the apps' crypto rows) through the AES unit's DMA, which on the S3 it
# lets read and write PSRAM directly. The patch moves a PSRAM buffer through
# one 512-byte internal block the CPU copies through the cache, a piece at a
# time, under the AES unit's lock: no allocation per operation, where ESP-IDF's
# own bounce for a misaligned buffer allocates its pieces (one such allocation
# failed under the browser console's load and ended a sealed answer on the
# T-Deck, 2026-12-20). The T-Deck's sealed /carts.json carried
# records whose tags did not verify, in bursts under load, made on the
# webhost's PSRAM stack (2026-12-19). Only an S3 with PSRAM compiles the
# patched branch: a P4's AES DMA takes the cache-line path above it, and a
# board without PSRAM leaves CONFIG_SPIRAM off. Reads IDF_DIR, REPO_ROOT.
moybyte_patch_aes_dma_psram_bounce() {
  local f="${IDF_DIR}/components/mbedtls/port/aes/dma/esp_aes_dma_core.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte (patches/esp_aes_dma_psram_bounce.patch)" "${f}"; then
    echo "== applying AES DMA PSRAM bounce patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_aes_dma_psram_bounce.patch" || exit 1
  fi
}

# The ESP32-P4 FPU-state patch (every P4 board, marker-guarded like the ones
# above). ESP-IDF gives the FPU to the task whose FPU instruction traps, and
# restores its registers when it has used the FPU before. A task's first use
# finds what the last owner left in f0..f31 and fcsr: for two native modules
# (native/moy_elf/moy_umode.h), one process reads another's. The patch zeroes
# them there.
moybyte_patch_p4_fpu_first_use() {
  local f="${IDF_DIR}/components/freertos/FreeRTOS-Kernel/portable/riscv/portasm.S"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: a task's first use finds the registers zeroed" "${f}"; then
    echo "== applying P4 FPU-state patch (the registers zeroed at a task's first use)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_fpu_zeroed_at_first_use.patch" || exit 1
  fi
}

# The ESP32-P4 vector-unit-state patch (every P4 board, over the FPU's above).
# ESP-IDF saves the vector unit's (PIE) registers when another task of the core
# uses it. v5.5.6's save leaves q3 out and its restore writes SAR and
# FFT_BIT_WIDTH each into the other's register (ESP-IDF master has both fixed),
# and neither keeps CFG. The patch keeps the whole state, in the same 216
# bytes, and zeroes it at a task's first use, so two processes that use the
# unit (native/moy_elf/moy_umode.h, THE LAZY COPROCESSORS) neither corrupt nor
# read each other's.
moybyte_patch_p4_pie_state() {
  local f="${IDF_DIR}/components/freertos/FreeRTOS-Kernel/portable/riscv/portasm.S"
  if [ -f "${f}" ] && ! grep -q "Moybyte P4: the last 8 bytes, as ESP-IDF master packs them" "${f}"; then
    echo "== applying P4 vector-unit-state patch (PIE kept whole, zeroed at first use)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_pie_state_kept_whole.patch" || exit 1
  fi
}

# esp_lcd's SPI colour write without the bus acquire (#66,
# patches/esp_lcd_tx_color_noacquire.patch): a continuation write (lcd_cmd < 0)
# is queue-only, but esp_lcd still calls spi_device_acquire_bus first, which
# waits out the device's in-flight transactions, so every banded flush would
# block on the previous band's DMA. The T-Deck's and the CoreS3's feeders
# queue their bands on it. Reads IDF_DIR, REPO_ROOT.
moybyte_patch_esp_lcd_tx_color() {
  local f="${IDF_DIR}/components/esp_lcd/spi/esp_lcd_panel_io_spi.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte #66" "${f}"; then
    echo "== applying esp_lcd tx_color no-acquire patch (#66)"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_lcd_tx_color_noacquire.patch" || exit 1
  fi
}

# A block cut from the high end of the heap's free space
# (patches/esp_heap_aligned_alloc_top.patch): heap_caps_aligned_alloc_top, on
# TLSF's own trim of a free block's front. ESP-IDF's heap cuts every block from
# the low end, so the layers and gc areas moy_pages takes (2 MB each on a P4)
# stood among the small blocks that last and left PSRAM in pieces when they
# went (native/moy_pages/moy_pages_esp.c, which does not build without it).
# Over it, the largest free block and the free blocks of a size read from the
# free lists (patches/esp_heap_free_lists.patch): ESP-IDF walks every block of
# the heap with the interrupts off, over PSRAM's thousands long enough that a
# DSI panel's next refresh did not start.
# Reads IDF_DIR, REPO_ROOT.
moybyte_patch_heap_alloc_top() {
  local f="${IDF_DIR}/components/heap/multi_heap.c"
  if [ -f "${f}" ] && ! grep -q "multi_heap_aligned_alloc_top" "${f}"; then
    echo "== applying the heap's high-end allocation patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_heap_aligned_alloc_top.patch" || exit 1
  fi
  if [ -f "${f}" ] && ! grep -q "multi_heap_largest_free_block" "${f}"; then
    echo "== applying the heap's free lists patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_heap_free_lists.patch" || exit 1
  fi
}

# The ESP32-P4's DMA memory that lasts, in ESP-IDF's DMA reserve
# (patches/p4_lasting_dma_in_reserve.patch, over the heap's above): the
# speaker's ring, made at the first sound (native/moy_audio/moy_aud_out.c), and
# the USB host's frame list,
# made again after the drive's turn at the port. In the main heap either could
# stand in the middle of the free space for good. The S3s' ring is a quarter
# of the size and their radios need the reserve. Reads IDF_DIR, REPO_ROOT.
moybyte_patch_p4_lasting_dma() {
  local f="${IDF_DIR}/components/esp_driver_i2s/i2s_common.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: a ring from ESP-IDF's DMA reserve" "${f}"; then
    echo "== applying the P4 lasting DMA memory patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/p4_lasting_dma_in_reserve.patch" || exit 1
  fi
}

# The speaker's ring made short and long again in place (every board with a
# speaker, patches/i2s_channel_ring.patch, over the P4's above):
# i2s_channel_ring, for the swap around a compiled cart's stream
# (native/moy_audio/moy_aud_out.c, chan_swap). Made again by the driver, the
# ring stood wherever the heap had room when the stream ended.
# Reads IDF_DIR, REPO_ROOT.
moybyte_patch_i2s_ring() {
  local f="${IDF_DIR}/components/esp_driver_i2s/i2s_common.c"
  if [ -f "${f}" ] && ! grep -q "i2s_channel_ring" "${f}"; then
    echo "== applying the I2S ring patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/i2s_channel_ring.patch" || exit 1
  fi
}

# Interrupt descriptions in a table (every two-core board,
# patches/esp_intr_descriptions_in_a_table.patch): ESP-IDF makes a 16-byte
# one from internal SRAM the first time a core uses an interrupt, and never
# gives it back. The first time the radios, a song or the USB host together
# needed one more than ever, it stood where the heap was then: a CoreS3's
# largest free block went from 87 KB to 60 for the rest of the boot. Reads
# IDF_DIR, REPO_ROOT.
moybyte_patch_intr_table() {
  local f="${IDF_DIR}/components/esp_hw_support/intr_alloc.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: a slot of its own" "${f}"; then
    echo "== applying the interrupt description table patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_intr_descriptions_in_a_table.patch" || exit 1
  fi
}

# ESP-IDF's timers in a table, the heap behind it (every two-core board,
# patches/esp_timers_in_a_table.patch), for the reason above: the WiFi
# library makes its power-save timer at the station's first traffic and keeps
# it, and the HTTP pool's reaper is made at the first request
# (native/moy_net/moy_net_port.c). Reads IDF_DIR, REPO_ROOT.
moybyte_patch_timer_table() {
  local f="${IDF_DIR}/components/esp_timer/src/esp_timer.c"
  if [ -f "${f}" ] && ! grep -q "Moybyte: the timers stand in a table" "${f}"; then
    echo "== applying the timer table patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/esp_timers_in_a_table.patch" || exit 1
  fi
}

# NimBLE's queues beside its pools (every board with Bluetooth,
# patches/nimble_queues_in_psram.patch): FreeRTOS makes a queue, a semaphore
# or a mutex in internal RAM, and NimBLE's start makes seven (788 bytes) that
# stand until its stop. One made after a game parted the Guition S3's free
# space into 38 KB and 22 (2026-12-26). With NimBLE's memory in PSRAM
# (CONFIG_BT_NIMBLE_MEM_ALLOC_MODE_EXTERNAL) they are there too. Reads
# IDF_DIR, REPO_ROOT.
moybyte_patch_nimble_queues() {
  local f="${IDF_DIR}/components/bt/host/nimble/port/include/esp_nimble_mem.h"
  if [ -f "${f}" ] && [ ! -f "${f%_mem.h}_queue_mem.h" ]; then
    echo "== applying the NimBLE queue memory patch"
    patch -d "${IDF_DIR}" -p1 < "${REPO_ROOT}/patches/nimble_queues_in_psram.patch" || exit 1
  fi
}

# Every ESP-IDF patch a board takes, onto IDF_DIR: what the board image's tree
# is made with (tools/ci_image/Dockerfile). The tree is one for every board, on
# a machine too (the boards reuse the P4's checkout), so each board builds
# against all of them once its siblings have built; a board's build.sh still
# calls its own, which then find themselves in place.
# tests/test_ci_image.py fails a patcher of IDF_DIR missing here.
# Reads IDF_DIR, REPO_ROOT.
moybyte_idf_patches() {
  moybyte_patch_esp_lcd_tx_color
  moybyte_patch_psram_retune
  moybyte_patch_tick_wakes_other_core
  moybyte_patch_sdspi_stack_bounce
  moybyte_patch_spi_dma_connect
  moybyte_patch_aes_dma_psram_bounce
  moybyte_patch_p4_dsi_underrun
  moybyte_patch_p4_ppa_srm_mb_order
  moybyte_patch_p4_ppa_blend_l8
  moybyte_patch_p4_ppa_trans_context
  moybyte_patch_p4_ppa_idle
  moybyte_patch_p4_coredump_dram
  moybyte_patch_p4_heap_low_sram
  moybyte_patch_p4_one_sram_region
  moybyte_patch_heap_alloc_top
  moybyte_patch_p4_lasting_dma
  moybyte_patch_i2s_ring
  moybyte_patch_intr_table
  moybyte_patch_timer_table
  moybyte_patch_nimble_queues
  moybyte_patch_p4_clk_switch
  moybyte_patch_p4_restart_system
  moybyte_patch_p4_fpu_first_use
  moybyte_patch_p4_pie_state
  moybyte_patch_p4_usb_fsls_only
  moybyte_patch_p4_usb_hcd_buffer_flash
  moybyte_patch_usb_ext_port_recovery
  moybyte_patch_p4_usb_keep
}
