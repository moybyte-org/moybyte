# #53 — OTA firmware updates: flash a new .bin from SD (dual-OTA + rollback)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-28
- **Updated:** 2026-08-15
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/53

## Description

## Goal

OTA firmware updates: flash a new app image from SD on the device itself, no USB cable — "download a .bin to SD and flash it."

## Mechanism (fits the T-Deck's constraints)

- **Dual-OTA partition table.** The build switches from a single `factory` app to `otadata + ota_0 + ota_1 + vfs` (lvgl_micropython builder `--ota`, both slots pinned at 4MB on the 16MB part; app is ~3.3MB and growing). The running slot is never touched — a new image is written to the *inactive* slot, then `set_boot()` + reset ping-pongs between ota_0/ota_1.
- **Rollback is the safety net.** `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y` (already in sdkconfig.base): a freshly-flashed app that doesn't call `esp32.Partition.mark_app_valid_cancel_rollback()` at a healthy boot is auto-reverted on the next reset. So a bad/aborted/corrupt update self-heals.
- **SD is the image source.** Copy to `/sd/update/*.bin` (the app-only `kidcode_micropython_tdeck.bin`, not the merged `..._full_*_0x0.bin`). SD shares the panel SPI host, so the updater reads through the same `with_sd_live` / `comp.sync()` wrapper as cart saves. Flash writes are internal (don't touch the shared bus).
- **One-time catch:** enabling OTA changes the partition layout, so the *first* flash of an OTA build must be a full-image USB flash (`make firmware-flash-lilygo-micropython-full-erase` — rewrites the partition table + clears otadata so the bootloader boots ota_0). After that, updates are wireless/SD forever.

## Scope

- [x] **Phase 1 — partition table + build** (`build.sh --ota`, merge at derived ota_0 offset; Makefile `MPY_APP_OFFSET`).
- [x] **Phase 2 — flash-from-SD updater** (`modules/kc_ota.py` `OtaUpdater`: stepwise `begin`/`step`/`finish`/`reset`; Settings → **UPDATE FW** screen in the shared console, driven one 32K chunk per frame with a progress bar; `mark_valid()` rollback-confirm at healthy boot in `run_desktop`).
- [ ] **Phase 3 — WiFi download** (fetch a version manifest + `.bin` to SD over the existing #38 wifi service, with checksum). Deferred.

## Verification

- Host: 529 tests pass; new spike tests assert the build/Makefile/updater/console wiring; host smoke drives confirm→install→done→reset and the no-bin error path. `bash -n` + `py_compile` clean.
- **Device: VERIFIED ON HARDWARE, BOTH BOARDS.** The full chain ran on glass on 2026-08-02 — `--ota` image, boots from ota_0, install from `/sd/update` (T-Deck) / `/moy/update` (P4), reboot into the other slot, and rollback self-heal (provoked on the P4 by resetting inside the confirm window, which is the state a firmware that dies in its first seconds leaves behind — no deliberately broken binary needed). The WiFi download ran too, which also settled the WLAN-vs-LCD-DMA coexistence #38 had flagged as the open risk.
- **The one-time full-erase migration is HISTORY on both boards** (owner-confirmed 2026-08-15): both carry the dual-OTA partition table, so `full-erase` is only for a board that has never had it — a fresh unit, or one recovered to a legacy single-app image. This line said "NEEDS ON-HARDWARE VERIFICATION" for two weeks after the verification, and it propagated into CLAUDE.md and the T-Deck README, where it read as work still to plan.

Implemented on branch `ota-from-sd`.

## Comments (5)

### nikola-j — 2026-06-29

**Status update — Phase 3 + two channels have shipped; the body's `[ ] Phase 3` checkbox is now stale.**

- ✅ **Phase 3 (WiFi download)** landed: `kc_ota.check_online()` fetches the version manifest, `begin_download()` / `download_step()` stream the `.bin` straight to SD (sha256-verified, never buffering the whole ~3MB image), reusing the injected wifi service.
- ✅ **Two OTA channels** (follow-on): STABLE / UNSTABLE, `Settings → CHANNEL` toggle, `ota.json` carries `{"channels": {"stable": url, "unstable": url}}`; the build stamps its identity into a gitignored `_ota_build.py` from `KIDCODE_OTA_CHANNEL` (channel is a build choice, clean across merges). An install is offered when the manifest's channel differs from the running one (a switch, incl. beta→stable rollback) or is a higher version within the channel.
- ✅ **Publish/serve tooling:** `make ota-publish-unstable` / `ota-publish-stable` (build with the channel stamp → `OTA_ROOT/<channel>/{firmware.bin,latest.json}`) served by `make ota-serve-install` (systemd `--user` unit).

**The one open item is on-hardware verification:** one full-erase USB flash of an `--ota` build → boot from ota_0 → exercise SD update + WiFi download → confirm reboot into the new slot → confirm a deliberately-broken image rolls back. The WLAN-stack vs LCD-DMA RAM coexistence (#38) is the open risk. Keeping this open until that's done on the device. Reminder: **bump `kc_ota.FIRMWARE_VERSION` on each stable release** or the online check won't offer the update.

### nikola-j — 2026-06-29

**On-device OTA milestone (this session):** the device is now **migrated to the dual-OTA layout** (full-erase USB flash of the `--ota` build → `otadata` + `ota_0`@0x20000 + `ota_1` + vfs) and **boots cleanly on it**: populated SD, reaches the desktop, and **survives reboot** → `init_display` succeeds → `run_desktop` calls `mark_valid()` → image confirmed → no rollback loop. So the OTA **partition + rollback mechanism is verified on hardware** (this was previously masked by the SD-with-files display-init bug, now fixed via #56).

**Open blocker:** `UPDATE ONLINE` / WiFi **won't connect** on-device, so the Phase 3 WiFi-download path can't be exercised yet — this is the #38 (WiFi manager) / #40 (WLAN-vs-LCD-DMA internal-RAM coexistence) risk materializing. Next: debug the WiFi connect, then test `UPDATE FW` (flash-from-SD, now reachable) and the online download. Keeping open for the WiFi piece.

### nikola-j — 2026-06-29

**WiFi OTA online (Phase 3) is now CONFIRMED working on hardware.** 🎉

The full flow ran end-to-end on the T-Deck Plus:
- WiFi **autoconnect** from saved creds (the `go_online` hook) → manifest fetch → 3 MB `.bin` **streamed to SD** (sha256-verified) → flashed to the **inactive** OTA slot → **rebooted clean** into the new slot → `mark_valid()` (no rollback).
- The **bad-image → rollback** path was also exercised: an old beta that predated the #56 boot fix black-screened on boot; a RESET rolled it back to the good slot. So both halves of the safety matrix are verified.

**Root cause of the earlier "won't connect":** a missing `/sd/update/ota.json` (the manifest-URL config) — **not** a code bug. The diagnostics added this round made that obvious immediately.

Landed in `32cd00d`:
- Verbose `KidCode OTA:` **serial diagnostics** across the whole online path (the native desktop loop hides serial, but the check/download are blocking socket I/O, so the trace reaches a passive reader).
- **4× faster streamed download** — 16 KB/frame in one SD write (was 4 KB); the per-frame flush/sync/repaint cost is fixed, so a bigger block divides it down.
- `FIRMWARE_VERSION → 2` for tonight's stable release (boot fix #56 + Sky Run #54 + this).

Net: the **WLAN-vs-LCD-DMA coexistence (#38/#40 risk) holds up in practice** for the OTA download. The dual-OTA + rollback mechanism (the core of this issue) is fully hardware-verified; remaining polish (e.g. HTTPS hosts, retry/resume) can be tracked separately.

### nikola-j — 2026-06-29

Closing: the full scope of this issue is now **hardware-confirmed** on the T-Deck Plus.

- **Dual-OTA + rollback**: device migrated to the ota_0/ota_1 layout; installs to the inactive slot, reboots into it, `mark_valid()` cancels rollback on a healthy boot. The bad-image→rollback path was exercised live (an old beta predating the #56 boot fix black-screened → RESET → rolled back to the good slot).
- **WiFi online update (Phase 3)**: WiFi autoconnect (saved creds) → manifest fetch → 3 MB `.bin` streamed to SD (sha256-verified) → install → clean reboot, all working. The WLAN-vs-LCD-DMA coexistence (#38/#40) holds up in practice for the download.
- **Two channels (stable/unstable)**: CHANNEL toggle + cross-channel offer verified; stable `v2` and a beta both published and pulled.

Original on-device failure was just a missing `/sd/update/ota.json` (config), not a code bug. Shipped this round: serial diagnostics across the online path, a faster streamed download, and `FIRMWARE_VERSION=2`.

Note on download speed: ~72 KB/s, which is near the **practical MicroPython-on-ESP32 TCP ceiling** (~100–300 KB/s, lwIP/esp-idf limited; ours is low-end due to the RAM-starved WiFi buffers from the LCD-DMA coexistence). Not worth chasing for a one-time, progress-barred update. Any further OTA polish (HTTPS hosts, retry/resume, async socket↔SD overlap) can be tracked as new issues.

### nikola-j — 2026-08-15

Body corrected 2026-08-15: the "Device: NEEDS ON-HARDWARE VERIFICATION" line had survived two weeks past the verification it was asking for, and the one-time `full-erase` migration is history on both boards (owner-confirmed) rather than a step anyone still has to plan.

It mattered because it propagated. The same stale framing had reached `CLAUDE.md`'s OTA entry — which ended "Still NEEDS ON-HARDWARE VERIFICATION" in the paragraph *directly above* the one recording the whole chain passing on glass on both boards — and the T-Deck README's "One-time switch to OTA" section, which read as pending work. Both fixed in the same change. Today that cost a real detour: I told the owner their T-Deck might need a full-erase flash before it could take this image, and it has been on the dual-OTA layout for two weeks.

Also worth flagging for whoever next touches the download path: this issue's note that ~72 KB/s is "near the practical MicroPython-on-ESP32 TCP ceiling" is superseded. The T-Deck measured **~137 KB/s** on 2026-08-02 (4,296,752 B in ~31 s); the install is the slow half now, at ~380 ms per 32 KB block. I left the line in place rather than rewriting the historical reasoning, but do not quote the ceiling.
