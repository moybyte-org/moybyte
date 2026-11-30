# #205 — moy_axs flush path hardening: a timed-out flush leaks its queue slot forever, three CS-asserted error exits, two unmeasured A/Bs

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:hardware, build:device
- **Author:** nikola-j
- **Created:** 2026-08-20
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/205

## Description

Code review of `firmware/guition_jc3248w535/native/moy_axs/modmoy_axs.c` (1,349 lines — the Guition S3's QSPI flush path: raw `spi_master`, whole frame under one CS, 48-row bands, 2 internal-SRAM bounce slots, core-0 feeder task). Four findings, one structural.

**Mitigating context first, because it decides the priority:** the board README records **0 timeouts / 0 tx errors over a 5,000-flush soak** on the feeder image, `fold_test` reports **0 mismatched bytes** on both synthesis passes, and `tests/test_guition_on_glass.py` has passed 10/10 through every revision of this file (#202). **This is hardening, not a live bug.** Every item below needs the board to verify, which is why this is an issue and not a patch.

## 1. A timed-out flush permanently loses an SPI queue slot (structural)

`moy_axs_retrieve()` reclaims only results the done-ISR has **counted** (`while (s_retrieved < (int)s_done)`). A band that was queued and never completed is therefore never retrieved, and **its `spi_master` queue slot is gone until reboot.**

The arithmetic is tight: `queue_size` is `MOY_AXS_BANDS + 2` = **12**, and a frame is **10** bands (480 panel rows / 48). So **two lost bands are enough** that every later frame's `spi_device_queue_trans` fails — `moy_axs_pump_locked` latches `s_tx_err`, `kick()` raises it one frame late, and the board never recovers on its own.

The header comment used to say arming CASET/RASET at every kick was *"also moy_lcd's recovery point after a timed-out flush"*. **It does not transfer.** `moy_lcd` can lean on `esp_lcd` recycling its own in-flight transactions; under raw `spi_master` there is nothing underneath to do that. (The comment is corrected in the same push that files this, and now points here.)

What a fix has to decide, none of it obvious without glass:

- reclaim with a non-blocking `spi_device_get_trans_result(..., 0)` loop until it returns `ESP_ERR_TIMEOUT`, instead of counting against the ISR — the ISR counter and the driver's queue can disagree exactly when it matters;
- **or** tear the device down and re-add it (`spi_bus_remove_device` / `spi_bus_add_device`) on a latched error, the only guaranteed way to drop orphaned transactions — which needs the feeder task quiesced first;
- and what a recovered frame does about CS state and the window arm.

## 2. Three error paths can exit with CS still asserted

`SPI_TRANS_CS_KEEP_ACTIVE` holds CS low until a transaction without the flag clears it, and **CS going high is what ends a write on this panel.** Three exits do not clear it:

- **`moy_axs_cmd_acquired()`** — the 4-byte opcode header goes out with `CS_KEEP_ACTIVE` whenever `len` is non-zero; if the parameter transmit then fails, it returns with CS low.
- **`moy_axs_run_frame()`'s `goto out`** after the pixel-write header — `out:` calls `spi_device_release_bus()`, which sends nothing, so CS stays asserted.
- **`moy_axs_pump_locked()`'s `queue_trans` failure mid-frame** — every band already queued carries `CS_KEEP_ACTIVE`, and the band that would have cleared it never goes out.

A one-transaction CS-clearing flush on each error path is cheap. Whether the panel then needs anything more (a re-arm, a dummy read) before the next frame is a glass question — and it interacts with item 1, since these are the same paths a recovery would run on.

## 3. `drain_locked()`'s failure return is discarded, then feeder state is mutated

`moy_axs_drain_locked()` returns `s_frame_clean && !s_frame_busy` — i.e. it can report "I gave up waiting". Two callers throw that away:

- **`moy_axs_kick()`** ignores it entirely and goes straight to `moy_axs_kick_locked(n)`;
- **`moy_axs_show()`** ignores the FIRST of its two drains (the second is checked and raises `OSError: moy_axs: flush timed out`).

Both then mutate feeder-owned state (`s_bnc_*`, the fold arm, the bounce slots) while the feeder may still be inside a frame reading it. At best the symptom surfaces one call late; at worst it is a torn band under a still-running flush.

## 4. Two cheap A/B candidates, both unmeasured

- **`#pragma GCC optimize("O3")` on the rotate / fold gather loops.** The precedent is exact and same-chip: one pragma line on `moy_gfx` took S3 Brick Siege 33–36 → 51–54 fps with render −40% (#66/#77), because that code is compute-bound. The rotate-gather is the same shape — sequential PSRAM reads, scattered writes into the uncached SRAM bounce, per pixel — and it cost ~4 ms/frame at 80 MHz MSPI, roughly halved net at 120. **Per-board verdicts do not transfer** (the same pragma measured null on the dispatch-bound P4), so this is an A/B, not a change.
- **`vTaskDelay(1)` instead of `fold_fence`'s 20 µs busy-spin.** `moy_axs_fold_fence()` spins on `esp_rom_delay_us(20)` with the GIL released. On the ordinary cadence it is two volatile reads and never spins (synthesis finishes in the first few ms of a flush), so this may be worth exactly nothing — which is why it wants measuring rather than assuming. Note the trap the run_frame loop already documents: `FREERTOS_HZ` is **100** on this board, so a tick is 10 ms and `pdMS_TO_TICKS(5)` is **zero ticks**; the notify-waits use raw ticks for that reason.

## How to verify

The board's own instruments: `moy_axs.stats()` / `pump_stats()` / `fold_stats()` (flushes, timeouts, tx errors, blocked µs), `moy_axs.fold_test()` (synthesizes every band both ways on-device and compares — 0 mismatched bytes is the standing result on both passes), `tests/test_guition_on_glass.py` (`MOYBYTE_GUITION_PORT`, 10/10), and a soak.

Item 1 additionally needs a **deliberate** timeout — shorten `MOY_AXS_FLUSH_TIMEOUT_US` (500,000 today) or otherwise stall the bus — and a proof that the *next* frame recovers. That is the whole difficulty: no natural run in three days of bring-up and measurement has produced one, so the failure path has never executed.

## Comments (2)

### nikola-j — 2026-08-21

## What the 2026-08-22 flush work does and does NOT cover here

A sibling defect was fixed in the **shared** engine (`native/moy_flush/`) the same night, and it is close enough to this issue's item 1 to be worth separating explicitly so nobody reads this as closed.

**Fixed, in `moy_flush` (both S3 boards):** `moy_flush_stop()` waited ~100 ms for the feeder task to acknowledge, **gave up silently**, then ran `moy_flush_free_bounce()` + `moy_flush_reset()` unconditionally with `moy_flush.task` left non-NULL — so the done-ISR could still `vTaskNotifyGiveFromISR` a handle that may be mid-delete, against slots that had just been freed. It was the only wait in the shared body with **no latch and no counter**; the drain and the feed both have one. Both boards' deinit comments asserted a guarantee the engine did not make. There is now a `stop_fails` counter riding `moy_flush_pump_stats_tuple` out to the PUMP line and the dev channel's `state`, so a board that cannot stop its feeder says so instead of looking healthy.

**NOT fixed, and still exactly as filed:** everything in this issue. `moy_axs` is the Guition's own transport — raw `spi_master` under one CS assertion — and it does **not** share `moy_flush`'s body for any of it. Specifically untouched:

1. `moy_axs_retrieve()` still reclaims only what the done-ISR counted, so a queued-but-never-completed band still loses its `spi_master` queue slot until reboot, and the 12-slot / 10-band arithmetic is unchanged.
2. The three CS-asserted error exits are unchanged.
3. `drain_locked()`'s discarded failure return is unchanged.
4. The two unmeasured A/Bs are unrun.

The mitigating context in the description also still holds: **0 timeouts / 0 tx errors** over the soak, and the on-glass suite passed **10/10** again on 2026-08-22 against a freshly built and flashed image. Still hardening, not a live bug.

One thing that is genuinely easier now: `pump_stats` carries `timeouts`, `errs` and `stop_fails`, and the Guition reads them through the dev channel's `state` (it stages no `device_diag`, so it has no PUMP line). If item 1 ever does fire in the field, there is now a counter that would show it rather than the board simply going quiet.

### nikola-j — 2026-09-18

Done on `dev` (`1fa542d`, 2026-09-05) — this supersedes the 2026-08-22 comment above, which correctly said none of it had been fixed yet. All four items:

1. **Queue-slot leak — gone, by removing the disagreement rather than reconciling it.** The QSPI device now runs `SPI_DEVICE_NO_RETURN_RESULT`: `spi_master` frees a transaction's slot as its ISR starts it and files no result, so the count-based retrieve loop is gone with the thing it could disagree with. The queue is sized for bands the ISR has NOT started, not bands per frame. Reproduced first with an injected late frame (the result queue fills to depth, drops completions, and `spi_bus_remove_device` then refuses the device). Teardown/re-add was DECLINED and the reason recorded: the driver cannot remove a device with an unfinished transaction, so it cannot drop an orphan, only be blocked by one.
2. **The three CS-asserted error exits** close: `frame_end` waits the queued bands out (bounded) and, when the frame's last band never went, sends one closing transfer itself.
3. **`drain_locked`'s discarded return** — the body it was in is gone; `moy_axs_require_idle()` now separates the two meanings of a false drain (frame finished unclean vs feeder never handed it back) and raises rather than proceeding onto the bus.
4. **Both A/Bs run on glass and DECLINED on data**: `-O3` on the rotated gathers made the feeder's per-frame CPU worse on every cart with the transport never starved either way; `vTaskDelay(1)` in the fold fence has nothing to buy — the fence never spins on the shipped cadence, and a 10ms tick is the wrong unit for the sub-millisecond wait when it does.

Guards: `tests/test_guition_on_glass.py`, `tests/test_board_routing.py`. The `moy_flush` sibling defect noted in the previous comment (`stop_fails`) stays fixed as described.
