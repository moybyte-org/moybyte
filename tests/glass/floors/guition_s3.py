"""The guition_s3's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1).
# The suite reads it first, before the perf start probe runs a cart
# (tests/glass/conftest.py's FIRST): the comparison is against a fresh boot.
# The baseline is (free, largest) internal SRAM at the launcher on a fresh
# boot of a module-free image of the same tree: board.toml's moy_wasm `take`
# turned to `deny`. Measured 2026-12-03 on dev 76c9c1069 with the SD card's
# transfers bounced in sdspi (no card hop task), the platform mutexes and the
# LED frames in PSRAM and the PSRAM retune task at 3 KB, three fresh boots,
# the store on the card: 91603 free and 51200 largest on each (the image with
# the engine, 91019 and 49152). A change that adds internal statics, or
# internal RAM the idle desk holds, re-measures it the same way.
WASM_IDLE_BASELINE = (91603, 51200)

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
