"""The cores3's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""



# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1). FIRST in
# the file on purpose: the comparison is against a fresh boot. The baseline is
# (free, largest) internal SRAM at the launcher on a fresh boot of a
# module-free image of the same tree: board.toml's moy_wasm `take` turned to
# `deny`. Measured 2026-12-01 on 7757f03f0 with the BLE keyboard started only
# when picked, three fresh boots, the store on the card: 142347 free and
# 102400 largest on each; the image with the engine read 141763 and 98304.
# A change that adds internal statics, or internal RAM the idle desk holds,
# re-measures it the same way.
WASM_IDLE_BASELINE = (142347, 102400)

# The idle desk starts no BLE by itself: the BLE keyboard is a second
# keyboard beside the pad, its radio started for one picked in Settings.
BLE_AT_BOOT = False
