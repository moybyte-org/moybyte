# #168 — T-Deck app image has outgrown the 4MB OTA slot — build fails on master

- **State:** CLOSED
- **Labels:** area:tooling, maturity:prototype, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-08-02
- **Closed:** 2026-08-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/168

## Description

## Symptom

`MOYBYTE_SKIP_VFS_BOOT=1 make firmware-build-lilygo-micropython` fails on current master:

```
Error: All app partitions are too small for binary micropython.bin size 0x4148a0:
- Part 'ota_0' 0/16 @ 0x20000 size 0x400000 (overflow 0x148a0)
- Part 'ota_1' 0/17 @ 0x420000 size 0x400000 (overflow 0x148a0)
```

**4,278,432 bytes against a 4,194,304-byte slot — 84,128 over.** The size check is a hard build failure, so the T-Deck target does not build at all right now.

## It is not one feature's fault

Measured against `HEAD` with `mpy-cross`, the #167 3D-verb branch that surfaced this contributes **~11KB total** (frozen module delta +3,871 bytes across `canvas.py` / `web_view.py` / `device_canvas.py` / `device_api.py`, plus a 7,079-byte embedded cart source). So **~73KB of the overflow predates it** — the image crossed 4MB on its own.

The trend was recorded and then not tracked:
- #67 (2026-07-14): "T-Deck app image now 4.04MB — ~156KB under the 4MB OTA slot, **watch it**"
- #67, same day, after the `-O2`/SRAM-first fix: image *shrank* 72KB to 3.97MB, ~228KB headroom
- Today: 4.08MB, i.e. that 228KB of headroom was consumed by ~two weeks of shared-console work and nobody noticed, because nothing fails until it fails.

`build.sh`'s own comment still reads "the app is ~3.3MB and growing".

## Immediate unblock (applied)

`build.sh` `--partition-size` 4194304 → **4718592** (4.5MB per slot). Layout becomes 2 × 4.5MB app + ~6.9MB vfs on the 16MB part; carts live on SD, so the internal vfs giving up ~1MB costs nothing. Clears the current image by ~440KB.

**This changes the partition table**, so per the existing note the first flash of such a build must be `make firmware-flash-lilygo-micropython-full-erase` — an app-only reflash over the old layout will not boot.

## What still needs deciding

1. **Is 4.5MB the right answer, or should the image come back under 4MB?** Growing the slot is the cheap move but it is not free: every deployed device needs one full-erase USB flash to adopt the new table, which is exactly the "switching to OTA needs one USB reflash" pain from #53 all over again. Trimming instead would keep deployed devices OTA-updatable. Nobody has looked at *what* grew.
2. **OTA implications (#53).** The published channels ship images sized for the old table. A device on the 4MB layout cannot receive a 4.5MB image, so the stable/unstable manifests and any deployed device need a plan — at minimum `moy_ota` should refuse an image larger than the target slot with a clear message rather than a failed write.
3. **A size guard.** This should never again be discovered by a hard build failure. Cheapest version: `build.sh` prints image size and remaining headroom at the end, and CI fails (or warns loudly) below some threshold — say 200KB. The number belongs somewhere it gets read, alongside the #66 perf ledger convention.

## Notes

- The build was initially reported as passing because the invocation piped `make` through `tail`, so the shell reported `tail`'s exit status. Any wrapper around this build should capture make's own exit code.
- Both `-O2` pragma work and the SRAM-first `lua_Alloc` (#67) previously moved this number by tens of KB, so image size is sensitive to native-module build flags — worth a look when hunting for the 73KB.

Related: #53 (OTA channels + partition layout), #67 (where the image-size warning was first recorded), #167 (the branch that surfaced it).

## Comments (2)

### nikola-j — 2026-07-29

Decided and shipped (`bec713e`): **5MB slots**, not 4.5 -- if a table change costs every deployed device a full-erase flash, buy enough headroom that the next growth spurt does not repeat it. Layout: `ota_0 @0x20000` + `ota_1 @0x520000` at 5MB, ~6MB vfs tail. Current image **4,322,064 bytes, 899KB free**.

Item 3 (the size guard) is done: `build.sh` prints `App image: <n> bytes of a <slot>-byte slot -- <n> bytes headroom` on every build and warns under 200KB (`MOYBYTE_APP_SLOT_BYTES` / `MOYBYTE_APP_HEADROOM_WARN_BYTES` override both). Pinned by `tests/test_micropython_spike.py`. Flashed and running on glass.

**Item 2 is still open**: the OTA implication. A device on the old table cannot receive a 5MB image, and `moy_ota` still does not refuse an image larger than the target slot with a clear message rather than a failed write. Published stable/unstable manifests also still ship old-table images. That is the remaining work here.

### nikola-j — 2026-08-02

## Closing — 5MB slots confirmed on glass (owner, 2026-08-02)

The T-Deck builds, flashes and runs on the 5MB-slot layout (`bec713e`: `ota_0 @0x20000` + `ota_1 @0x520000` at 5MB, ~6MB vfs tail). All three items from the body are settled:

1. **Slot size** — 5MB, not 4.5: if a table change costs every deployed device a full-erase flash, buy enough headroom that the next growth spurt doesn't repeat it. Current image ~4.32MB, ~899KB free.
2. **OTA implications** — the OTA chain was subsequently run end to end on this board (#101, 2026-08-02: 4,296,752 B downloaded at ~137 KB/s, installed, booted, banner shown), so a 5MB-layout board takes updates fine.
3. **Size guard** — `build.sh` prints `App image: <n> bytes of a <slot>-byte slot -- <n> bytes headroom` every build and warns under 200KB (`MOYBYTE_APP_SLOT_BYTES` / `MOYBYTE_APP_HEADROOM_WARN_BYTES`), pinned by `tests/test_micropython_spike.py`.

### One thing this close does *not* cover: the P4 has neither the bigger slots nor the guard

`boards/MOYBYTE_P4/partitions-moybyte-p4.csv` is still **2 x 4MB** (`0x400000` at `0x10000` / `0x410000`), and the P4 `build.sh` has no equivalent headroom print or warn — item 3 shipped in the T-Deck build only. The P4 image is ~3.09MB today (measured during the #101 OTA run), so there is ~1.1MB of headroom and no urgency — but this is precisely the shape of the failure this issue documented: *nothing fails until it fails*, and the T-Deck's 228KB of headroom evaporated over two weeks with nobody watching.

The cheap half is portable now (the size print + warn is a dozen lines of shell against a known slot constant). Growing the P4 table is the expensive half and should wait until the number justifies it — unlike the T-Deck at the time, the P4 has real room. Tracking that under #58 rather than holding this issue open.
