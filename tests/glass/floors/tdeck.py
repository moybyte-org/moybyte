"""The tdeck's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1). FIRST in
# the file on purpose: the comparison is against a fresh boot, and the wasm
# block at the end brings the radios up. The baseline is (free, largest)
# internal SRAM at the launcher on a fresh boot of a module-free image of the
# same tree: board.toml's moy_wasm `take` turned to `deny`. Measured
# 2026-11-22 on 8a49d256e, three fresh boots: 126103, 125963 and 125963 free,
# 86016 largest; the image with the engine read 125391 free (three boots),
# 81920 largest. The idle desk's bar reads the battery gauge (its low glyph),
# so the baseline holds what the ADC driver keeps in internal SRAM once read.
# A change that adds internal statics, or internal RAM the idle desk holds,
# re-measures it the same way.
WASM_IDLE_BASELINE = (125963, 86016)

# Compiled carts from the launcher, WiFi off -- the state a cart plays in, so
# before the radio guards. The floors are this board's median drawn fps
# less a margin -- the hello cart's measured on 2026-09-25, the blit fixture's
# on 2026-09-28 with its frames going to the glass from the cart's memory; the
# measurements are the owner's to post, and native/moy_wasm/README.md states
# the per-board ceiling.
WASM_HELLO_FPS_FLOOR = 27

WASM_BLIT_FPS_FLOOR = 49

# The compiled tier's showcase, Jet Teapot (ports/jet/README.md), from the
# launcher: uncapped with WiFi off, in Phong -- the costliest of its three
# shadings and the steadiest to measure -- at half and at full width. The
# floors sit about a fifth under what this board drew, its raster on both
# cores, when they were set (2026-09-30); the figures are #158's. The cart stays installed as it ships.
JET_HALF_FPS_FLOOR = 15

JET_FULL_FPS_FLOOR = 12

# Doom, built by the recipe (experiments/wasm_aot/doom/): its load needs the
# linear memory's block, the pool and the text at once, which is about what
# this board's 3 MB cart-runtime reserve has free with the shell resident --
# more on a fresh boot, less once the radios and a session's carts have run.
# So the fit check decides, and the suite holds the board to it: where it
# fits, the frames are the host's and the run's median drawn fps holds a
# floor about a fifth under what this board drew when it was set
# (2026-09-28, the figures are #158's); the fit notice where it does not.
# Skips until the developer has built the cart.
DOOM_FPS_FLOOR = 28

# The idle desk starts no BLE by itself.
BLE_AT_BOOT = False

# Doom's fit moves with what the shell holds here: it runs or opens the
# fit notice (doom_runs_or_opens_the_notice).
DOOM_MUST_RUN = False

# The shelf fling's (x0, x1, y), across the home's shelf.
SWIPE = (260, 60, 140)
