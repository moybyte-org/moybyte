# #219 — The conformance suite has only ever run on glass on the P4 -- run it on both S3 boards

- **State:** CLOSED
- **Labels:** area:tooling, maturity:prototype, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-09-03
- **Updated:** 2026-09-03
- **Closed:** 2026-09-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/219

## Description

## What

SPEC.md §11's conformance suite — the fifteen scenes vendored in `tests/spec_conformance/` — has only ever been run on glass on the **P4**. `hashes.json`'s provenance says "confirmed … by an ESP32-P4 over serial", and that is the whole hardware record: the two **Xtensa** boards have never had their compiled raster checked against the goldens. All three compile one libmoy and one moy_gfx kernel, so the risk is low — an integer raster, the same source, the same `-O3` pragma — which is exactly why nobody noticed. But "one cart, every tier" is a claim that has been checked on one of three architectures.

## Why it never ran there

`tools/p4_conformance.py` could not attach to an S3 at all until 2026-09-03 (`6fefe73`):

- it opened the port with the **P4's line state**, which chip-resets a board whose USB-Serial/JTAG is on the SoC (`board.toml` `[serial]` carries the why per board);
- its on-board grab allocated a **whole index frame** (76,800 bytes), and an S3 with the desk up has hundreds of KB free and no run that long — `MemoryError` on every scene.

Both are fixed: `--board {tdeck,guition_s3,p4}` opens per the board's declaration, and the grab RLE-encodes while it scans (a frame that will not compress is pulled raw in slices and reduced on the host).

## State

- One scene (`screen_pal`) verified through the repaired harness on the Guition, and host-side on both S3s — pixel-identical to the golden.
- The full fifteen: running now, both boards in parallel, each behind its own `--serve`. Results below.
- If green, the provenance line in moy-spec's `conformance/build.py` can honestly say the three console boards, not one.

## Still slow, separately

`push_cart` in the harness rescans the **whole cart store** after every scene's push (~60 s of a ~70 s scene on the P4). Push all fifteen once and rescan once, or scan only the new folder. Not needed for correctness; it is why a run is ten minutes and not two.

## Comments (1)

### nikola-j — 2026-09-03

Closed on the owner's call -- not a separate ticket. The S3 run's result and the harness state go on #202 and in the commit that fixed the harness (6fefe73).
