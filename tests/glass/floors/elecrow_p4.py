"""The elecrow_p4's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# (free, largest block) of internal SRAM on this board's idle desk, read on a
# fresh boot with no radio up (three boots, identical): the add-on step holds
# the radio only where there is something to fetch, so a card in the slot or an
# add-on already in the store leaves the guard below to compare, where it
# skips a desk whose WiFi came up. It bounds this image's growth.
WASM_IDLE_BASELINE = (276283, 188416)

# This board's store is the 2.7 MB tail of a 16 MB flash and the seeds take 1.4
# MB of it, so the compiled-cart fixtures cannot all stay: before a test, a
# store with less than STORE_ROOM_BLOCKS free (4 KiB each: the showcase's 150
# is the biggest fixture) is given back, and the fixtures below are scoped to
# the test, which pushes what it needs again (files already there are skipped).
STORE_ROOM_BLOCKS = 160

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
