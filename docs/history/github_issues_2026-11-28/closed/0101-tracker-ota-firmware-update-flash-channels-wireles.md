# #101 — [tracker] OTA / firmware update — flash channels + wireless update

- **State:** CLOSED
- **Labels:** tracker, maturity:device, area:ota
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/101

## Description

**Living tracker** — the on-device firmware update pipeline (`moy_ota.OtaUpdater`), dual-OTA partitions, and the STABLE/UNSTABLE channels.

**Maturity:** ⑥ hardened — the whole chain is verified on glass on **both boards** (2026-08-02): GitHub-served channels, signed manifests, download, install, reboot-into-new-slot and rollback self-heal. **`v0.6` shipped 2026-08-02**, so `firmware-latest` now carries signed per-board manifests (`latest-tdeck.json` / `latest-p4.json`, version 3, label `0.6`) and the STABLE channel answers for the first time. Caveat worth keeping in mind: stable has not yet been *fetched by a device* — both boards did their end-to-end runs on the beta channel, and the mechanism is identical, but the first real stable fetch is still ahead.

**Known gaps / wishlist** (add freely):
- [x] On-hardware verification: flash into inactive slot, reboot-into-new-slot, rollback self-heal, WiFi `.bin` download — **done on both boards 2026-08-02.** WLAN↔LCD-DMA coexistence (#38) held on the T-Deck; signature verify 46ms (P4) / 53ms (S3); download ~55 KB/s (P4, internal VFS) / ~137 KB/s (T-Deck, SD)
- [x] P4 OTA wiring — **done 2026-08-02**: `moy_ota` staged, `/moy/update` staging dir, `_ota_build` stamp with `BOARD`, rollback enabled, app-only image emitted, `mark_valid()` at a healthy boot (under #58 / #84)
- [ ] Update UX polish (progress, error recovery) — partly done 2026-08-02 (a 404 now reads "NOTHING NEW YET" rather than a failed update; the switch screen shows what you are leaving; the boot after an install says whether it worked). Remaining: what a mid-download network drop looks like, and retry/resume
- [x] Cut the first STABLE release so `firmware-latest` carries per-board manifests — **done: `v0.6`, 2026-08-02.** Both manifests verify against the baked key; a one-byte tamper is refused
- [ ] `FIRMWARE_VERSION` is bumped by `make release`, not by hand — don't hand-edit it

## Comments (4)

### nikola-j — 2026-08-02

## "Did the update work?" — the confirm now means something, and the verdict is visible (2026-08-02)

Two holes, both found by running it on the P4 rather than reasoning about it.

**1. The rollback confirm was made too early.** `mark_valid()` fired where the desktop finished *constructing* — which certifies an image that has never drawn a pixel. That is exactly #56, where every boot print appeared and the panel stayed dark: the safety net cannot save a board from a fault the firmware promised in advance would not happen.

It now fires from the **frame loop** (`moy_ota.confirm_when_healthy(ws._frames_drawn)`, called every iteration) and waits for two things, because either alone is satisfied by a board nobody would call healthy:

- `HEALTHY_PAINTS` (=1) — frames that reached the glass. **This cannot be raised.** The first version gated on 120 *painted* frames; on glass the board sat at **one painted frame six seconds after boot**, because the console repaints only when something changes. A 120-paint gate would have rolled back every update nobody happened to be poking at.
- `HEALTHY_LOOPS` (=120) — loop iterations survived afterwards, counted by the updater itself (one call per iteration is what the loop makes it). ~3s idle; ~10s while the update banner is up, since a repainting desktop runs the loop at ~12/s instead of ~40/s.

**2. A rollback was silent.** The kid sat through a download, an install and a reboot, landed on the firmware they started with, and nothing anywhere said so. `finish()` now writes `<update_dir>/pending.json` naming the slot it pointed the bootloader at; `boot_check()` compares it with the slot actually running on the next boot → `("ok"|"rolled_back", text)`.

The interlock worth knowing: **the marker is cleared at the confirm, not at the read.** An image that boots, reports "it worked", and then dies still carries its evidence into the boot after the rollback — otherwise that second, worse failure would be the silent one.

The verdict surfaces as a **system notice banner** on the desktop (an update lands during a reboot, so there is no screen left to report to) and again on Settings → UPDATE for whoever missed it.

### On glass (P4, 15/15)

```
[1] install -> reboot
    pending marker written        {"label": "v2", "slot": "ota_0", "channel": "stable", "version": 2}
    booted into the new slot      ota_1 -> ota_0
    boot reported it              OTA: last update ok (v2 -> v2)
    banner                        ('MOYBYTE UPDATED', 'now v2', 'ok')
    confirm fired from the loop   after 5s, 120 loops
    marker cleared by the confirm

[2] install -> reboot -> RESET inside the confirm window
    bootloader put the old image back   ota_0
    boot reported it                    OTA: last update rolled_back (put v2 back)
    banner                              ('UPDATE UNDONE', 'still on v2', 'warn')
```

[2] is the real self-heal path and needed **no deliberately broken binary**: resetting inside the confirm window leaves precisely the state a firmware that dies in its first seconds leaves behind, with a known-good image in both slots either way. So `rollback self-heal` is now verified on the P4 as well as the T-Deck.

### A CI bug this turned up

The Collect step copied only the T-Deck's `ota_build.json`. The P4's lives at `dist/p4/`, outside `firmware/`, so it never travelled — and the publisher fell back to the committed `FIRMWARE_VERSION`. Every **P4 beta so far shipped a manifest saying `unstable` over an image stamped `stable v2`**, which means a P4 on the beta channel was offered that same install on every check, forever. That is the precise failure the comment above that line was written to prevent. Fixed, pinned by a test, and the step now emits a `::warning::` if any board's stamp goes missing.

### Still open

- The **online** path on the P4 (TLS → GitHub, the redirect, signature check against the real CI-signed manifest, the 3MB download). The board has no saved network; being set up now.
- T-Deck: none of this session's work has been on that board's glass yet.

### nikola-j — 2026-08-02

## The GitHub-served channels, on glass at last (P4, real WiFi, 2026-08-02)

Every link in the online chain now has a hardware data point. Driven over the serial harness against the **actual published beta**, not a local mirror:

```
autoconnect (saved creds)  -> 192.168.1.150
TLS github.com             -> 302, header block 5167 B
follow to the release CDN  -> 200, manifest 846 B
verify_manifest            -> True in 46 ms   (baked key)
  tampered sha256          -> refused
  unsigned                 -> refused
offers()                   -> True (stable v2 -> unstable)
download 3,085,168 B       -> 55 s @ ~55 KB/s, sha256 OK against the SIGNED manifest
install                    -> 11 steps, 55 s
reboot                     -> ota_0 -> ota_1, running "beta 2026-08-02 12:10 / unstable"
```

**The 5167 B header block is the headline.** This code originally capped the header read at 4096 and would have failed exactly there — on the redirect, against GitHub, every time. It only ever worked in testing because `Location:` sat at byte 95.

### One fix the path forced

`ensure_online()` reported "wifi offline" on a network seconds from ready. `DeviceWifi.connect()` polls `isconnected()` for 4s and returns what it sees; measured from a cold reset, the link came up **1.5s after it gave up** — the radio here is a separate C6 over SDIO, so association from cold outlasts the interactive budget. The wait now lives in `ensure_online()` (`ONLINE_WAIT_MS`), not in `connect()`: that caller has already committed to a blocking round trip behind a CHECKING screen, whereas a longer `connect()` would freeze the desktop for every wrong password too.

### Correction to my earlier comment

I said CI published a P4 beta whose **image** was stamped `stable v2`. That was wrong — the image is stamped correctly; the board came up reading `beta 2026-08-02 12:10 / unstable`. It is the **manifest** that carried version 2, because the publisher found no `ota_build.json` for that board and fell back to the committed `FIRMWARE_VERSION`.

So the consequence is the opposite of what I described, and worse in a quieter way: a P4 **already on beta** compares its epoch version against a manifest claiming `2`, finds it lower, and is **never offered a newer beta at all**. Beta updates on the P4 have been silently dead, rather than looping. Same one-line cause, same fix (collect both boards' stamps; a `::warning::` if one goes missing).

### Two things worth knowing

- The verdict machinery cannot be tested by installing an image that predates it — the *installing* image writes the marker, the *booted* image reads it, and CI's beta has no reader. It was verified separately by self-install.
- A **cable flash over a pending marker** makes the next boot say `rolled_back`. Technically accurate (the OTA'd image is not what is running), but a developer-only artifact; not worth a heuristic to suppress.

Remaining on this tracker: none of this session's work has been on **T-Deck** glass.

### nikola-j — 2026-08-02

## T-Deck: the same chain, on the other silicon (2026-08-02)

Owner-driven on glass, baked URLs (a leftover `/sd/update/ota.json` from earlier LAN testing was overriding them and had to be deleted first — worth remembering, since the card WINS by design and a stale one silently reroutes every check, and skips the signature requirement while it does).

```
manifest_url -> .../firmware-latest/latest-tdeck.json (baked)
ensure_online -> False                    -> "wifi offline"
ensure_online -> True ... 192.168.1.155
stable: http 404 -> no manifest published on this channel for tdeck
beta:   302, hdr=5177B -> CDN -> 200, manifest 893B
verify_manifest -> True in 53ms
download 4,296,752 B -> /sd/update/firmware.bin
install -> reboot -> "MOYBYTE UPDATED" banner
```

- The **404 -> "NOTHING NEW YET"** fix works on this board (it is what the stable channel does today for both boards).
- The rollback confirm fires from the frame loop: `ota marked app valid (slot ota_0)` at **6.4s after the first frame**, with the launcher at ~50-72ms/frame — 120 loop iterations, as designed. On an idle desktop with one painted frame, which is the case a paint-count gate would have failed.
- **Signature verify: 53ms** on the S3 vs 46ms on the P4. The ~100ms budget guessed for the slower Xtensa was pessimistic.
- `hdr=5177B` — the **third** board/asset combination past 4096. The original header cap did not fail by bad luck; it could not have worked against GitHub at all.

### A number in our docs is stale by ~2x

The download ran at **~137 KB/s** — each 16 KB chunk one `with_sd` op at ~110-125ms, 4.3 MB in ~31s. CLAUDE.md and #53 both carry "~72 KB/s, roughly the MicroPython TCP ceiling, don't chase". That is no longer what the hardware does; whether the earlier figure predated `DL_CHUNK` going to 16 KB or was measured on a different path, it should not keep being quoted as a ceiling.

The **install** is now the slow half: ~380ms per 32 KB block, ~50s for the image.

### State

Both boards run the current `dev` tree end to end. What remains before a stable release is the release itself: `firmware-latest` has never carried a per-board manifest, which is why every board on the stable channel gets a 404 today.

### nikola-j — 2026-10-03

Closing this tracker. The chain it tracked is hardened:
- **The updater:** `device/moy_ota.py` has signed per-board manifests, a streamed download into the inactive slot (7ac70c2b), `confirm_when_healthy`, rollback self-heal, and the verdict banner after the reboot.
- **Every board:** it now covers the Guition boards and the headless Zero too (`zero_host.ZeroUpdate`, driven through `device/moy_webhost.py`), plus the C6 updater (`device/moy_c6_update.py`).
- Pinned by `tests/test_moy_ota.py`, `tests/test_ota_health.py`, `tests/test_ota_manifest.py` and `tests/test_ota_signing.py`.

Not built: retry or resume after a download drops mid-way. A failed download is safe, because the partial slot is dropped and the error is shown, but the update starts over. "`FIRMWARE_VERSION` is bumped by `make release`" is a standing rule that the `release` skill carries, not a task.

---
_Generated by [Claude Code](https://claude.ai/code)_
