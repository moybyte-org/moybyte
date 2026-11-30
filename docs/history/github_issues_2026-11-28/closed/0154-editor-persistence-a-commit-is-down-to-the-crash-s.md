# #154 — Editor persistence: a commit is down to the crash-safety contract plus the syntax gate

- **State:** CLOSED
- **Labels:** area:perf, area:editor, area:p4, maturity:device, area:tdeck, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-25
- **Updated:** 2026-09-20
- **Closed:** 2026-09-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/154

## Description

Split out of the 2026-07-25 on-glass P4 session (owner report: "slow switching between project tabs"). The immediate cause — an unconditional hard commit on every tab leave — was fixed first (a clean-tab guard in `EditorApp.save_tab`, tab switches 0.5–1.6s → ~1ms). This issue is the remaining half: when there IS something to save, persisting it blocks the interaction.

## What a store write costs: a FLOOR plus the PAYLOAD

**It is not metadata, and it is not independent of size.** That is what this issue said until 2026-09-19, off five littlefs metadata ops (`.tmp` write, stat, remove `.bak`, two renames) that the publish-marker rework (`5b244b6`, lever 2 below) deleted. The dance is gone and with it the ~800 ms fixed cost every plan here was built on; what remains is proportional. Three points on one board (P4, internal-flash littlefs, measured 2026-09-19):

| payload | write |
|---|---|
| 450 B (`commit_code`, small file) | ~110 ms |
| `system.json` (`ws.prefs.persist()`) | 125 ms steady, 1,691 ms on the first cold write |
| 33 KB (`commit_sprites`) | 1,366–1,377 ms |

So: a **~110 ms floor plus roughly 25 KB/s** — and `_write_atomic` writes the payload more than once (the publish marker, the `.bak` redo log, the file), so the medium's real rate is about double that.

The consequence for planning is the opposite of what the old reading implied: **the way to make a save cheap is to write fewer bytes**, and any scheme that trades bytes for metadata ops now loses.

**The T-Deck's card is the same shape with different constants** (carts on SD, measured 2026-09-20): a write costs **32 ms per file OPEN plus 7.1 ms/KB**. An empty file is 32 ms; 1 KB 42; 5 KB 76; 20 KB 187; 60 KB 487; 120 KB 915 — so the marginal rate is 140 KB/s. Reads run ~430 KB/s, four times faster. Chunking inside one open buys nothing (20 KB as twenty 1 KB writes is 189 ms against 187), while twenty *separate* 1 KB files cost 812 ms — the per-open tax, twenty times. A rename is 31 ms, a crc32 over 20 KB is 17–19 ms.

So on this board a save is priced by bytes AND by file count, and `_write_atomic` spends three opens per published file.

## Where that leaves each lever

**1. Defer the commit off the interaction** (owner's suggestion, 2026-07-25). Take persistence off the tap entirely: mark the debt, pay it behind the frame that already painted the destination, and on every hard exit. The console has this contract for `pmem` (#66: RAM + a dirty mark, `Pmem.flush()` at cart exit / crash capture / workspace swap / a 60 s frame-boundary tick).
   - **DONE 2026-09-20** for the tab switch (`EditorApp.commit_later`/`flush_pending`, `ws.defer(..., toast=False)`): the tap costs 1 ms on the T-Deck where it cost 2.2 s, and the commit rides the same `ws.defer` tail #184 already uses for PLAY and a cart launch. Exposure is one frame, not the idle debounce's seconds, and `save_current` pays the debt before every hard exit does its own write.
   - The idle debounce that covers EVERY tab (not just code) landed separately — `HistoryRouter.idle_tick`, 3 s typing / 5 s drawing.

**2. Write fewer bytes.**
   - **DONE:** the publish-marker rework (`5b244b6`) removed the metadata floor — ~800 ms → ~110 ms per write.
   - **DONE 2026-09-20:** `SpriteSheet.to_hex` stops at the last painted row and encodes through `binascii.hexlify` instead of a per-pixel `"%x"`. Brick Siege's sheet is 16 painted rows of 256, so its blob went 33,023 → 2,063 characters and the serialize 1,322 → 16 ms; `commit_sprites` on the T-Deck went 2,163 → 253 ms. A short blob is the format's own case (`_fill_hex_grid` lands one in the top rows with tile ids unchanged), so nothing migrates.
   - **DECLINED for now:** a row-level DELTA write of `sprites.moygfx`. `_read_recover`'s rule is "the published file is a strict PREFIX of the backup's payload", which is exactly what an interrupted whole-file publish leaves; an in-place row patch leaves a full-length file with some rows old, which that rule cannot see. Making it see one means the `.bak` becomes a row-delta log and every writer's guarantee changes. Not worth it while the payload is 2 KB.
   - Also declined: caching the hex per row on the sheet. `moy_sheet_pset` in libmoy writes the same buffer from C on the Lua tier (a cart's `sset`), so a Python-side cache would go stale invisibly and write the wrong art.
   - **DONE 2026-09-20:** the journal stops writing the payload a THIRD time. Every `commit_*` verb publishes through `_write_atomic` first, which leaves a stamped copy of exactly those bytes in `<file>.bak` — and that file is spent the moment the publish returns, because the marker's stamp fits the published file so no reader opens it again before the next save. The snapshot now CLAIMS it (`moy_fs._claim_bak`: one stamp-line read to prove it is the right bytes, then a rename). 189 ms → 39 ms on a 20 KB `main.py`, and a code commit puts 41 KB on the card instead of 61.5 KB. Bytes that were never published — the graduation BASELINE entry — fail the stamp check and still get a written snapshot.
   - **DONE 2026-09-20:** entries carry their snapshot's `crc` beside `len`, so the no-op check ("a debounce fired with nothing changed") is a crc over the new text (19 ms) instead of reading the last snapshot back off the card (52 ms).
   - **DONE 2026-09-20:** `cursor.json` exists only while something is REWOUND. An absent cursor already means "every file at its newest entry" — the safe state this journal documents — and that is exactly the map every commit leaves when the kid has not pressed UNDO, so a normal commit removes it instead of writing it: 131 ms of three file opens for ~200 bytes, gone. An undo writes it (that position cannot be recomputed); a redo back to the top removes it again. The rotation byte-total moved out of that file and is summed from the entries' own `len` — derived, so it cannot drift, and it costs no `os.stat` per snapshot.
   - **MEASURED AND REJECTED: deflating the snapshot.** The obvious "write fewer bytes" move is 15× worse than what it saves. Compressing 20,536 chars on the T-Deck's S3 costs **2,874 ms** (ratio 47.3%; inflate is only 54 ms) against the 190 ms write it would cut to 107. MicroPython's `deflate` compressor is not in the same cost class as its decompressor. Do not re-propose.
   - **DECLINED: a snapshot every N commits with ops in between** (this issue's own earlier next step). It buys what the claimed backup buys and pays for it with the property the journal is built on — "one bad snapshot loses one step, never the whole history" — and it needs the op batch to be present and exactly replayable, which it only is while the code editor is live.
   - **DECLINED: spreading a write across frames.** SD shares the panel's SPI host on the T-Deck (`ws._with_sd` drains panel DMA before every session), so a write held open across frames blocks the display. Not available on this board.

## What a save costs now, and what is left is the contract

On the T-Deck (carts on SD, Brick Siege's 20,536-char `main.py`, 2026-09-20):

| | ms |
|---|---|
| tab switch with a dirty sprite tab — the tap | **1** |
| …the commit paid behind that frame | 253–265 |
| `commit_code` | **725 / 740 / 746** (was 1,004 / 1,026 / 1,035) |

Every millisecond of that 740 is now accounted for:

| ms | what |
|---|---|
| **439** | the store write — 41 KB (the file AND its stamped `.bak`) plus the marker, at 32 ms/open + 7.1 ms/KB |
| **106** | `runtime_compile_check` — MicroPython compiling 20 KB, the gate that licenses the write |
| 39 | the snapshot: one stamp-line read + one rename |
| 29 | `journal.jsonl` read + the raw line append |
| 40 | crc (19) + `text_diff_op` (19) + the text join (2) |
| 10 | the cursor — a failed unlink, because it is not there |
| ~77 | the op-history drain, the graduation check, `set_source`, interpreter overhead |

**545 of the 740 ms is the two things that make a save safe** — the payload written twice (once as the file, once as the crash backup that catches a FAT torn write) and the syntax gate that stops a half-typed line being published — and both sit at the medium's measured ceiling. Everything discretionary is gone.

Harness: `tools/p4_autotest.py` + the `py`/`state` serial commands make all of this re-measurable in one command, on any board.

## Comments (4)

### nikola-j — 2026-08-01

## T-Deck / SD numbers — this issue is now the whole remaining editor-save cost on that board

Measured on glass 2026-08-01 while chasing #183 (which turned out to be an unrelated quadratic in `text_diff_op`). With that fixed, **everything left in a code commit is this issue**:

```
COMMIT code=967ms write=477 burst=48 ops=0 journal=442 n=18576
COMMIT code=829ms write=382 burst=17 ops=0 journal=430 n=18581
COMMIT code=845ms write=379 burst=19 ops=0 journal=447 n=18595
COMMIT code=883ms write=410 burst=34 ops=1 journal=438 n=18598
COMMIT code=902ms write=403 burst=48 ops=0 journal=451 n=18601
```

(`write` = `save_code` → `_write_atomic`; `journal` = `journal_append`; `burst`/`ops` = the in-RAM op-history work, now negligible. Brick Siege, 18.5KB `main.py`, T-Deck carts on **SD** via the native `moy_sd` attach.)

So on the T-Deck a code autosave is **~830–970ms, of which ~810–920ms is two SD sessions** — and it fires on every typing pause, so the kid feels it constantly while writing code.

Notable against the P4 numbers already in the body:

- The split is **roughly even between the store write and the journal append** here (~390 / ~440), where the P4 measured 815–867 for the write and 173 for the journal. The journal's full-file snapshot is proportionally much more expensive on SD/FAT.
- The **payload-independence holds on this board too**: a 450-byte P4 write cost the same as a 16KB one, and these ~380ms writes are of an 18.5KB file.

Per-op detail is available from the same session — the T-Deck build now brackets every SD session (`moy_runtime.SD_TRACE`, added for #183):

```
SD > sync
SD > op (sync 0ms)
SD < op 474ms          <- save_code
SD > sync
SD > op (sync 0ms)
SD < op 440ms          <- journal_append
COMMIT code=967ms write=477 burst=48 ops=0 journal=442
```

Ordinary non-commit SD ops in the same session run **6–33ms**, so the ~400ms is specifically the atomic-publish dance, not the card. That is the same conclusion the P4 reached by a different route, on a different filesystem — which makes lever 2 (a cheaper publish scheme) look like the portable fix rather than a per-board tune.

Note when working this: `_write_atomic` is reached through `ws._with_sd` on the T-Deck, and that wrapper drains the panel DMA (`comp.sync()`) first because SD shares the display's SPI host. The drain measured **0–1ms** every time, so it is not part of the cost.

### nikola-j — 2026-09-18

## Re-measured on glass (P4, 2026-09-19) — the ~800 ms fixed cost this issue is built on is GONE, and what is left is bandwidth

Anyone planning off the table above would chase a metadata cost that no longer exists. Same board, same internal-flash littlefs, measured through the real `Project` calls:

| what | this issue (2026-07-25) | today |
|---|---|---|
| `commit_code`, small file | **~980 ms** (write 808 + journal 173) | **109 / 110 / 116 ms** |
| `ws.prefs.persist()` (system.json, same `_write_atomic`) | — | **125 ms** steady (1,691 ms on the first, cold write) |
| `commit_sprites` total | ~1.2 s | **2.1 / 2.3 s** (first 4.8 s cold) |
| └ `sheet.to_hex()` | 220 ms | **484 / 484 / 723 ms** |
| └ store write (33,023-char payload) | 815–867 ms | **1,366 / 1,377 ms** (first 3,075 cold) |

**Lever 2 landed and worked.** The per-write metadata floor is down from ~800 ms to ~110 ms — that is the publish-marker rework (`5b244b6`), and it is why `commit_code` is now a ninth of what this issue reports. The "slow switching between project tabs" complaint this was split out of is answered for code.

**But the issue's central claim is now false and should not be carried forward:** *"the write cost is essentially independent of payload size — it's metadata, not bandwidth."* Three points on one board say otherwise — 450 B → ~110 ms, system.json → 125 ms, 33 KB → ~1,370 ms. That is a ~110 ms floor plus roughly **25 KB/s**, and `_write_atomic` writes the payload more than once (publish marker, `.bak` redo log, the file), so the effective rate is about double that. The cost is proportional now because the thing that used to dominate it isn't there.

**So the remaining problem is the sprite path specifically, and it is bigger than the headline.** `commit_sprites` is ~2.1 s, not 1.2 s — not a regression in the write but a 33 KB payload meeting a bandwidth-bound writer, plus `to_hex()` itself now costing **~500 ms** on its own, which the old split charged 220 ms. Two levers left, and they are different from the two in the body:

1. **Defer to idle** (lever 1 here, untouched) — still the right answer for a 2 s stall the kid is watching.
2. **Stop rewriting the whole sheet.** Now that cost tracks bytes, a full-sheet rewrite per commit is the expense; a dirty-region or delta write is what a bandwidth-bound writer wants. The old "it is metadata, size does not matter" reading is exactly what would have ruled this out.

Also worth fixing while nearby: `runtime/editor_app.py` still prices `_write_atomic` at "~800ms" in two docstrings, and `runtime/crash_guard.py` justifies its arm/heal design with "on the P4 a settings write is ~800 ms of flash" — measured 125 ms. Those claims decide designs, so they are the stale kind that bites.

Method: attach, `py ws.exit()`, `open_in_editor`, then time the real `commit_code` / `to_hex` + `save_sprites` calls three times each (first call reported separately — it is a cold block).

### nikola-j — 2026-09-19

## Landed: the tab switch stops paying, and the sprite blob stops carrying rows nobody painted

Measured on the T-Deck (carts on **SD**), same board, same cart (Brick Siege, 18.5 KB `main.py`), before and after — the "before" column is this board on today's tip, not the 2026-07 P4 numbers in the body.

| | before | after |
|---|---|---|
| **tab switch off a dirty sprite tab — the tap the kid watches** | **2,197 / 2,415 ms** | **28 / 1 / 1 ms** |
| …the commit, paid behind the frame that painted the new tab | (was inside the tap) | 264 / 265 / 258 ms |
| `sheet.to_hex()` | 1,322 / 1,322 / 1,325 ms | **17 / 16 / 16 ms** |
| `commit_sprites` | 2,809 / 2,199 / 2,163 ms | **262 / 264 / 253 ms** |
| `sprites.moygfx` payload | 33,023 chars | **2,063 chars** |
| `commit_code` (20,476-char `main.py`) | 584 / 591 / 581 ms | 608 / 621 / 691 ms (untouched) |
| leaving Scene / leaving Music, untouched | 1 ms | 1 ms |

Split of the old 2,163 ms sprite commit on this board: `to_hex` 1,322 + store write 698 + journal 137. **`to_hex` was 61% of it** and never touched the card — the P4's 484 ms for the same call is the same shape one tier up.

### Lever 1 — the switch owes its commit instead of taking it

`EditorApp.commit_later` / `flush_pending`, over `ws.defer(fn, toast=False)`.

A tab switch is the ONE leaving event that is not a boundary: the project stays open, every editor core stays live, the bytes are still in RAM. Writing inside the tap buys nothing but a shorter power-loss window and charges the kid the whole write for it. So the switch records the debt and the `ws.defer` tail — the mechanism #184 already uses for PLAY and a cart launch — pays it behind the frame that has already painted the destination.

- Exposure is **one frame**, not the idle debounce's 3–5 s, because the queue drains at that same frame's tail.
- `save_current()` pays anything owed FIRST, and every hard exit already calls it (go home, the context-X, a window close, a workspace swap, PLAY, the OTA reboot). The frame drain is a courtesy; the guarantee is unchanged.
- `defer` grew a quiet lane: a `LOADING...` pill over a tab that has finished switching would announce the one thing the shell promises never to show (`shell_ux_v1.md` §7, save is invisible). Without it the shell goldens moved, which is how it was caught.

Guards: `tests/test_autosave_exit.py` now pins all three halves — the switch writes nothing inside itself, the next frame writes, and a hard exit with NO frame in between still lands the edit (plus the workspace-swap boundary).

### Lever 2 — write fewer bytes

`SpriteSheet.to_hex` now (a) packs pixel pairs and hexes them with `binascii.hexlify` — the exact inverse of the `bytes.fromhex` + `_NIBBLES` decode that was already there — and (b) **stops at the last painted row**.

A short blob is the format's own case: `_fill_hex_grid` lands one in the TOP rows with tile ids unchanged, which is what every pre-512 cart and every PICO-8 import already is. So nothing migrates, and the round trip is exact — verified on glass by painting at (3, 200), committing, and reloading from the card: 25,928 chars, pixels identical, `pget(3,200) == 11`. `TileMap.to_hex` takes the same call with nothing to pack (14 ms → 1 ms on a 15×15 map).

One contract had to be restated rather than kept: `test_gfx_roundtrip_stable` asserted the vendored p8 converter's blob IS `to_hex`'s output character for character (which is what licenses the converter to skip a normalization pass). The stdlib converter emits all 128 rows; the editor now cuts the blank tail. The fixed point is now stated in PIXELS plus a prefix match, which still catches every way the converter could really be wrong — nibble order, row width, hex case, a shifted row — and additionally pins that the rows it emits past the editor's are actually blank.

Encoder candidates benchmarked on glass against the live sheet, all byte-identical to the old output: per-row pack + hexlify **207 ms**, per-row table 309, whole-sheet pack 614, table 783, `map` 868, the old `"%x"` 1,344. Row-at-a-time wins because the big intermediate buffers cost more than the loop saves. `bytearray.translate` does not exist on MicroPython.

### Two things considered and declined, with the reason

- **A row-level DELTA write of `sprites.moygfx`.** `_read_recover`'s rule is "the published file is a strict PREFIX of the backup's payload" — exactly what an interrupted whole-file publish leaves. An in-place row patch leaves a full-length file with some rows old, which that rule cannot see; making it see one turns the `.bak` into a row-delta log and changes every writer's guarantee. Not worth it now that the payload is 2 KB.
- **Caching the hex per row on the sheet.** libmoy's `moy_sheet_pset` writes the SAME buffer from C on the Lua tier (a cart's `sset`), and it bumps no Python-side generation — so the cache would go stale invisibly and write the wrong art to the card. That is a data-loss shape, not a perf trade.

### The body's central claim was false and has been rewritten, not appended to

*"the write cost is essentially independent of payload size — it's metadata, not bandwidth"* described five littlefs metadata ops that `5b244b6` deleted. The body now states what a write is: a **~110 ms floor plus roughly 25 KB/s**, with `_write_atomic` putting the payload down more than once. The consequence is the opposite of the old reading, and it is what made lever 2 the trim rather than a cheaper publish scheme.

Also corrected: the body's "Scene and Music have no `dirty` flag on their editor cores" — they have had one since `5f25306`, and on glass today both tabs leave in **1 ms**. `_tab_is_clean` covers the whole ladder.

### Stale claims fixed while nearby

`runtime/editor_app.py`'s "~850ms SD" on the PLAY defer, `docs/app_api_v1.md`'s "~800ms on the P4" for a `close()` write, and the tab-switch-hard-commits wording in `docs/shell_ux_v1.md` §6/§7, `runtime/README.md` and `editor_app.py`'s own header. (The two `_write_atomic` docstrings and `crash_guard.py`'s "~800 ms of flash" were already corrected by `bc9017e`.)

### Left open, with the next step

`commit_code` is untouched: **~600 ms for a 20 KB file**, roughly half the store write and half the undo journal's full-file snapshot, on every typing-idle debounce. It lands in a gap rather than mid-keystroke, so the kid does not watch it — but it is still most of a second of frozen loop on a long file, and it is what this issue has left. **Next step: the journal's snapshot.** `_journal` appends the WHOLE file per commit where the op batch riding beside it already describes the change; a snapshot every N commits with ops in between would halve the code commit without touching the store write. `tests/test_autosave_exit.py` + `tools/p4_autotest.py` make it re-measurable in one command.

Verified: full `pytest`, the shell goldens, and `tests/test_tdeck_on_glass.py` (15 passed) against a T-Deck flashed with this build.

### nikola-j — 2026-09-20

## Landed: the commit stops writing the kid's file a third time, and stops writing the cursor at all

Measured on the T-Deck (carts on **SD**, Brick Siege's 20,536-char `main.py`), one flashed image per column, same board, same session.

| | before | after |
|---|---|---|
| **`commit_code`** | **1,004 / 1,026 / 1,035 ms** | **725 / 740 / 746 ms** |
| store `_write_atomic(main.py)` | 449 | 439 |
| journal snapshot WRITE | 189 | — *(claimed: 8 ms stamp read + 31 ms rename)* |
| dedup read of the previous snapshot | 52 | — *(19 ms crc, no read)* |
| `cursor.json` write | 131 | — *(absent while nothing is rewound)* |
| `cursor.json` reads | 2 × 9 | — |
| `journal.jsonl` read | 11 | 13 |
| **bytes written per commit** | **61.5 KB** | **41 KB** |

### First, what the card actually charges

Everything below rests on this, and it was worth measuring before touching anything: a write on this board costs **32 ms per file OPEN plus 7.1 ms/KB**. An empty file is 32 ms; 1 KB 42; 5 KB 76; 20 KB 187; 60 KB 487; 120 KB 915 — marginal rate 140 KB/s. Reads run ~430 KB/s. Chunking inside one open buys nothing (20 KB as twenty 1 KB writes: 189 ms vs 187); twenty *separate* 1 KB files cost 812 ms. A rename is 31 ms; a crc32 over 20 KB is 17–19 ms.

So a save is priced by bytes **and** by file count — and a code commit was opening six files to publish one.

### Lever 1 — the snapshot is the publish backup, claimed

`_write_atomic(main.py, src)` leaves `main.py.bak` holding a stamped copy of exactly the bytes it just published, and that file is **spent the moment the publish returns**: the marker's stamp fits the published file, so `_read_recover` never opens the backup again before the next save overwrites it. The journal was then writing those same 20 KB a third time, under a different name.

It now claims that file instead — `moy_fs._claim_bak`: read the backup's one stamp line, compare it to the caller's own `_stamp_of(data)`, and `os.rename` it into `journal/s/`. **189 ms → 39 ms**, and a third copy of the kid's file stops reaching the card at all.

The stamp check is what makes it safe rather than clever: bytes that were *never* published — the graduation BASELINE entry, which journals source the live file does not hold — fail it and fall through to a written snapshot. The claimed file keeps its stamp line and the entry is marked `"stamped": 1`, so it reads back through `_read_stamped`, which validates a **crc over the payload** — strictly more than the old `len` check could see.

### Lever 2 — the no-op check stops reading the snapshot back

Entries now carry `crc` beside `len`. "A debounce fired with nothing changed" is answered by a crc over the new text (19 ms) instead of pulling the previous snapshot off the card (52 ms). Older entries have no crc and are still compared by reading.

### Lever 3 — the cursor exists only while something is REWOUND

`cursor.json` cost **131 ms** — three file opens (marker, `.bak`, the file) for ~200 bytes, the second-largest item in the whole commit.

An absent cursor already means "every file at its newest entry"; this journal has documented that as the safe state from the start. And that is *exactly* the map a commit leaves whenever the kid has not pressed UNDO. So a commit whose map equals that default **removes** the file instead of writing it, and the next read finds nothing and defaults. An undo writes it — a rewound position is the one thing nothing can recompute — and a redo back to the top removes it again.

The rotation byte-total lived in that file, so it moved: it is now summed from the entries' own `len`. Derived, so it cannot drift the way a carried counter could, and it replaces an `os.stat` per snapshot (a file lookup each, on a card) with arithmetic over dicts that are already parsed.

### And a latent one, found while in there

`cursor.json` was **written** through `_write_atomic` but **read** with a plain `_read` — so the backup beside it was never consulted, and the three-write publish was paying for a recovery nothing had wired up. The module's own docstring claimed it was "torn-write-proof" via an "atomic rename" that `5b244b6` had already deleted. It now reads through `_read_recover`, and `test_a_torn_cursor_is_recovered_not_defaulted` tears a cursor mid-publish and proves the position survives instead of falling back.

### Measured and rejected

- **Deflating the snapshot** — the obvious "write fewer bytes" move, and **15× worse than what it saves**: compressing 20,536 chars on this S3 costs **2,874 ms** (ratio 47.3%; inflate only 54 ms) against the 190 ms write it would cut to 107. MicroPython's `deflate` compressor is not in the same cost class as its decompressor. Do not re-propose.
- **A snapshot every N commits with ops in between** — this issue's own earlier next step. It buys what lever 1 buys and pays with the property the journal is built on ("one bad snapshot loses one step, never the whole history"), and it needs the op batch present and exactly replayable, which it only is while the code editor is live.
- **Spreading a write across frames.** SD shares the panel's SPI host here (`ws._with_sd` drains panel DMA before every session), so a write held open across frames blocks the display.

### Where the remaining 740 ms goes — all of it

| ms | what |
|---|---|
| **439** | the store write: 41 KB (the file AND its stamped `.bak`) + the marker |
| **106** | `runtime_compile_check` — MicroPython compiling 20 KB |
| 39 | the snapshot: stamp read + rename |
| 29 | `journal.jsonl` read + raw line append |
| 40 | crc 19 + `text_diff_op` 19 + text join 2 |
| 10 | the cursor (a failed unlink) |
| ~77 | op-history drain, graduation check, `set_source`, interpreter overhead |

**545 of it is the contract, not waste**: the payload written twice — once as the file, once as the crash backup that catches the FAT torn write nothing else can see — and the syntax gate that stops a half-typed line being published. Both are at the medium's measured ceiling. Closing.

### Guards

`tests/test_journal.py` gained seven: a published commit claims its backup and writes no snapshot payload; bytes that were never published get a written one; both kinds walk in one history; a same-length corruption of a claimed snapshot is refused and the live file left alone; a no-op answers from the stamp without reading `s/`; one cursor read per commit; a commit with nothing rewound writes no cursor while an undo writes one atomically and a redo removes it again. Plus the torn-cursor recovery above. The four suites that read a snapshot file directly now read it through `_journal_read_snap`, which is the contract that actually matters.

On glass: `commit_code` ×4 with the file-op trace above, then undo ×2 / redo ×2 against the real journal — each step byte-identical to what its entry says it holds, crossing from claimed entries to a pre-change plain one. `tests/test_tdeck_on_glass.py` 15/15. Full `pytest` 5,125 passed.
