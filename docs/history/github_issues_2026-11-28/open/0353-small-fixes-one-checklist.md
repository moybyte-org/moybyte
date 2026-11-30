# #353 — Small fixes (one checklist)

- **State:** OPEN
- **Labels:** maturity:spec, area:apps
- **Author:** nikola-j
- **Created:** 2026-11-27
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/353

## Description

Small fixes, one checklist (owner, 2026-11-27: "one big issue with a checklist rather than a ton of smaller ones"). Each item was its own issue; that issue is closed and points here. Its body and comments stay readable there.

## UI and apps
- [ ] **Password fields** (was #240): `ui.field`'s `secret` exists and draws `*`. Still to do:
  - Settings' Wi-Fi password field uses it (`runtime/system/wifi_ui.py` doesn't today);
  - the eye toggle;
  - showing the last typed character briefly;
  - the Lua and wasm faces.
- [ ] **Notes on a multi-megabyte file** (was #266): Notes has no large-file guard and fails with MemoryError. Refuse, or stream, with a message.
- [ ] **Files: Move** (was #265): move a file out of Downloads and between places.
- [ ] **Crash report as a QR code** (was #264): `moy_qr` stops at version 4, so a full report doesn't fit. Support larger versions, or split the report.

## Bugs
- [ ] **C3: retry the device crash** (was #269 item 1b). Every other item of #269 is fixed on dev. 1b hasn't been retried on a C3 since the memory rework (#337). #269 also lists `zero_host.pump` as unguarded; check it in the same pass.
