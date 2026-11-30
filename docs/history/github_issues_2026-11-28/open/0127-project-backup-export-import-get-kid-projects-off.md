# #127 — Project backup / export / import — get kid projects off the device

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-16
- **URL:** https://github.com/moybyte-org/moybyte/issues/127

## Description

Kid projects live on one SD card (or the P4's internal flash). This is the "the SD card died and my kid cried" issue.

**Landed:** USB mass storage of the card on the T-Deck and the Waveshare P4 (2ac0cbc09, 31bdea54e), SFTP/scp of the files tree (36708fbae), and the store's format door with its pre-step archive (`runtime/carts/moy_backup.py`, refactor phase 13).

**Decided (owner, 2026-11-15): a backup is a copy of the whole moybyte folder, settings included.** No on-device archive step and no Settings backup row: a backup is only worth something once it is off the device, and every route off it (a card reader, USB drive mode, SFTP, a host pull) already copies a folder without the console working through it. Writing an archive on the device cost the T-Deck a 73-second frozen frame for a 13 MB store and protected nothing against losing the card. Restore is putting the folder back and booting: the store's door (`sweep_store`) steps an older format, as it does for any store. Sensitive rows (WiFi passwords, `system/password`, `authorized_keys`) stay in the copy; the owner expects them there.

**What's left:**
- [x] **The folder restores on its own** (b909d0d96, checked on glass 2026-11-16). `system/` rides along with the carts (consent, appearance, favourites, open-with, milestones). A board stamps its id beside its settings; a boot that finds another board's stamp drops or rebuilds the rows bound to a device: Bluetooth pairings, the crash ledgers, the SSH host key, any per-panel calibration. `installed.json` is rebuilt from the cart folders at boot, so it cannot disagree with them.
- [x] **`tools/console_backup.py pull` mirrors the folder** (b909d0d96), copying only what changed since the last pull, and `push` puts a tree back; the zip transport goes. A copy taken while the console writes can catch a half-written file: the pull reads the store's own markers, and USB drive mode or a powered-off card avoids it.
- [ ] **A cart's own device identity.** moymesh keeps a node identity in the folder (its `moymesh_node` settings row and the app key `system/keys/moymesh/node`), which `app_keys.py` treats as the owner's. A folder moved to a second board while the first still runs would put two nodes on the air with one identity. Decide whether an app key can be marked bound to the board, so the stamp check drops it as it drops the SSH host key.
- [ ] **LAN auto-backup (later)** is the same mirror on an interval to a host on the same WiFi. The sync wire that already moves carts per cart (§3.4 sync RPC, `moy_store_skip`) is the likely transport.

**Stays:** the archive the format door writes before a step (CLAUDE.md, "A store format change goes through ONE door"). It runs only at a format change and guards against a bad step, not a lost card.

Non-goal for v1: no cloud accounts or off-LAN sync; the parent's computer is the cloud.

Relates to #108 (user files ride along), #100, #111, #122.

## Comments (1)

### nikola-j — 2026-11-15

Status after the 2026-11 refactor sprint (phase 13, #258): the archive and restore exist, with the format stamp in the manifest, saves and journal in, thumbnails out, and the seed and provenance rules kept. `tools/console_backup.py pull/push` and the dev channel's `backup` and `restore` words reach them from a host (`runtime/carts/moy_backup.py`). Still open here: the on-device action (a Backup / Restore row with its confirm and restore picker), and the LAN auto-backup, which is an incremental mirror rather than an archive (the body's second item).
