"""The p4's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1). FIRST in
# the file on purpose: the comparison is against a fresh boot, and the wasm
# block at the end brings the radios up. Measured 2026-09-30 on a module-free
# image of the same tree, at the launcher right after boot: (free, largest)
# internal SRAM -- less TF_CARD_SRAM, what the card driver holds once the card
# is the cart store (2026-10-05, same image and same fresh boot: 275143 free
# with the engine and no card code, 274299 with the card mounted). The engine's
# own cost stays the bound the guard measures.
TF_CARD_SRAM = 844

# And less KERNEL_SRAM, the kernel's static share (native/moy_kernel: its
# panic wrapper in IRAM and its statics), which every console image carries
# and native/moy_play/moy_play.h bounds on its own: measured
# 2026-10-06 on the Waveshare P4; the Guition P4 runs the same code, the internal heap an image that takes
# the module has against the same tree denying it.
# Plus the glass's statics (native/moy_glass: its tables' roots and the
# present engine), 48 bytes of .dram0.bss by the link map against dev
# 82144715, 2026-10-07.
# And the links' statics (native/moy_net/moy_link.c: the link's ring header,
# its latch and its flag), 40 bytes of .bss and .data by the objects' sizes,
# 2026-10-07; the port's espnow module they replace held its ring in the heap.
# And the WiFi driver's (native/moy_net/moy_wifi.c: its state, latch and
# connect flag), 56 bytes of .bss and .data by the object's sizes, 2026-10-07.
# Plus the kernel's audio (native/moy_audio, which this
# board takes since #82: its table roots, counters and output state), 304 bytes
# of .dram0.data and .bss by the link map against dev cafae3a2, 2026-10-07; the
# feeder's stack, ring and lock are allocated at the first cart, not at boot.
# Plus input's statics (native/moy_input: the kernel table's latches, the
# drivers' state, the kernel's I2C bus, which the carve compiled as a stub, and
# NimBLE's bond cache, ble_store_config, in place of MicroPython's bluetooth),
# 1455 bytes of .dram0.bss and .data by the objects' sizes, 2026-10-07.
# And the webhost's (native/moy_net/moy_webhost.c: the pointer to its state,
# which with its buffers is PSRAM), 4 bytes of .bss by the link map, 2026-10-07.
# And the WiFi driver's reconnect timer handle and backoff, 5 bytes of .bss by
# the link map, 2026-10-07 (the esp_timer it creates is the heap's).
# And the updater's (native/moy_net/moy_ota.c: the pointers to its state, its
# clients, its keys and the trusted set, which are PSRAM), its slot's position
# (moy_net_port.c) and the WiFi driver's kept-network flag, 38 bytes of .bss by
# the objects' sizes, 2026-10-07.
# And the web-console switch's (native/moy_net/moy_webconsole.c: the pointer
# to its state, which is PSRAM), 4 bytes of .bss by the object's size,
# 2026-10-07.
# And the setup portal's responder (native/moy_net/moy_dns.c: the pointer to
# its state, PSRAM) and the WiFi driver's access-point interface, 8 bytes of
# .bss by the objects' sizes, 2026-10-08.
# And the internal flash volume's (native/moy_store/moy_kvfs.c: the pointer to
# the kernel's littlefs instance, whose config and caches are PSRAM), 4 bytes
# of .bss by the object's size, 2026-10-08.
# And the frame's (native/moy_kernel: the loop's, the reader's and the
# ladder's statics and the VM-side stage table; the meters, the PERF window
# and the line buffer are PSRAM), 756 bytes of idle internal heap measured
# 2026-10-08 against the same tree's dev image on a fresh boot.
# Less what moy_alloc's registry gave back, its nodes moved to PSRAM beside
# their buffers (native/moy_alloc), net of first light, the board's
# dev-channel words and the kernel's HITCH and LOOP lines: 312 bytes of idle
# internal heap measured 2026-10-08 against dev 326a147f, fresh boots.
# And the cart path's statics (native/moy_play: the run's pointer, whose state
# is PSRAM, and the binding's two root pointers; native/moycore: the frame's
# split, which replaced the binding's own), 16 bytes of internal heap by the
# heap's total against dev 502be7fd, fresh boots, 2026-10-08.
# And the kernel's screens in the look (native/moy_kernel, native/moy_gfx/
# moy_path.c: the floor's view at 64 columns and its geometry's band and
# scratch, the splash palette, the faces' lent scratch and the screens'
# PSRAM block's pointer), 270 bytes of .bss by the objects' sizes,
# 2026-10-26; the scratch and the band themselves are PSRAM.
# And the terminal's shell (native/moy_sh: moy_sh_g, the running or parked
# session's pointer; every session is PSRAM), 4 bytes of .bss by the
# link map, 2026-11-05.
# Less the floor's state (native/moy_kernel: the recovery view and its
# geometry, k_floor_t), PSRAM since 2026-11-05 where it was .bss: 640 bytes
# by the link map.
KERNEL_SRAM = 1288 + 48 + 40 + 56 + 304 + 1455 + 4 + 5 + 38 + 4 + 8 + 4 + 756 - 312 + 16 + 270 + 4 - 640

# And less TEXT_SRAM, the text view's statics (native/moy_ui/moy_ui_text.c,
# moy_ui_api_text.c, modmoy_ui.c: the code tones and the pointers to the
# block the views share, which is PSRAM, with the compiled face's line
# cursor, whose moy_ui_wasm.c the clean cut removed): 44 bytes of .bss and
# .data by the objects' sizes, 2026-10-28.
TEXT_SRAM = 44

# And less LATE_SRAM, the statics that landed while this guard was skipped
# (from 2026-11-06 a password on the card served SSH, which held the radio at
# boot), by the link maps of 26fe07bc5 and of a 2026-10-20 build:
# U-mode's (native/moy_elf/moy_umode.S and .c, a3e255c43: the trap entry, the
# vector table and the kernel side of a U-mode call, in IRAM because a trap
# taken with the cache off must reach them, and their statics), 5206 bytes;
# and the USB device stack's, net: MicroPython's TinyUSB CDC device, 3130
# bytes of statics in the module-free image, went with the `usb` host
# (cce0e58f2, 2026-11-04), and native/moy_usbdisk's TinyUSB MSC device
# (2ac0cbc09, 2026-11-08) keeps 1107, its endpoint buffer PSRAM
# (tools/patch_tinyusb_msc_psram.py). A static moves the end of the internal
# heap's low region, and the boot's allocations that no longer fit there
# land ahead of the high region's largest block, so the largest block's
# baseline takes them too.
LATE_SRAM = 5206 + 1107 - 3130

# Less CORE_DUMP_SRAM, what the core dump keeps internal (8fa65650d,
# 2026-11-09), all of it reached by a panic with the cache off: its own
# 1792-byte stack (the IDF's floor while task stacks may be PSRAM), 1892 with
# what the IDF adds to it; the ISR stacks, which an ELF dump needs at 2096
# bytes a core where they were 1536, 1120; the kernel's table of loaded
# modules, which the dump carries (native/moy_elf/moy_elf_maps.h,
# .dram2.coredump), and its keys, 240; and the panic's registers,
# frames, ELF notes and flash config, with the flash, port and log functions
# the writer calls with the cache off, 809 by the objects' sizes.
# 4040 bytes by the heap's start against dev eb0498275 less the other objects'
# growth, link maps, 2026-11-09.
# And BATCH6_SRAM, the statics of the kernel's alarms (native/moy_kernel/
# moy_evq.c: the woken pids and the timer counters, the timers themselves
# PSRAM in their queues), the media service's last run's end and key time
# (native/moy_media/moy_media.c, its state PSRAM) and the VM queue's flag,
# 70 bytes of .bss, and 2 bytes of IRAM the compiler's output moved: 72 by
# the link map against dev eb0498275, 2026-11-09; and 48 bytes more of the
# idle heap in use, which no allocation in the batch names: fresh boots read
# 269731 free at eb0498275 and 265571 at 65e7e49ae, 4160 against the heap
# start's 4112.
CORE_DUMP_SRAM = 4040

BATCH6_SRAM = 72 + 48

# Plus MOVED_SRAM, internal statics moved to PSRAM against them, each made at
# its first use: the per-verb profiler's counters (native/moycore/
# moycore_prof.c, 2304 bytes, made when LUAPROF installs), the compiled face's
# shape scratch (native/moy_ui/moy_ui_run.c, 1236, made while a compiled
# app's theme names another shape) and the dev channel's `state` line while a
# run is in front (native/moy_kernel/moy_devch.c, 1024): 4560 bytes by the
# heap's start against 65e7e49ae, link maps, 2026-11-09. With them the
# heap's start sits where it was at eb0498275 or lower, and the largest
# block with it.
MOVED_SRAM = 4560

# And TAP_FONTS_SRAM, the tap floor's two font roles in the UI's font tables
# (native/moy_ui/moy_ui.c's `s_font`, 8, and the main instance's `font_from`
# and `font_local`, native/moy_ui/moy_ui_api.h, 16): ids the draw path reads
# every row, so they stay internal. 24 bytes of .bss by the link map against
# dev 57dfc2d20, 2026-11-11.
TAP_FONTS_SRAM = 24

WASM_IDLE_BASELINE = (276743 - TF_CARD_SRAM - KERNEL_SRAM - TEXT_SRAM - LATE_SRAM
                      - CORE_DUMP_SRAM - BATCH6_SRAM + MOVED_SRAM - TAP_FONTS_SRAM,
                      188416 - LATE_SRAM)

# Compiled carts from the launcher, WiFi off -- the state a cart plays in, so
# before the radio guards. The floors are this board's median drawn fps
# measured on 2026-09-25, less a margin; the measurements are the owner's to
# post, and native/moy_wasm/README.md states the per-board ceiling.
WASM_HELLO_FPS_FLOOR = 27

WASM_BLIT_FPS_FLOOR = 50

# The compiled tier's showcase, Jet Teapot (ports/jet/README.md), from the
# launcher: uncapped with WiFi off, in Phong -- the costliest of its three
# shadings and the steadiest to measure -- at half and at full width. The
# floors sit about a fifth under what this board drew, its raster on both
# cores, when they were set (2026-10-01); the figures are #158's. The cart stays installed as it ships.
JET_HALF_FPS_FLOOR = 27

JET_FULL_FPS_FLOOR = 22

# Doom, built by the recipe (experiments/wasm_aot/doom/): its frames are the
# host's, and the run's median drawn fps holds a floor about a fifth under
# what this board drew when it was set (2026-09-28, the figures are #158's).
# Skips until the developer has built the cart, which is never in the
# repository or CI.
DOOM_FPS_FLOOR = 32

# BLE is up at boot.
BLE_AT_BOOT = True

# Doom fits: its frames are compared every pass.
DOOM_MUST_RUN = True
