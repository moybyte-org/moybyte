# #183 — T-Deck: editing code hard-hangs the device (no serial output at all)

- **State:** CLOSED
- **Labels:** area:editor, maturity:prototype, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/183

## Description

**Owner report, 2026-07-31, on glass:** editing code on the T-Deck **freezes the device** (tried with Brick Siege). Nothing on serial afterwards — no traceback, no PERF lines, no output at all.

Filed as its own issue rather than folded into #172 (that one is an fps hunt on the same board) because this is a hard hang, not a slowdown.

## Why "no serial output" is the load-bearing detail

The T-Deck's USB-CDC **RX** is dead under the desktop, but **TX streams fine** — that's the measured 2026-07-10 verdict that replaced the old "the native loop starves USB" lore (PERF/HITCH lines flow for hours). So silence here does **not** mean "a message couldn't get out"; it means the loop stopped running.

That eliminates the ordinary shapes and leaves the ones that are silent by construction:

- A Python exception would print a traceback (and the console catches cart errors anyway). Not this.
- The documented **shared-SPI silent hang**: *"the write itself lands on SD, then resume freezes; no panic, USB stays enumerated but dead."* An editor edit → commit → `with_sd_live` write → next panel flush is exactly that sequence, on exactly that bus.
- A watchdog / hard fault after the output path is already gone.

This is the same shape as **#14** ("on-device: editing a cart can corrupt the SD / hang the launcher"), closed 2026-06-25 — i.e. before the native `moy_sd` live-attach path, before `_with_sd_synced`'s `comp.sync()` DMA drain, and before the whole v0.5 shell. Worth reading that issue's analysis first; it may be the same bug returning through a different door.

## The path under suspicion

On this board the editor's persistence lands on SD over the panel's SPI host:

`Project.commit_*` → `moy_carts.save_code` → `moy_fs._write_atomic` → `ws._with_sd` = `_with_sd_synced` (`comp.sync()` to drain the panel DMA, then `moybyte_sd.with_sd_live`) → …then the loop's next panel flush.

Commits fire on the typing-idle autosave debounce **and** on every exit path (tab-leave / PLAY / HOME / workspace swap) — there is no SAVE button — so "typed a few characters, then it died" and "left the tab, then it died" are different bracketings of the same suspect.

## Unknowns to pin first

- **When** does it hang — on opening the Code tab, on the first keystroke, or ~1s after typing stops (the autosave debounce)? The commit hypothesis predicts the last one, and #154 measured a commit at ~1.2s of blocking write work, so there should be a visible pause before the freeze.
- Brick Siege only, or any cart? (Brick Siege is a big `main.py`, so payload size is a variable.)
- Does RST bring it back, and is the cart intact afterwards — or is `main.py` truncated/corrupt (the #14 half that wasn't the hang)?
- **Which image is on the board?** Master hasn't built for T-Deck since #168 (the app image outgrew the 4MB OTA slot); the unblock changed the partition table, and a board flashed app-only over the old layout is its own failure mode. Worth recording the build before drawing conclusions from it.
- Same session as #182's web-view symptom? If the board was already hung when the browser was pointed at it, that report is a consequence, not a second bug — see the note there.

## How to look (T-Deck = TX-only, no REPL, so this is print-bracketing)

1. Print-instrument the commit path end to end (`commit_code` → `save_code` → `_write_atomic`'s five metadata ops → return → next frame). **The last line before the silence brackets the hang to one op** — that's the whole diagnostic, and it's cheap.
2. If the last print is *before* the write, it's the SD/mount path. If it's *after* the write and the next expected output is a frame, it's the panel flush — i.e. the documented shared-bus corruption, and the fix is upstream of the editor.
3. While instrumenting, respect the constraints that cause this failure mode in the first place: never tear the SD device down between ops, never reconfigure `TFT_CS`/`SD_CS`, and never flush the panel inside an SD session.

Related: #154 (the commit is ~1.2s of blocking write work — the same code path, measured on the P4), #14 (the closed original), #182 (same board, web view), #168 (unknown build/partition state on the board).

## Comments (5)

### nikola-j — 2026-07-31

Cross-ref: the same-session web-view symptom is recorded on #182 (device serves `GET /` fine but `GET /assets` returns `ERR_EMPTY_RESPONSE`). If the board was already hung from this bug when the browser was pointed at it, that report is downstream of this one — noted there.

### nikola-j — 2026-07-31

## The shared editing path is exonerated — this is device-side

Owner confirms the board was restarted before the web-view attempt, so #182 is a separate bug (root-caused there: `moy_webserver` never re-exported `effective_input_kinds`, so `/assets` raised and closed with zero bytes). This issue keeps the freeze.

**Ruled out by running it:** the whole shared editing path over the real Brick Siege cart on the host — 40 typing bursts, each followed by an idle window that fires the autosave commit (store write → journal snapshot → graduation check → op-history flush), then the tab-leave commits.

```
opened: Brick Siege  src bytes: 18550
burst  0  0.098s  journal=131 bytes
burst 10  0.061s  journal=1532 bytes
burst 20  0.053s  journal=2981 bytes
burst 30  0.052s  journal=4273 bytes
TOTAL 2.47s  worst burst 0.098s
tab -> sprites  0.003s   map 0.007s   config 0.002s   code 0.004s
```

Linear journal growth, no runaway, no unbounded loop, worst commit 98ms. So the hang is **not** in `Project.commit_*` / `moy_carts` / `op_history` / the debounce — it is in the device half (the SD/panel SPI session, a native module, or memory), and it needs glass.

Also checked and cleared while looking:

- `with_sd_live` is correct — mounts once, keeps the card resident, no per-op `sdspi_host_deinit`, leaves `TFT_CS`/`SD_CS` alone. The documented hang-maker is not present in the source.
- The `moy_gfx` span/fill kernels clamp their clip to the destination buffer's capacity (`moy_gfx_clip(dw, cap, ...)`), so the #163/#167 batch verbs are not writing out of bounds.
- The keyboard mode switch the Code tab triggers is correctly deferred to the #69 poller thread rather than writing I2C from the frame loop, so it is not a bus race.
- The compositor's DMA spin loops are guarded (`_await_dma`, `_drain_dma`), so neither can hang forever.

**The one unbounded wait left on that path** is inside `lcd_bus`: `_drain_dma`'s non-async branch ends in `tx_color(..., last=True)`, which is a C busy-wait (`while !trans_done`) with no cap of its own. That is where "the write lands on SD, then resume freezes" would actually stop. It is a hypothesis, not a finding.

## Shipped: the bracket that will name the op

The T-Deck cannot be interrogated (USB-CDC RX dead, no REPL) but **TX streams fine**, so the next flash prints its phase around every SD session — `moy_runtime.SD_TRACE`, on while this issue is open, and it only fires on commits, never per frame:

```
SD > sync            about to drain the panel DMA
SD > op (sync 3ms)   drain returned; about to touch the card
SD < op 812ms        the SD write returned
SD = panel ok        the first panel flush AFTER the session completed
```

Whichever line is **last** before the silence names the op that wedged:

| last line | verdict |
|---|---|
| `> sync` | the pre-op DMA drain — `comp.sync()` → `_drain_dma` → the `lcd_bus` busy-wait |
| `> op` | the SD write itself (`moy_sd` / `_write_atomic`) |
| `< op` with no `= panel ok` | **the next panel flush** — the documented shared-bus corruption, the predicted one |
| `= panel ok` | the SD session was survivable; the freeze is somewhere else entirely and this whole theory is wrong |

That last row matters as much as the others: it would send the hunt somewhere completely different (memory, the native canvas, the poller thread) instead of costing another session on the bus theory.

**To run it:** flash, open Brick Siege in the Editor's Code tab, type, and let it sit ~1.5s so the autosave debounce fires — with a serial reader attached (`make firmware-monitor-lilygo-micropython`, or anything passively reading `/dev/ttyACM*`; TX survives the desktop loop). Note the build state first: master has not built for T-Deck since #168, and that fix changes the partition table, so the first flash of such a build must be `make firmware-flash-lilygo-micropython-full-erase`.

Still unanswered from the original report, and worth capturing in the same session: does the board come back on RST, and is `main.py` intact afterwards or truncated?

### nikola-j — 2026-08-01

## Root-caused and fixed — it was `text_diff_op`, quadratic on MicroPython only

Verified on glass 2026-08-01, T-Deck. The bracket shipped in the previous comment did its job in one run.

### The measurement

```
COMMIT code=36908ms write=472 burst=36042 ops=0 journal=394 n=18553
HITCH  frame=37064ms ... ws(hi=0 hp=1 frm=37034)
```

**36 of the 37 seconds were inside `ws._close_code_burst()`.** Everything the issue suspected was innocent: the store write was 472ms, the journal append 394ms, `hist.flush()` 0ms — and every single `SD` bracket in the whole session closed with `SD = panel ok`, so **the shared-bus theory is dead** and the earlier "silence after `SD < op`" was just the stall starting there, not the panel hanging.

### The bug

`op_history.text_diff_op` found the common prefix with

```python
while i < n and before[i] == after[i]:
    i += 1
```

**MicroPython stores `str` as UTF-8, so `s[i]` walks from the start of the string** to find the i-th character. That makes the scan **O(n²) on device** — ~340M byte-steps for an 18.5KB `main.py` — while being perfectly linear on CPython, where indexing is O(1). The suffix loop is the same shape.

This is why it never showed up anywhere else: a host repro (40 autosave commits over the real Brick Siege) ran the identical code path in 2.5 seconds total. The bug is invisible on the machine the tests run on. It also scaled with *where in the file you typed* — the deeper the edit, the longer the prefix scan — which is why it looked nondeterministic.

Every editor tab and Writer share this function, so this was every large-document autosave, not just code.

### The fix

Scan in **byte space** (`bytes` indexing is O(1) on both runtimes) with a UTF-8 lead-byte backoff so a codepoint is never split, converting to a character `pos` only at the end — and skipping even that decode for ASCII.

Then a second pass after the first on-glass measurement: byte space made it O(n) but still **one interpreted iteration per byte** (~380ms/commit — a visible hitch on every typing pause, in the editor a kid lives in). Now it strides in 256-byte blocks compared with a single C-level slice compare, so the per-byte loop only runs inside the one block that differs: `~n/256 + 256` iterations instead of `n`.

### On glass, same test, same cart

| | `_close_code_burst` |
|---|---|
| before | **36,042 ms** |
| byte-space scan | 359–434 ms |
| + chunked stride | **17–48 ms** |

```
COMMIT code=829ms write=382 burst=17 ops=0 journal=430 n=18581
COMMIT code=845ms write=379 burst=19 ops=0 journal=447 n=18595
```

The editor no longer freezes.

### Tests

- **17 hand-written pairs + 7 chunk-boundary cases** checked against the original character-space implementation, kept in the test file as an oracle.
- **40,000 randomised differential pairs** (20k ASCII, 20k mixed 1/2/3/4-byte codepoints) against that oracle — zero mismatches, and every op verified to reconstruct its `after` when applied in character space.
- A **behavioural regression guard**: a `str` subclass counting `__getitem__`, asserting zero calls. This one is the important one — on CPython the quadratic version is *fast*, so no timing test could ever catch a reintroduction. Only the device pays.

All three fail on the old implementation (verified by reverting).

### What remains, and it is not this bug

The commit is now **~850ms, entirely SD**: `write ~380-477` + `journal ~430-450`. That is **#154** (`_write_atomic`'s five metadata ops per save), which until now had only P4 numbers — T-Deck/SD numbers posted there.

A separate ~1.9s stall in `handle_pointer` surfaced in the same session and is filed on its own.

### Diagnostics left in the tree

- `moy_runtime.SD_TRACE` (T-Deck) — the SD-session phase bracket. It did its job; **turn it off when closing this issue**.
- `HITCH ... ws(hi/hp/frm)` — the loop already measured all three and only printed the lump. Worth keeping: it is what turned "somewhere in the ws step" into a function name.
- `COMMIT code=… write=… burst=… ops=… journal=…` in `Project.commit_code`, perf_capture-gated and only printed above 500ms.

### nikola-j — 2026-08-01

Cross-ref: the ~1.9s `handle_pointer` stall that surfaced in the same verification session is now #184 — with #183 fixed and the commit down to ~850ms of SD (#154), that one is the biggest remaining hitch on the board.

### nikola-j — 2026-08-01

Closing: root-caused, fixed, and verified on glass — the editor no longer freezes.

`op_history.text_diff_op` scanned for the common prefix/suffix with `before[i] == after[i]`. **MicroPython stores `str` as UTF-8, so `s[i]` walks from the start of the string**, making the scan **O(n²) on device and O(n) on CPython**. An 18.5KB `main.py` cost ~340M byte-steps per autosave: **36 seconds of frozen console**, which read as a hardware hang and cost this issue a full round of SD/panel-bus theory. The SD write in that same commit was 472ms, and every `SD` bracket closed `= panel ok`.

Fixed by scanning in byte space (O(1) indexing on both runtimes, UTF-8 lead-byte backoff so a codepoint is never split), then striding in 256-byte blocks compared with a single C-level slice compare so the per-byte loop only runs inside the one block that differs.

| | `_close_code_burst` |
|---|---|
| before | **36,042 ms** |
| byte-space scan | 359–434 ms |
| + chunked stride | **17–48 ms** |

Shared by every editor tab and Writer, so this was every large-document autosave.

**The lesson worth keeping** (it is why this survived a green suite and a clean host repro): the bug is *invisible on the machine the tests run on*. A host repro ran 40 autosave commits over the same cart in 2.5 seconds. So the regression guard counts `str.__getitem__` calls via a `str` subclass rather than timing anything — a timing test on CPython would pass on the broken version forever. Backed by 40,000 randomised differential pairs (ASCII + mixed 1/2/3/4-byte codepoints) against the original implementation kept as an oracle.

### Follow-ups, both filed

- **#154** — the commit is now ~850ms, *entirely* two SD sessions (`write ~380-477` + `journal ~430-450`). T-Deck/SD numbers posted there; it had only P4 numbers before.
- **#184** — `handle_pointer` stalling ~1.9s, now the largest hitch on the board.

### Diagnostics kept

`moy_runtime.SD_TRACE` stays **ON** deliberately: it is the instrument for #154, which is now the whole remaining editor-save cost. One line to flip when that closes. `HITCH ... ws(hi/hp/frm)` and the `COMMIT` stage line stay too — splitting the `ws` lump is what turned a 37-second mystery into a function name in a single run, and #184 needs the same move on `hp`.
