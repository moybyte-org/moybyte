"""The cores3's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""



# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1). FIRST in
# the file on purpose: the comparison is against a fresh boot. The baseline is
# (free, largest) internal SRAM at the launcher on a fresh boot of a
# module-free image of the same tree: board.toml's moy_wasm `take` turned to
# `deny`. Measured 2026-11-28 on c6f938bb3, three fresh boots, the store on
# the card: 93407 free and 53248 largest on each. A change that adds internal
# statics, or internal RAM the idle desk holds, re-measures it the same way.
WASM_IDLE_BASELINE = (93407, 53248)
