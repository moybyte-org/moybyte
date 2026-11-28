"""The guition_s3's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1). FIRST in
# the file on purpose: the comparison is against a fresh boot, and the wasm
# block at the end brings the radios up. Measured 2026-09-25 on a module-free
# image of the same tree, at the launcher right after boot: (free, largest)
# internal SRAM -- less EXFAT_SRAM, what FatFS's exFAT build holds in internal
# SRAM at the idle desk (2026-10-05, the same image and a fresh boot:
# 93091 free with it, 93731 without), so the guard keeps measuring the engine's
# own cost.
EXFAT_SRAM = 640

# And less KERNEL_SRAM, the kernel's static share (native/moy_kernel: its
# panic wrapper in IRAM and its statics), which every console image carries
# and native/moy_play/moy_play.h bounds on its own: measured
# 2026-10-06 on this board, the internal heap an image that takes
# the module has against the same tree denying it (the worse of two fresh
# boots: 93067 and 93131 free without it, 92039 with it).
# Plus the glass's statics (native/moy_glass: its tables' roots and the
# present engine), 56 bytes of .dram0.bss by the link map against dev
# 82144715, 2026-10-07.
# And the links' statics (native/moy_net/moy_link.c: the link's ring header,
# its latch and its flag), 40 bytes of .bss and .data by the objects' sizes,
# 2026-10-07; the port's espnow module they replace held its ring in the heap.
# And the WiFi driver's (native/moy_net/moy_wifi.c: its state, latch and
# connect flag), 56 bytes of .bss and .data by the object's sizes, 2026-10-07.
# Plus input's statics (native/moy_input: the kernel table's latches, the
# drivers' state, the kernel's I2C bus, which the carve compiled as a stub, and
# NimBLE's bond cache, ble_store_config, in place of MicroPython's bluetooth),
# 1024 bytes of .dram0 by the link map against dev 8ecf490a, 2026-10-07.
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
# and the line buffer are PSRAM), 488 bytes of idle internal heap measured
# 2026-10-08 against the same tree's dev image on a fresh boot.
# Less what moy_alloc's registry gave back: its nodes moved to PSRAM beside
# their buffers (native/moy_alloc), 580 bytes of idle internal heap measured
# 2026-10-08 against the same tree's image before the move, fresh boots.
# And first light's, the board's dev-channel words' and the kernel's HITCH and
# LOOP lines', 92 bytes of idle internal heap measured 2026-10-08 against the
# same tree before them, fresh boots.
# And the cart path's statics (native/moy_play: the run's pointer, whose state
# is PSRAM, and the binding's two root pointers; native/moycore: the frame's
# split, which replaced the binding's own), 8 bytes of internal heap by the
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
# Less mDNS's scratch (the espressif/mdns component's four function-static
# buffers, a PSRAM block while the responder runs, moybyte_patch_mdns_psram):
# 1849 bytes of .bss by the link map against dev 145567a4f, 2026-11-06.
KERNEL_SRAM = (1092 + 56 + 40 + 56 + 1024 + 4 + 5 + 38 + 4 + 8 + 4 + 488 - 580 + 92 + 8 + 270
               + 4 - 640 - 1849)

# And less CARD_SRAM, the card volume's remaining internal SRAM: the SPI3 bus
# moy_sd initialises and keeps, and its sdspi device and driver structs (the
# store's FATFS, read cache and card state are PSRAM): measured 2026-10-07 on
# this board, the same tree with tf_card mounting the card volume and with it
# left out, fresh boots at the launcher (91747 free with it, 93551 without,
# twice each).
CARD_SRAM = 1804

# And less LOOK_SRAM, the 2026-10 look's statics in the UI and text kernels
# (native/moy_gfx/moy_text.c's sixteen font slots, native/moy_ui's depth
# paints and marks, the theme's block-nearest tables, the RUN face's shape,
# native/moy_app's theme row): 1272 bytes of .dram0 by the heap's start
# against dev 64572552, 2026-10-18, which the idle heap's total and free both
# fell by on a fresh boot (91727 free before, 90455 after), and the largest
# block with them, by one of the heap's steps (51200 before, 49152 after).
# The look's corner and shadow caches and the UI API's run context are PSRAM.
LOOK_SRAM = (1272, 2048)

# Less CORE_DUMP_SRAM, what the core dump keeps internal (8fa65650d,
# 2026-11-09), all of it reached by a panic with the cache off: its own
# 1792-byte stack (the IDF's floor while task stacks may be PSRAM), 1892 with
# what the IDF adds to it; the ISR stacks, which an ELF dump needs at 2096
# bytes a core where they were 1536, 1120; the kernel's table of loaded
# modules, which the dump carries (native/moy_elf/moy_elf_maps.h,
# .dram2.coredump), and its keys, 240; the panic's registers, frames,
# flash config and the writer's other statics, 941; and 177 bytes of IRAM,
# the flash and port functions the writer calls with the cache off, which
# move the DRAM's start a 256-byte step.
# 4466 bytes by the heap's start against dev eb0498275 less the other objects'
# growth, link maps, 2026-11-09.
# And BATCH6_SRAM, the statics of the kernel's alarms (native/moy_kernel/
# moy_evq.c: the woken pids and the timer counters, the timers themselves
# PSRAM in their queues) and the VM queue's flag: 46 bytes of .bss by the
# link map against dev eb0498275, 2026-11-09; and 68 bytes more of the idle
# heap in use, which no allocation in the batch names: fresh boots of
# eb0498275 and 65e7e49ae read 265987 total / 89927 free and 261475 / 85347
# (the total fell by the heap's start, 4512, the free by 4580).
CORE_DUMP_SRAM = 4466

BATCH6_SRAM = 46 + 68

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

WASM_IDLE_BASELINE = (95507 - EXFAT_SRAM - KERNEL_SRAM - CARD_SRAM - LOOK_SRAM[0]
                      - CORE_DUMP_SRAM - BATCH6_SRAM + MOVED_SRAM - TAP_FONTS_SRAM,
                      55296 - LOOK_SRAM[1])

# Compiled carts from the launcher, WiFi off -- the state a cart plays in, so
# before the radio guards. The floors are this board's median drawn fps
# less a margin -- the hello cart's measured on 2026-09-25, the blit fixture's
# on 2026-09-28 with its frames going to the glass from the cart's memory; the
# measurements are the owner's to post, and native/moy_wasm/README.md states
# the per-board ceiling.
WASM_HELLO_FPS_FLOOR = 27

WASM_BLIT_FPS_FLOOR = 50

# The compiled tier's showcase, Jet Teapot (ports/jet/README.md), from the
# launcher: uncapped with WiFi off, in Phong -- the costliest of its three
# shadings and the steadiest to measure -- at half and at full width. The
# floors sit about a fifth under what this board drew, its raster on both
# cores, when they were set (2026-09-29); the figures are #158's. The cart
# stays installed as it ships.
JET_HALF_FPS_FLOOR = 16

JET_FULL_FPS_FLOOR = 12

# BLE is up at boot.
BLE_AT_BOOT = True

# Doom fits: its frames are compared every pass.
DOOM_MUST_RUN = True

# The shelf fling's (x0, x1, y), across the home's shelf.
SWIPE = (400, 80, 160)
