"""The guition_p4's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1).
# The suite reads it first, before the perf start probe runs a cart
# (tests/glass/conftest.py's FIRST): the comparison is against a fresh boot.
# The baseline is (free, largest) internal SRAM at the launcher on a fresh
# boot of a module-free image of the same tree: board.toml's moy_wasm `take`
# turned to `deny`. Measured 2026-12-03 on 4342c2d1d (dev with the paged
# PSRAM and the kept-glass front), three fresh boots, the store on the card
# and its add-on fitting the image: 181615 free and 90112 largest on each
# (the image with the engine, 180555 to 180567 and 90112). A change that
# adds internal statics, or internal RAM the idle desk holds, re-measures it
# the same way.
WASM_IDLE_BASELINE = (181615, 90112)

# Compiled carts from the launcher, WiFi off -- the state a cart plays in, so
# before the radio guards. The floors are this board's median drawn fps
# measured on 2026-09-25, less a margin; the measurements are the owner's to
# post, and native/moy_wasm/README.md states the per-board ceiling.
WASM_HELLO_FPS_FLOOR = 27

WASM_BLIT_FPS_FLOOR = 38

# The compiled tier's showcase, Jet Teapot (ports/jet/README.md), from the
# launcher: uncapped with WiFi off, in Phong -- the costliest of its three
# shadings and the steadiest to measure -- at half and at full width. The
# floors sit about a fifth under what this board drew, its raster on both
# cores, when they were set (2026-10-01); the figures are #158's. The cart
# stays installed as it ships.
JET_HALF_FPS_FLOOR = 26

JET_FULL_FPS_FLOOR = 22

# BLE is up at boot.
BLE_AT_BOOT = True

# Doom fits: its frames are compared every pass.
DOOM_MUST_RUN = True
