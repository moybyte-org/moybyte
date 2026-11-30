# #198 — Storage: littlefs costs 98 block reads per path lookup and 33 writes per 4KB - FAT does 2 and 5

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:hardware, status:pending-decision
- **Author:** nikola-j
- **Created:** 2026-08-14
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/198

## Description

## One line

The console's storage is **littlefs**, and on this workload it costs **98 block reads to resolve one path** and **33 write operations to store 4KB**. FAT does the same jobs in **2** and **5**. That is a filesystem gap, not a flash gap, and it is worth deciding deliberately rather than by default.

## How this came up

Serving the cart store to a browser (plan §3.4 pull half) was slow, and the hunt kept ending at the filesystem. Measured on P4 glass, 2026-08-14:

| operation | cost on the real store |
|---|---|
| `stat /moy` (depth 1) | 5.3 ms |
| `stat /moy/carts` (depth 2, 46 entries) | 28.9 ms |
| `stat /moy/carts/<cart>/main.py` (depth 4) | **59.4 ms** |
| `open + read(11 KB) + close` | 44.0 ms |

**A `stat` cost more than opening and reading an 11 KB file.** littlefs resolves every path from the root, so cost scales with depth and with how many entries the directories along the way hold — and `/moy/carts` holds 46.

## The A/B, on the board

Both filesystems mounted on the SAME in-RAM block device (4096-byte blocks), same tree — 46 cart directories × 4 files. A RAM device makes each block operation nearly free, so **read the operation COUNTS as the transferable result** and the milliseconds as CPU-only; on flash every one of those counts is a real access.

| filesystem | `stat` | reads | `open+read` | reads |
|---|---|---|---|---|
| lfs2 `readsize=32` (our default) | 13.06 ms | **98** | 1.98 ms | 59 |
| lfs2 `readsize=512` | 78.30 ms | 20 | 62.28 ms | 11 |
| **FAT** | 15.36 ms | **2** | 32.78 ms | 3 |

| filesystem | rewrite a 4 KB file | reads | writes | bytes written |
|---|---|---|---|---|
| **lfs2** | **1525 ms** | 84 | **33** | 4,064 |
| **FAT** | **215 ms** | 6 | **5** | 20,480 |

**Writes are the worse half**, and writes are the console's hot path: there is no SAVE, so commits fire on the typing-idle debounce and on every exit (#111).

## Two hypotheses this KILLED

- **Bigger `readsize` helps.** It is the most-cited littlefs tuning advice. Measured **6× WORSE** — fewer reads (98 → 20) but 2.4× the bytes. Do not ship it on that reasoning.
- **The radio is the problem.** P4+C6 over SDIO reaches ~36 Mbps; the endpoint was running at 23 KB/s, ~200× below. With the network removed entirely the board still spent 92% of the time in its own filesystem.

## So would an SD card be faster?

Mostly the wrong question. An SD card would be **FAT**, and the table above says FAT is the win — but you can have FAT **on the flash already fitted**. The medium is not what is costing; the filesystem is.

And SD is not free on either board:
- **P4:** not currently available — SDMMC slot 1 belongs to the C6 and claiming it panics the board; the LDO4 power fix is a follow-up (see the P4 README).
- **T-Deck:** SD shares the SPI bus with the display, with the hard-won constraints in CLAUDE.md (never tear the device down between ops, never flush the panel inside a session).

## The catch, and why this is a decision and not a task

**FAT is not power-fail safe. littlefs is.** This is a console a child switches off mid-sentence, and the autosave that would get faster is exactly the write that would get corrupted. That trade is the reason to have littlefs and it is not obviously wrong.

Options, roughly in increasing risk:
1. **Do fewer operations.** Already worth 61s → 16.6s on the pull endpoint (streaming, `json.dumps`, and one `ilistdir` per directory instead of a `stat` per entry) without touching storage. Flatter cart directories would help every path op.
2. **A FAT partition on internal flash for REGENERABLE data only** — thumbs, caches, the web bundle — leaving carts on littlefs. Gets the speed where corruption costs nothing.
3. **`lookahead`** (untested): only affects the free-block bitmap, i.e. writes, which is where the pain is. The one remaining tuning lever with a plausible story.
4. **Flash QIO/80 MHz** — the boot banner reports `SPI mode:DIO, clock div:2`, so raw flash bandwidth may be leaving 2–4× on the table. Helps bytes, not operation counts.
5. **Carts on FAT.** The big win and the real risk. Would need an answer for power-fail — journal replay, or write-to-temp-and-rename, which FAT does not make atomic either.

## What would settle it

The A/B above on a **flash-backed** partition rather than RAM, which is the one thing the numbers here cannot tell you: how much of littlefs's 98 reads is latency the flash cache absorbs. That needs a spare partition on a board and about an hour.

## Comments (3)

### nikola-j — 2026-08-14

## SETTLED ON FLASH (2026-08-14) — and it reverses the write half

The tables above were measured on an in-RAM block device, with the caveat that only the operation COUNTS transfer. That caveat mattered more than expected: **on real flash the write result flips**.

Re-run on a real 4 MB flash partition (`ota_1`, unused — we cable-flash `ota_0`), same tree, 46 cart dirs × 4 files:

| | build 184 files | `stat` | `open+read` | rewrite 4 KB |
|---|---|---|---|---|
| **lfs2** (ours) | **11,525 ms** | 11.6 ms | 7.0 ms | **72.7 ms** |
| **FAT** | 56,768 ms | **1.2 ms** | **1.9 ms** | 320.3 ms |

- **FAT reads ~10× faster** (`stat` 1.2 vs 11.6 ms) — the 98-vs-2 block-lookup gap is real and it shows up on flash.
- **littlefs WRITES 4.4× faster**, and builds a whole store **4.9× faster**.

**Why the RAM test lied.** On flash a write is erase-then-program. FAT rewrites in place, so a 4 KB change erases and reprograms a sector; littlefs is copy-on-write and appends to a fresh block. A RAM block device makes erase free, which deletes precisely the cost that decides this. littlefs is doing the thing it was designed for.

## What that means for the decision

**Switching the cart store to FAT would make the console's hot path worse.** There is no SAVE: commits fire on the typing-idle debounce and on every exit (#111), so writes are what a kid actually waits on — and they would get 4.4× slower, on top of losing power-fail safety. The option list above is re-ordered accordingly:

- ~~carts on FAT~~ **rejected on measurement**, not on the power-fail argument alone.
- **FAT for regenerable, read-mostly data** is still live and now better motivated: thumbs, caches, the web bundle are written once and read often, which is exactly FAT's shape.
- **Doing fewer operations** remains the best lever and the only one that has delivered (61s → 16.6s on the pull endpoint).

## A new finding worth chasing

The live store's `stat` measured **59.4 ms**, but a FRESHLY formatted littlefs with the same 46-directory shape measures **11.6 ms** — 5× faster for the same structure. That points at **metadata degradation as the filesystem ages**, which is a known littlefs behaviour ([micropython#13209](https://github.com/micropython/micropython/issues/13209): module load times drop consistently as files are written).

If that holds, a periodic compaction — or simply the fact that a reflash-and-reseed restores it — is worth more than any tuning parameter here. Untested; needs a reformat of a real store to confirm, so it wants a board that can be wiped.

**Board note:** `ota_1` now holds a scratch FAT filesystem instead of an app image. Harmless (otadata points at `ota_0`, and `make firmware-flash-p4` erases otadata anyway), but a rollback slot is not there until the next full flash.

### nikola-j — 2026-08-14

## The aging hypothesis is CONFIRMED, and it is ~1.6x — with directory size a second, separate 1.5x

Owner cleared a wipe, so this was tested properly: baseline the real store, `erase_flash`, reflash, let the console re-seed, re-measure. The catch is that a fresh board seeds **34** carts where the aged one held **46**, and lookup cost is O(entries) — so a third run padded the fresh store back to 46 to separate the two effects.

All three at the same path depth (`/moy/carts/<cart>/main.py`), P4, 2026-08-14:

| filesystem | entries | `stat` deep | `listdir /moy/carts` |
|---|---|---|---|
| **aged** (months of commits) | 46 | **62.5 ms** | **677 ms** |
| fresh | 34 | 31.5 ms | 246 ms |
| **fresh, padded back** | **46** | **38.1 ms** | **442 ms** |

**Two independent effects, both real:**

1. **Aging — 1.6x.** At the same 46 entries, aged vs fresh is 62.5 vs 38.1 ms on `stat` and 677 vs 442 ms on `listdir`. A reflash-and-reseed genuinely gives that back. This is the documented littlefs behaviour ([micropython#13209](https://github.com/micropython/micropython/issues/13209)) and it means **the console really does get slower the longer it is used**, measurably, independent of how much is stored.

2. **Directory size — 1.5x for 12 more carts.** 34 -> 46 entries costs `listdir` 246 -> 442 ms (+80%) and `stat` 31.5 -> 38.1 ms (+21%). Every path operation pays for how many carts sit beside the one being opened, so this grows with the kid's library.

Together they are the whole 2x between a fresh 34-cart board and the aged 46-cart one, and they compound: an old console with a big library pays both.

## What this changes

- **A flat `/moy/carts` is a scaling problem, not just a slow spot.** The store puts every cart in one directory, so the cost of opening *any* cart grows with the number of carts. Sharding (a level of nesting) would bound it. That is a store-format change with a migration, so it wants its own issue — but it is now a measured problem rather than a theoretical one.
- **Compaction has a number.** ~1.6x is what a rewrite of the store would return. MicroPython exposes no online littlefs compaction, so the realistic forms are a periodic rewrite of the store, or simply knowing that a reflash restores it.
- **It is NOT an argument for FAT.** FAT's writes measured 4.4x slower on flash (see the previous comment); trading a 1.6x aging drift for a 4.4x write penalty on the console's hot path is a bad trade.

The board was left clean: erased, reflashed, re-seeded to 34 carts, padding removed.

### nikola-j — 2026-10-03

Closing. The question is settled:
- **FAT for carts was rejected on measurement.** Its writes measured 4.4x slower on flash.
- **The levers taken:** the littlefs size patch (`tools/patch_lfs_sizes.py`, both P4 builds, `tests/test_esp32_build_lib.py`) and fewer operations per path (5b244b6c, 53c7bbff).

The levers still open are now #235: store aging, a sharded `/moy/carts`, a FAT partition for regenerable data, and QIO flash.

---
_Generated by [Claude Code](https://claude.ai/code)_
