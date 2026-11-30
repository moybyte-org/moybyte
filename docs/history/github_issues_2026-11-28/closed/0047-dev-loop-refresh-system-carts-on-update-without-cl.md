# #47 — Dev-loop: refresh system carts on update without clobbering kid edits

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-27
- **Updated:** 2026-06-28
- **Closed:** 2026-06-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/47

## Description

## Dev-loop: system-cart updates don't reach a device that already seeded them

`kid_carts.seed_builtins` SKIPS any cart already present on the SD (by design, to preserve kid edits — comment: "user clears /sd/kidcode/carts once to pick up new seeds"). So after a firmware update, **changes to a `.kcart`'s own files (main.py / blocks.json / sprites) never reach the device** — only console/runtime code refreshes on reflash. This bit us twice already (the WiFi cart's `textmode()` fix, and now the ocean-fish flip): the fix is in the firmware bundle but the device runs the stale SD copy until the user manually DELetes it and reboots.

### Want
A way to refresh system carts on update WITHOUT nuking user-edited copies. Options:
- **Version the bundled carts** (a version/hash in manifest.json); on boot, re-seed a system cart when the bundled version is newer **and** the SD copy is unmodified (untouched since seed). If the kid edited it, leave it (or offer "update available").
- A Settings action: "Restore/Update system carts" (re-seed all built-ins, with a confirm).
- At minimum: document the DEL-+-reboot workaround in the UI.

### Why
Every cart-content change currently needs a manual per-cart re-seed, which is confusing ("did you build it?") and makes content iteration painful. This is the seed/skip logic in `runtime/kid_carts.py` (`seed_builtins`, ~line 153-165).

## Comments (1)

### nikola-j — 2026-06-28

Done (shipped + device-confirmed this session). `seed_builtins` now version-gates the re-seed: every `system_carts/*/manifest.json` carries an integer `"version"`, and an on-SD built-in is replaced only when the baked version is **newer** — while the kid's data (`pmem.json` saves + `config.json` tuning) is **preserved** across the re-seed (`_RESEED_PRESERVE`). Pre-versioning carts read as v0, so the first updated boot refreshes every stale built-in once without a manual carts-dir wipe. Convention recorded in CLAUDE.md: bump a built-in's manifest `version` when you change its content. Tests in `tests/test_device_seed_parity.py`.
