# #56 — Device: SD-with-files intermittently breaks boot display init (shared-SPI handoff, `can't convert '' to int`) — NOT a code regression

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-29
- **Updated:** 2026-06-29
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/56

## Description

## Symptom

The **current `master` (`38b97da`) firmware does not boot on the T-Deck Plus.** First observed as `KidCode display init failed` → stable serial fallback; after SD removal / resets it degraded to a `dmesg` `error -71` USB re-enumeration storm (a reset loop), black screen.

Bisected on hardware (USB flash, factory images). **Two independent regressions**, both in the range `57eb2a7..38b97da`:

1. **OTA-build → `display init failed`** (stable fallback, serial alive). Appears on the real OTA `master` build. Likely OTA-build-specific (dual-OTA partition / sdkconfig affecting memory/PSRAM, since the *factory* build's display init succeeds — see #2).
2. **Code reset-loop crash in `run_desktop`** — a hard fault very early (before the first composed frame; backlight never turns on → black screen → `error -71` reset storm). Revealed only once display init *succeeds*, i.e. on a **factory** build. This is a real code regression, **not** OTA and **not** SD.

## Bisection (all flashed as USB factory images, SD failing/`root=None` throughout)

| Commit | What | Result |
|---|---|---|
| `5eb76d5` | before #43-flush, OTA, scroll | ✅ boots, runs carts |
| `57eb2a7` | #43 flush rework (PSRAM-direct DMA) | ✅ boots — and **fast**: `flush=1ms`, fps 23–28 (was 21ms / 15–18). Flush rework is good. |
| `c1c7c50` | scroll engine (last commit before this session) | ⏳ **PENDING** (factory image built, awaiting flash) |
| `38b97da` (master) **as factory** | full current code, no OTA | ❌ hard crash — `error -71` reset storm, black screen |
| `38b97da` (master) **as OTA** | the real shipped build | ❌ `display init failed` → fallback; then rollback loop |

Frozen app sizes (possible RAM/size threshold): `57eb2a7` 3.323 MB (boots) → `c1c7c50` 3.339 MB → master 3.359 MB (crashes).

## Root cause: a code regression in `57eb2a7..master` (lvgl_micropython #514 RULED OUT)

The symptom matched [lvgl_micropython #514](https://github.com/lvgl-micropython/lvgl_micropython/issues/514) (`StoreProhibited` when the LVGL TaskHandler inits), but research **rules it out for us**:
- #514's StoreProhibited lives entirely in the **RGB parallel-panel** driver (`rgb_bus_rotation.c`, a NULL framebuffer pointer after an ESP-IDF struct-offset change). The T-Deck is an **SPI / `st7789`** panel (`lcd_bus.SPIBus`) — it never runs that code path. The #514 reporter confirmed the same firmware ran fine on a non-RGB board.
- #514 was **fixed upstream** in `7d783f5a` (2025-12-17); our clone `14ad6ce` (2026-05-02) is ~4.5 months past it.

So the crash is **our own code**: master-as-factory hard-crashes on the **same lvgl_micropython** (`14ad6ce`) that the booting `57eb2a7` uses — the only difference is our code in `57eb2a7..master`. It's a hard fault very early in boot (before the first frame), and the smaller-frozen `57eb2a7` boots while the bigger master crashes, so the leading theory is a **memory issue tripped by this session's frozen-code growth** (music editor #50 + dropdown #52 + blocks #48) — consistent with the earlier #54 "frozen-module limit" note. `c1c7c50`-as-factory splits it: **boots** → this session is the trigger (`71ec81d..38b97da`); **crashes** → earlier (`f6ce6e9` native draw / scroll).

**Build hygiene fix landed (`6890dd9`):** `build.sh` was cloning lvgl_micropython `main` UNPINNED, so a fresh `.build/` could pull a different/regressing upstream and invalidate this bisection. Now pinned to the tested `14ad6ce` (override via `KIDCODE_LVGL_MPY_COMMIT`).

## SD finding (separate issue)

The SD card **never mounted** in any test (`prefetched N carts (root=None)` → built-in carts). But boot **degrades gracefully**: `ws.can_manage = carts_root is not None` gates all SD writes, `load_icon_sheet` checks `carts_root`, and the OTA `mark_valid`/updater are try/except'd — which is why `5eb76d5`/`57eb2a7` boot fine *with* the SD failing. So **the SD failure is NOT the boot blocker**. It is a separate problem (SD won't mount/populate — the "can't create on SD" symptom) to chase after the boot regression.

## Recovery / known-good

- **`57eb2a7` is a fully-working device image** (boots, fast, carts + audio) — use it meanwhile.
- **Build any commit as a factory (non-OTA) image:** strip the hardcoded `--ota` from `build.sh`'s `BUILD_COMMAND` (line ~297), then `KIDCODE_SKIP_VFS_BOOT=1 make firmware-build-lilygo-micropython`. Produces a single-`factory` partition (app @ 0x10000), no rollback.
- **Flash a factory image** (escapes the OTA rollback loop + switches off the OTA layout):
  ```
  esptool --chip esp32s3 -p /dev/ttyACM0 erase_flash         # wipes otadata/OTA partition table
  make firmware-flash-lilygo-micropython PORT=... MPY_APP_OFFSET=0x10000 MPY_OTADATA_OFFSET=
  ```
- **Recovery from the reset loop:** the S3 ROM download mode (hold BOOT, tap RESET) is always reachable; `erase_flash` + factory flash recovers.

## Fix + next steps

- [x] **Pin lvgl_micropython** (`6890dd9`) — `build.sh` now pins `14ad6ce` instead of cloning latest `main` (reproducibility + keeps the bisection valid). Not the boot fix, but a real hygiene fix.
- [ ] **Run `c1c7c50`-as-factory** (image already built) → boots vs `error -71`. **This is the key remaining test** — it splits the crash to this session (`71ec81d..38b97da`) vs earlier (`f6ce6e9`/scroll).
- [ ] Pin/fix the actual regression once split: if it's RAM/frozen-size, options are reduce frozen size, raise the heap/qstr budget, or lazy-import the heavy editors; if it's a specific change, revert/fix it.
- [ ] Problem #1 (OTA-build `display init failed`): re-test once #2 is fixed (may be the same memory issue on the OTA layout).
- [ ] Make OTA boot resilient regardless: `run_desktop` only calls `mark_valid()` after a healthy desktop, so *any* boot failure on an OTA image → rollback loop. Add a boot-count guard / mark valid earlier so a display hiccup can't brick into a loop.
- [ ] Separate: fix SD mount (`root=None`) so carts populate/persist on SD.

Refs: #53 (OTA / rollback), #54 (scroll + frozen-module limit), #43 (flush/native draw).

## Comments (2)

### nikola-j — 2026-06-29

## Root cause found — the bisection was confounded by SD-card state

On-hardware (`c1c7c50` as factory, but it reproduces on every commit incl. `5eb76d5`/`57eb2a7`/master):
- **No SD → boots fine.**
- **Empty SD → boots fine.**
- **SD with files → `display init failed: can't convert  to int`** (intermittent — "works once, then the `error -71` dmesg spam").

**There is no code regression in `57eb2a7..master`.** Every tested build boots with no/empty SD; the earlier "master crashes / 57eb2a7 boots" split was just **different SD states between runs**, not different code. (lvgl_micropython #514 stays ruled out — RGB-only. The `build.sh` pin `6890dd9` stays as good hygiene.)

### Mechanism
The boot prefetch (`kidcode_shell._prefetch_carts` → `kid_runtime._load_carts` → `kidcode_sd.with_sd`) mounts the SD on the **shared SPI host before `init_display()`**. With files present the mount succeeds; `with_sd` *does* deinit the bus it created, but evidently doesn't fully release the `esp_lcd` SPI host, so `init_display`'s `machine.SPI.Bus(host=1)` / `lcd_bus.SPIBus(...)` hits an already-initialized host and throws the native `can't convert '' to int`. Empty/absent card → mount fails fast → host stays free → display inits clean. This is the documented SD↔display shared-SPI fragility — **longstanding** (prefetch/`kc_sd`/`tdeck_display`), not recent feature work.

### Workaround (now)
The device boots + runs (built-in carts) with **no SD or an empty SD**.

### Fix directions (need on-device iteration)
1. After the prefetch, **fully free the SPI host** (the bus deinit is evidently incomplete) before `init_display`.
2. Better — **skip the pre-display prefetch and load carts via `with_sd_live` AFTER display init** (the `kc_sd` attach pattern is bus-safe with the panel up; it's why on-device cart *saves* already work post-display). No pre-display SD mount → no bus clobber → display init is always clean.

Supersedes the "code regression" framing in the issue body above.

### nikola-j — 2026-06-29

## Fixed + confirmed on hardware — closing

**Option 2 (`9ff4822`) resolves it.** `kidcode_shell` no longer mounts the SD before `init_display()` (`PREFETCH_SD_BEFORE_DISPLAY=False`); carts load *after* the panel is up via the bus-safe `with_sd_live` attach (`prefetched=None → _load_carts(with_sd_live)`), degrading to built-in carts on any SD failure.

On-device confirmation (LilyGO T-Deck Plus):
- **Factory build + populated SD → boots to the desktop** — the previously-failing case. Carts load post-`display ready` via `with_sd_live`.
- **OTA build (dual-OTA, ota_0) + populated SD → boots AND survives reboot** — i.e. `init_display` succeeds → `run_desktop` runs → `mark_valid()` confirms the image → no rollback loop. The device is now migrated to the OTA layout.

Also landed: `build.sh` pins lvgl_micropython to the tested `14ad6ce` (`6890dd9`) so an unpinned `main` clone can't silently regress the firmware. (lvgl #514 was ruled out — RGB-panel-only; we're SPI/st7789.) CLAUDE.md updated (`1a97ce5`).

**Separate follow-up (NOT this issue):** `UPDATE ONLINE` / WiFi won't connect on-device — tracked on #53 (OTA Phase 3) / #38 (WiFi manager).

Closing as fixed.
