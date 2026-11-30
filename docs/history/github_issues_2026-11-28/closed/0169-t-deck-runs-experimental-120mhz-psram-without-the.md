# #169 — T-Deck runs experimental 120MHz PSRAM without the temperature-drift mitigation

- **State:** CLOSED
- **Labels:** maturity:spec, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-07-28
- **Updated:** 2026-09-20
- **Closed:** 2026-09-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/169

## Description

## Symptom class

The T-Deck build runs **experimental 120 MHz octal PSRAM with Espressif's crash mitigation switched off**. From the generated sdkconfig:

```
CONFIG_SPIRAM_SPEED_120M=y
CONFIG_IDF_EXPERIMENTAL_FEATURES=y
# CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR is not set
```

Espressif's own documentation on 120 MHz octal mode ([flash/PSRAM config guide](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/flash_psram_config.html)):

> If your chip powers on at a certain temperature, then after the temperature increases or decreases over 20 celsius degree, the accesses to/from PSRAM/flash will crash randomly.

and describes 120 MHz DDR as "an experimental feature", unsuitable for production without temperature compensation.

## Why this matters here

The failure mode is **temperature drift from boot**, not absolute temperature, and ±20 °C is an ordinary day for a handheld:

- boots indoors at ~22 °C, goes outside at ~0 °C
- sits in a warm pocket or a car, or in sunlight
- a long play session self-heating next to the panel and WiFi

The symptom is *random* crashes in any PSRAM or flash access — so it presents as unexplained instability, corrupted draws, or a hang, with no consistent reproducer and no obvious tie to the code that was running. That is the worst diagnostic shape: it looks like a firmware bug wherever it happens to land.

Everything material lives in PSRAM on this board — the compositor framebuffer (`fb=psram`), cart layers, the Lua heap's overflow allocations — so there is no part of the system this can't hit.

## Fix

Two options, not exclusive:

1. **Enable `CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR`** — re-tunes the PSRAM phase point from the on-chip sensor periodically (`CONFIG_SPIRAM_TIMING_MEASURE_TEMPERATURE_INTERVAL_SECOND`). Keeps 120 MHz, costs a periodic sensor read.
2. **Drop to 80 MHz** — `MOYBYTE_EXTMEM_SPEED=stock` already exists as the escape hatch, so the mechanism is in place. Costs PSRAM bandwidth, which #66 shows is already near its ceiling on fills, so this is not free.

Option 1 first; option 2 is the fallback if the tuning proves insufficient or the sensor read is disruptive.

## Verification

Hard to prove absent, easy to prove present. The honest test is a **thermal soak**: boot at room temperature, then move the board through a ≥20 °C swing in both directions (freezer bag and a warm room are enough) while a cart runs, and watch for crashes on the current build versus a build with the mitigation on. Without the mitigation it should eventually fault; with it, it should not.

Worth checking whether any past unexplained instability correlates — this has been in the build for a while and would have been attributed elsewhere.

## Note on the P4

The P4 (`firmware/esp32_p4_wifi6_touch_lcd_7b`) has its own PSRAM requirement — its README records that PSRAM must run at 200 MHz or the DSI scan-out underruns — so it needs its own look rather than inheriting this conclusion. Per #77's rule, per-board verdicts do not transfer.

Found while investigating whether S3 cache settings could be improved for #167's software-3D work. They cannot — I-cache (32 KB) and D-cache (64 KB) are both already at the chip's ceiling — but this turned up alongside.

## Comments (3)

### nikola-j — 2026-07-29

Shipped (`bec713e`) -- and the reason the first attempt aborted is now understood, from the IDF source rather than guessed.

`psram_adjust_timing_point_via_tsens()` starts the retune task only for flash vendor `0xC8`/`0x20` and otherwise returns `ESP_ERR_NOT_SUPPORTED` -- from an `ESP_SYSTEM_INIT_FN(..., SECONDARY, ...)`, so a failure aborts the boot. That is Espressif's support-verification gate, not a known incompatibility, and the task it guards only re-tunes PSRAM timing points from the on-chip sensor.

`patches/esp_psram_temp_retune_any_vendor.patch` relaxes it to a warning and runs the task anyway, and turns the task's **other** brick path -- `abort()` when the scanned timing points share no temperature range -- into "stop adjusting", which degrades to exactly the un-mitigated build (boot-tuned point stays in force). So the two ways this could kill a boot are both gone.

`fast` now ships the retune ON. `MOYBYTE_EXTMEM_SPEED=fast_notemp` is the one-variable A/B (120MHz, retune off), `=stock` the 80MHz fallback from option 2.

**On glass**: flashed, booted, played. Measurably free -- Battle City **46-47fps with the retune on vs 45 with it off**, i.e. no cost within noise (that A/B was run for an unrelated fps regression, now #172).

**Still open: the verification.** The honest test is the thermal soak in the issue body -- boot at room temperature, move the board through a >=20C swing both ways with a cart running, on this build vs `fast_notemp`. Absence of crashes has not been demonstrated, only that the mitigation is now enabled and costs nothing.

### nikola-j — 2026-09-20

## Already fixed — the mitigation has been on since 2026-08-16, and this issue has been stale ever since

This issue's premise ("`# CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR is not set`") stopped being true a few weeks after it was filed. Option 1 was taken. Verified today on the current `dev` build, not read off a doc:

**In the board's own sdkconfig facts** (`firmware/lilygo_t_deck_plus_mainline/boards/MOYBYTE_TDECK/sdkconfig.board`):

```
CONFIG_SPIRAM_SPEED_120M=y
CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR=y
CONFIG_SPIRAM_TIMING_MEASURE_TEMPERATURE_INTERVAL_SECOND=5
```

**In the GENERATED sdkconfig** of the image flashed to the board today — which is the half that matters, since Kconfig can refuse an option silently:

```
CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR=y
CONFIG_SPIRAM_TIMING_MEASURE_TEMPERATURE_INTERVAL_SECOND=5
CONFIG_SPIRAM_SPEED=120
```

**And the retune is not merely compiled in — the board booting is the proof it RUNS.** IDF only starts the temperature retune for verified flash vendor IDs (0xC8/0x20) and otherwise returns `ESP_ERR_NOT_SUPPORTED` from a secondary `ESP_SYSTEM_INIT_FN`, which aborts the boot. That is why `patches/esp_psram_temp_retune_any_vendor.patch` exists, applied by `moybyte_patch_psram_retune` (`tools/esp32_build_lib.sh:219`, called from this board's `build.sh:130`). A board with the option set and the patch missing flashes cleanly, says nothing on serial and never reaches the console — measured 2026-08-16 and misread for an hour as a PSRAM timing problem. This board reaches the console, so the retune initialised.

**The Guition S3 is the other 120 MHz board and carries the same pair.** The two P4s and the Zero do not run 120 MHz octal PSRAM, so the option does not apply to them; the P4's own 200 MHz DSI requirement is its own question and unaffected.

## The owner's field evidence, stated for what it is

Owner report today: no crash has ever been observed on the T-Deck. That is consistent with the mitigation being on, and it is now the expected outcome rather than a surprise — but on its own it would have been weak evidence either way, because the failure mode is drift of >=20 C **from boot temperature**, and a desk-bound board boots at room temperature and stays there. Absence of the trigger and absence of the fault look identical.

Closing. If 120 MHz is ever revisited, `MOYBYTE_EXTMEM_SPEED=stock` remains the escape hatch and the fragment's own comment block is the authority on why the five flags move together.

### nikola-j — 2026-09-20

## How far the die actually drifts in desk use: 4 C (measured 2026-09-20)

Filed here because it says what the retune is and is not doing in practice. T-Deck on the current `dev` image, `esp32.mcu_temperature()` sampled every 20 s: 7 minutes idle at the launcher, then 13 minutes of dank tomb (a Lua cart holding the CPU and the panel busy).

| phase | n | min | max |
|---|---|---|---|
| idle at the launcher | 21 | 31 C | 32 C |
| dank tomb, sustained | 39 | 33 C | 35 C |

**Self-heating drift: 4 C.** Nowhere near the >=20 C the 120 MHz octal failure mode needs, so on a board that boots and stays on a desk the retune has essentially no work to do, and self-heating alone will never trigger the drift this issue was about.

Which means the mitigation is doing its job in the only place it can: **ambient** change from boot — outdoors, a car, a pocket, sunlight — the handheld cases this issue's body named. It also means "it has never crashed on a desk" cannot be read as the mitigation being field-proven; that scenario has not been exercised. Keeping it on costs a sensor read every 5 s and is the right trade for a device meant to leave the room.
