# #222 — M5Stack Core2 + Faces: the first non-S3 port — a 320×240 player-tier candidate (a candidate answer to #213)

- **State:** CLOSED
- **Labels:** area:perf, maturity:idea, area:hardware, status:pending-decision, area:input, build:device
- **Author:** nikola-j
- **Created:** 2026-09-06
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/222

## Description

**Status:** OPEN — idea, gated on one bring-up measurement. Owner has a Core2; Faces keyboard/gamepad accessories ordered (2026-09-06).
**Relates to:** #213 (hardware tiers — this is a candidate answer to its open "which 320×240 board"), #66 (the ledger these numbers belong in), #202 (the port kit), #77, #67 (the Lua tier), #56 (the shared-SPI hazard), #83/#98 (BLE/USB HID — see below, this board does *not* depend on them)

## One line

The Core2 is **320×240 native — the exact cart canvas, 1:1, no scaler** — in a case, with a wired I2C gamepad. It is the closest off-the-shelf board to the player format #213 describes. The cost is that it would be the **first non-S3 board** (ESP32-D0WD), and the risk there is chip-class perf, not code.

## Why this is a candidate answer to #213

#213's open question is *"Which 320×240 board. Not chosen. Wants: 320×240 native, cheap, a case, and enough SRAM headroom."* The Core2 is all four minus the last, which is the thing to measure.

Two further points against #213 as written:

- **It sidesteps that issue's stated prerequisite.** #213 names BLE gamepad support as the prerequisite for either shape, because `device/ble_keyboard.py` "deliberately targets standard BLE keyboards, not arbitrary HID report maps". **Faces is an I2C accessory, not BLE HID** — so a Core2 + Faces gamepad needs no report-map work at all. That does not close #83/#98; it means this board is not blocked behind them.
- **It does not repeat the Guition's disqualification.** #213 rejects the Guition as the player board partly because 480×320 against a 320×240 canvas is 1.5× on both axes. 320×240 is 1×.

## What the port costs (against `docs/board_ports_2026-08.md`)

| piece | verdict |
|---|---|
| `moy_gfx` / the raster | portable C, no intrinsics — nothing to port |
| panel (ILI9342C over SPI) | the checklist's cheap case: subclass `device/banded_panel.BandedCompositor` over `native/moy_flush` + three transport hooks |
| SD + panel on one SPI bus | the **#56 hazard we already have rules for** (`.claude/rules/boards.md`: nothing touches SD before the panel is up; no per-op teardown) |
| Faces keyboard/gamepad (I2C) | one driver; needs the "InputState core separable from the keyboard driver" split the Guition port already flagged |
| AXP192 PMU | genuinely new — power, backlight, battery. Bounded but real. |
| patch ladder | `esp_psram_temp_retune_any_vendor.patch` is S3-only and simply does not apply |
| flash | 16 MB → the existing 5 MB dual-OTA table (`partitions-moybyte-tdeck.csv` shape) fits unchanged |
| build | `tools/esp32_build_lib.sh` is IDF-specific but not S3-specific; `IDF_TARGET esp32` is new ground for this repo and is the unknown here |

## Perf: two axes worse, one possibly *better*

**MEASURED** (T-Deck, from #66 and its `sdkconfig.board`) — the anchors:

- PSRAM octal @120 MHz: **37.8 MB/s write**, a 153,600 B fill in **4.06 ms**. At 80 MHz: 25.6 MB/s / 5.99 ms.
- Cache geometry 32 KB icache / **64 KB dcache** (up from 16/32) was worth *"same kid loop 30–43 → 13–21 ms"* (#63).
- The panel is wiring-capped: *"80 MHz SPI is requested, not delivered"* — MOSI 41 / SCK 40 are not the S3's IOMUX-native FSPI pins, so everything routes through the GPIO matrix (`firmware/lilygo_t_deck_plus_mainline/README.md:758`, `modmoy_lcd.c:180`).

**ESTIMATED** (Core2 — nothing here is measured; this is the part to falsify):

- **PSRAM ~3× worse.** Quad-lane, 80 MHz ceiling, shared with flash → roughly half of octal-80, ~12–13 MB/s, ~12 ms for the same fill. Hits render (pixel fill) *and* logic (the gc heap lives in PSRAM — #66 shows the `logic=` tax moving 1.50 → 2.00 ms from the 120→80 drop alone).
- **The #63 cache lever cannot be bought here at all.** ESP32 classic tops out at 32 KB dcache. This is the one to flag hardest, because it is measured in this repo rather than assumed.
- **CPU:** LX6 vs LX7 at the same 240 MHz, ~10–25% lower IPC. The smallest term.
- **Possibly better: the flush.** The Core2's panel sits on SCK 18 / MOSI 23 / CS 5 — the ESP32's VSPI **IOMUX-native** pins — so a real 80 MHz is architecturally available where the T-Deck's wiring forbids it. If it holds, the flush-ceiling regime (#66: Sky Run, Hop Quest) largely disappears *on the weaker chip*. Confirm on hardware with the recipe in `docs/history/spi_flush_80mhz.md` §1.1 (time a full-frame flush; 1,228,800 bits ÷ measured ms), do not assume it.
- It also skips all three of the structural extras that made the Guition start at half the T-Deck: no 2× flush byte count, no system-canvas ≠ game-canvas composite seam, no rotate in the band copy.

**Working estimate, to be replaced by a measurement rather than defended:** render- and logic-bound carts land around half to a third of T-Deck rates — Brick Siege ~20–28 against its 55 — i.e. Guition territory or a little under, but with *more spread* than the Guition: better on flush-bound carts, worse on fill-bound and logic-bound ones.

Note there is no config lever left to buy it back: per CLAUDE.md the engine-side lever chain is exhausted. The remaining one is the **#67 Lua tier**, and a logic-bound board is exactly where it pays (the #6 spike ran Sakura's whole frame in 3.73 ms from Lua).

## The gate: two numbers before committing to a port

Stage 0 (`board.toml` + `boards/MOYBYTE_CORE2/` + `build.sh`, `make test` green) plus a bring-up image, then:

1. the `bg=` 153,600 B PSRAM fill;
2. one Brick Siege sample via `tools/p4_perf.py`.

These are the two numbers every other board in the ledger was judged on. They belong in **#66's body as a fourth column** (comments are the changelog), and they decide whether this is a player-tier board or a curiosity.

## Not in scope until those numbers exist

Any claim about the Core2's fps, and any enclosure/BOM work — #213 owns the format question.

## Comments (1)

### nikola-j — 2026-11-01

Shelved (owner, 2026-11-01): Brick Siege runs at 21 fps on the Core2, against about 58 on the T-Deck. Branch core2 (8dc930f7d, never merged) is parked as the base for a CoreS3 port, which is now the candidate for #213.
