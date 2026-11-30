# #84 — P4: OTA updates + device web-view wiring (partitions are ready; the services aren't)

- **State:** CLOSED
- **Labels:** maturity:idea, area:p4, area:webview, area:ota, build:device
- **Author:** nikola-j
- **Created:** 2026-07-12
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/84

## Description

Split out of #58 (the port ledger) so the non-perf tail has its own trackable items. Two WiFi-dependent services the S3 already has that the P4 build doesn't wire yet — WiFi itself works on the P4 (C6 over SDIO, `device_wifi` staged).

## OTA

The P4 partition table is already OTA-shaped (2×4MB app slots + auto-vfs tail), but nothing uses it:

- Port `moy_ota.OtaUpdater` to the P4 build. The S3 flow stages downloads on `/sd/update`; the P4's store is the internal-flash VFS, so stream to `/moy/update` instead — same sha256-verified manifest flow.
- Stamp `_ota_build` (channel/version/label) in the P4 `build.sh` like the S3 build does, and teach the publish flow (`make ota-publish-*`) to emit **per-board** artifacts + manifests — one manifest can't serve two boards' `.bin`s.
- Rollback / `mark_valid()` wiring in the P4 boot path (the S3 pattern: mark once the desktop is up).

## Device web-view

`moy_webserver` (the #41 persistent-WS draw-command transport + the #76 per-surface delta) is S3-only today. The P4 is arguably the *better* host: real WiFi, a much faster CPU, and the windowed desktop already produces the per-surface streams the web transport wants (the host `--windowed` web console is the working reference). Wire the same `WebView` controller into the P4 loop and measure whether the ~72KB/s MicroPython TCP ceiling (#76) moves on this SoC/WiFi path — the S3's WiFi↔LCD-DMA coexistence caveat (#38/#40) shouldn't apply here (WiFi lives on the C6 over SDIO; the DSI scans PSRAM), but verify.

## Acceptance

Settings → UPDATE ONLINE installs a published beta on the P4 and rolls back a bad image; a browser on the LAN shows the running P4 desktop at usable fps.

Refs: #58 (port ledger), #53 (OTA, closed — the S3 flow being ported), #76 (web-view perf), #41 (transport), #38/#40 (S3-specific coexistence caveats).

## Comments (1)

### nikola-j — 2026-08-17

Closing: both halves are resolved, one shipped and one re-based.

**OTA: shipped and verified on glass 2026-08-02.** Every bullet in the description landed — `moy_ota` staged to the P4 (board-agnostic, `update_dir` a ctor arg), staging on the internal VFS at `/moy/update`, the `_ota_build` stamp (now including `BOARD`), per-board signed manifests (`latest-<board>.json`; the board is inside the `moybyte-ota-v2` signature), rollback + `mark_valid()` in the boot path. The acceptance ran on hardware: Settings → UPDATE ONLINE installed a GitHub-served beta over real WiFi (TLS → 302 → signature verified in 46 ms → 3 MB streamed → booted the other slot), and rollback self-heal was verified by resetting inside the confirm window. The trail lives in #53's records and CLAUDE.md's OTA sections.

**Web view: re-based by the 2026-08 streaming sunset** (`docs/moycore_plan_2026-08.md` §3.2). The draw-command stream this issue wanted wired was deleted repo-wide; the browser's job belongs to the wasm head, and since 2026-08-15 the P4 image *bakes* that console and serves it over its own WiFi (`moy_webhost` + the `moy_web` usermod — the acceptance's "browser on the LAN" now shows the wasm console at 60 fps, served by the board). Mirror-of-glass is the recorded accepted loss; a screenshot verb on the §3.4 sync RPC is the open question, tracked there — not here.
